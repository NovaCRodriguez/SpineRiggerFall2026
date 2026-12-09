import importlib

import mayaRiggingTools.core.mayaUtilities

importlib.reload(mayaRiggingTools.core.mayaUtilities)

from mayaRiggingTools.core.mayaUtilities import ResetControls, GetShortName
import maya.cmds as mc

#select controllers (from any rig) and click the shelf button:
#translate and rotate go back to 0, scale goes back to 1,
#custom attributes (curl, stretch, ikfk_blend...) go back to the default they were made with
#only controllers are reset, so a drag over the whole character just works:
#   joints, offset groups, ik handles, attach locators, and meshes in the selection are left alone
#   selecting a group (ex: a rig_grp, or the character's top group) resets every controller under it
#locked or driven channels are skipped, so selecting a mix of controllers just works
#(typing 0 into the channel box stops at the first controller that has that channel locked)

def ResetSelectedControls():
    selection = mc.ls(sl=True, long=True) or []
    if not selection:
        mc.warning("Reset Controls: nothing selected, please select the controllers (or a rig group) to reset.")
        return

    #one ctrl+z undoes the whole reset
    mc.undoInfo(openChunk=True)
    try:
        controls, resetCount, skipped, ignored = ResetControls(selection)
    finally:
        mc.undoInfo(closeChunk=True)

    #locked channels are normal (ex: fk spine controllers can't translate), so they're only listed, not warned about
    if skipped:
        print("Reset Controls skipped (locked or driven): " + ", ".join(plug.split("|")[-1] for plug in skipped))
    if ignored:
        print("Reset Controls left alone (not controllers): " + ", ".join(GetShortName(obj) for obj in ignored))

    if not controls:
        mc.warning("Reset Controls: no controllers in the selection, nothing was reset.")
        return

    mc.inViewMessage(amg=f"Reset <hl>{len(controls)}</hl> controller(s), {resetCount} channel(s)", pos="topCenter", fade=True)

ResetSelectedControls()
