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

def CreateSquare(name, size):
    #flat square lying on the ground plane (XZ), size is the full width, like CreateBox
    half = size * 0.5
    points = [(half, 0, half), (-half, 0, half), (-half, 0, -half), (half, 0, -half), (half, 0, half)]
    #d=1 = straight lines between the points, the last point repeats the first to close the square
    return mc.curve(n=name, d=1, p=points)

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

#the value each transform channel goes back to when a controller is reset
RESET_DEFAULTS = {"tx": 0, "ty": 0, "tz": 0,
                  "rx": 0, "ry": 0, "rz": 0,
                  "sx": 1, "sy": 1, "sz": 1}

def IsAttrResettable(plug):
    if mc.getAttr(plug, lock=True):
        return False

    #keyed attributes are connected to an anim curve, those can still be set (with autokey on they get a new key)
    #anything else plugged in (constraints, expressions, utility nodes) is driven, setting it would error
    sources = mc.listConnections(plug, s=True, d=False, skipConversionNodes=True) or []
    return all(mc.nodeType(source).startswith("animCurve") for source in sources)

def GetCustomAttrDefaults(obj):
    #the attributes added with addAttr (curl, stretch, ikfk_blend...) and the default value they were made with
    #only the ones the animator sees in the channel box: keyable, or shown but not keyable
    attrs = set(mc.listAttr(obj, userDefined=True, keyable=True) or [])
    attrs.update(mc.listAttr(obj, userDefined=True, channelBox=True) or [])

    defaults = {}
    for attr in sorted(attrs):
        #compound attributes (ex: a double3) list their children as "parent.child", the children are listed on their own too
        if "." in attr:
            continue
        try:
            #listDefault only works on number/bool/enum attributes, strings and messages raise, so they're skipped
            #enums store their default as the index of the option
            default = mc.attributeQuery(attr, node=obj, listDefault=True)
        except RuntimeError:
            continue
        #compound parents return one default per child, they get reset through their children instead
        if default and len(default) == 1:
            defaults[attr] = default[0]
    return defaults

def IsController(obj):
    #every controller the riggers make is a curve (circles, boxes, squares, the ikfk plus),
    #except the pole vector, which is a locator named ac_...
    #anything else is rig plumbing that must keep its transforms:
    #   joints (zeroing translate collapses them onto their parent, ex: spine_chest_jnt dropping the shoulders)
    #   _grp / _driven / space groups (they hold the controller's rest position, they have no shape)
    #   ik handles, attach locators, meshes
    if not mc.objectType(obj, isAType="transform") or mc.objectType(obj, isAType="joint"):
        return False

    shapes = mc.listRelatives(obj, s=True, ni=True, fullPath=True) or []
    shapeTypes = {mc.nodeType(shape) for shape in shapes}
    if "nurbsCurve" in shapeTypes:
        return True
    return "locator" in shapeTypes and GetShortName(obj).startswith("ac_")

def CollectControls(objs):
    #the controllers in the selection, in selection order, each one once
    #a selected controller only resets itself (not the controllers under it)
    #anything else that's selected (ex: a rig_grp or the character's top group) resets every controller under it,
    #so a drag over the whole character or selecting the rig groups resets all of its controllers
    #returns (controllers, selected objects that weren't controllers and had none under them)
    controls = []
    seen = set()
    ignored = []

    def Add(ctrl):
        if ctrl not in seen:
            seen.add(ctrl)
            controls.append(ctrl)

    for obj in objs:
        #if a shape was selected (ex: in the outliner), use its transform instead
        if mc.objectType(obj, isAType="shape"):
            obj = GetParent(obj)
        if not obj:
            continue
        obj = mc.ls(obj, long=True)[0]

        if IsController(obj):
            Add(obj)
            continue

        #[::-1] = top of the hierarchy first, so parents reset before their children
        descendants = (mc.listRelatives(obj, ad=True, type="transform", fullPath=True) or [])[::-1]
        found = [d for d in descendants if IsController(d)]
        for ctrl in found:
            Add(ctrl)
        if not found:
            ignored.append(obj)

    return controls, ignored

def ResetControls(objs):
    #sets translate/rotate to 0, scale to 1, and custom attributes back to the default they were made with
    #only controllers are reset (see CollectControls), everything else in the selection is left alone
    #locked or driven channels are skipped instead of stopping on them
    #(the channel box stops at the first locked channel when several controllers are selected)
    #returns (controllers reset, number of channels reset, list of skipped plugs, list of ignored non-controllers)
    controls, ignored = CollectControls(objs)
    resetCount = 0
    skipped = []
    for obj in controls:
        attrDefaults = dict(RESET_DEFAULTS)
        attrDefaults.update(GetCustomAttrDefaults(obj))

        for attr, value in attrDefaults.items():
            plug = f"{obj}.{attr}"
            if not IsAttrResettable(plug):
                skipped.append(plug)
                continue

            mc.setAttr(plug, value)
            resetCount += 1

    return controls, resetCount, skipped, ignored