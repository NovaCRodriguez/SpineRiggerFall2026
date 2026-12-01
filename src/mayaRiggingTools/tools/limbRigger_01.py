import  importlib

import mayaRiggingTools.core.mayaWidget
import mayaRiggingTools.core.mayaUtilities

import mayaRiggingTools.core.mayaWidget
importlib.reload(mayaRiggingTools.core.mayaWidget)
importlib.reload(mayaRiggingTools.core.mayaUtilities)


from mayaRiggingTools.core.mayaWidget import QMayaWidget
from mayaRiggingTools.core.mayaUtilities import (GetParent,
                                                 CreateFKCircleControllerForJoint,
                                                 CreateIkBoxControllerForJnt,
                                                 CreatePlus,
                                                 GetPosAsMVec,
                                                 PrintVec,
                                                 SetPosToMVec)
from PySide6.QtWidgets import QVBoxLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QMessageBox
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

    def CollectSelectionAsJnts(self):
        selection = mc.ls(sl=True)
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
        endCtrl, endCtrlGrp = CreateFKCircleControllerForJoint(self.endJnt)
        midCtrl, midCtrlGrp = CreateFKCircleControllerForJoint(self.midJnt)
        rootCtrl, rootCtrlGrp = CreateFKCircleControllerForJoint(self.rootJnt)

        mc.parent(midCtrlGrp, rootCtrl)
        mc.parent(endCtrlGrp, midCtrl)

        ikEndCtrl, ikEndCtrlGrp = CreateIkBoxControllerForJnt(self.endJnt)


        ikHandleName = f"ikhANDLE_{self.nameBase}"
        mc.ikHandle(n=ikHandleName, sj=self.rootJnt, ee=self.endJnt, sol="ikRPsolver")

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

        ikMidCtrl = f"ac_ik_{self.midJnt}"
        #the locator in maya
        mc.spaceLocator(n=ikMidCtrl)

        ikMidCtrlGrp = ikMidCtrl +"_grp"
        mc.group(ikMidCtrl, n=ikMidCtrlGrp)

        SetPosToMVec(ikMidCtrlGrp, poleVectorCtrlPos)
        mc.poleVectorConstraint(ikMidCtrl, ikHandleName)

        mc.parent(ikHandleName, ikEndCtrl)

        ikfkBlendCtrl = CreatePlus(self.nameBase + "ikfk_blend", 2)
        ikfkBlendGrp = (f"{ikfkBlendCtrl}_grp")
        mc.group(ikfkBlendCtrl, n=ikfkBlendCtrl)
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

        endOrientConstraint = mc.orientConstraint(ikEndCtrl, self.endJnt)
        print(endOrientConstraint)

        #will be added in as an expression in the exression editor
        mc.expression(s=f"{ikHandleName}.ikBlend={ikfkBlendAttr};")
        mc.expression(s=f"{ikEndCtrlGrp}.v={ikfkBlendAttr};")
        mc.expression(s=f"{ikMidCtrlGrp}.v={ikfkBlendAttr};")

        #mc.expression(s=f"{}")

        #finish the rest of the rig
        #1, control the fk visibility with expressions 1-the ikfk ? rootGrp. only 1 line
        #2. control the ikfk blend for the wrist rotation with expressions, should be two lines each controls one of the weight on the orient constraint
        #3. group everything into a group with the name self.namebase+"_rig_grp" possibly 3-5 lines of code
        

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

        rigBtn = QPushButton("Rig Limb")
        rigBtn.clicked.connect(self.RigBtnClicked)
        masterLayout.addWidget(rigBtn)

    def RigBtnClicked(self):
        try:
            self.rigger.nameBase = self.nameBaseLineEdit.text()
            self.rigger.RigLimb()
        except LimbRiggerException as e:
            QMessageBox.critical(self, "Failed to rig the limb", f"{e}")

    def CollectJntNameBtnClicked(self):
        try :
            self.rigger.CollectSelectionAsJnts()
            self.jntSelectionLineEdit.setText(f"{self.rigger.rootJnt}, {self.rigger.midJnt}, {self.rigger.endJnt}")
        except LimbRiggerException as e:
            QMessageBox.critical(self, "Failed to collect joints", f"{e}")

    def GerWidgetHash(self):
        return "2a7b2535a9dfb827e4dad7e3051freeze739ba22b20610baa27ffcd170c0960c32e"

LimbRiggerWidget().show()


