# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Overview

Maya rigging tools (Python 3.12, PySide6) that run **inside Autodesk Maya**. There is no build system, test suite, or linter; code can only be executed in a Maya session. Outside Maya, `maya.*`, `PySide6`, and `shiboken6` imports resolve only to the stubs in `vendor/mayaSDK/` (for editor autocomplete via `.env` → `PYTHONPATH=./src;./vendor/mayaSDK`), so scripts cannot actually run from the terminal.

`vendor/` is third-party Maya SDK stub code — don't edit it or search it when looking for project code.

## Installing / running in Maya

Drag `install.mel` into the Maya viewport. It resolves its own path, then adds a shelf button (on the currently selected shelf) whose Python command:
1. appends `<repo>/src/` to `sys.path`, and
2. runs `exec(open("<repo>/src/mayaRiggingTools/tools/<scriptName>.py").read())`.

The icon is `Assets/Icon/<scriptName>.png` if it exists (falls back to `pythonFamily.png`). To register a new tool, add another `AddPlugginToShelf("<scriptName>", "<Label>");` call at the bottom of `install.mel`.

## Architecture

- `src/mayaRiggingTools/core/` — code shared across tools:
  - `mayaWidget.py`: `QMayaWidget`, a `QWidget` parented to Maya's main window (via `shiboken6.wrapInstance`). On construction it deletes any existing widget with the same object name, so re-running a tool replaces its window instead of duplicating it. Subclasses must override `GetWidgetHash()` with a unique string.
  - `mayaUtilities.py`: `maya.cmds` helpers — controller creation (FK circle, FK circle with a "driven" group, IK box, plus-shaped curve), controller thickness/color, parent lookup, and `MVector` position get/set. Maya silently renames new nodes on name clashes, so always use the name a Maya command returns, never the name you asked for.
  - `controllerStyle.py`: `ControllerStyleWidget`, the shared size / thickness slider / preset-or-custom color UI used by every rigger.
- `src/mayaRiggingTools/tools/` — one file per shelf tool. Because each tool is run via `exec()` (not imported), the file must:
  - `importlib.reload()` the core modules at the top so edits are picked up without restarting Maya, and
  - end with a module-level call that shows the UI (e.g. `LimbRiggerWidget().show()`).
  Tools follow a pattern of a logic class (e.g. `LimbRigger`), a custom exception (e.g. `LimbRiggerException`) shown via `QMessageBox` in the UI, and a `QMayaWidget` subclass for the UI.

### Limb Rigger (`tools/limbRigger.py`)

User selects 3 joints root→end, clicks `<<<` to load them, enters a name base, and clicks "Rig Limb". It builds FK circle controls (orient-constrained, parented in a chain), an IK RP handle with a box control on the end joint, a pole-vector locator placed along the IK handle's pole vector, and a plus-shaped `ikfk_blend` control whose attribute drives IK/FK visibility and constraint weights via `mc.expression`. Everything is grouped under `<nameBase>_rig_grp`.

Naming conventions: controls are `ac_FK_<jnt>` / `ac_ik_<jnt>`, each with a `<ctrl>_grp` offset group.

### Hand Rigger (`tools/handRigger.py`)

User selects the wrist joint; each child joint chain is a finger, and each finger gets a role (Thumb/Index/…, guessed from the joint name, editable in the UI). FK controls use `ctrl_grp > ctrl_driven > ctrl`; one expression per finger drives the `_driven` groups from attributes on a hand control (`curl`, `spread`, `<finger>_bend`, `pose` enum, `poseBlend`). Poses are the `POSES` table at the top of the file. The rig group is parent-constrained to the wrist.

`tools/handRigger_update.py` is an experimental copy that auto-detects the bend/spread axis and sign **per joint** from joint world matrices instead of using one global axis. Palm side is resolved in order: bind-pose finger curl → thumb offset → L/R joint name → wrist ±X side → guess (user can flip). Convention: positive bend = toward palm, positive spread = toward the pinky side.

Feature requests live in `devlog/requestNN_*.md`.

`limbRigger_01.py` is an older, incomplete snapshot of the limb rigger (not wired to the shelf); `limbRigger.py` is the current version.
