# Maya Rigging Tools
-----------------
This is the rigging tools to help speed up rigging in Maya

### Tech Stack

|Name | Version | 
|-----|-----|
| Python| 3.12 | 
| PySide | 6 | 



### Projet Structure
describe how the plugin is structured 
- src
-- The src folder is used to hold all the original written code for this tool. This folder contains 2 other folders which seperate the original code into two categories: mayaRiggingTools/tools and mayaRiggingTools/core. The tools folder holds all of the code needed for the specific tool to work, and the core folder is used to hold onto code that can be utilized in more than one tool.  
- assets
-- The assests folder is used to hold all of the assets needed to make the tool work and look properly. This would include the picture icon for the tool itself in the Maya shelf.
- vendor
-- The vendor folder is used to hold all of the scripts from other programmers that help with the making of the original code.
- .env
-- The environment file is used to connect the tool to maya by running PythonPath which all Python codes know.
- install
-- The install file contains code that will allow the tool to show up in the Maya shelf as well as for the prrogram to be run to open the tool when the icon is selected.s

## How to Install

Installing this pluggin is as simple as it gets. Sipmly, locate where the folder is located and drag the file titled "install.mel" into the Maya viewport with the shelf you with the tool to be loaded on opened.

## Limb Rigger

<img src="./assets/PhotoAssets/ExampleImage.png">

This limb rigger will be useful to rig limbs in Maya quickly. To use the tool, the user will need to select 3 joints of a limb in order of root to end with the tool open. Press the button with "<<<" to load the joints into the tool, type in the name you want the controls to follow at the bottom, and then press the "rig limb" button below that.

## General Code Structure

