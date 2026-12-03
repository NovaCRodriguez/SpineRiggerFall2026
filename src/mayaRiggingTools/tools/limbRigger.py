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
        mc.group(rootCtrlGrp, ikfkBlendCtrlGrp, ikEndCtrlGrp, ikMidCtrlGrp, n = self.nameBase + "_rig_grp")

        for ctrl in (rootCtrl, midCtrl, endCtrl, ikEndCtrl, ikMidCtrl, ikfkBlendCtrl):
            SetCtrlThicknessAndColor(ctrl, self.controllerThickness, self.controllerColor)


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

    def GetWidgetHash(self):
        return "2a7b2535a9dfb827e4dad7e3051freeze739ba22b20610baa27ffcd170c0960c32e"

LimbRiggerWidget().show()

