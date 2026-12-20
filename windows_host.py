"""Keep the Windows event PC awake and the console from pausing the server.

Both helpers do nothing on other platforms, so tests and development on
Linux or macOS are unaffected.
"""

import ctypes
import sys

# SetThreadExecutionState flags
ES_CONTINUOUS = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001
ES_DISPLAY_REQUIRED = 0x00000002

# Console input mode flags
ENABLE_QUICK_EDIT_MODE = 0x0040
ENABLE_EXTENDED_FLAGS = 0x0080
STD_INPUT_HANDLE = -10


def keep_awake():
    """Stop Windows sleeping or turning the display off while Paath runs.

    The request belongs to the calling thread, so call it from the main thread,
    which stays alive for the whole server run. Windows drops the request
    automatically when the process exits, even after a crash.
    Returns True if the request was accepted.
    """
    if sys.platform != "win32":
        return False
    try:
        kernel = ctypes.windll.kernel32
        kernel.SetThreadExecutionState.restype = ctypes.c_uint
        flags = ES_CONTINUOUS | ES_SYSTEM_REQUIRED | ES_DISPLAY_REQUIRED
        return kernel.SetThreadExecutionState(flags) != 0
    except (AttributeError, OSError):
        return False


def allow_sleep():
    """Hand power management back to Windows on a clean shutdown."""
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.kernel32.SetThreadExecutionState(ES_CONTINUOUS)
    except (AttributeError, OSError):
        pass


def disable_quick_edit():
    """A stray click in the console selects text and pauses every print.

    With Quick Edit on, Windows blocks any thread that writes to the console
    until someone presses Enter or Esc, which can freeze the server mid-event.
    Returns True if Quick Edit was turned off.
    """
    if sys.platform != "win32":
        return False
    try:
        kernel = ctypes.windll.kernel32
        handle = kernel.GetStdHandle(STD_INPUT_HANDLE)
        mode = ctypes.c_uint()
        if not kernel.GetConsoleMode(handle, ctypes.byref(mode)):
            return False  # No console, e.g. started without a window.
        new_mode = (mode.value | ENABLE_EXTENDED_FLAGS) & ~ENABLE_QUICK_EDIT_MODE
        return bool(kernel.SetConsoleMode(handle, new_mode))
    except (AttributeError, OSError):
        return False
