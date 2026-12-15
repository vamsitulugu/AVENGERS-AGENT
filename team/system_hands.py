"""Phase 50 - SYSTEM HANDS: control the whole laptop by voice (settings, Wi-Fi, Bluetooth, dark mode, lock, power, windows, info).

Everything here is a strict rule (no model call, so it answers in about a second) AND a tool the Brain can call.

  pc_do         lock | settings <page> | radio "wifi on" | theme dark/light | screenshot | key <name> | launch <name>
                | wifi_connect <name> | wifi_disconnect | empty_recycle_bin | click | double_click | right_click
  window_do     minimize | maximize | restore | snap_left | snap_right | focus   of "this window" or a named app.
                Works with Windows' own window calls, so it needs NO keypress and never hits the AVENGERS window by mistake.
  power_do      shutdown | restart | sleep | hibernate | signout | cancel   (always asks first; shutdown/restart wait 30 s so "cancel" works)
  process_kill  force-end a program by name (asks first; protects Windows, Python, Ollama and Chrome, which also hosts AVENGERS LAB)
  pc_info       ip | wifi | disk | uptime | top_memory | open_apps | wifi_list

Safety: Windows-key shortcuts still go through computer_service's policy (only a short vetted list is allowed); power and kill
actions need your approval every time and obey Emergency Stop. Turn the module off with AVENGERS_SYSTEM=0.
"""
import os
import re
import subprocess
import sys
import time
from pathlib import Path

WIN = sys.platform == "win32"

# ------------------------------------------------------------------ vocabulary
SETTINGS = {
    "wifi": "network-wifi", "wi fi": "network-wifi", "network": "network", "internet": "network", "bluetooth": "bluetooth",
    "display": "display", "screen": "display", "sound": "sound", "audio": "sound", "battery": "batterysaver", "power": "powersleep",
    "apps": "appsfeatures", "installed apps": "appsfeatures", "update": "windowsupdate", "updates": "windowsupdate", "windows update": "windowsupdate",
    "privacy": "privacy", "personalization": "personalization", "personalisation": "personalization", "themes": "themes", "taskbar": "taskbar",
    "notifications": "notifications", "storage": "storagesense", "accounts": "yourinfo", "account": "yourinfo", "time": "dateandtime",
    "date and time": "dateandtime", "default apps": "defaultapps", "about": "about", "night light": "nightlight", "keyboard": "typing",
    "mouse": "mousetouchpad", "touchpad": "mousetouchpad", "printers": "printers", "printer": "printers", "camera": "privacy-webcam",
    "microphone": "privacy-microphone", "startup": "startupapps", "startup apps": "startupapps", "airplane mode": "network-airplanemode",
    "flight mode": "network-airplanemode", "vpn": "network-vpn", "hotspot": "network-mobilehotspot", "language": "regionlanguage",
    "accessibility": "easeofaccess", "do not disturb": "notifications", "focus assist": "notifications", "focus": "notifications",
}
LAUNCH = {  # spoken name -> (command or uri, how)
    "task manager": ("taskmgr", "exe"), "control panel": ("control", "exe"), "device manager": ("devmgmt.msc", "msc"),
    "disk management": ("diskmgmt.msc", "msc"), "event viewer": ("eventvwr.msc", "msc"), "resource monitor": ("resmon", "exe"),
    "system information": ("msinfo32", "exe"), "on screen keyboard": ("osk", "exe"), "magnifier": ("magnify", "exe"),
    "snipping tool": ("ms-screenclip:", "uri"), "camera": ("microsoft.windows.camera:", "uri"), "clock": ("ms-clock:", "uri"),
    "alarms": ("ms-clock:", "uri"), "calendar": ("outlookcal:", "uri"), "mail": ("outlookmail:", "uri"), "store": ("ms-windows-store:", "uri"),
    "microsoft store": ("ms-windows-store:", "uri"), "maps": ("bingmaps:", "uri"), "photos": ("ms-photos:", "uri"), "weather": ("msnweather:", "uri"),
    "windows security": ("windowsdefender:", "uri"), "settings": ("ms-settings:", "uri"), "character map": ("charmap", "exe"),
    "recycle bin": ("shell:RecycleBinFolder", "shell"), "this pc": ("shell:MyComputerFolder", "shell"), "file explorer": ("explorer", "exe"),
}
# Win-key shortcuts that are harmless; sent through ui_hotkey so computer_service's policy, approval and Emergency Stop still apply.
KEYS = {
    "snip": "win+shift+s", "task view": "win+tab", "clipboard history": "win+v", "voice typing": "win+h",
    "notifications": "win+n", "quick settings": "win+a", "project": "win+p", "new desktop": "ctrl+win+d", "next desktop": "ctrl+win+right",
    "previous desktop": "ctrl+win+left", "close desktop": "ctrl+win+f4", "widgets": "win+w",
}
# computer_service/policy.py keeps Run, Win+X, Settings and the rest blocked; only the combos in its _WIN_OK list (the values above) are allowed.
PROTECTED_PROCS = {"explorer", "csrss", "winlogon", "wininit", "services", "lsass", "svchost", "system", "smss", "dwm", "python", "pythonw",
                   "py", "ollama", "ollama app", "electron", "node", "chrome", "wt", "windowsterminal", "powershell", "cmd", "conhost"}
SHELL_PROCS = {"textinputhost", "searchhost", "startmenuexperiencehost", "shellexperiencehost", "searchapp", "lockapp"}
_THIS = {"", "this", "it", "this window", "the window", "window", "current", "current window", "the current window", "that", "that window", "my window"}


def _norm(s):
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 +.=]", " ", str(s or "").lower())).strip()


def settings_uri(page):
    key = _norm(page).replace("the ", "", 1) if _norm(page).startswith("the ") else _norm(page)
    key = re.sub(r"\bsettings?\b", "", key).strip()
    if key in SETTINGS:
        return "ms-settings:" + SETTINGS[key]
    return None


def clamp_window_target(target):
    t = _norm(target)
    t = re.sub(r"^(?:the|my)\s+", "", t)
    t = re.sub(r"\s+(?:window|app|application)$", "", t).strip()
    return "" if t in _THIS or t in ("window",) else t


def pick_window(windows, target, skip_title="avengers"):
    """-> (hwnd_dict or None, why). target '' = the window you were just working in: the first window in front-to-back order
    that is not AVENGERS and not a Windows shell helper. A named target uses desk_hands' matching."""
    cands = [w for w in windows if skip_title not in str(w.get("title", "")).lower()
             and str(w.get("proc", "")).lower() not in SHELL_PROCS and str(w.get("title", "")).strip()]
    if not target:
        return (cands[0], "") if cands else (None, "I could not find a window to use.")
    from team import desk_hands as dh
    hits = dh.match_windows(target, cands)
    if not hits:
        return None, f"I could not find an open window for {target}."
    return hits[0], ""


# ------------------------------------------------------------------ Windows calls (each injectable)
def _ps(script, timeout=25):
    r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", script], capture_output=True, text=True, timeout=timeout)
    return (r.stdout or "").strip() + ((" " + (r.stderr or "").strip()) if r.returncode and r.stderr else "")


def _cmd(args, timeout=25):
    r = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
    return ((r.stdout or "") + (r.stderr or "")).strip()


def _start(target, how):
    if how == "exe":
        subprocess.Popen([target], shell=False)
    elif how == "msc":
        subprocess.Popen(["mmc", target])
    elif how == "shell":
        subprocess.Popen(["explorer", target])
    else:
        os.startfile(target)   # uri


RADIO_SCRIPT = r"""
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | ? { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
Function Await($WinRtTask, $ResultType) { $asTask = $asTaskGeneric.MakeGenericMethod($ResultType); $netTask = $asTask.Invoke($null, @($WinRtTask)); $netTask.Wait(-1) | Out-Null; $netTask.Result }
[Windows.Devices.Radios.Radio,Windows.System.Devices,ContentType=WindowsRuntime] | Out-Null
[Windows.Devices.Radios.RadioAccessStatus,Windows.System.Devices,ContentType=WindowsRuntime] | Out-Null
Await ([Windows.Devices.Radios.Radio]::RequestAccessAsync()) ([Windows.Devices.Radios.RadioAccessStatus]) | Out-Null
$radios = Await ([Windows.Devices.Radios.Radio]::GetRadiosAsync()) ([System.Collections.Generic.IReadOnlyList[Windows.Devices.Radios.Radio]])
$r = $radios | ? { $_.Kind -eq '__KIND__' }
if (-not $r) { 'NORADIO'; exit }
Await ($r.SetStateAsync('__STATE__')) ([Windows.Devices.Radios.RadioAccessStatus]) | Out-Null
Start-Sleep -Milliseconds 600
($radios | ? { $_.Kind -eq '__KIND__' }).State
"""


def radio_script(kind, on):
    return RADIO_SCRIPT.replace("__KIND__", "WiFi" if kind == "wifi" else "Bluetooth").replace("__STATE__", "On" if on else "Off")


def _theme_registry():
    import winreg
    return winreg


def _list_windows():
    from team import desk_hands as dh
    return dh.list_top_windows()


def _win_state(hwnd):
    import ctypes
    u = ctypes.windll.user32
    return "min" if u.IsIconic(int(hwnd)) else "max" if u.IsZoomed(int(hwnd)) else "normal"


def _show(hwnd, cmd):   # 3 maximize, 6 minimize, 9 restore
    import ctypes
    ctypes.windll.user32.ShowWindow(int(hwnd), cmd)


def _work_area():
    import ctypes
    from ctypes import wintypes
    r = wintypes.RECT()
    ctypes.windll.user32.SystemParametersInfoW(48, 0, ctypes.byref(r), 0)
    return r.left, r.top, r.right, r.bottom


def _move(hwnd, x, y, w, h):
    import ctypes
    ctypes.windll.user32.MoveWindow(int(hwnd), int(x), int(y), int(w), int(h), True)


def _front(hwnd):
    """Bring a window to the front. Windows refuses this sometimes, so the caller must check the result."""
    import ctypes
    u = ctypes.windll.user32
    if u.IsIconic(int(hwnd)):
        u.ShowWindow(int(hwnd), 9)
    u.keybd_event(0x12, 0, 0, 0)          # a tap on Alt lets SetForegroundWindow through
    u.keybd_event(0x12, 0, 2, 0)
    u.SetForegroundWindow(int(hwnd))
    time.sleep(0.4)
    return u.GetForegroundWindow() == int(hwnd)


def _pag():
    import pyautogui
    pyautogui.FAILSAFE = True
    return pyautogui


# ------------------------------------------------------------------ the tools
def make_tools(core, runner=None, cmd=None, starter=None, windows_fn=None, show=None, state=None, workarea=None, mover=None, front=None,
               registry=None, grab=None, sleep=time.sleep, clicker=None, stopped=None):
    runner, cmd, starter = runner or _ps, cmd or _cmd, starter or _start
    windows_fn, show, state = windows_fn or _list_windows, show or _show, state or _win_state
    workarea, mover, front = workarea or _work_area, mover or _move, front or _front

    def _stop_flag():
        if stopped is not None:
            return stopped()
        try:
            from computer_service import client
            return bool(client.state().get("stopped"))
        except Exception:
            return True   # the service is off: refuse the dangerous things

    def _need_windows():
        if not WIN and windows_fn is _list_windows:
            return "ERROR: this works on Windows only."
        return ""

    # ---------------- pc_do
    def pc_do(action: str, value: str = "") -> str:
        a, v = _norm(action).replace(" ", "_"), str(value or "").strip()
        if a == "lock":
            cmd(["rundll32.exe", "user32.dll,LockWorkStation"])
            return "Locked the laptop."
        if a == "settings":
            uri = settings_uri(v) if v else "ms-settings:"
            if not uri:
                return f"ERROR: I do not know a settings page called {v}. Pages: " + ", ".join(sorted(set(SETTINGS))[:25]) + "."
            starter(uri, "uri")
            return f"Opened Windows settings ({v or 'home'})."
        if a == "launch":
            key = _norm(v)
            if key not in LAUNCH:
                return f"ERROR: I do not know how to open {v}. I can open: " + ", ".join(sorted(LAUNCH)) + "."
            target, how = LAUNCH[key]
            starter(target, how)
            return f"Opened {key}."
        if a == "key":
            name = _norm(v)
            if name not in KEYS:
                return f"ERROR: unknown shortcut {v}. Shortcuts: " + ", ".join(sorted(KEYS)) + "."
            if "ui_hotkey" not in core.TOOLS:
                return "ERROR: keyboard control is not loaded."
            return str(core.TOOLS["ui_hotkey"][0](keys=KEYS[name]))
        if a == "radio":
            m = re.match(r"^(wi ?-?fi|wifi|bluetooth)\s+(on|off)$", _norm(v))
            if not m:
                return "ERROR: say wifi on, wifi off, bluetooth on or bluetooth off."
            kind, on = ("bluetooth" if m.group(1) == "bluetooth" else "wifi"), m.group(2) == "on"
            out = runner(radio_script(kind, on)).strip()
            word = "On" if on else "Off"
            if "NORADIO" in out:
                return f"ERROR: this laptop reports no {kind} radio."
            if out.endswith(word) or out.splitlines()[-1:] == [word]:
                return f"Turned {kind} {m.group(2)} (checked: Windows reports it is {word})."
            return f"NOT CONFIRMED: I asked Windows to turn {kind} {m.group(2)}, but it reports: {out[-120:] or 'nothing'}. Try the quick settings panel."
        if a == "theme":
            dark = _norm(v).startswith("dark")
            reg = registry or _theme_registry()
            path = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
            with reg.OpenKey(reg.HKEY_CURRENT_USER, path, 0, reg.KEY_SET_VALUE | reg.KEY_READ) as k:
                for name in ("AppsUseLightTheme", "SystemUsesLightTheme"):
                    reg.SetValueEx(k, name, 0, reg.REG_DWORD, 0 if dark else 1)
                back = [reg.QueryValueEx(k, n)[0] for n in ("AppsUseLightTheme", "SystemUsesLightTheme")]
            if back == [0 if dark else 1] * 2:
                return f"Switched to {'dark' if dark else 'light'} mode (checked in the registry)."
            return "NOT CONFIRMED: Windows did not keep the theme change."
        if a == "screenshot":
            from team import desk_hands as dh
            pics = dh._known_folder("Pictures") or (core.HOME / "Pictures")
            folder = Path(pics) / "Screenshots"
            folder.mkdir(parents=True, exist_ok=True)
            f = folder / f"avengers_{time.strftime('%Y%m%d_%H%M%S')}.png"
            if f.exists():
                f.unlink()
            if grab:
                grab(f)
            else:
                from PIL import ImageGrab
                ImageGrab.grab(all_screens=True).save(f)
            if f.is_file() and f.stat().st_size > 0:
                return f"Saved a screenshot (checked: file exists, {f.stat().st_size // 1024} KB): {f}"
            return "NOT CONFIRMED: the screenshot file was not created."
        if a == "wifi_connect":
            if not v:
                return "ERROR: which Wi-Fi network?"
            out = cmd(["netsh", "wlan", "connect", f"name={v}"])
            sleep(5)
            now = cmd(["netsh", "wlan", "show", "interfaces"])
            if re.search(r"^\s*SSID\s*:\s*" + re.escape(v) + r"\s*$", now, re.M | re.I):
                return f"Connected to {v} (checked: Windows shows it as the current network)."
            return f"NOT CONFIRMED: I asked Windows to connect to {v}. It said: {out[:120]}. Only networks you saved before can be joined by voice."
        if a == "wifi_disconnect":
            return "Disconnected from Wi-Fi: " + cmd(["netsh", "wlan", "disconnect"])[:100]
        if a in ("click", "double_click", "right_click"):
            p = (clicker or _pag())
            {"click": lambda: p.click(), "double_click": lambda: p.doubleClick(), "right_click": lambda: p.rightClick()}[a]()
            return f"Did a {a.replace('_', ' ')} where the mouse is."
        if a == "empty_recycle_bin":
            if _stop_flag():
                return "BLOCKED: Emergency stop is on or the computer service is off."
            if not core.confirm("Empty the Recycle Bin? Everything in it is gone for good."):
                return "DENIED: you did not approve, so the Recycle Bin was left alone."
            out = runner("Clear-RecycleBin -Force -ErrorAction SilentlyContinue; (Get-ChildItem -Force 'C:\\$Recycle.Bin' -Recurse -ErrorAction SilentlyContinue | Measure-Object).Count")
            return "Emptied the Recycle Bin." + (f" (items left over: {out[-6:].strip()})" if out.strip().isdigit() and int(out.strip()) > 0 else "")
        return "ERROR: unknown action " + action + ". Actions: lock, settings, launch, key, radio, theme, screenshot, wifi_connect, wifi_disconnect, click, double_click, right_click, empty_recycle_bin."

    # ---------------- window_do
    def window_do(action: str, target: str = "") -> str:
        bad = _need_windows()
        if bad:
            return bad
        a, tg = _norm(action).replace(" ", "_"), clamp_window_target(target)
        wins = windows_fn()
        if tg and "avengers" in tg:
            return "BLOCKED: the AVENGERS window is protected."
        w, why = pick_window(wins, tg)
        if not w:
            return "ERROR: " + why
        title, hwnd = str(w.get("title", ""))[:50], w["hwnd"]
        if a in ("minimize", "maximize", "restore"):
            show(hwnd, {"minimize": 6, "maximize": 3, "restore": 9}[a])
            sleep(0.3)
            want = {"minimize": "min", "maximize": "max", "restore": "normal"}[a]
            verb = {"minimize": "Minimized", "maximize": "Maximized", "restore": "Restored"}[a]
            return (f"{verb} {title} (checked)." if state(hwnd) == want
                    else f"NOT CONFIRMED: I asked Windows to {a} {title}, but it did not change.")
        if a in ("snap_left", "snap_right"):
            show(hwnd, 9)
            sleep(0.2)
            l, t, r, b = workarea()
            half = (r - l) // 2
            mover(hwnd, l if a == "snap_left" else l + half, t, half, b - t)
            return f"Put {title} on the {'left' if a == 'snap_left' else 'right'} half of the screen."
        if a == "focus":
            if front(hwnd):
                return f"Brought {title} to the front (checked)."
            return f"NOT CONFIRMED: Windows would not bring {title} to the front. I pressed nothing. Click it on the taskbar."
        return "ERROR: unknown window action. Actions: minimize, maximize, restore, snap_left, snap_right, focus."

    # ---------------- power_do
    def power_do(action: str) -> str:
        a = _norm(action).replace(" ", "")
        plan = {"shutdown": (["shutdown", "/s", "/t", "30"], "Shut down the laptop in 30 seconds? (Say 'cancel shutdown' to stop it.) Save your work first.", "Shutting down in 30 seconds. Say cancel shutdown to stop it."),
                "restart": (["shutdown", "/r", "/t", "30"], "Restart the laptop in 30 seconds? (Say 'cancel restart' to stop it.) Save your work first.", "Restarting in 30 seconds. Say cancel restart to stop it."),
                "sleep": (["rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0"], "Put the laptop to sleep now?", "Going to sleep."),
                "hibernate": (["shutdown", "/h"], "Hibernate the laptop now?", "Hibernating."),
                "signout": (["shutdown", "/l"], "Sign out of Windows now? Open apps will close.", "Signing out.")}
        if a in ("cancel", "cancelshutdown", "cancelrestart", "abort"):
            out = cmd(["shutdown", "/a"])
            return "Cancelled the shutdown or restart." if "1116" not in out else "Nothing was waiting to shut down."
        if a not in plan:
            return "ERROR: unknown power action. Actions: shutdown, restart, sleep, hibernate, signout, cancel."
        if _stop_flag():
            return "BLOCKED: Emergency stop is on or the computer service is off, so nothing was done."
        args, ask, done = plan[a]
        if not core.confirm(ask):
            return "DENIED: you did not approve, so nothing was done."
        cmd(args)
        return done

    # ---------------- process_kill
    def process_kill(name: str) -> str:
        raw = str(name or "").strip().lower()
        if not re.fullmatch(r"[a-z0-9_.\- ]{2,40}", raw):
            return "ERROR: which program should I end? Give just its name, like notepad."
        n = re.sub(r"\.exe$", "", raw.replace(" ", ""))
        if n in PROTECTED_PROCS:
            why = ("Chrome also hosts the AVENGERS LAB window, so I will not force-end it. Say close chrome instead." if n == "chrome"
                   else f"{n} is protected (Windows, this agent or its brain).")
            return "BLOCKED: " + why
        if _stop_flag():
            return "BLOCKED: Emergency stop is on or the computer service is off."
        if not core.confirm(f"Force-end every {n}.exe process? Unsaved work in it is lost."):
            return "DENIED: you did not approve, so nothing was ended."
        out = cmd(["taskkill", "/IM", n + ".exe", "/F"])
        left = cmd(["tasklist", "/FI", f"IMAGENAME eq {n}.exe"])
        if n + ".exe" in left.lower():
            return f"NOT CONFIRMED: {n} is still running. Windows said: {out[:100]}"
        return f"Ended {n} (checked: it is no longer running)." if "success" in out.lower() else f"No program called {n} was running."

    # ---------------- pc_info
    def pc_info(what: str) -> str:
        w = _norm(what).replace(" ", "_")
        if w == "ip":
            out = runner("(Get-NetIPAddress -AddressFamily IPv4 | ? { $_.IPAddress -notlike '169.*' -and $_.IPAddress -ne '127.0.0.1' } | Select -First 3 -Expand IPAddress) -join ', '")
            return f"Your local IP address is {out}." if out else "ERROR: I could not read an IP address. Are you connected?"
        if w == "wifi":
            now = cmd(["netsh", "wlan", "show", "interfaces"])
            m = re.search(r"^\s*SSID\s*:\s*(.+)$", now, re.M)
            return f"You are connected to Wi-Fi {m.group(1).strip()}." if m else "You are not connected to a Wi-Fi network."
        if w == "wifi_list":
            out = cmd(["netsh", "wlan", "show", "networks"])
            names = re.findall(r"^SSID \d+ : (.+)$", out, re.M)
            return ("Wi-Fi networks in range: " + ", ".join(n.strip() for n in names[:12])) if names else "I see no Wi-Fi networks right now."
        if w == "disk":
            out = runner("Get-PSDrive -PSProvider FileSystem | % { '{0}: {1:N0} GB free of {2:N0} GB' -f $_.Name, ($_.Free/1GB), (($_.Free+$_.Used)/1GB) }")
            return out or "ERROR: I could not read the disks."
        if w == "uptime":
            out = runner("$s=(Get-Date)-(Get-CimInstance Win32_OperatingSystem).LastBootUpTime; '{0} hours {1} minutes' -f [int]$s.TotalHours, $s.Minutes")
            return f"The laptop has been on for {out}." if out else "ERROR: I could not read the uptime."
        if w == "top_memory":
            out = runner("Get-Process | Sort WorkingSet -Desc | Select -First 5 | % { '{0} {1:N0} MB' -f $_.ProcessName, ($_.WorkingSet/1MB) }")
            return "Using the most memory: " + out.replace("\r", "").replace("\n", "; ") if out else "ERROR: I could not read the processes."
        if w == "open_apps":
            if _need_windows():
                return _need_windows()
            names = []
            for x in windows_fn():
                if str(x.get("proc", "")).lower() in SHELL_PROCS:
                    continue
                t = str(x.get("title", ""))[:40]
                if t and "avengers" not in t.lower() and t not in names:
                    names.append(t)
            return ("Open windows: " + "; ".join(names[:12])) if names else "No other windows are open."
        return "ERROR: unknown info. Say: ip, wifi, wifi list, disk, uptime, top memory or open apps."

    return pc_do, window_do, power_do, process_kill, pc_info


# ------------------------------------------------------------------ voice rules
_PRE = re.compile(r"^(?:(?:please|can you|could you|would you|will you|hey|ok|okay|just|now|jarvis)\b[\s,]*)+", re.I)
_RADIO = [re.compile(r"^(?:turn|switch)\s+(on|off)\s+(?:the\s+|my\s+)?(wi ?-?fi|bluetooth)$", re.I),
          re.compile(r"^(enable|disable)\s+(?:the\s+|my\s+)?(wi ?-?fi|bluetooth)$", re.I),
          re.compile(r"^(?:the\s+)?(wi ?-?fi|bluetooth)\s+(on|off)$", re.I)]


def _radio(low):
    for i, rx in enumerate(_RADIO):
        m = rx.match(low)
        if m:
            kind, state = (m.group(2), m.group(1)) if i < 2 else (m.group(1), m.group(2))
            state = {"enable": "on", "disable": "off"}.get(state.lower(), state.lower())
            return f"{'bluetooth' if kind.lower() == 'bluetooth' else 'wifi'} {state}"
    return None


def system_fast(text):
    """Spoken phrase -> (hero, tool, args) or None. Full-sentence matches only, so room chatter and normal chat never trigger it."""
    low = _PRE.sub("", re.sub(r"\s+", " ", str(text or "").strip().rstrip(".!?"))).strip().lower()
    if not low:
        return None
    S, H = "SPIDER_MAN", "HULK"
    if re.match(r"^(?:lock)(?:\s+(?:the|my))?(?:\s+(?:laptop|computer|pc|screen|system))?$|^lock it$", low):
        return (H, "pc_do", {"action": "lock"})
    r = _radio(low)
    if r:
        return (S, "pc_do", {"action": "radio", "value": r})
    m = re.match(r"^(?:switch|turn|change|go)\s+(?:on\s+|to\s+)?(dark|light)\s+(?:mode|theme)$|^(?:enable|activate)\s+(dark|light)\s+(?:mode|theme)$|^(dark|light)\s+(?:mode|theme)(?:\s+on)?$", low)
    if m:
        return (S, "pc_do", {"action": "theme", "value": m.group(1) or m.group(2) or m.group(3)})
    if re.match(r"^(?:take\s+(?:a\s+)?screenshot|screenshot|capture\s+(?:the\s+)?screen|save\s+(?:a\s+)?screenshot)(?:\s+of\s+(?:the|my)\s+screen)?$", low):
        return (S, "pc_do", {"action": "screenshot"})
    m = re.match(r"^(?:open|show|go to|take me to)\s+(?:the\s+|my\s+)?(.+?)\s+settings?$|^(?:open|show)\s+(?:the\s+|my\s+)?settings$", low)
    if m:
        page = m.group(1) or ""
        if not page or settings_uri(page):
            return (H, "pc_do", {"action": "settings", "value": page})
    m = re.match(r"^(?:open|start|launch|show)\s+(?:the\s+|my\s+)?(.+)$", low)
    if m and _norm(m.group(1)) in LAUNCH and _norm(m.group(1)) != "settings":
        return (H, "pc_do", {"action": "launch", "value": _norm(m.group(1))})
    for rx, name in ((r"^(?:open\s+)?(?:the\s+)?(?:screen\s*)?snip(?:ping)?(?:\s+tool)?$|^(?:clip|snip)\s+(?:the\s+|my\s+)?screen$", "snip"),
                     (r"^(?:open\s+|show\s+)?(?:the\s+)?clipboard history$", "clipboard history"),
                     (r"^(?:start\s+|use\s+)?(?:voice typing|dictation)$", "voice typing"),
                     (r"^(?:open\s+|show\s+)?(?:the\s+)?(?:notifications?|notification (?:panel|center|centre))$", "notifications"),
                     (r"^(?:open\s+|show\s+)?(?:the\s+)?quick settings$", "quick settings"),
                     (r"^(?:open\s+|show\s+)?(?:the\s+)?task view$|^show all (?:my\s+)?(?:open\s+)?windows$", "task view"),
                     (r"^(?:new|create|add)\s+(?:a\s+)?(?:virtual\s+)?desktop$", "new desktop"),
                     (r"^(?:next|right)\s+(?:virtual\s+)?desktop$|^(?:go|switch)\s+to\s+(?:the\s+)?next\s+(?:virtual\s+)?desktop$", "next desktop"),
                     (r"^(?:previous|last|left)\s+(?:virtual\s+)?desktop$|^(?:go|switch)\s+to\s+(?:the\s+)?(?:previous|last)\s+(?:virtual\s+)?desktop$", "previous desktop"),
                     (r"^(?:close|remove)\s+(?:this\s+|the\s+)?(?:virtual\s+)?desktop$", "close desktop"),
                     (r"^(?:project|duplicate|extend)\s+(?:the\s+)?(?:screen|display)$|^(?:open\s+)?(?:the\s+)?project(?:ion)? (?:menu|panel)$", "project"),
                     (r"^(?:open\s+)?(?:the\s+)?widgets$", "widgets")):
        if re.match(rx, low):
            return (H, "pc_do", {"action": "key", "value": name})
    m = re.match(r"^(minimi[sz]e|maximi[sz]e|restore)\s+(?:the\s+|this\s+|my\s+)?(.*)$", low)
    if m and not re.match(r"^(?:all|everything|all windows|all apps)$", m.group(2).strip()):
        act = {"minimi": "minimize", "maximi": "maximize", "restor": "restore"}[m.group(1)[:6]]
        return (H, "window_do", {"action": act, "target": m.group(2).strip()})
    m = re.match(r"^(?:snap|put|move|dock)\s+(?:the\s+|this\s+|my\s+)?(.*?)\s*(?:window\s+)?(?:to|on|at)\s+(?:the\s+)?(left|right)(?:\s+(?:half|side))?(?:\s+of\s+(?:the\s+)?screen)?$|"
                 r"^(?:snap)\s+(?:the\s+|this\s+)?(?:window\s+)?(left|right)$", low)
    if m:
        side = m.group(2) or m.group(3)
        return (H, "window_do", {"action": "snap_" + side, "target": (m.group(1) or "").strip()})
    m = re.match(r"^(?:switch to|bring up|focus(?: on)?)\s+(?:the\s+|my\s+)?(.+?)(?:\s+window)?$", low)
    if m:
        tg = m.group(1).strip()
        if not re.match(r"^(?:next|previous|last|dark|light|desktop|settings|home|main|another|a different|other|wi ?-?fi|mode)\b", tg) and "." not in tg and len(tg.split()) <= 3:
            return (H, "window_do", {"action": "focus", "target": tg})
    for rx, act in ((r"^(?:shut ?down|power off|turn off)(?:\s+(?:the|my))?\s*(?:laptop|computer|pc|system)?$|^shut ?down now$", "shutdown"),
                    (r"^(?:restart|reboot)(?:\s+(?:the|my))?\s*(?:laptop|computer|pc|system)?$", "restart"),
                    (r"^(?:(?:put|send)\s+(?:the\s+|my\s+)?(?:laptop|computer|pc)\s+to\s+sleep|go to sleep mode|sleep mode|sleep now|suspend)$", "sleep"),
                    (r"^(?:hibernate)(?:\s+(?:the|my))?\s*(?:laptop|computer|pc)?$", "hibernate"),
                    (r"^(?:sign|log)\s*out(?:\s+of\s+windows)?$", "signout"),
                    (r"^(?:cancel|abort|stop)\s+(?:the\s+)?(?:shutdown|restart|reboot)$", "cancel")):
        if re.match(rx, low):
            return (S, "power_do", {"action": act})
    m = re.match(r"^(?:force (?:close|quit|end|stop)|kill|end task|end the task|terminate)\s+(?:the\s+)?(?:process\s+|program\s+|app\s+)?([\w .\-]{2,40})$", low)
    if m:
        return (H, "process_kill", {"name": m.group(1).strip()})
    m = re.match(r"^(?:connect|join|switch)\s+to\s+(?:the\s+)?(?:wi ?-?fi|wifi|network)\s+(?:called\s+|named\s+)?(.+)$", low)
    if m:
        return (S, "pc_do", {"action": "wifi_connect", "value": m.group(1).strip()})
    if re.match(r"^(?:disconnect|leave)\s+(?:from\s+)?(?:the\s+|my\s+)?(?:wi ?-?fi|wifi)$", low):
        return (S, "pc_do", {"action": "wifi_disconnect"})
    if re.match(r"^empty\s+(?:the\s+|my\s+)?(?:recycle bin|trash|bin)$|^clear\s+(?:the\s+|my\s+)?recycle bin$", low):
        return (H, "pc_do", {"action": "empty_recycle_bin"})
    m = re.match(r"^(double|right)?\s*click(?:\s+here)?$|^(left)\s+click$", low)
    if m:
        return (H, "pc_do", {"action": {"double": "double_click", "right": "right_click"}.get((m.group(1) or "").lower(), "click")})
    for rx, what in ((r"^what(?:'s| is)\s+my\s+(?:local\s+)?ip(?:\s+address)?$|^my ip(?: address)?$|^what(?:'s| is)\s+the\s+ip(?:\s+address)?$", "ip"),
                     (r"^(?:which|what)\s+wi ?-?fi\s+(?:am i|are we|is this|am i connected to|are we connected to)(?:\s+(?:connected to|on))?$|^(?:what(?:'s| is)\s+)?(?:the\s+|my\s+)?wi ?-?fi\s+name$|^am i connected to (?:the\s+)?(?:wi ?-?fi|internet)$", "wifi"),
                     (r"^(?:list|show|scan)\s+(?:the\s+|nearby\s+|available\s+)?wi ?-?fi(?:\s+networks)?$|^what wi ?-?fi networks (?:are|can i see).*$", "wifi_list"),
                     (r"^(?:how much\s+)?(?:disk|storage|drive|hard disk)\s+(?:space\s+)?(?:is\s+)?(?:left|free)$|^(?:how much\s+)?(?:disk|storage|free)\s+space(?:\s+(?:is\s+)?(?:left|free))?$|^how much (?:space|storage) (?:do i have|is left)(?: left)?$", "disk"),
                     (r"^(?:how long\s+(?:has|have)\s+(?:my|the)\s+(?:laptop|pc|computer)\s+been\s+(?:on|running|up))$|^(?:laptop |pc |system )?uptime$", "uptime"),
                     (r"^what(?:'s| is)\s+(?:using|eating|taking)\s+(?:the\s+|my\s+)?(?:ram|memory|cpu)$|^(?:top|biggest)\s+(?:memory\s+)?(?:processes|apps|programs)$|^which app uses the most (?:ram|memory)$", "top_memory"),
                     (r"^(?:what|which)\s+(?:apps|windows|programs)\s+are\s+(?:open|running)$|^(?:list|show)\s+(?:my\s+)?(?:open|running)\s+(?:apps|windows|programs)$", "open_apps")):
        if re.match(rx, low):
            return (S, "pc_info", {"what": what})
    return None


# ------------------------------------------------------------------ install
S_ = {"type": "string"}
SPEC = {
    "pc_do": ("Do one laptop action. action = lock | settings (value = page like wifi, display, sound, battery, update) | launch (value = task manager, control panel, "
              "device manager, camera, clock, snipping tool, magnifier ...) | key (value = snip, clipboard history, voice typing, notifications, quick settings, "
              "task view, new desktop, next desktop, previous desktop, close desktop) | radio (value = 'wifi on', 'wifi off', 'bluetooth on', 'bluetooth off') | theme (value = dark or light) | "
              "screenshot | wifi_connect (value = saved network name) | wifi_disconnect | click | double_click | right_click | empty_recycle_bin (asks first).",
              {"action": S_, "value": S_}, ["action"]),
    "window_do": ("Change a window without keystrokes. action = minimize | maximize | restore | snap_left | snap_right | focus. target = an app name like chrome, "
                  "or empty for the window the boss is working in.", {"action": S_, "target": S_}, ["action"]),
    "power_do": ("Shut down, restart, sleep, hibernate, sign out or cancel a pending shutdown. Always asks the boss first.", {"action": S_}, ["action"]),
    "process_kill": ("Force-end a stuck program by name (asks first). Prefer close_target, which closes politely.", {"name": S_}, ["name"]),
    "pc_info": ("Read a fact about the laptop. what = ip | wifi | wifi_list | disk | uptime | top_memory | open_apps.", {"what": S_}, ["what"]),
}
HEROES = {"HULK": ["pc_do", "window_do", "process_kill", "pc_info"], "SPIDER_MAN": ["pc_do", "power_do", "pc_info", "window_do"]}


def install(core):
    funcs = dict(zip(SPEC, make_tools(core)))
    for name, (desc, props, req) in SPEC.items():
        core.TOOLS[name] = (funcs[name], core._tool(name, desc, props, req))
    for hero, names in HEROES.items():
        for n in names:
            if hero in core.SPECIALISTS and n not in core.SPECIALISTS[hero]["tools"]:
                core.SPECIALISTS[hero]["tools"].append(n)
    core.SELF_EXPLAINING |= set(SPEC)
    core.DISPLAY_TOOLS |= {"pc_info"}
    if hasattr(core, "BRAIN_GROUPS"):
        core.BRAIN_GROUPS["pc"] = list(SPEC) + ["ui_hotkey"]
        core.BRAIN_KEYWORDS["pc"] = (r"\b(wi-?fi|bluetooth|dark mode|light mode|lock|sleep|shut ?down|restart|reboot|screenshot|snip|minimi[sz]e|maximi[sz]e|"
                                     r"snap|settings|recycle bin|task manager|ip address|uptime|disk space|virtual desktop|hibernate|sign ?out|kill|force close)\b")
