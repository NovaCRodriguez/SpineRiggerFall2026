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
                                                 CreateFKCircleControllerForJoint,
                                                 CreateIkBoxControllerForJnt,
                                                 CreatePlus,
                                                 SetCtrlThicknessAndColor,
                                                 GetPosAsMVec,
                                                 PrintVec,
                                                 SetPosToMVec)
from PySide6.QtWidgets import QVBoxLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QMessageBox, QCheckBox
from PySide6.QtGui import QRegularExpressionValidator
import maya.cmds as mc

from maya.OpenMaya import MVector

class LimbRiggerException(Exception):
    pass

class LimbRigger:
    def __init__(self):
        self.nameBase = None
        self.rootJnt = None
        self.midJnt = None
        self.endJnt = None
        self.controllerSize = 10
        self.controllerThickness = 2
        self.controllerColor = (1.0, 1.0, 0.0) #rgb 0-1, yellow
        #False: the ik box copies the end joint's rotation (good for hands)
        #True: the ik box lines up with the world, ex: a foot control that sits flat on the floor
        self.worldAlignedIk = False
        #optional, what the limb hangs from, ex: the spine rigger's hip_attach (legs) or chest_attach (arms) locator
        #the fk controllers stay attached to it and get a "follow" attribute to choose if they also rotate with it
        self.attachObj = None

    def CollectSelectionAsAttach(self):
        #nothing selected clears it, so the limb isn't attached to anything
        selection = mc.ls(sl=True, long=True) or []
        if not selection:
            self.attachObj = None
            return

        if len(selection) != 1:
            raise LimbRiggerException(f"{len(selection)} objects selected, please select only the object the limb should attach to (ex: hip_attach).")

        selected = selection[0]
        #if the user picked a shape (ex: the locator shape), use its transform instead
        if mc.objectType(selected, isAType="shape"):
            selected = GetParent(selected)

        if not mc.objectType(selected, isAType="transform"):
            raise LimbRiggerException(f"{GetShortName(selected)} can't be attached to, please select a transform, joint, or locator.")

        self.attachObj = selected

    def CheckAttachObj(self):
        if not mc.objExists(self.attachObj):
            raise LimbRiggerException(f"{GetShortName(self.attachObj)} no longer exists, please load the attach object again.")

        #the limb's own joints (or anything under them) would make the fk controllers follow themselves
        fullPath = mc.ls(self.attachObj, long=True)[0]
        if fullPath == self.rootJnt or fullPath.startswith(self.rootJnt + "|"):
            raise LimbRiggerException(f"{GetShortName(self.attachObj)} is part of the limb, please attach to something above it (ex: hip_attach).")

    def CollectSelectionAsJnts(self):
        #long=True gives full paths so joints with the same short name (ex: a duplicated arm) don't clash
        selection = mc.ls(sl=True, long=True)
        if not selection or len(selection) != 3:
            raise LimbRiggerException(f"{selection} is the wrong selection, please select the root, middle, and end joint of the limb.")

        for selected in selection:
            if mc.objectType(selected) != "joint":
                raise LimbRiggerException(f"{selection} is/are not a joint(s), please select the root, middle, and end joint of the limb.")

        if GetParent(selection[2]) != selection[1] or GetParent(selection[1]) != selection[0]:
            raise LimbRiggerException(f"Selected joints are not a limb chain: {selection}")

        self.rootJnt = selection[0]
        self.midJnt = selection[1]
        self.endJnt = selection[2]
        
                
    def RigLimb(self):
        if not self.rootJnt:
            raise LimbRiggerException("No joints loaded, select the root, middle, and end joint and press <<<.")

        if not self.nameBase:
            raise LimbRiggerException("Please type in a name base.")

        if mc.objExists(self.nameBase + "_rig_grp"):
            raise LimbRiggerException(f"A rig named \"{self.nameBase}\" already exists, please use a different name base for each limb.")

        if self.attachObj:
            self.CheckAttachObj()

        endCtrl, endCtrlGrp = CreateFKCircleControllerForJoint(self.endJnt, self.controllerSize)
        midCtrl, midCtrlGrp = CreateFKCircleControllerForJoint(self.midJnt, self.controllerSize)
        rootCtrl, rootCtrlGrp = CreateFKCircleControllerForJoint(self.rootJnt, self.controllerSize)

        mc.parent(midCtrlGrp, rootCtrl)
        mc.parent(endCtrlGrp, midCtrl)

        ikEndCtrl, ikEndCtrlGrp = CreateIkBoxControllerForJnt(self.endJnt, self.controllerSize)

        #the end joint copies the rotation of this object while in ik
        ikEndOrientTarget = ikEndCtrl
        if self.worldAlignedIk:
            #zero the group's world rotation, it keeps its position on the end joint
            mc.xform(ikEndCtrlGrp, ro=(0, 0, 0), ws=True)
            #the box no longer has the joint's rotation, so the joint would snap to the world when it copies the box
            #a hidden child that still has the joint's rotation fixes that, the joint copies the child instead
            #(maintain offset can't be used: the fk controller shares the same orient constraint, and a constraint only has one offset)
            ikEndOrientTarget = mc.group(em=True, n=f"{ikEndCtrl}_jntOrient", p=ikEndCtrl)
            mc.matchTransform(ikEndOrientTarget, self.endJnt)
            mc.setAttr(f"{ikEndOrientTarget}.v", 0)


        ikHandleName = mc.ikHandle(n=f"ikHandle_{self.nameBase}", sj=self.rootJnt, ee=self.endJnt, sol="ikRPsolver")[0]

        rootJntPos = GetPosAsMVec(self.rootJnt)
        endJntPos = GetPosAsMVec(self.endJnt)
        poleVectorValues = mc.getAttr(f"{ikHandleName}.poleVector")[0]
        poleVector = MVector(poleVectorValues[0], poleVectorValues[1], poleVectorValues[2])
        poleVector.normalize()

        PrintVec(rootJntPos)
        PrintVec(endJntPos)
        PrintVec(poleVector)

        #- is to root to end vector length
        rootToEndVec = endJntPos - rootJntPos
        limbLength = rootToEndVec.length()

        poleVectorCtrlPos = rootJntPos + rootToEndVec/2.0 + poleVector * limbLength

        #the locator in maya
        ikMidCtrl = mc.spaceLocator(n=f"ac_ik_{GetShortName(self.midJnt)}")[0]

        ikMidCtrlGrp = mc.group(ikMidCtrl, n=ikMidCtrl + "_grp")

        SetPosToMVec(ikMidCtrlGrp, poleVectorCtrlPos)
        mc.poleVectorConstraint(ikMidCtrl, ikHandleName)

        mc.parent(ikHandleName, ikEndCtrl)

        ikfkBlendCtrl = CreatePlus(self.nameBase + "ikfk_blend", 2)
        ikfkBlendCtrlGrp = mc.group(ikfkBlendCtrl, n=f"{ikfkBlendCtrl}_grp")
        ikfkBlendPos = rootJntPos + MVector(rootJntPos.x, 0, 0)
        SetPosToMVec(ikfkBlendCtrl, ikfkBlendPos)

        ikfkBlendAttrName = "ikfk_blend"
        mc.addAttr(ikfkBlendCtrl, ln=ikfkBlendAttrName, k=True, min=0, max=1, at="double")
        ikfkBlendAttr = f"{ikfkBlendCtrl}.{ikfkBlendAttrName}"
        mc.setAttr(f"{ikfkBlendCtrl}.tx", lock=True, channelBox=False, k=False)
        mc.setAttr(f"{ikfkBlendCtrl}.ty", lock=True, channelBox=False, k=False)
        mc.setAttr(f"{ikfkBlendCtrl}.tz", lock=True, channelBox=False, k=False)

        mc.setAttr(f"{ikfkBlendCtrl}.sx", lock=True, channelBox=False, k=False)
        mc.setAttr(f"{ikfkBlendCtrl}.sy", lock=True, channelBox=False, k=False)
        mc.setAttr(f"{ikfkBlendCtrl}.sz", lock=True, channelBox=False, k=False)

        mc.setAttr(f"{ikfkBlendCtrl}.rx", lock=True, channelBox=False, k=False)
        mc.setAttr(f"{ikfkBlendCtrl}.ry", lock=True, channelBox=False, k=False)
        mc.setAttr(f"{ikfkBlendCtrl}.rz", lock=True, channelBox=False, k=False)

        mc.setAttr(f"{ikfkBlendCtrl}.v", lock=True, channelBox=False, k=False)

        endOrientConstraint = mc.orientConstraint(ikEndOrientTarget, self.endJnt)[0]
        print(endOrientConstraint)

        #will be added in as an expression in the exression editor
        mc.expression(s=f"{ikHandleName}.ikBlend={ikfkBlendAttr};")
        mc.expression(s=f"{ikEndCtrlGrp}.v={ikfkBlendAttr};")
        mc.expression(s=f"{ikMidCtrlGrp}.v={ikfkBlendAttr};")

        #mc.expression(s=f"{}")

        #finish the rest of the rig
        #1, control the fk visibility with expressions 1-the ikfk ? rootGrp. only 1 line
        mc.expression(s=f"{rootCtrlGrp}.v=1-{ikfkBlendAttr};")
        #2. control the ikfk blend for the wrist rotation with expressions, should be two lines each controls one of the weight on the orient constraint
        #ask the constraint for its weight attribute names instead of guessing them
        fkWeight, ikWeight = mc.orientConstraint(endOrientConstraint, q=True, weightAliasList=True)
        mc.expression(s=f"{endOrientConstraint}.{fkWeight}=1-{ikfkBlendAttr};")
        mc.expression(s=f"{endOrientConstraint}.{ikWeight}={ikfkBlendAttr};")
        #3. group everything into a group with the name self.namebase+"_rig_grp" possibly 3-5 lines of code
        rigGrp = mc.group(rootCtrlGrp, ikfkBlendCtrlGrp, ikEndCtrlGrp, ikMidCtrlGrp, n = self.nameBase + "_rig_grp")

        #4. (optional) attach the fk controllers to the hips/chest, with a switch to follow their rotation or not
        if self.attachObj:
            self.SetupFollow(rootCtrl, rootCtrlGrp, rigGrp)

        for ctrl in (rootCtrl, midCtrl, endCtrl, ikEndCtrl, ikMidCtrl, ikfkBlendCtrl):
            SetCtrlThicknessAndColor(ctrl, self.controllerThickness, self.controllerColor)


    def SetupFollow(self, rootCtrl, rootCtrlGrp, rigGrp):
        #two empty "space" groups that start exactly where the fk root controller's group is:
        #   followSpace is under the attach object, so it moves AND rotates with the hips
        #   worldSpace is under the rig group, so it never rotates with the hips
        #because both start at the same spot and rotation, the constraint needs no offset and switching never pops
        #(an orient constraint only has one offset, so maintain offset can't work with 2 targets that start different)
        followSpace = mc.group(em=True, n=f"{rootCtrl}_followSpace", p=self.attachObj)
        mc.matchTransform(followSpace, rootCtrlGrp)
        worldSpace = mc.group(em=True, n=f"{rootCtrl}_worldSpace", p=rigGrp)
        mc.matchTransform(worldSpace, rootCtrlGrp)

        #the fk controllers always stay attached to the hips (position)...
        mc.pointConstraint(followSpace, rootCtrlGrp)
        #...but their rotation blends between the hips (follow = 1) and the world (follow = 0)
        orientConstraint = mc.orientConstraint(followSpace, worldSpace, rootCtrlGrp)[0]
        followWeight, worldWeight = mc.orientConstraint(orientConstraint, q=True, weightAliasList=True)

        #default 1 = the limb rotates with the hips, like it's parented to them
        mc.addAttr(rootCtrl, ln="follow", k=True, min=0, max=1, dv=1, at="double")
        mc.expression(s=f"{orientConstraint}.{followWeight}={rootCtrl}.follow;")
        mc.expression(s=f"{orientConstraint}.{worldWeight}=1-{rootCtrl}.follow;")

        #the fk controllers only ROTATE the joints, the root joint's position comes from its parent
        #if the leg isn't parented under a joint the spine moves, the hips would leave the leg behind in ik
        #pinning the root joint to the attach object makes the leg ride with the hips in both ik and fk,
        #in ik the foot control stays planted so the knee bends instead (a constraint works in world space,
        #so it's harmless if the joint's parent already follows the hips)
        if self.IsTranslateFree(self.rootJnt):
            mc.pointConstraint(followSpace, self.rootJnt, mo=True)
        else:
            print(f"{GetShortName(self.rootJnt)} translate is locked or connected, it was not pinned to {GetShortName(self.attachObj)}.")

    def IsTranslateFree(self, obj):
        for attr in ("tx", "ty", "tz"):
            plug = f"{obj}.{attr}"
            if mc.getAttr(plug, lock=True) or mc.connectionInfo(plug, isDestination=True):
                return False
        return True


class LimbRiggerWidget(QMayaWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Limb Rigger")

        self.rigger = LimbRigger()

        masterLayout = QVBoxLayout()
        self.setLayout(masterLayout)

        masterLayout.addWidget(QLabel("PLease Select the root, middle, and end of the limb:"))

        #adds the layout with masyer layout or else it wouldn't show up
        jntInfoLayout = QHBoxLayout()
        masterLayout.addLayout(jntInfoLayout)
        jntInfoLayout.addWidget(QLabel("Joints:"))
        self.jntSelectionLineEdit = QLineEdit()
        self.jntSelectionLineEdit.setReadOnly(True)
        jntInfoLayout.addWidget(self.jntSelectionLineEdit)
        collectJntNameBtn = QPushButton("<<<")
        collectJntNameBtn.clicked.connect(self.CollectJntNameBtnClicked)
        jntInfoLayout.addWidget(collectJntNameBtn)

        rigInfoLayout = QHBoxLayout()
        masterLayout.addLayout(rigInfoLayout)
        rigInfoLayout.addWidget(QLabel("name base:"))
        self.nameBaseLineEdit = QLineEdit()
        #("character you're allowing+") + is a quantifier but at least 1 and * means any amouont including 0
        self.nameBaseLineEdit.setValidator(QRegularExpressionValidator("[a-zA-Z_]+[0-9]*"))
        rigInfoLayout.addWidget(self.nameBaseLineEdit)

        #optional: what the limb hangs from, ex: the spine rigger's hip_attach (legs) or chest_attach (arms)
        attachLayout = QHBoxLayout()
        masterLayout.addLayout(attachLayout)
        attachLayout.addWidget(QLabel("attach to (optional):"))
        self.attachLineEdit = QLineEdit()
        self.attachLineEdit.setReadOnly(True)
        self.attachLineEdit.setPlaceholderText("select ex: hip_attach and press <<<, select nothing to clear")
        attachLayout.addWidget(self.attachLineEdit)
        collectAttachBtn = QPushButton("<<<")
        collectAttachBtn.clicked.connect(self.CollectAttachBtnClicked)
        attachLayout.addWidget(collectAttachBtn)

        self.worldAlignedIkCheckBox = QCheckBox("world-aligned IK control (ex: foot flat to the floor)")
        self.worldAlignedIkCheckBox.setChecked(self.rigger.worldAlignedIk)
        masterLayout.addWidget(self.worldAlignedIkCheckBox)

        #size, thickness, and color settings for the controllers
        self.ctrlStyleWidget = ControllerStyleWidget(defaultSize=self.rigger.controllerSize, defaultThickness=self.rigger.controllerThickness)
        masterLayout.addWidget(self.ctrlStyleWidget)

        rigBtn = QPushButton("Rig Limb")
        rigBtn.clicked.connect(self.RigBtnClicked)
        masterLayout.addWidget(rigBtn)

    def RigBtnClicked(self):
        try:
            self.rigger.nameBase = self.nameBaseLineEdit.text()
            self.rigger.worldAlignedIk = self.worldAlignedIkCheckBox.isChecked()
            self.rigger.controllerSize = self.ctrlStyleWidget.GetSize()
            self.rigger.controllerThickness = self.ctrlStyleWidget.GetThickness()
            self.rigger.controllerColor = self.ctrlStyleWidget.GetColor()
            self.rigger.RigLimb()
        except LimbRiggerException as e:
            QMessageBox.critical(self, "Failed to rig the limb", f"{e}")
        except RuntimeError as e:
            #maya command errors, show them instead of only printing to the script editor
            QMessageBox.critical(self, "Maya error while rigging the limb", f"{e}")

    def CollectJntNameBtnClicked(self):
        try :
            self.rigger.CollectSelectionAsJnts()
            self.jntSelectionLineEdit.setText(", ".join(GetShortName(j) for j in (self.rigger.rootJnt, self.rigger.midJnt, self.rigger.endJnt)))
        except LimbRiggerException as e:
            QMessageBox.critical(self, "Failed to collect joints", f"{e}")

    def CollectAttachBtnClicked(self):
        try:
            self.rigger.CollectSelectionAsAttach()
            self.attachLineEdit.setText(GetShortName(self.rigger.attachObj) if self.rigger.attachObj else "")
        except LimbRiggerException as e:
            QMessageBox.critical(self, "Failed to collect the attach object", f"{e}")

    def GetWidgetHash(self):
        return "2a7b2535a9dfb827e4dad7e3051freeze739ba22b20610baa27ffcd170c0960c32e"

LimbRiggerWidget().show()

