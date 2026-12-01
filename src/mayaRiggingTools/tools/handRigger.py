import importlib
import re

import mayaRiggingTools.core.mayaWidget
import mayaRiggingTools.core.mayaUtilities
import mayaRiggingTools.core.controllerStyle

importlib.reload(mayaRiggingTools.core.mayaWidget)
importlib.reload(mayaRiggingTools.core.mayaUtilities)
importlib.reload(mayaRiggingTools.core.controllerStyle)

from mayaRiggingTools.core.mayaWidget import QMayaWidget
from mayaRiggingTools.core.controllerStyle import ControllerStyleWidget
from mayaRiggingTools.core.mayaUtilities import (GetShortName,
                                                 CreateFKCircleControllerWithDrivenGrpForJoint,
                                                 LockAndHideAttrs,
                                                 SetCtrlThicknessAndColor,
                                                 GetPosAsMVec,
                                                 SetPosToMVec)
from PySide6.QtWidgets import (QVBoxLayout, QHBoxLayout, QGridLayout, QWidget, QLabel, QLineEdit,
                               QPushButton, QMessageBox, QComboBox, QCheckBox)
from PySide6.QtGui import QRegularExpressionValidator
import maya.cmds as mc

from maya.OpenMaya import MVector

#which finger is which, the poses and the spread need to know this
FINGER_ROLES = ["Thumb", "Index", "Middle", "Ring", "Pinky", "Other"]

#words to look for in the joint name to guess the role of a finger
ROLE_KEYWORDS = {
    "Thumb": ["thumb"],
    "Index": ["index", "point"],
    "Middle": ["middle"],
    "Ring": ["ring"],
    "Pinky": ["pinky", "pinkie", "little", "small"],
}

#how much each finger turns when the spread attribute is at 1, fingers on each side of the middle go opposite ways
SPREAD_FACTOR = {"Thumb": -1.0, "Index": -0.5, "Middle": 0.0, "Ring": 0.5, "Pinky": 1.0, "Other": 0.0}

#the thumb curls less than the other fingers when the hand curls
CURL_FACTOR = {"Thumb": 0.5, "Index": 1.0, "Middle": 1.0, "Ring": 1.0, "Pinky": 1.0, "Other": 1.0}

#attribute value 10 = this many degrees
BEND_DEGREES_PER_UNIT = 9    #bend/curl 10 -> 90 degrees
SPREAD_DEGREES_PER_UNIT = 3  #spread 10 -> 30 degrees on the pinky

#predefined poses: pose name -> {role: (bend degrees for every joint of the finger, spread degrees for the first joint)}
#the order here is the order in the pose dropdown on the hand controller (after "None")
POSES = {
    "Fist":     {"Thumb": (40, 0),   "Index": (90, 0),   "Middle": (90, 0),  "Ring": (90, 0),  "Pinky": (90, 0),  "Other": (90, 0)},
    "Victory":  {"Thumb": (40, 0),   "Index": (0, -15),  "Middle": (0, 10),  "Ring": (90, 0),  "Pinky": (90, 0),  "Other": (90, 0)},
    "Point":    {"Thumb": (40, 0),   "Index": (0, 0),    "Middle": (90, 0),  "Ring": (90, 0),  "Pinky": (90, 0),  "Other": (90, 0)},
    "Rock":     {"Thumb": (40, 0),   "Index": (0, -5),   "Middle": (90, 0),  "Ring": (90, 0),  "Pinky": (0, 10),  "Other": (90, 0)},
    "ThumbsUp": {"Thumb": (0, -10),  "Index": (90, 0),   "Middle": (90, 0),  "Ring": (90, 0),  "Pinky": (90, 0),  "Other": (90, 0)},
    "Open":     {"Thumb": (-5, -20), "Index": (-5, -15), "Middle": (-5, 0),  "Ring": (-5, 10), "Pinky": (-5, 20), "Other": (-5, 0)},
}

def GuessFingerRole(jnt):
    name = GetShortName(jnt).lower()
    for role, keywords in ROLE_KEYWORDS.items():
        for keyword in keywords:
            if keyword in name:
                return role
    return "Other"

def GetFingerChain(fingerRoot):
    #follows the first child joint down until the tip
    chain = [fingerRoot]
    current = fingerRoot
    while True:
        children = mc.listRelatives(current, c=True, type="joint", fullPath=True)
        if not children:
            break
        current = children[0]
        chain.append(current)
    return chain

class HandRiggerException(Exception):
    pass

class HandRigger:
    def __init__(self):
        self.nameBase = None
        self.wristJnt = None
        self.fingerChains = []  #list of joint lists, one per finger, from knuckle to tip
        self.fingerRoles = []   #one role from FINGER_ROLES per finger
        self.bendAxis = "z"
        self.spreadAxis = "y"
        self.flipBend = False
        self.flipSpread = False
        self.controllerSize = 2
        self.controllerThickness = 2
        self.controllerColor = (1.0, 1.0, 0.0)

    def CollectSelectionAsWrist(self):
        selection = mc.ls(sl=True, long=True)
        if not selection or len(selection) != 1:
            raise HandRiggerException(f"{selection} is the wrong selection, please select only the wrist joint.")

        wrist = selection[0]
        if mc.objectType(wrist) != "joint":
            raise HandRiggerException(f"{GetShortName(wrist)} is not a joint, please select the wrist joint.")

        fingerRoots = mc.listRelatives(wrist, c=True, type="joint", fullPath=True)
        if not fingerRoots:
            raise HandRiggerException(f"{GetShortName(wrist)} has no child joints, please select the wrist joint of a hand.")

        self.wristJnt = wrist
        self.fingerChains = [GetFingerChain(root) for root in fingerRoots]
        self.fingerRoles = [GuessFingerRole(root) for root in fingerRoots]

    def GetFingerAttrNames(self):
        #use the role as the attribute name (ex: index_bend) when it is clear, otherwise the joint name
        names = []
        for chain, role in zip(self.fingerChains, self.fingerRoles):
            if role != "Other" and self.fingerRoles.count(role) == 1:
                baseName = role.lower()
            else:
                #attribute names can only have letters, numbers, and _
                baseName = re.sub(r"[^a-zA-Z0-9_]", "_", GetShortName(chain[0]))
            names.append(baseName + "_bend")
        return names

    def RigHand(self):
        if not self.wristJnt:
            raise HandRiggerException("No wrist loaded, select the wrist joint and press <<<.")

        if not self.nameBase:
            raise HandRiggerException("Please type in a name base.")

        if mc.objExists(self.nameBase + "_rig_grp"):
            raise HandRiggerException(f"A rig named \"{self.nameBase}\" already exists, please use a different name base for each hand.")

        if self.bendAxis == self.spreadAxis:
            raise HandRiggerException("The bend axis and spread axis can not be the same.")

        #everything in one undo step, so one ctrl+z removes the whole rig
        mc.undoInfo(openChunk=True, chunkName="Rig Hand")
        try:
            self.BuildRig()
        finally:
            mc.undoInfo(closeChunk=True)

    def BuildRig(self):
        allCtrls = []

        #1. fk controllers for each finger, each one parented under the controller of the joint before it
        fingerDrivenGrps = []
        fingerRootCtrlGrps = []
        for chain in self.fingerChains:
            #the tip joint does not need a controller, unless the finger is only one joint
            ctrlJnts = chain[:-1] if len(chain) > 1 else chain

            drivenGrps = []
            prevCtrl = None
            for jnt in ctrlJnts:
                ctrl, drivenGrp, ctrlGrp = CreateFKCircleControllerWithDrivenGrpForJoint(jnt, self.controllerSize)
                if prevCtrl:
                    mc.parent(ctrlGrp, prevCtrl)
                else:
                    fingerRootCtrlGrps.append(ctrlGrp)
                prevCtrl = ctrl
                drivenGrps.append(drivenGrp)
                allCtrls.append(ctrl)

            fingerDrivenGrps.append(drivenGrps)

        #2. the hand controller that holds the global attributes, floating above the fingers
        handCtrl = mc.circle(n=f"ac_{self.nameBase}_hand", nr=(0, 1, 0), d=1, s=4, r=self.controllerSize * 2)[0]
        handCtrlGrp = mc.group(handCtrl, n=handCtrl + "_grp")
        allCtrls.append(handCtrl)

        wristPos = GetPosAsMVec(self.wristJnt)
        fingersCenter = MVector(0, 0, 0)
        for chain in self.fingerChains:
            fingersCenter = fingersCenter + GetPosAsMVec(chain[0])
        fingersCenter = fingersCenter / float(len(self.fingerChains))
        offset = (fingersCenter - wristPos).length() or self.controllerSize * 3
        SetPosToMVec(handCtrlGrp, fingersCenter + MVector(0, offset, 0))

        mc.addAttr(handCtrl, ln="curl", at="double", min=-10, max=10, dv=0, k=True)
        mc.addAttr(handCtrl, ln="spread", at="double", min=-10, max=10, dv=0, k=True)
        fingerAttrNames = self.GetFingerAttrNames()
        for attrName in fingerAttrNames:
            mc.addAttr(handCtrl, ln=attrName, at="double", min=-10, max=10, dv=0, k=True)
        poseNames = list(POSES.keys())
        mc.addAttr(handCtrl, ln="pose", at="enum", en=":".join(["None"] + poseNames), k=True)
        mc.addAttr(handCtrl, ln="poseBlend", at="double", min=0, max=1, dv=1, k=True)
        LockAndHideAttrs(handCtrl)

        #3. one expression per finger that adds up bend + curl + spread + pose on the driven groups
        bendSign = -1 if self.flipBend else 1
        spreadSign = -1 if self.flipSpread else 1
        for drivenGrps, role, attrName in zip(fingerDrivenGrps, self.fingerRoles, fingerAttrNames):
            #(pose == 1) is 1 when that pose is picked and 0 otherwise, so only the picked pose's value is added
            poseBend = " + ".join(f"({handCtrl}.pose == {i}) * {POSES[name][role][0]}" for i, name in enumerate(poseNames, start=1))
            poseSpread = " + ".join(f"({handCtrl}.pose == {i}) * {POSES[name][role][1]}" for i, name in enumerate(poseNames, start=1))

            bend = (f"{bendSign} * (({handCtrl}.{attrName} + {handCtrl}.curl * {CURL_FACTOR[role]}) * {BEND_DEGREES_PER_UNIT}"
                    f" + {handCtrl}.poseBlend * ({poseBend}))")
            spread = (f"{spreadSign} * ({handCtrl}.spread * {SPREAD_DEGREES_PER_UNIT} * {SPREAD_FACTOR[role]}"
                      f" + {handCtrl}.poseBlend * ({poseSpread}))")

            lines = []
            for i, drivenGrp in enumerate(drivenGrps):
                lines.append(f"{drivenGrp}.r{self.bendAxis} = {bend};")
                #only the knuckle spreads
                if i == 0:
                    lines.append(f"{drivenGrp}.r{self.spreadAxis} = {spread};")

            mc.expression(s="\n".join(lines), n=f"{self.nameBase}_{attrName}_expr")

        #4. group everything and make it follow the wrist
        rigGrp = mc.group(em=True, n=self.nameBase + "_rig_grp")
        mc.parent(fingerRootCtrlGrps + [handCtrlGrp], rigGrp)
        mc.parentConstraint(self.wristJnt, rigGrp, mo=True)

        for ctrl in allCtrls:
            SetCtrlThicknessAndColor(ctrl, self.controllerThickness, self.controllerColor)

        mc.select(handCtrl)


class HandRiggerWidget(QMayaWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Hand Rigger")

        self.rigger = HandRigger()
        self.fingerRoleComboBoxes = []

        masterLayout = QVBoxLayout()
        self.setLayout(masterLayout)

        masterLayout.addWidget(QLabel("Please select the wrist joint:"))

        wristLayout = QHBoxLayout()
        masterLayout.addLayout(wristLayout)
        wristLayout.addWidget(QLabel("Wrist:"))
        self.wristLineEdit = QLineEdit()
        self.wristLineEdit.setReadOnly(True)
        wristLayout.addWidget(self.wristLineEdit)
        collectWristBtn = QPushButton("<<<")
        collectWristBtn.clicked.connect(self.CollectWristBtnClicked)
        wristLayout.addWidget(collectWristBtn)

        #filled in after the wrist is loaded: one row per finger with a dropdown to set which finger it is
        masterLayout.addWidget(QLabel("Fingers (check that each finger has the right role):"))
        fingerListWidget = QWidget()
        self.fingerListLayout = QGridLayout()
        self.fingerListLayout.setContentsMargins(0, 0, 0, 0)
        fingerListWidget.setLayout(self.fingerListLayout)
        masterLayout.addWidget(fingerListWidget)

        nameBaseLayout = QHBoxLayout()
        masterLayout.addLayout(nameBaseLayout)
        nameBaseLayout.addWidget(QLabel("name base:"))
        self.nameBaseLineEdit = QLineEdit()
        self.nameBaseLineEdit.setValidator(QRegularExpressionValidator("[a-zA-Z_]+[0-9]*"))
        nameBaseLayout.addWidget(self.nameBaseLineEdit)

        #which local rotation axis bends the fingers, and which one spreads them, depends on how the joints are oriented
        axisLayout = QHBoxLayout()
        masterLayout.addLayout(axisLayout)
        axisLayout.addWidget(QLabel("bend axis:"))
        self.bendAxisComboBox = QComboBox()
        self.bendAxisComboBox.addItems(["x", "y", "z"])
        self.bendAxisComboBox.setCurrentText(self.rigger.bendAxis)
        axisLayout.addWidget(self.bendAxisComboBox)
        self.flipBendCheckBox = QCheckBox("flip")
        axisLayout.addWidget(self.flipBendCheckBox)
        axisLayout.addWidget(QLabel("spread axis:"))
        self.spreadAxisComboBox = QComboBox()
        self.spreadAxisComboBox.addItems(["x", "y", "z"])
        self.spreadAxisComboBox.setCurrentText(self.rigger.spreadAxis)
        axisLayout.addWidget(self.spreadAxisComboBox)
        self.flipSpreadCheckBox = QCheckBox("flip")
        axisLayout.addWidget(self.flipSpreadCheckBox)

        #size, thickness, and color settings for the controllers
        self.ctrlStyleWidget = ControllerStyleWidget(defaultSize=self.rigger.controllerSize, defaultThickness=self.rigger.controllerThickness)
        masterLayout.addWidget(self.ctrlStyleWidget)

        rigBtn = QPushButton("Rig Hand")
        rigBtn.clicked.connect(self.RigBtnClicked)
        masterLayout.addWidget(rigBtn)

    def CollectWristBtnClicked(self):
        try:
            self.rigger.CollectSelectionAsWrist()
            self.wristLineEdit.setText(GetShortName(self.rigger.wristJnt))
            self.RebuildFingerList()
        except HandRiggerException as e:
            QMessageBox.critical(self, "Failed to collect the wrist", f"{e}")

    def RebuildFingerList(self):
        #remove the rows from the last wrist
        while self.fingerListLayout.count():
            widget = self.fingerListLayout.takeAt(0).widget()
            if widget:
                widget.deleteLater()
        self.fingerRoleComboBoxes = []

        for row, (chain, role) in enumerate(zip(self.rigger.fingerChains, self.rigger.fingerRoles)):
            self.fingerListLayout.addWidget(QLabel(GetShortName(chain[0])), row, 0)
            roleComboBox = QComboBox()
            roleComboBox.addItems(FINGER_ROLES)
            roleComboBox.setCurrentText(role)
            self.fingerListLayout.addWidget(roleComboBox, row, 1)
            self.fingerListLayout.addWidget(QLabel(f"{len(chain)} joints"), row, 2)
            self.fingerRoleComboBoxes.append(roleComboBox)

    def RigBtnClicked(self):
        try:
            self.rigger.nameBase = self.nameBaseLineEdit.text()
            self.rigger.fingerRoles = [comboBox.currentText() for comboBox in self.fingerRoleComboBoxes]
            self.rigger.bendAxis = self.bendAxisComboBox.currentText()
            self.rigger.spreadAxis = self.spreadAxisComboBox.currentText()
            self.rigger.flipBend = self.flipBendCheckBox.isChecked()
            self.rigger.flipSpread = self.flipSpreadCheckBox.isChecked()
            self.rigger.controllerSize = self.ctrlStyleWidget.GetSize()
            self.rigger.controllerThickness = self.ctrlStyleWidget.GetThickness()
            self.rigger.controllerColor = self.ctrlStyleWidget.GetColor()
            self.rigger.RigHand()
        except HandRiggerException as e:
            QMessageBox.critical(self, "Failed to rig the hand", f"{e}")
        except RuntimeError as e:
            #maya command errors, show them instead of only printing to the script editor
            QMessageBox.critical(self, "Maya error while rigging the hand", f"{e}")

    def GetWidgetHash(self):
        return "hand_rigger_7f3c9a1e5b2d4c8f9e0a6b1d3c5e7f9a"

HandRiggerWidget().show()
