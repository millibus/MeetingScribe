"""Optional exclusion of the app window from screen sharing and screenshots (Windows 10 2004+)."""
import ctypes
from ctypes import wintypes
import sys

WDA_NONE = 0
WDA_EXCLUDEFROMCAPTURE = 0x11
GA_ROOT = 2


def _user32():
    return ctypes.windll.user32


def _configure(func, argtypes, restype):
    try:
        func.argtypes = argtypes
        func.restype = restype
    except (AttributeError, TypeError):
        pass
    return func


def _coerce_handle(value):
    if isinstance(value, ctypes.c_void_p):
        value = value.value
    if isinstance(value, bool) or not isinstance(value, int):
        return 0
    return value if value > 0 else 0


def top_level_handle(widget_id):
    """Tk's winfo_id is a child window; display affinity applies to its top-level root window."""
    if sys.platform != 'win32':
        return 0
    hwnd = _coerce_handle(widget_id)
    if not hwnd:
        return 0
    try:
        user32 = _user32()
    except (AttributeError, OSError):
        return 0
    get_ancestor = getattr(user32, 'GetAncestor', None)
    if get_ancestor is not None:
        try:
            _configure(get_ancestor, [wintypes.HWND, wintypes.UINT], wintypes.HWND)
            handle = _coerce_handle(get_ancestor(hwnd, GA_ROOT))
            if handle:
                return handle
        except (AttributeError, OSError, ValueError, OverflowError, ctypes.ArgumentError, TypeError):
            pass
    get_parent = getattr(user32, 'GetParent', None)
    if get_parent is not None:
        try:
            _configure(get_parent, [wintypes.HWND], wintypes.HWND)
            return _coerce_handle(get_parent(hwnd))
        except (AttributeError, OSError, ValueError, OverflowError, ctypes.ArgumentError, TypeError):
            return 0
    return 0


def exclude_from_capture(hwnd, enabled):
    """Return True only when Windows accepted the new display affinity."""
    if sys.platform != 'win32':
        return False
    handle = _coerce_handle(hwnd)
    if not handle:
        return False
    try:
        user32 = _user32()
        set_affinity = _configure(user32.SetWindowDisplayAffinity,
                                  [wintypes.HWND, wintypes.DWORD], wintypes.BOOL)
        return bool(set_affinity(handle, WDA_EXCLUDEFROMCAPTURE if enabled else WDA_NONE))
    except (AttributeError, OSError, ValueError, OverflowError, ctypes.ArgumentError, TypeError):
        return False
