"""Maximize, minimize or restore the AVENGERS LAB window itself (Windows only)."""
import os
import threading
import time

SHOW = {"maximize": 3, "minimize": 6, "restore": 9}


def control(action):
    """True when a window titled exactly 'AVENGERS LAB' was found and told to change."""
    if os.name != "nt" or action not in SHOW:
        return False
    import ctypes
    from ctypes import wintypes
    user, found = ctypes.windll.user32, []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def each(hwnd, _):
        title = ctypes.create_unicode_buffer(256)
        user.GetWindowTextW(hwnd, title, 256)
        if title.value == "AVENGERS LAB" and user.IsWindowVisible(hwnd):
            found.append(hwnd)
            user.ShowWindow(hwnd, SHOW[action])
            if action != "minimize":
                user.SetForegroundWindow(hwnd)
        return True

    user.EnumWindows(each, 0)
    return bool(found)


def maximize_when_ready(seconds=30):
    """The browser needs a moment to create the window, so keep trying for a while."""
    def wait():
        end = time.time() + seconds
        while time.time() < end and not control("maximize"):
            time.sleep(0.3)
    threading.Thread(target=wait, daemon=True).start()
