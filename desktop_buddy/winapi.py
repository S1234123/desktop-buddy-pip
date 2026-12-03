"""Windows-specific helpers (ctypes, no third-party packages).

Why this module exists - Tkinter alone can't do these things:

* ``make_overlay``  - adds WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW so clicking Pip never
  steals keyboard focus from the user's real application, and Pip stays out of Alt-Tab.
* ``enable_dpi_awareness`` - without it Windows bitmap-stretches the whole window on
  high-DPI displays, which blurs pixel art.
* ``monitor_areas_at`` - the usable "work area" (screen minus taskbar) of the monitor
  Pip is on, so hops stay in sensible places.
* ``mouse_button_down`` - lets the popup menu notice clicks *outside* itself even though
  it never takes focus.

Every function degrades to a harmless no-op / fallback on other platforms or on error.
"""
from __future__ import annotations

import ctypes
import logging
import sys
from ctypes import wintypes

log = logging.getLogger(__name__)

IS_WINDOWS = sys.platform == "win32"

Rect = tuple[int, int, int, int]  # left, top, right, bottom

GWL_EXSTYLE = -20
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_NOACTIVATE = 0x08000000
GA_ROOT = 2
SWP_NOSIZE, SWP_NOMOVE, SWP_NOZORDER, SWP_NOACTIVATE, SWP_FRAMECHANGED = 0x1, 0x2, 0x4, 0x10, 0x20
MONITOR_DEFAULTTONEAREST = 2
VK_LBUTTON, VK_RBUTTON = 0x01, 0x02

_user32 = None
_get_style = _set_style = None


class _MonitorInfo(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("rcMonitor", wintypes.RECT),
        ("rcWork", wintypes.RECT),
        ("dwFlags", wintypes.DWORD),
    ]


if IS_WINDOWS:
    try:
        _user32 = ctypes.WinDLL("user32", use_last_error=True)
        _user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
        _user32.GetAncestor.restype = wintypes.HWND
        _get_style = getattr(_user32, "GetWindowLongPtrW", None) or _user32.GetWindowLongW
        _set_style = getattr(_user32, "SetWindowLongPtrW", None) or _user32.SetWindowLongW
        _get_style.argtypes = [wintypes.HWND, ctypes.c_int]
        _get_style.restype = ctypes.c_ssize_t
        _set_style.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
        _set_style.restype = ctypes.c_ssize_t
        _user32.SetWindowPos.argtypes = [
            wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
            ctypes.c_int, ctypes.c_int, wintypes.UINT,
        ]
        _user32.MonitorFromPoint.argtypes = [wintypes.POINT, wintypes.DWORD]
        _user32.MonitorFromPoint.restype = wintypes.HANDLE
        _user32.GetMonitorInfoW.argtypes = [wintypes.HANDLE, ctypes.POINTER(_MonitorInfo)]
        _user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
        _user32.GetAsyncKeyState.restype = ctypes.c_short
    except Exception:  # noqa: BLE001
        log.warning("Could not initialise user32; Windows integration disabled", exc_info=True)
        _user32 = None


def enable_dpi_awareness() -> None:
    """Call before creating the Tk root so Windows doesn't blur the window."""
    if not IS_WINDOWS:
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)  # system DPI aware
    except Exception:  # noqa: BLE001
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:  # noqa: BLE001
            log.debug("DPI awareness not set", exc_info=True)


def make_overlay(widget) -> bool:
    """Make a Tk toplevel non-activating and hidden from Alt-Tab. Returns success."""
    if _user32 is None:
        return False
    try:
        widget.update_idletasks()
        hwnd = _user32.GetAncestor(widget.winfo_id(), GA_ROOT)
        if not hwnd:
            return False
        style = _get_style(hwnd, GWL_EXSTYLE)
        _set_style(hwnd, GWL_EXSTYLE, style | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW)
        _user32.SetWindowPos(
            hwnd, None, 0, 0, 0, 0,
            SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE | SWP_FRAMECHANGED,
        )
        return True
    except Exception:  # noqa: BLE001
        log.warning("make_overlay failed; window may take focus when clicked", exc_info=True)
        return False


def monitor_areas_at(x: int, y: int, fallback: Rect) -> tuple[Rect, Rect]:
    """Return (monitor_rect, work_rect) for the monitor nearest to (x, y)."""
    if _user32 is not None:
        try:
            hmon = _user32.MonitorFromPoint(wintypes.POINT(int(x), int(y)), MONITOR_DEFAULTTONEAREST)
            info = _MonitorInfo()
            info.cbSize = ctypes.sizeof(info)
            if hmon and _user32.GetMonitorInfoW(hmon, ctypes.byref(info)):
                m, w = info.rcMonitor, info.rcWork
                return (m.left, m.top, m.right, m.bottom), (w.left, w.top, w.right, w.bottom)
        except Exception:  # noqa: BLE001
            log.debug("monitor query failed", exc_info=True)
    return fallback, fallback


def mouse_button_down() -> bool:
    """True while the left or right mouse button is held anywhere on screen."""
    if _user32 is None:
        return False
    try:
        return bool(
            (_user32.GetAsyncKeyState(VK_LBUTTON) & 0x8000)
            or (_user32.GetAsyncKeyState(VK_RBUTTON) & 0x8000)
        )
    except Exception:  # noqa: BLE001
        return False
