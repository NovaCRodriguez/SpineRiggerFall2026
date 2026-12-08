import importlib

import mayaRiggingTools.core.mayaUtilities

importlib.reload(mayaRiggingTools.core.mayaUtilities)

from mayaRiggingTools.core.mayaUtilities import ResetControls
import maya.cmds as mc

#select any controllers (from any rig) and click the shelf button:
#translate and rotate go back to 0, scale goes back to 1,
#custom attributes (curl, stretch, ikfk_blend...) go back to the default they were made with
#locked or driven channels are skipped, so selecting a mix of controllers just works
#joints are skipped too, zeroing a joint's translate would collapse it onto its parent
#(typing 0 into the channel box stops at the first controller that has that channel locked)

def ResetSelectedControls():
    selection = mc.ls(sl=True, long=True) or []
    if not selection:
        mc.warning("Reset Controls: nothing selected, please select the controllers to reset.")
        return

    #one ctrl+z undoes the whole reset
    mc.undoInfo(openChunk=True)
    try:
        resetCount, skipped = ResetControls(selection)
    finally:
        mc.undoInfo(closeChunk=True)

    #locked channels are normal (ex: fk spine controllers can't translate), so they're only listed, not warned about
    if skipped:
        print("Reset Controls skipped (locked, driven, or joints): " + ", ".join(plug.split("|")[-1] for plug in skipped))

    mc.inViewMessage(amg=f"Reset <hl>{len(selection)}</hl> controller(s), {resetCount} channel(s)", pos="topCenter", fade=True)

ResetSelectedControls()
