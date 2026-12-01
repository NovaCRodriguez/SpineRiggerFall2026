from PySide6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QLabel, QDoubleSpinBox, QSlider, QComboBox, QColorDialog
from PySide6.QtGui import QColor, QPixmap, QIcon
from PySide6.QtCore import Qt

#(name, hex color) for the color dropdown, the first one is the default
PRESET_COLORS = [
    ("Yellow", "#ffff00"),
    ("Red", "#ff0000"),
    ("Blue", "#0000ff"),
    ("Green", "#00ff00"),
    ("Cyan", "#00ffff"),
    ("Magenta", "#ff00ff"),
    ("Orange", "#ff8000"),
    ("White", "#ffffff"),
]
CUSTOM_COLOR_TEXT = "Custom..."

def MakeColorIcon(color):
    #a small square filled with the color, used as the icon in the dropdown
    pixmap = QPixmap(16, 16)
    pixmap.fill(color)
    return QIcon(pixmap)

#shared ui for the size, thickness, and color of controllers, used by more than one tool
class ControllerStyleWidget(QWidget):
    def __init__(self, defaultSize=10, defaultThickness=2):
        super().__init__()
        masterLayout = QVBoxLayout()
        masterLayout.setContentsMargins(0, 0, 0, 0)
        self.setLayout(masterLayout)

        #how big the controllers are
        sizeLayout = QHBoxLayout()
        masterLayout.addLayout(sizeLayout)
        sizeLayout.addWidget(QLabel("controller size:"))
        self.sizeSpinBox = QDoubleSpinBox()
        self.sizeSpinBox.setRange(0.1, 1000)
        self.sizeSpinBox.setSingleStep(1)
        self.sizeSpinBox.setValue(defaultSize)
        sizeLayout.addWidget(self.sizeSpinBox)

        #slider for how thick the controller curves are drawn, with a label showing the value
        thicknessLayout = QHBoxLayout()
        masterLayout.addLayout(thicknessLayout)
        thicknessLayout.addWidget(QLabel("controller thickness:"))
        self.thicknessSlider = QSlider(Qt.Orientation.Horizontal)
        self.thicknessSlider.setRange(1, 10)
        self.thicknessSlider.setValue(defaultThickness)
        thicknessLayout.addWidget(self.thicknessSlider)
        self.thicknessLabel = QLabel(str(self.thicknessSlider.value()))
        self.thicknessLabel.setMinimumWidth(20)
        thicknessLayout.addWidget(self.thicknessLabel)
        #valueChanged sends the new value, so the label updates while dragging
        self.thicknessSlider.valueChanged.connect(lambda value: self.thicknessLabel.setText(str(value)))

        #dropdown of preset colors, the last item opens a color editor for a custom color
        colorLayout = QHBoxLayout()
        masterLayout.addLayout(colorLayout)
        colorLayout.addWidget(QLabel("controller color:"))
        self.colorComboBox = QComboBox()
        for colorName, colorHex in PRESET_COLORS:
            self.colorComboBox.addItem(MakeColorIcon(QColor(colorHex)), colorName, QColor(colorHex))
        self.colorComboBox.addItem(CUSTOM_COLOR_TEXT)
        #activated (instead of currentIndexChanged) fires even when picking "Custom..." again
        self.colorComboBox.activated.connect(self.ColorComboBoxActivated)
        colorLayout.addWidget(self.colorComboBox)

        #small square that shows the color that will be used
        self.colorSwatch = QLabel()
        self.colorSwatch.setFixedSize(20, 20)
        colorLayout.addWidget(self.colorSwatch)

        self.color = QColor(PRESET_COLORS[0][1])
        self.lastColorIndex = 0
        self.UpdateColorSwatch()

    def ColorComboBoxActivated(self, index):
        presetColor = self.colorComboBox.itemData(index)
        if presetColor is not None:
            self.color = presetColor
        else:
            #"Custom..." item, open the color editor
            pickedColor = QColorDialog.getColor(self.color, self, "Pick Controller Color")
            #isValid is False when the user cancels the color editor, go back to the previous choice
            if not pickedColor.isValid():
                self.colorComboBox.setCurrentIndex(self.lastColorIndex)
                return
            self.color = pickedColor
            self.colorComboBox.setItemIcon(index, MakeColorIcon(pickedColor))

        self.lastColorIndex = index
        self.UpdateColorSwatch()

    def UpdateColorSwatch(self):
        self.colorSwatch.setStyleSheet(f"background-color: {self.color.name()}; border: 1px solid black;")

    def GetSize(self):
        return self.sizeSpinBox.value()

    def GetThickness(self):
        return self.thicknessSlider.value()

    def GetColor(self):
        #rgb with each value between 0 and 1, the way maya wants it
        return (self.color.redF(), self.color.greenF(), self.color.blueF())
