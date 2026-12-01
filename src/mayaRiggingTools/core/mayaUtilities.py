import maya.cmds as mc
import maya.mel as mel
from maya.OpenMaya import MVector

def GetParent(objectToGetParent):
    #full path so it can be compared with mc.ls(sl=True, long=True)
    parent = mc.listRelatives(objectToGetParent, p=True, fullPath=True)
    if not parent or len(parent) == 0:
        return None

    return parent[0]

def GetShortName(obj):
    #"|grp|joint2" -> "joint2", "|" is not allowed in new node names
    return obj.split("|")[-1]

#NOTE: if a name is already taken, maya silently renames the new node (ex: ctrl -> ctrl1),
#so always use the name maya returns instead of the name we asked for
def CreateFKCircleControllerForJoint(jnt, size=10):
    ctrlName = mc.circle(n="ac_FK_" + GetShortName(jnt), r=size, nr=(1, 0, 0))[0]
    ctrlGrp = mc.group(ctrlName, n=ctrlName + "_grp")

    mc.matchTransform(ctrlGrp, jnt)

    mc.orientConstraint(ctrlName, jnt)

    return ctrlName, ctrlGrp

def CreateFKCircleControllerWithDrivenGrpForJoint(jnt, size=10):
    #hierarchy: ctrlGrp (offset, matches the joint) > drivenGrp (rotated by global attributes) > ctrl (animator keys this)
    #so the global attributes and the animator's keys add together instead of fighting
    ctrlName = mc.circle(n="ac_FK_" + GetShortName(jnt), r=size, nr=(1, 0, 0))[0]
    #empty groups are created at the origin with their pivot at their own center
    ctrlGrp = mc.group(em=True, n=ctrlName + "_grp")
    drivenGrp = mc.group(em=True, n=ctrlName + "_driven", p=ctrlGrp)
    ctrlName = mc.parent(ctrlName, drivenGrp)[0]

    mc.matchTransform(ctrlGrp, jnt)

    mc.orientConstraint(ctrlName, jnt)

    return ctrlName, drivenGrp, ctrlGrp

def LockAndHideAttrs(obj, attrs=("tx", "ty", "tz", "rx", "ry", "rz", "sx", "sy", "sz", "v")):
    for attr in attrs:
        mc.setAttr(f"{obj}.{attr}", lock=True, channelBox=False, k=False)

def CreateIkBoxControllerForJnt(jnt, size=10):
    boxName = CreateBox("ac_ik_" + GetShortName(jnt), size)
    boxGrpName = mc.group(boxName, n=boxName + "_grp")
    mc.matchTransform(boxGrpName, jnt)

    return boxName, boxGrpName


def CreateBox(name, size):
    name = mel.eval(f"curve -n {name} -d 1 -p 0.5 0.5 0.5 -p -0.5 0.5 0.5 -p -0.5 -0.5 0.5 -p 0.5 -0.5 0.5 -p 0.5 0.5 0.5 -p 0.5 -0.5 0.5 -p 0.5 -0.5 -0.5 -p 0.5 0.5 -0.5 -p 0.5 0.5 0.5 -p 0.5 0.5 -0.5 -p -0.5 0.5 -0.5 -p -0.5 -0.5 -0.5 -p 0.5 -0.5 -0.5 -p -0.5 -0.5 -0.5 -p -0.5 -0.5 0.5 -p -0.5 0.5 0.5 -p -0.5 0.5 -0.5 -k 0 -k 1 -k 2 -k 3 -k 4 -k 5 -k 6 -k 7 -k 8 -k 9 -k 10 -k 11 -k 12 -k 13 -k 14 -k 15 -k 16")
    mc.setAttr(f"{name}.scale", size, size, size, type="double3")

    #freese transformation
    mc.makeIdentity(name, apply=True)
    return name

def CreatePlus(name, size):
    name = mel.eval(f"curve -n {name} -d 1 -p -1 6 0 -p -1 5 0 -p -2 5 0 -p -2 4 0 -p -1 4 0 -p -1 3 0 -p 0 3 0 -p 0 4 0 -p 1 4 0 -p 1 5 0 -p 0 5 0 -p 0 6 0 -p -1 6 0 -k 0 -k 1 -k 2 -k 3 -k 4 -k 5 -k 6 -k 7 -k 8 -k 9 -k 10 -k 11 -k 12")
    mc.setAttr(f"{name}.scale", size, size, size, type="double3")
    #freese transformation
    mc.makeIdentity(name, apply=True)
    return name

def SetCtrlThicknessAndColor(ctrl, thickness, color):
    #thickness: curve line width, color: (r, g, b) with each value between 0 and 1
    #the look of a controller lives on its shape nodes, not the transform
    for shape in mc.listRelatives(ctrl, s=True, fullPath=True) or []:
        #lineWidth only exists on curve shapes (Maya 2022+), locators don't have it
        if mc.attributeQuery("lineWidth", node=shape, exists=True):
            mc.setAttr(f"{shape}.lineWidth", thickness)

        mc.setAttr(f"{shape}.overrideEnabled", 1)
        mc.setAttr(f"{shape}.overrideRGBColors", 1) #use rgb instead of the color index palette
        mc.setAttr(f"{shape}.overrideColorRGB", color[0], color[1], color[2], type="double3")

def GetPosAsMVec(Object)->MVector:
    #matrix multiplication the ultamate way to present transform
    positions = mc.xform(Object, q=True, t=True, ws=True)
    #q=True is asking for information t=True is asking about the translation of the object
    #ws=true is world space
    return MVector(positions[0], positions[1], positions[2]) #returns list of [x,y,z] where it's the xyz translations

def PrintVec(vec: MVector):
    print(f"<{vec.x}, {vec.y}, {vec.z}>")

def SetPosToMVec(Object, vec):
    mc.xform(Object, t=(vec.x,vec.y,vec.z), ws=True) #this is how you move stuff