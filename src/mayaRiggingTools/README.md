# Maya Rigging Tools
-----------------
This is the rigging tools to help speed up rigging in Maya

### Tech Stack

|Name | Version | 
|-----|-----|
| Python| 3.12 | 
| PySide | 6 | 



### Project Structure
describe how the plugin is structured 
- src
-- The src folder is used to hold all the original written code for this tool. This folder contains 2 other folders which separate the original code into two categories: mayaRiggingTools/tools and mayaRiggingTools/core. The tools folder holds all of the code needed for the specific tool to work, and the core folder is used to hold onto code that can be utilized in more than one tool.  
- assets
-- The assets folder is used to hold all of the assets needed to make the tool work and look properly. This would include the picture icon for the tool itself in the Maya shelf.
- vendor
-- The vendor folder is used to hold all of the scripts from other programmers that help with the making of the original code.
- .env
-- The environment file is used to connect the tool to maya by running PythonPath which all Python codes know.
- install
-- The install file contains code that will allow the tool to show up in the Maya shelf as well as for the program to be run to open the tool when the icon is selected.

## How to Install

Installing this plugin is as simple as it gets. Simply, locate where the folder is located and drag the file titled "install.mel" into the Maya viewport with the shelf you wish the tool to be loaded on opened.

## Limb Rigger

<img src="./assets/PhotoAssets/ExampleImage.png">

This limb rigger will be useful to rig limbs in Maya quickly. To use the tool, the user will need to select 3 joints of a limb in order of root to end with the tool open. Press the button with "<<<" to load the joints into the tool, type in the name you want the controls to follow at the bottom, and then press the "rig limb" button below that.

## Spine Rigger

This spine rigger will be useful to rig the spine of a biped or a quadruped in Maya quickly. It can build the spine from a curve you draw, or on top of the character's existing spine joints.

### How to Use

1. Click the "Spine Rigger" button on the shelf. Clicking it again replaces the window instead of opening a second one.
2. Tell the tool where the spine is, using one of these:
    - Existing skeleton (recommended for a character that is already built): select the first (hip) and last (chest) spine joint, in either order, and press the "<<<" button next to "spine joints". The rig builds one joint for each of yours and drives your joints, so the mesh skinned to them follows.
    - Curve: draw a curve from the hips to the chest with the CV or EP Curve tool, select it, and press the "<<<" button next to "Curve". The rig makes its own spine joints along it.
3. (Optional) If the spine stops below the shoulders, select 1 or 2 clavicle joints and press the "<<<" button next to "clavicles". This adds a chest joint between the shoulders and an upper chest control, and the arms follow the chest.
4. Type in the name you want the controls to follow, choose the rig type, and set the options (see below).
5. Press the "Rig Spine" button at the bottom. A message tells you what was built. One Ctrl+Z undoes the whole rig.
6. Rig the limbs next: in the Limb Rigger, load "<name>_hip_attach" as the "attach to" object for the legs, and "<name>_chest_attach" for the arms.

### The Widget

| Row | What it does |
|-----|-----|
| Curve <<< | Loads the selected curve. It has to be a single NURBS curve. |
| spine joints <<< | Loads the joint chain between the two selected joints (at least 3 joints, one has to be above the other in the hierarchy). While joints are loaded, "joint count" and "reverse curve direction" are greyed out because the chain decides them. Pressing it with nothing selected clears it. |
| clavicles (optional) <<< | Loads 1 or 2 clavicle joints. Pressing it with nothing selected clears them. |
| constrain clavicles to the chest joint | On: the clavicles (and the arms) follow the chest. Turn it off if the clavicles are already driven or locked. |
| name base | The prefix for everything, ex: "ac_COG_spine" and "spine_rig_grp". Letters and underscores, then optional numbers. Each spine needs its own name. |
| joint count | How many joints to build along a curve (3 to 50). Not used with existing joints. |
| rig type | Auto guesses from the shape: mostly vertical = Biped, mostly horizontal = Quadruped. Biped / Quadruped force the choice, which changes the joint orientation and where the COG sits (hips for a biped, middle of the back for a quadruped). |
| stretch spine | The joints stretch and squash with the curve instead of sliding off its end. Adds "stretch" and "volume" switches to the COG. |
| hybrid FK controllers | Adds 3 FK circles up the spine. The chest rides on them, so the spine can be bent FK style while still using the IK controls. |
| reverse curve direction | Only for curves: flips the tool's guess of which end is the hip (ex: a quadruped facing -Z). |
| size / thickness / color | The controller size, line thickness, and a preset or custom color. |
| Rig Spine | Builds the rig. Problems (nothing loaded, the name is taken, a joint is locked or already constrained) show up in a message box and nothing is built. |

### The Controls

- COG square ("ac_COG_<name>"): moving it moves the whole body from the hips while IK feet stay on the ground, rotating it bends only the waist up. Set "hipsFollow" to 0 to make it waist up only.
- Hip and chest boxes ("ac_ik_<name>_hip" / "ac_ik_<name>_chest"): move and rotate the bottom and top of the spine. Rotating them also twists the spine between them.
- Mid circle ("ac_ik_<name>_mid"): move only. It follows halfway between the hip and chest, and can push the belly in or out on top of that.
- FK circles ("ac_FK_<name>_01" to "_03"): rotate only, they bend the spine from the bottom up.
- Pelvis circle ("ac_<name>_pelvis"): tilts or moves just the hips and legs without bending the spine.
- Upper chest collar ("ac_<name>_upperChest", only with clavicles): rotate only. It turns the ribcage and shoulders without moving the spine below.

To put the rig back to its starting pose, select the controls (or just the "<name>_rig_grp") and click the "Reset Controls" shelf button.

## General Code Structure

