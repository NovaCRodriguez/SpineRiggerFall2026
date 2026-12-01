import maya.cmds as mc
from PySide6.QtWidgets import QMainWindow, QWidget
from PySide6.QtCore import Qt
import maya.OpenMayaUI as omui
from shiboken6 import wrapInstance

def GetMayaMainWindow()->QMainWindow:
    mayaMainWindow = omui.MQtUtil.mainWindow()
    #mayaMainWindow is a low C++ object, we convert it to an int to get it's addresss, and then convert to python QMainWindow
    return wrapInstance(int(mayaMainWindow), QMainWindow)

def RemoveWidgetWithHash(hashName):
    for widget in GetMayaMainWindow().findChildren(QWidget, hashName):
        #wont delete yet but will close the window
        widget.deleteLater()

#creates a class that is based on QWidget
class QMayaWidget(QWidget):
    def __init__(self):
        super().__init__(parent = GetMayaMainWindow())
        #remove any existing widget with that hash
        RemoveWidgetWithHash(self.GetWidgetHash())

        #give every new instance of this widget the same hash as their name
        self.setObjectName(self.GetWidgetHash())
        self.setWindowFlags(Qt.WindowType.Window)

    #a hash is a globally unique id
    def GetWidgetHash(self):
        return "2a7b2535a9dfb827e4dad7e3051fee739ba22b20610baa27ffcd170c0960c32e"
