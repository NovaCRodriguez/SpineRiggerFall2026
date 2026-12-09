import  importlib

import mayaRiggingTools.core.mayaWidget
import mayaRiggingTools.core.mayaUtilities
import mayaRiggingTools.core.controllerStyle

importlib.reload(mayaRiggingTools.core.mayaWidget)
importlib.reload(mayaRiggingTools.core.mayaUtilities)
importlib.reload(mayaRiggingTools.core.controllerStyle)


from mayaRiggingTools.core.mayaWidget import QMayaWidget
from mayaRiggingTools.core.controllerStyle import ControllerStyleWidget
from mayaRiggingTools.core.mayaUtilities import (GetParent,
                                                 GetShortName,
                                                 CreateBox,
                                                 CreateSquare,
                                                 LockAndHideAttrs,
                                                 SetCtrlThicknessAndColor,
                                                 GetPosAsMVec,
                                                 SetPosToMVec)
from PySide6.QtWidgets import (QVBoxLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QMessageBox,
                               QSpinBox, QComboBox, QCheckBox)
from PySide6.QtGui import QRegularExpressionValidator
import maya.cmds as mc

#api 2.0 has the curve math we need (length, point at a length along the curve)
import maya.api.OpenMaya as om2
from maya.OpenMaya import MVector

#how the spine is built:
#   user curve -> duplicated, frozen, and rebuilt into a smooth 5 cv "driver" curve
#   bind joints are placed evenly along the driver curve
#   an ik spline handle makes the bind joints follow the driver curve
#   3 driver joints (hip, mid, chest) are skinned to the driver curve, controllers move the driver joints
#   so: controller -> driver joint -> driver curve -> ik spline -> bind joints

RIG_TYPE_AUTO = "Auto"
RIG_TYPE_BIPED = "Biped"
RIG_TYPE_QUADRUPED = "Quadruped"

#the only real differences between a biped and a quadruped spine live in this table
#secondaryAxisOrient: which world direction the joints' local Y axis points to
#   biped spine goes up (+Y), so local Y points forward (+Z)
#   quadruped spine goes forward (+Z), so local Y points up (+Y)
#cogPercent: where the center of gravity controller sits along the spine (0 = hip end, 1 = chest end)
#   biped balances over the pelvis, quadruped balances around the middle of the back
RIG_TYPE_SETTINGS = {
    RIG_TYPE_BIPED: {"secondaryAxisOrient": "zup", "cogPercent": 0.0},
    RIG_TYPE_QUADRUPED: {"secondaryAxisOrient": "yup", "cogPercent": 0.5},
}

#where the hybrid fk controllers sit along the spine (percent of the curve length)
FK_CTRL_PERCENTS = (0.0, 1.0 / 3.0, 2.0 / 3.0)

#only used when clavicles are loaded: where the chest controller's shape is drawn
#between the last spine joint (0) and the center of the clavicles (1), 0.5 = halfway
CHEST_CTRL_SHAPE_PERCENT = 1.0

#only used when clavicles are loaded: how far the front and back of the upper chest "collar" controller
#dip down, as a fraction of its radius (0 = a flat circle, bigger = drapes lower over the shoulders)
UPPER_CHEST_DROP = 0.5

#a clavicle (or an existing spine joint) can't be constrained if any of these are already connected or locked
CLAVICLE_CONSTRAIN_ATTRS = ("tx", "ty", "tz", "rx", "ry", "rz")


def GetCurveFn(curve):
    #MFnNurbsCurve is the api "function set" that can do math on a curve shape
    sel = om2.MSelectionList()
    sel.add(curve)
    dagPath = sel.getDagPath(0)
    #we have the transform, the curve data lives on the shape under it
    dagPath.extendToShape()
    return om2.MFnNurbsCurve(dagPath)

def GetPointAtLengthPercent(curveFn, percent):
    #curve parameters are NOT spread evenly along a curve, so 50% of the parameter is not always the middle
    #findParamFromLength converts a real distance along the curve into a parameter, which keeps joints evenly spaced
    param = curveFn.findParamFromLength(curveFn.length() * percent)
    point = curveFn.getPointAtParam(param, om2.MSpace.kWorld)
    return MVector(point.x, point.y, point.z)

def CreateCtrlWithGrp(name, size, shape="circle"):
    #every controller gets an offset group (_grp) so the controller itself starts with zeroed transforms
    if shape == "box":
        ctrl = CreateBox(name, size)
    else:
        #nr=(1,0,0) makes the circle face down the joint's X axis, which is the direction the spine goes
        ctrl = mc.circle(n=name, r=size, nr=(1, 0, 0), ch=False)[0]

    #the ctrl is at the origin, so the group's pivot is also at the origin, moving the group moves both
    ctrlGrp = mc.group(ctrl, n=ctrl + "_grp")
    return ctrl, ctrlGrp


def GetChainBetween(startJnt, endJnt):
    #walks up from the end joint until it reaches the start joint, returns [start, ..., end]
    #returns None if the start joint is not above the end joint
    chain = [endJnt]
    current = endJnt
    while current != startJnt:
        current = GetParent(current)
        if not current:
            return None
        chain.append(current)
    return chain[::-1]


class SpineRiggerException(Exception):
    pass

class SpineRigger:
    def __init__(self):
        self.nameBase = None
        self.curve = None
        self.jointCount = 7
        self.rigType = RIG_TYPE_AUTO
        self.stretch = True
        self.hybridFK = True
        self.reverseCurve = False
        #optional, 1 or 2 clavicle joints, used when the spine joints stop below the shoulders
        self.clavicleJnts = []
        self.constrainClavicles = True
        #optional, the character's existing spine joints (hip -> chest)
        #without these the rig builds its own joints and the character's real spine never moves,
        #only the constrained clavicles (shoulders) would follow the controllers
        self.spineJnts = []
        self.controllerSize = 10
        self.controllerThickness = 2
        self.controllerColor = (1.0, 1.0, 0.0) #rgb 0-1, yellow

        #filled in while rigging so the ui can tell the user what was built
        self.usedRigType = None

    def CollectSelectionAsCurve(self):
        selection = mc.ls(sl=True, long=True)
        if not selection or len(selection) != 1:
            raise SpineRiggerException(f"{selection} is the wrong selection, please select only the spine curve.")

        selected = selection[0]
        #if the user picked the shape (ex: in the outliner with shapes shown), use its transform instead
        if mc.objectType(selected) == "nurbsCurve":
            selected = GetParent(selected)

        curveShapes = mc.listRelatives(selected, s=True, type="nurbsCurve", fullPath=True) or []
        if len(curveShapes) != 1:
            raise SpineRiggerException(f"{GetShortName(selected)} is not a single nurbs curve, please draw the spine with the CV or EP curve tool.")

        self.curve = selected

    def CollectSelectionAsClavicles(self):
        #nothing selected clears the clavicles, so the user can go back to a normal chest
        selection = mc.ls(sl=True, long=True) or []
        if len(selection) > 2:
            raise SpineRiggerException(f"{len(selection)} objects selected, please select 1 or 2 clavicle joints (or nothing to clear).")

        for selected in selection:
            if mc.objectType(selected) != "joint":
                raise SpineRiggerException(f"{GetShortName(selected)} is not a joint, please select the clavicle joint(s).")

        self.clavicleJnts = selection

    def CollectSelectionAsSpineJoints(self):
        #nothing selected clears the spine joints, so the user can go back to building from a curve
        selection = mc.ls(sl=True, long=True) or []
        if not selection:
            self.spineJnts = []
            return

        if len(selection) != 2:
            raise SpineRiggerException(f"{len(selection)} objects selected, please select the first (hip) and last (chest) spine joint.")

        for selected in selection:
            if mc.objectType(selected) != "joint":
                raise SpineRiggerException(f"{GetShortName(selected)} is not a joint, please select the first and last spine joint.")

        #the hierarchy decides the order, so it doesn't matter which one was selected first
        chain = GetChainBetween(selection[0], selection[1]) or GetChainBetween(selection[1], selection[0])
        if not chain:
            raise SpineRiggerException(f"{GetShortName(selection[0])} and {GetShortName(selection[1])} are not in the same joint chain, "
                                       "one has to be a parent (or grandparent...) of the other.")

        if len(chain) < 3:
            raise SpineRiggerException("A spine needs at least 3 joints, please select a longer chain.")

        self.spineJnts = chain

    def CheckSpineJoints(self):
        for jnt in self.spineJnts:
            if not mc.objExists(jnt):
                raise SpineRiggerException(f"Spine joint {GetShortName(jnt)} no longer exists, please load the spine joints again.")

            if jnt in self.clavicleJnts:
                raise SpineRiggerException(f"{GetShortName(jnt)} is loaded as both a spine joint and a clavicle.")

            #each existing joint gets parent constrained to the rig, so translate and rotate have to be free
            for attr in CLAVICLE_CONSTRAIN_ATTRS:
                plug = f"{jnt}.{attr}"
                if mc.getAttr(plug, lock=True) or mc.connectionInfo(plug, isDestination=True):
                    raise SpineRiggerException(f"{GetShortName(jnt)}.{attr} is locked or already connected, "
                                               "free that attribute (is this spine already rigged?).")

    def CheckClavicles(self):
        for clavicle in self.clavicleJnts:
            if not mc.objExists(clavicle):
                raise SpineRiggerException(f"Clavicle {GetShortName(clavicle)} no longer exists, please load the clavicles again.")

            if not self.constrainClavicles:
                continue

            #a constraint needs to connect into translate and rotate, so they have to be free
            #checking now means we fail before building anything instead of halfway through
            for attr in CLAVICLE_CONSTRAIN_ATTRS:
                plug = f"{clavicle}.{attr}"
                if mc.getAttr(plug, lock=True) or mc.connectionInfo(plug, isDestination=True):
                    raise SpineRiggerException(f"{GetShortName(clavicle)}.{attr} is locked or already connected, "
                                               "turn off \"constrain clavicles\" or free that attribute.")

    def RigSpine(self):
        #with existing spine joints loaded the curve is made from the joints, so no curve is needed
        if not self.spineJnts and (not self.curve or not mc.objExists(self.curve)):
            raise SpineRiggerException("No curve or spine joints loaded, select the spine curve (or the first and last spine joint) and press <<<.")

        if not self.nameBase:
            raise SpineRiggerException("Please type in a name base.")

        if mc.objExists(self.nameBase + "_rig_grp"):
            raise SpineRiggerException(f"A rig named \"{self.nameBase}\" already exists, please use a different name base for each spine.")

        if not self.spineJnts and self.jointCount < 3:
            raise SpineRiggerException("A spine needs at least 3 joints.")

        self.CheckSpineJoints()
        self.CheckClavicles()

        #puts every command into one undo step, so one ctrl+z removes the whole rig
        mc.undoInfo(openChunk=True)
        try:
            self.BuildRig()
        finally:
            #finally runs even if building failed, otherwise maya's undo queue stays open
            mc.undoInfo(closeChunk=True)

    def BuildRig(self):
        #1. a clean copy of the user's curve, the user's original curve is never changed
        driverCurve = self.CreateDriverCurve()

        #2. biped or quadruped, and make sure the curve starts at the hips
        rigType = self.ResolveRigTypeAndDirection(driverCurve)
        self.usedRigType = rigType
        settings = RIG_TYPE_SETTINGS[rigType]
        curveFn = GetCurveFn(driverCurve)

        #3. bind joints, these are the joints the mesh gets skinned to
        #with existing spine joints, the rig's joints are made on top of them and later drive them (step 12)
        if self.spineJnts:
            jntPositions = [GetPosAsMVec(jnt) for jnt in self.spineJnts]
        else:
            jntPositions = [GetPointAtLengthPercent(curveFn, i / (self.jointCount - 1)) for i in range(self.jointCount)]
        bindJnts = self.CreateJointsAtPositions(jntPositions, settings["secondaryAxisOrient"])

        #4. the ik spline makes the bind joints follow the driver curve
        #NOTE: this MUST happen before the curve is skinned
        #skinning gives the curve a second hidden "Orig" shape that never moves,
        #if the ik is made after the skin it can grab that frozen shape and the spine never bends
        ikHandleName = mc.ikHandle(n=f"ikHandle_{self.nameBase}_spine", sj=bindJnts[0], ee=bindJnts[-1],
                                   sol="ikSplineSolver", ccv=False, c=driverCurve, pcv=False)[0]

        #5. driver joints, these bend the driver curve
        #the skin slides in between the original shape and the visible shape the ik is reading,
        #so the ik sees every change the driver joints make
        hipDrv, midDrv, chestDrv = self.CreateDriverJoints(curveFn, bindJnts)
        self.SkinDriverCurve(driverCurve, hipDrv, midDrv, chestDrv)

        #6. groups that hold the rig together
        rigGrp = mc.group(em=True, n=self.nameBase + "_rig_grp")
        ctrlGrp = mc.group(em=True, n=self.nameBase + "_ctrl_grp", p=rigGrp)
        jntGrp = mc.group(em=True, n=self.nameBase + "_jnt_grp", p=rigGrp)
        #the driver curve is skinned, the skin already moves it, so if this group also moved it
        #the curve would move twice as far ("double transform"), inheritsTransform=0 stops that
        noXformGrp = mc.group(em=True, n=self.nameBase + "_noXform_grp", p=rigGrp)
        mc.setAttr(f"{noXformGrp}.inheritsTransform", 0)
        mc.setAttr(f"{noXformGrp}.v", 0)

        #mc.parent returns the new names, always keep them
        bindJnts[0] = mc.parent(bindJnts[0], jntGrp)[0]
        #the rest of the chain moved with the root, so ask for their new names
        bindJnts = [bindJnts[0]] + (mc.listRelatives(bindJnts[0], ad=True, type="joint") or [])[::-1]
        hipDrv, midDrv, chestDrv = mc.parent(hipDrv, midDrv, chestDrv, jntGrp)
        ikHandleName = mc.parent(ikHandleName, noXformGrp)[0]
        driverCurve = mc.parent(driverCurve, noXformGrp)[0]

        #7. controllers
        cogCtrl, hipCtrl, midCtrl, chestCtrl, fkCtrls = self.CreateControllers(curveFn,
                                                                               bindJnts,
                                                                               settings["cogPercent"],
                                                                               ctrlGrp,
                                                                               hipDrv,
                                                                               midDrv,
                                                                               chestDrv)

        #8. twist, rotating the hip/chest controllers twists the spine smoothly between them
        self.SetupTwist(ikHandleName, hipCtrl, chestCtrl)

        #9. stretch, the joints get longer/shorter with the curve instead of sliding off its end
        if self.stretch:
            self.SetupStretch(driverCurve, bindJnts, cogCtrl, rigGrp)

        #10. (optional) the spine stops below the shoulders, use the clavicles to build a proper chest
        #done after the stretch so the extra chest joint is NOT in bindJnts and never gets stretched
        chestAttachJnt = bindJnts[-1]
        extraCtrls = []
        if self.clavicleJnts:
            chestAttachJnt, upperChestCtrl = self.CreateUpperChest(chestCtrl, bindJnts[-1])
            extraCtrls.append(upperChestCtrl)

        #11. pelvis, a controller that moves only the hips (and the legs), the spine stays where it is
        pelvisCtrl, pelvisJnt = self.CreatePelvis(hipCtrl, hipDrv, jntGrp)

        #12. locators the limb rigger (or anything else) can be constrained to
        self.CreateAttachLocators(pelvisJnt, chestAttachJnt)

        #13. (optional) make the character's existing spine follow the rig
        if self.spineJnts:
            self.DriveExistingSpine(bindJnts, pelvisJnt)

        for ctrl in [cogCtrl, hipCtrl, midCtrl, chestCtrl, pelvisCtrl] + fkCtrls + extraCtrls:
            SetCtrlThicknessAndColor(ctrl, self.controllerThickness, self.controllerColor)

        mc.select(cl=True)
        print(f"Built {rigType} spine rig: {rigGrp}")

    def CreateDriverCurve(self):
        if self.spineJnts:
            #ep = edit points, the curve passes through every spine joint (hip first)
            points = [(pos.x, pos.y, pos.z) for pos in (GetPosAsMVec(jnt) for jnt in self.spineJnts)]
            driverCurve = mc.curve(n=f"{self.nameBase}_spine_crv", ep=points, d=3)
        else:
            #duplicate copies the curve's shape but not its construction history
            driverCurve = mc.duplicate(self.curve, n=f"{self.nameBase}_spine_crv")[0]

            #duplicate also copies anything parented under the curve, we only want the curve
            extraChildren = mc.listRelatives(driverCurve, c=True, type="transform", fullPath=True)
            if extraChildren:
                mc.delete(extraChildren)

            #move it to the world so its parent's transforms can't affect it
            if GetParent(driverCurve):
                driverCurve = mc.parent(driverCurve, world=True)[0]

        #freeze transformations, bakes the move/rotate/scale into the cvs so the curve's transform is clean
        mc.makeIdentity(driverCurve, apply=True, t=True, r=True, s=True)

        #rebuild into a smooth degree 3 curve with 2 spans (= 5 cvs)
        #few cvs = smooth bending with only 3 controllers, a dense curve makes the spine lumpy
        #kr=0 means the parameter goes from 0 to 1, rpo=True replaces the curve instead of making a new one
        mc.rebuildCurve(driverCurve, ch=False, rpo=True, rt=0, end=1, kr=0, kcp=False, kep=True, kt=False, s=2, d=3)
        return driverCurve

    def ResolveRigTypeAndDirection(self, curve):
        curveFn = GetCurveFn(curve)
        startPos = GetPointAtLengthPercent(curveFn, 0.0)
        endPos = GetPointAtLengthPercent(curveFn, 1.0)

        rigType = self.rigType
        if rigType == RIG_TYPE_AUTO:
            #mostly vertical curve = biped, mostly horizontal curve = quadruped
            startToEnd = endPos - startPos
            horizontalLength = (startToEnd.x ** 2 + startToEnd.z ** 2) ** 0.5
            rigType = RIG_TYPE_BIPED if abs(startToEnd.y) >= horizontalLength else RIG_TYPE_QUADRUPED

        #the curve has to start at the hips
        #biped: hips are the lowest end, quadruped: hips are the back end (maya characters face +Z)
        if rigType == RIG_TYPE_BIPED:
            needsReverse = startPos.y > endPos.y
        else:
            needsReverse = startPos.z > endPos.z

        #the user can flip our guess (ex: a quadruped that faces -Z)
        if self.reverseCurve:
            needsReverse = not needsReverse

        #a curve made from existing joints already starts at the root of the chain (the hip)
        #reversing it would put the rig's joints in the opposite order of the joints they drive
        if self.spineJnts:
            needsReverse = False

        if needsReverse:
            mc.reverseCurve(curve, ch=False, rpo=True)

        return rigType

    def CreateJointsAtPositions(self, positions, secondaryAxisOrient):
        #with nothing selected, each new joint is parented to the joint made before it, building a chain
        mc.select(cl=True)
        bindJnts = []
        for i, pos in enumerate(positions):
            jnt = mc.joint(n=f"{self.nameBase}_spine{i + 1:02d}_jnt", p=(pos.x, pos.y, pos.z))
            bindJnts.append(jnt)

        #oj="xyz": X points down the chain to the next joint
        #sao: the secondary axis (Y) points toward this world direction (see RIG_TYPE_SETTINGS)
        #ch=True does the whole chain, zso zeroes the scale orient
        mc.joint(bindJnts[0], e=True, oj="xyz", sao=secondaryAxisOrient, ch=True, zso=True)
        #the end joint has no child to aim at, oj="none" makes it copy its parent's orientation
        mc.joint(bindJnts[-1], e=True, oj="none", zso=True)

        mc.select(cl=True)
        return bindJnts

    def CreateDriverJoints(self, curveFn, bindJnts):
        midIndex = len(bindJnts) // 2
        #(name, percent along the curve, bind joint to copy the rotation from)
        driverInfos = [("hip", 0.0, bindJnts[0]),
                       ("mid", 0.5, bindJnts[midIndex]),
                       ("chest", 1.0, bindJnts[-1])]

        driverJnts = []
        for driverName, percent, rotationJnt in driverInfos:
            #clear the selection so these joints are NOT chained together
            mc.select(cl=True)
            pos = GetPointAtLengthPercent(curveFn, percent)
            drv = mc.joint(n=f"{self.nameBase}_{driverName}_drv_jnt", p=(pos.x, pos.y, pos.z))
            mc.matchTransform(drv, rotationJnt, rot=True)
            #drawStyle 2 = None, hides the joint but it still works
            mc.setAttr(f"{drv}.drawStyle", 2)
            driverJnts.append(drv)

        mc.select(cl=True)
        return driverJnts

    def SkinDriverCurve(self, driverCurve, hipDrv, midDrv, chestDrv):
        #tsb=True binds only to the joints we list, not their whole hierarchy
        skin = mc.skinCluster(hipDrv, midDrv, chestDrv, driverCurve, tsb=True, n=f"{self.nameBase}_spine_skin")[0]

        #set the weights by hand so each controller has a clear job
        #cv 0 and 1 follow the hip: rotating the hip also tilts the bottom of the curve
        #cv 2 follows the mid
        #cv 3 and 4 follow the chest: rotating the chest also tilts the top of the curve
        mc.skinPercent(skin, f"{driverCurve}.cv[0:1]", tv=[(hipDrv, 1.0)])
        mc.skinPercent(skin, f"{driverCurve}.cv[2]", tv=[(midDrv, 1.0)])
        mc.skinPercent(skin, f"{driverCurve}.cv[3:4]", tv=[(chestDrv, 1.0)])

    def CreateControllers(self, curveFn, bindJnts, cogPercent, ctrlGrp, hipDrv, midDrv, chestDrv):
        size = self.controllerSize

        #center of gravity / root, a big flat square that sits on the hips and stays world aligned for the animator
        #MOVING it carries the hips and everything above (hipsFollow, below), ik feet stay planted so the knees bend
        #ROTATING it only bends the body from the waist up, the hips (and the legs attached to them) don't swing
        #width size * 4 = the same width the old circle had (radius size * 2)
        cogCtrl = CreateSquare(f"ac_COG_{self.nameBase}", size * 4)
        cogGrp = mc.group(cogCtrl, n=cogCtrl + "_grp")
        SetPosToMVec(cogGrp, GetPointAtLengthPercent(curveFn, cogPercent))
        cogGrp = mc.parent(cogGrp, ctrlGrp)[0]

        #hip and chest are ik boxes, matched to their driver joint so the controller's axes match the joints
        hipCtrl, hipGrp = CreateCtrlWithGrp(f"ac_ik_{self.nameBase}_hip", size, shape="box")
        mc.matchTransform(hipGrp, hipDrv)
        chestCtrl, chestGrp = CreateCtrlWithGrp(f"ac_ik_{self.nameBase}_chest", size, shape="box")
        mc.matchTransform(chestGrp, chestDrv)
        midCtrl, midGrp = CreateCtrlWithGrp(f"ac_ik_{self.nameBase}_mid", size)
        mc.matchTransform(midGrp, midDrv)

        #the hip is beside the cog, not under it, so the cog never moves the hips or legs
        hipGrp = mc.parent(hipGrp, ctrlGrp)[0]

        #"hipsFollow" on the cog makes the hips follow the cog's MOVEMENT (not its rotation)
        #so moving the cog moves the whole body from the hips, with ik legs and planted feet the knees bend
        #rotating the cog still only bends the waist up, so the legs never swing with it
        #set it to 0 to go back to a waist-up-only cog
        #two empty "space" groups on the hip: one that stays still, one that moves with the cog
        #both start exactly on the hip, so switching never pops (no offset needed)
        hipStaticSpace = mc.group(em=True, n=f"{hipCtrl}_staticSpace", p=ctrlGrp)
        hipCogSpace = mc.group(em=True, n=f"{hipCtrl}_cogSpace", p=cogCtrl)
        for space in (hipStaticSpace, hipCogSpace):
            mc.matchTransform(space, hipGrp, pos=True)

        #point constraint = position only, so the hip's rotation never comes from the cog
        hipFollowConstraint = mc.pointConstraint(hipStaticSpace, hipCogSpace, hipGrp)[0]
        staticWeight, cogWeight = mc.pointConstraint(hipFollowConstraint, q=True, weightAliasList=True)

        #default 1 = the hips move with the cog (the cog is the body's root), 0 = the cog is waist up only
        mc.addAttr(cogCtrl, ln="hipsFollow", k=True, min=0, max=1, dv=1, at="double")
        mc.connectAttr(f"{cogCtrl}.hipsFollow", f"{hipFollowConstraint}.{cogWeight}")
        #reverse node = 1 - input, so the 2 weights always add up to 1
        hipFollowReverse = mc.createNode("reverse", n=f"{self.nameBase}_hipsFollow_rev")
        mc.connectAttr(f"{cogCtrl}.hipsFollow", f"{hipFollowReverse}.inputX")
        mc.connectAttr(f"{hipFollowReverse}.outputX", f"{hipFollowConstraint}.{staticWeight}")
        midGrp = mc.parent(midGrp, cogCtrl)[0]

        fkCtrls = []
        if self.hybridFK:
            #fk chain under the cog, each fk controller is parented under the one before it
            #the chest sits under the last fk, so bending the fk chain carries the chest (and the ik spine) with it
            parentCtrl = cogCtrl
            for i, percent in enumerate(FK_CTRL_PERCENTS):
                fkCtrl, fkGrp = CreateCtrlWithGrp(f"ac_FK_{self.nameBase}_{i + 1:02d}", size * 1.3)
                #copy the rotation of the closest bind joint, then move it onto the curve
                closestJnt = bindJnts[round(percent * (len(bindJnts) - 1))]
                mc.matchTransform(fkGrp, closestJnt, rot=True)
                SetPosToMVec(fkGrp, GetPointAtLengthPercent(curveFn, percent))
                mc.parent(fkGrp, parentCtrl)
                #fk spine controllers only rotate
                LockAndHideAttrs(fkCtrl, ("tx", "ty", "tz", "sx", "sy", "sz", "v"))
                fkCtrls.append(fkCtrl)
                parentCtrl = fkCtrl
            chestGrp = mc.parent(chestGrp, fkCtrls[-1])[0]
        else:
            chestGrp = mc.parent(chestGrp, cogCtrl)[0]

        #the mid controller's group follows halfway between hip and chest (2 targets = 50/50 weights)
        #the animator can still move the mid controller on top of that
        mc.parentConstraint(hipCtrl, chestCtrl, midGrp, mo=True)

        #controllers move the driver joints, the driver joints bend the curve
        mc.parentConstraint(hipCtrl, hipDrv, mo=True)
        mc.parentConstraint(midCtrl, midDrv, mo=True)
        mc.parentConstraint(chestCtrl, chestDrv, mo=True)

        #scaling controllers would break the spine, hiding them avoids accidents
        for ctrl in (cogCtrl, hipCtrl, midCtrl, chestCtrl):
            LockAndHideAttrs(ctrl, ("sx", "sy", "sz", "v"))

        #the mid driver joint only owns the single middle cv of the curve (see SkinDriverCurve)
        #a cv rotating around itself stays in place, so rotating the mid controller did nothing
        #it's a move-only controller, bending/twisting comes from the hip, chest, and fk controllers
        LockAndHideAttrs(midCtrl, ("rx", "ry", "rz"))

        return cogCtrl, hipCtrl, midCtrl, chestCtrl, fkCtrls

    def SetupTwist(self, ikHandleName, hipCtrl, chestCtrl):
        #without this the ik spline has no idea which way is "up" and the spine can flip
        mc.setAttr(f"{ikHandleName}.dTwistControlEnable", 1)
        #4 = Object Rotation Up (Start/End): up comes from the rotation of a start object and an end object
        mc.setAttr(f"{ikHandleName}.dWorldUpType", 4)
        #0 = Positive X, the joints' X axis goes down the chain
        mc.setAttr(f"{ikHandleName}.dForwardAxis", 0)
        #0 = Positive Y, the joints' Y axis is the one that gets aimed "up"
        mc.setAttr(f"{ikHandleName}.dWorldUpAxis", 0)
        #the controllers were matched to the joints, so the controllers' local Y is the joints' Y
        #that's why (0,1,0) works for both biped and quadruped
        mc.setAttr(f"{ikHandleName}.dWorldUpVector", 0, 1, 0, type="double3")
        mc.setAttr(f"{ikHandleName}.dWorldUpVectorEnd", 0, 1, 0, type="double3")
        mc.connectAttr(f"{hipCtrl}.worldMatrix[0]", f"{ikHandleName}.dWorldUpMatrix")
        mc.connectAttr(f"{chestCtrl}.worldMatrix[0]", f"{ikHandleName}.dWorldUpMatrixEnd")

    def SetupStretch(self, driverCurve, bindJnts, cogCtrl, rigGrp):
        #on/off switches on the cog for the animator
        mc.addAttr(cogCtrl, ln="stretch", k=True, min=0, max=1, dv=1, at="double")
        mc.addAttr(cogCtrl, ln="volume", k=True, min=0, max=1, dv=1, at="double")

        #utility nodes instead of expressions here: they update faster and show up in the node editor
        #curveInfo gives the curve's current length, arclen with ch=True creates and connects it for us
        #the curve is skinned now, so it has 2 shapes, ni=True (no intermediate) skips the frozen "Orig" one
        #measuring the Orig shape would always give the rest length and the spine would never stretch
        deformedShape = mc.listRelatives(driverCurve, s=True, ni=True, fullPath=True)[0]
        curveInfo = mc.arclen(deformedShape, ch=True)
        restLength = mc.getAttr(f"{curveInfo}.arcLength")

        #if the whole rig is scaled up, the curve gets longer too, that should NOT count as stretching
        #so the rest length is multiplied by the rig's world scale
        #decomposeMatrix comes from the matrixNodes plugin, it's built into newer maya so loading can fail, that's fine
        try:
            if not mc.pluginInfo("matrixNodes", q=True, loaded=True):
                mc.loadPlugin("matrixNodes", quiet=True)
        except RuntimeError:
            pass
        rigScale = mc.createNode("decomposeMatrix", n=f"{self.nameBase}_rigScale_decompose")
        mc.connectAttr(f"{rigGrp}.worldMatrix[0]", f"{rigScale}.inputMatrix")

        scaledRestLength = mc.createNode("multiplyDivide", n=f"{self.nameBase}_scaledRestLength_md")
        mc.setAttr(f"{scaledRestLength}.operation", 1) #1 = multiply
        mc.setAttr(f"{scaledRestLength}.input1X", restLength)
        mc.connectAttr(f"{rigScale}.outputScaleY", f"{scaledRestLength}.input2X")

        #stretch amount = current length / rest length (1 = normal, 2 = twice as long)
        stretchAmount = mc.createNode("multiplyDivide", n=f"{self.nameBase}_stretch_md")
        mc.setAttr(f"{stretchAmount}.operation", 2) #2 = divide
        mc.connectAttr(f"{curveInfo}.arcLength", f"{stretchAmount}.input1X")
        mc.connectAttr(f"{scaledRestLength}.outputX", f"{stretchAmount}.input2X")

        #blendColors mixes color1 and color2 by "blender": stretch=1 uses the stretch amount, stretch=0 uses 1 (no stretch)
        stretchBlend = mc.createNode("blendColors", n=f"{self.nameBase}_stretch_blend")
        mc.connectAttr(f"{stretchAmount}.outputX", f"{stretchBlend}.color1R")
        mc.setAttr(f"{stretchBlend}.color2R", 1)
        mc.connectAttr(f"{cogCtrl}.stretch", f"{stretchBlend}.blender")

        #volume preservation: when the spine stretches it gets thinner, when it squashes it gets thicker
        #thickness = stretch ^ -0.5 (same as 1 / square root of stretch)
        volumePower = mc.createNode("multiplyDivide", n=f"{self.nameBase}_volume_md")
        mc.setAttr(f"{volumePower}.operation", 3) #3 = power
        mc.connectAttr(f"{stretchBlend}.outputR", f"{volumePower}.input1X")
        mc.setAttr(f"{volumePower}.input2X", -0.5)

        volumeBlend = mc.createNode("blendColors", n=f"{self.nameBase}_volume_blend")
        mc.connectAttr(f"{volumePower}.outputX", f"{volumeBlend}.color1R")
        mc.setAttr(f"{volumeBlend}.color2R", 1)
        mc.connectAttr(f"{cogCtrl}.volume", f"{volumeBlend}.blender")

        #scaleX of a joint stretches the distance to its child, so the end joint is skipped (it has no child)
        for jnt in bindJnts[:-1]:
            mc.connectAttr(f"{stretchBlend}.outputR", f"{jnt}.scaleX")
            mc.connectAttr(f"{volumeBlend}.outputR", f"{jnt}.scaleY")
            mc.connectAttr(f"{volumeBlend}.outputR", f"{jnt}.scaleZ")

    def GetClavicleCenter(self):
        #average of the clavicle positions, with 2 clavicles this is the point between the shoulders
        center = MVector(0, 0, 0)
        for clavicle in self.clavicleJnts:
            center += GetPosAsMVec(clavicle)
        #multiply by 1/count instead of dividing, the old api MVector is safest with *
        return center * (1.0 / len(self.clavicleJnts))

    def CreateUpperChest(self, chestCtrl, lastSpineJnt):
        clavicleCenter = self.GetClavicleCenter()
        lastSpinePos = GetPosAsMVec(lastSpineJnt)

        #move only the chest controller's SHAPE up toward the clavicles
        #its pivot stays on the last spine joint, so the ik spine and twist still work exactly the same,
        #the animator just grabs it where the chest actually is
        shapeOffset = (clavicleCenter - lastSpinePos) * CHEST_CTRL_SHAPE_PERCENT
        mc.move(shapeOffset.x, shapeOffset.y, shapeOffset.z, f"{chestCtrl}.cv[*]", r=True, ws=True)

        #an extra joint at the clavicles fills the gap between the top of the spine and the shoulders
        #the upper chest can be skinned to it, and it gives the clavicles something to follow
        mc.select(cl=True)
        chestJnt = mc.joint(n=f"{self.nameBase}_chest_jnt", p=(clavicleCenter.x, clavicleCenter.y, clavicleCenter.z))
        mc.matchTransform(chestJnt, lastSpineJnt, rot=True)
        chestJnt = mc.parent(chestJnt, lastSpineJnt)[0]
        #freeze the rotation into the joint orient so the joint's rotate channels start at 0
        mc.makeIdentity(chestJnt, apply=True, r=True)
        mc.select(cl=True)

        #its translate is the gap up to the clavicles, if it got zeroed (ex: by the reset controls tool)
        #the joint and the clavicles constrained to it would drop down onto the last spine joint
        #only the orient constraint below should move it, so lock the channels nothing else should touch
        for attr in ("tx", "ty", "tz", "sx", "sy", "sz"):
            mc.setAttr(f"{chestJnt}.{attr}", lock=True)

        #the upper chest controller drives it, so the joint itself never needs to be grabbed in the viewport
        #drawStyle 2 = None: hidden and can't be clicked, but it still works and can still be skinned to
        #(hiding it with visibility would also hide the chest attach locator under it)
        mc.setAttr(f"{chestJnt}.drawStyle", 2)

        #the upper chest controller rides on the chest controller and rotates only the chest joint
        #(and the clavicles/arms on it), the spine below doesn't move
        upperChestCtrl = self.CreateUpperChestCtrl(clavicleCenter, chestCtrl)

        #the ik spline only bends the chain, it doesn't fully copy the chest controller's rotation
        #the orient constraint makes the ribcage rotate exactly like the upper chest controller,
        #which is under the chest controller, so the chest controller still turns the ribcage too
        mc.orientConstraint(upperChestCtrl, chestJnt, mo=True)

        if self.constrainClavicles:
            #the clavicles (and the arms under them) now ride along with the chest
            for clavicle in self.clavicleJnts:
                mc.parentConstraint(chestJnt, clavicle, mo=True)

        return chestJnt, upperChestCtrl

    def GetShoulderRadius(self, clavicleCenter):
        #how far the shoulders reach from the middle of the chest, so the collar drapes over them
        #a clavicle's first child joint is the shoulder, without one the clavicle itself is used
        radius = 0.0
        for clavicle in self.clavicleJnts:
            children = mc.listRelatives(clavicle, c=True, type="joint", fullPath=True) or []
            shoulderPos = GetPosAsMVec(children[0] if children else clavicle)
            radius = max(radius, (shoulderPos - clavicleCenter).length())
        #never smaller than the other controllers, ex: a single clavicle that sits in the middle
        return max(radius, self.controllerSize * 1.5)

    def CreateUpperChestCtrl(self, clavicleCenter, chestCtrl):
        #a circle around the spine, bent like a collar that drapes over the shoulders:
        #the sides stay level on the shoulders, the front and back dip down onto the chest and upper back
        radius = self.GetShoulderRadius(clavicleCenter)
        dropDepth = radius * UPPER_CHEST_DROP

        #the directions the collar is built in, the circle goes around the spine (spineDir)
        #biped spine goes up (+Y), quadruped spine goes forward (+Z), shoulders are always to the sides (X)
        if self.usedRigType == RIG_TYPE_QUADRUPED:
            spineDir, sideDir, dipDir = MVector(0, 0, 1), MVector(1, 0, 0), MVector(0, 1, 0)
        else:
            spineDir, sideDir, dipDir = MVector(0, 1, 0), MVector(1, 0, 0), MVector(0, 0, 1)

        #8 sections = enough cvs to bend smoothly, ch=False because the cvs are moved by hand below
        ctrl = mc.circle(n=f"ac_{self.nameBase}_upperChest", r=radius, nr=(0, 1, 0), s=8, ch=False)[0]
        cvs = mc.ls(f"{ctrl}.cv[*]", flatten=True)
        #a circle's cvs sit a bit outside its radius, so measure the real reach to make the dip exactly dropDepth
        maxReach = max(abs(mc.xform(cv, q=True, os=True, t=True)[2]) for cv in cvs) or 1.0
        for cv in cvs:
            x, _, z = mc.xform(cv, q=True, os=True, t=True)
            #(z / maxReach) squared: 0 on the shoulders (sides), 1 at the front and back
            dip = dropDepth * (z / maxReach) ** 2
            pos = sideDir * x + dipDir * z - spineDir * dip
            mc.xform(cv, os=True, t=(pos.x, pos.y, pos.z))

        #world aligned like the cog and pelvis, the pivot sits on the chest joint so it rotates the ribcage from there
        ctrlGrp = mc.group(ctrl, n=ctrl + "_grp")
        SetPosToMVec(ctrlGrp, clavicleCenter)
        #under the chest controller, so the chest (and everything that moves it) carries it along
        mc.parent(ctrlGrp, chestCtrl)
        #rotate only: moving the chest joint would stretch it away from the spine
        LockAndHideAttrs(ctrl, ("tx", "ty", "tz", "sx", "sy", "sz", "v"))
        return ctrl

    def CreatePelvis(self, hipCtrl, hipDrv, jntGrp):
        #the hip ik controller moves the bottom of the spine curve, so it always bends the lower back too
        #the pelvis controller sits under it and only moves the pelvis joint, the spine curve never sees it
        size = self.controllerSize

        #a pelvis joint the hips can be skinned to, it starts on the hip driver (same spot and rotation as the first spine joint)
        mc.select(cl=True)
        pelvisJnt = mc.joint(n=f"{self.nameBase}_pelvis_jnt")
        mc.matchTransform(pelvisJnt, hipDrv)
        pelvisJnt = mc.parent(pelvisJnt, jntGrp)[0]
        #freeze the rotation into the joint orient so the joint's rotate channels start at 0
        mc.makeIdentity(pelvisJnt, apply=True, r=True)
        mc.select(cl=True)

        #flat circle, bigger than the hip box so it's easy to grab, world aligned like the cog:
        #rotating x tips the pelvis forward/back, z tilts it side to side, y turns it
        pelvisCtrl = mc.circle(n=f"ac_{self.nameBase}_pelvis", r=size * 1.5, nr=(0, 1, 0), ch=False)[0]
        pelvisGrp = mc.group(pelvisCtrl, n=pelvisCtrl + "_grp")
        SetPosToMVec(pelvisGrp, GetPosAsMVec(hipDrv))
        #under the hip controller, so the hip ik still carries the pelvis with it (the cog doesn't, it's waist up only)
        pelvisGrp = mc.parent(pelvisGrp, hipCtrl)[0]
        LockAndHideAttrs(pelvisCtrl, ("sx", "sy", "sz", "v"))

        #mo=True: the controller is world aligned but the joint isn't, keep the joint's rotation as it is
        mc.parentConstraint(pelvisCtrl, pelvisJnt, mo=True)

        #with existing spine joints, the character's own pelvis is skinned, so hide the rig's copy
        if self.spineJnts:
            mc.setAttr(f"{pelvisJnt}.drawStyle", 2)

        return pelvisCtrl, pelvisJnt

    def DriveExistingSpine(self, rigJnts, pelvisJnt):
        #the rig's joints were made on the existing joints, so joint i of the rig matches existing joint i
        #mo=True keeps each existing joint exactly where it is now, even if its orientation is different from the rig's
        #parentConstraint works in world space, so it doesn't matter that the existing joints are parented to each other
        for i, (rigJnt, existingJnt) in enumerate(zip(rigJnts, self.spineJnts)):
            #the first existing joint is usually the pelvis, and the legs are parented under it
            #the ik spline aims the rig's first joint at the next joint on the curve, so bending/rotating the
            #mid, chest, or fk controllers would swing it (and the legs with it)
            #the rig's pelvis joint only moves with the pelvis and hip controllers, so the legs stay put otherwise
            driver = pelvisJnt if i == 0 else rigJnt
            mc.parentConstraint(driver, existingJnt, mo=True)
            #the existing joints are the ones the mesh is skinned to, hide the rig's copy so they don't overlap
            #drawStyle 2 = None (hiding with visibility would also hide the attach locator under the chest)
            mc.setAttr(f"{rigJnt}.drawStyle", 2)

    def CreateAttachLocators(self, pelvisJnt, chestJnt):
        #legs attach to the pelvis, arms (biped) or front legs (quadruped) attach to the chest
        for attachName, parentJnt in (("hip", pelvisJnt), ("chest", chestJnt)):
            loc = mc.spaceLocator(n=f"{self.nameBase}_{attachName}_attach")[0]
            locScale = self.controllerSize * 0.3
            mc.setAttr(f"{loc}.localScale", locScale, locScale, locScale, type="double3")
            mc.matchTransform(loc, parentJnt)
            mc.parent(loc, parentJnt)


class SpineRiggerWidget(QMayaWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Spine Rigger (Biped / Quadruped)")

        self.rigger = SpineRigger()

        masterLayout = QVBoxLayout()
        self.setLayout(masterLayout)

        masterLayout.addWidget(QLabel("Draw a curve from the hips to the chest, select it, and press <<<\n"
                                      "OR load the character's existing spine joints to rig them directly:"))

        curveInfoLayout = QHBoxLayout()
        masterLayout.addLayout(curveInfoLayout)
        curveInfoLayout.addWidget(QLabel("Curve:"))
        self.curveLineEdit = QLineEdit()
        self.curveLineEdit.setReadOnly(True)
        curveInfoLayout.addWidget(self.curveLineEdit)
        collectCurveBtn = QPushButton("<<<")
        collectCurveBtn.clicked.connect(self.CollectCurveBtnClicked)
        curveInfoLayout.addWidget(collectCurveBtn)

        #optional: the character's existing spine, without it only the clavicles (shoulders) follow the rig
        spineJntLayout = QHBoxLayout()
        masterLayout.addLayout(spineJntLayout)
        spineJntLayout.addWidget(QLabel("spine joints:"))
        self.spineJntLineEdit = QLineEdit()
        self.spineJntLineEdit.setReadOnly(True)
        self.spineJntLineEdit.setPlaceholderText("select the first and last spine joint and press <<<, select nothing to clear")
        spineJntLayout.addWidget(self.spineJntLineEdit)
        collectSpineJntBtn = QPushButton("<<<")
        collectSpineJntBtn.clicked.connect(self.CollectSpineJntBtnClicked)
        spineJntLayout.addWidget(collectSpineJntBtn)

        #optional: if the spine joints stop below the shoulders, the clavicles tell us where the chest really is
        clavicleLayout = QHBoxLayout()
        masterLayout.addLayout(clavicleLayout)
        clavicleLayout.addWidget(QLabel("clavicles (optional):"))
        self.clavicleLineEdit = QLineEdit()
        self.clavicleLineEdit.setReadOnly(True)
        self.clavicleLineEdit.setPlaceholderText("select 1-2 clavicles and press <<<, select nothing to clear")
        clavicleLayout.addWidget(self.clavicleLineEdit)
        collectClavicleBtn = QPushButton("<<<")
        collectClavicleBtn.clicked.connect(self.CollectClavicleBtnClicked)
        clavicleLayout.addWidget(collectClavicleBtn)

        self.constrainClaviclesCheckBox = QCheckBox("constrain clavicles to the chest joint")
        self.constrainClaviclesCheckBox.setChecked(self.rigger.constrainClavicles)
        masterLayout.addWidget(self.constrainClaviclesCheckBox)

        nameBaseLayout = QHBoxLayout()
        masterLayout.addLayout(nameBaseLayout)
        nameBaseLayout.addWidget(QLabel("name base:"))
        self.nameBaseLineEdit = QLineEdit("spine")
        #letters/underscores first, then optional numbers, same rule as the limb rigger
        self.nameBaseLineEdit.setValidator(QRegularExpressionValidator("[a-zA-Z_]+[0-9]*"))
        nameBaseLayout.addWidget(self.nameBaseLineEdit)

        jointCountLayout = QHBoxLayout()
        masterLayout.addLayout(jointCountLayout)
        jointCountLayout.addWidget(QLabel("joint count:"))
        self.jointCountSpinBox = QSpinBox()
        self.jointCountSpinBox.setRange(3, 50)
        self.jointCountSpinBox.setValue(self.rigger.jointCount)
        jointCountLayout.addWidget(self.jointCountSpinBox)

        rigTypeLayout = QHBoxLayout()
        masterLayout.addLayout(rigTypeLayout)
        rigTypeLayout.addWidget(QLabel("rig type:"))
        self.rigTypeComboBox = QComboBox()
        #Auto guesses from the curve: mostly vertical = biped, mostly horizontal = quadruped
        self.rigTypeComboBox.addItems([RIG_TYPE_AUTO, RIG_TYPE_BIPED, RIG_TYPE_QUADRUPED])
        rigTypeLayout.addWidget(self.rigTypeComboBox)

        self.stretchCheckBox = QCheckBox("stretch spine")
        self.stretchCheckBox.setChecked(self.rigger.stretch)
        masterLayout.addWidget(self.stretchCheckBox)

        self.hybridFKCheckBox = QCheckBox("hybrid FK controllers")
        self.hybridFKCheckBox.setChecked(self.rigger.hybridFK)
        masterLayout.addWidget(self.hybridFKCheckBox)

        #the tool guesses which end is the hip, this flips that guess
        self.reverseCurveCheckBox = QCheckBox("reverse curve direction (hip end was guessed wrong)")
        self.reverseCurveCheckBox.setChecked(self.rigger.reverseCurve)
        masterLayout.addWidget(self.reverseCurveCheckBox)

        #size, thickness, and color settings for the controllers
        self.ctrlStyleWidget = ControllerStyleWidget(defaultSize=self.rigger.controllerSize, defaultThickness=self.rigger.controllerThickness)
        masterLayout.addWidget(self.ctrlStyleWidget)

        rigBtn = QPushButton("Rig Spine")
        rigBtn.clicked.connect(self.RigBtnClicked)
        masterLayout.addWidget(rigBtn)

    def RigBtnClicked(self):
        try:
            self.rigger.nameBase = self.nameBaseLineEdit.text()
            self.rigger.jointCount = self.jointCountSpinBox.value()
            self.rigger.rigType = self.rigTypeComboBox.currentText()
            self.rigger.stretch = self.stretchCheckBox.isChecked()
            self.rigger.hybridFK = self.hybridFKCheckBox.isChecked()
            self.rigger.reverseCurve = self.reverseCurveCheckBox.isChecked()
            self.rigger.constrainClavicles = self.constrainClaviclesCheckBox.isChecked()
            self.rigger.controllerSize = self.ctrlStyleWidget.GetSize()
            self.rigger.controllerThickness = self.ctrlStyleWidget.GetThickness()
            self.rigger.controllerColor = self.ctrlStyleWidget.GetColor()
            self.rigger.RigSpine()
            QMessageBox.information(self, "Spine rigged", f"Built a {self.rigger.usedRigType} spine: {self.rigger.nameBase}_rig_grp")
        except SpineRiggerException as e:
            QMessageBox.critical(self, "Failed to rig the spine", f"{e}")
        except RuntimeError as e:
            #maya command errors, show them instead of only printing to the script editor
            QMessageBox.critical(self, "Maya error while rigging the spine", f"{e}")

    def CollectCurveBtnClicked(self):
        try:
            self.rigger.CollectSelectionAsCurve()
            self.curveLineEdit.setText(GetShortName(self.rigger.curve))
        except SpineRiggerException as e:
            QMessageBox.critical(self, "Failed to collect the curve", f"{e}")

    def CollectSpineJntBtnClicked(self):
        try:
            self.rigger.CollectSelectionAsSpineJoints()
            spineJnts = self.rigger.spineJnts
            if spineJnts:
                self.spineJntLineEdit.setText(f"{GetShortName(spineJnts[0])} -> {GetShortName(spineJnts[-1])} ({len(spineJnts)} joints)")
                #the rig makes one joint per existing joint, so the count and direction come from the chain
                self.jointCountSpinBox.setValue(len(spineJnts))
            else:
                self.spineJntLineEdit.clear()
            self.jointCountSpinBox.setEnabled(not spineJnts)
            self.reverseCurveCheckBox.setEnabled(not spineJnts)
        except SpineRiggerException as e:
            QMessageBox.critical(self, "Failed to collect the spine joints", f"{e}")

    def CollectClavicleBtnClicked(self):
        try:
            self.rigger.CollectSelectionAsClavicles()
            self.clavicleLineEdit.setText(", ".join(GetShortName(j) for j in self.rigger.clavicleJnts))
        except SpineRiggerException as e:
            QMessageBox.critical(self, "Failed to collect the clavicles", f"{e}")

    def GetWidgetHash(self):
        return "9c41e7b2d05f8a63c1e4b97a20d5f3e8b6a1c47d92e05f18a3b6c9d2e7f40a15"

SpineRiggerWidget().show()
