"""
AVENGERS 3D Lab (Phase 1)  -  run:  python avengers_lab.py

Serves the ./lab folder on localhost and opens it in its own app-style window (Edge/Chrome --app),
falling back to your default browser. Pure standard library: nothing to install, nothing is sent online.
It does not import or change avengers_core.py, so the agents and voice commands are unaffected.
"""
import atexit
import http.server
import json
import os
import shutil
import socketserver
import subprocess
import sys
import threading
import time
import urllib.parse
import webbrowser

from lab_backend import Backend
from lab_bridge import LabState

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "lab")
# Character models (.glb) live outside lab/ and are served read-only under /avatars/. Override with AVENGERS_AVATAR_DIR.
AVATAR_DIR = os.path.abspath(os.environ.get("AVENGERS_AVATAR_DIR") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "5_characters-Avatars"))
PORT = int(os.environ.get("AVENGERS_LAB_PORT", "8765"))


WINDOW_TITLE = "AVENGERS LAB"   # the <title> of lab/index.html: how we can tell the window is still on screen


def _lab_window_open():
    """True while a window titled AVENGERS LAB exists (a minimised one still counts). Windows only.
    If it cannot be checked we answer True, so a failure here never closes the app by mistake."""
    if os.name != "nt":
        return False
    try:
        import ctypes
        from ctypes import wintypes
        user32, found = ctypes.windll.user32, []

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def look(hwnd, _):
            n = user32.GetWindowTextLengthW(hwnd) if user32.IsWindowVisible(hwnd) else 0
            if n:
                buf = ctypes.create_unicode_buffer(n + 1)
                user32.GetWindowTextW(hwnd, buf, n + 1)
                if WINDOW_TITLE in buf.value:
                    found.append(hwnd)
                    return False
            return True
        user32.EnumWindows(look, 0)
        return bool(found)
    except Exception:
        return True


class Life:
    """Closing the lab window closes the whole app, like a normal program.

    The page sends a heartbeat every few seconds and a goodbye when it is closed. The app quits when
      * the window said goodbye, and 8 s later no lab window is on screen and none came back (a refresh does come back), or
      * the heartbeat stopped for 150 s and no lab window is on screen (the window crashed or was killed), or
      * no window ever showed up within 120 s.
    A minimised window is still "on screen", so the agent keeps listening while the lab is minimised."""
    GRACE, SILENT, START = 8.0, 150.0, 120.0

    def __init__(self, window_open=_lab_window_open, clock=time.time):
        self.window_open, self.clock = window_open, clock
        self.t0, self.seen, self.bye = clock(), 0.0, 0.0

    def alive(self):
        self.seen = self.clock()
        return {"ok": True}

    def goodbye(self):
        self.bye = self.clock()
        return {"ok": True}

    def check(self):
        """Why the app should quit now, or None."""
        now = self.clock()
        if self.bye > self.seen and now - self.bye > self.GRACE and not self.window_open():
            return "the lab window was closed"
        if now - (self.seen or self.t0) > (self.SILENT if self.seen else self.START) and not self.window_open():
            return "the lab window is gone"
        return None


def voice_quit():
    """'close avengers' was said and approved: close the lab window too, then let main() stop everything."""
    core = BACKEND._m.core if BACKEND.ready else None
    if not getattr(core, "QUIT_APP", False):
        return None
    time.sleep(2.5)   # let the goodbye be heard
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes
        user = ctypes.windll.user32

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def each(hwnd, _):
            title = ctypes.create_unicode_buffer(256)
            user.GetWindowTextW(hwnd, title, 256)
            # exact title = our own app window; a browser with other tabs open is never touched
            if title.value == "AVENGERS LAB":
                user.PostMessageW(hwnd, 0x0010, 0, 0)   # WM_CLOSE
            return True

        user.EnumWindows(each, 0)
    return "closed by voice"


def planner_action(d):
    from pathlib import Path
    from team import planner
    core = BACKEND._m.core if BACKEND.ready else None
    out = planner.handle(core.DATA_DIR if core else Path.home() / "avengers_data", d)
    if core and out["reminders"] and "reminder_add" in core.TOOLS:
        core.TOOLS["reminder_add"][0].start()   # make sure the background ringer is running
    return out


LIFE = Life()
STATE = LabState()
BACKEND = Backend(STATE)
ACTIONS = {
    "send": lambda d: BACKEND.send(d.get("text")), "force": lambda d: BACKEND.force(d.get("agent")),
    "toggle": lambda d: BACKEND.toggle(d.get("name"), d.get("on")), "mic": lambda d: BACKEND.mic_button(),
    "answer": lambda d: BACKEND.answer(d.get("id"), d.get("ok") is True), "decide": lambda d: BACKEND.decide(d.get("id"), d.get("ok") is True),
    "cancel": lambda d: BACKEND.cancel(d.get("id")), "stop": lambda d: BACKEND.stop_toggle(), "autoscan": lambda d: BACKEND.auto_face(retry=d.get("retry") is True), "skipface": lambda d: BACKEND.skip_face(), "stopjob": lambda d: BACKEND.stop_job(), "clear": lambda d: BACKEND.clear() or {"ok": True},
    "planner": planner_action, "alive": lambda d: LIFE.alive(), "bye": lambda d: LIFE.goodbye(),
}
HOSTS = {f"127.0.0.1:{PORT}", f"localhost:{PORT}"}


class Handler(http.server.SimpleHTTPRequestHandler):
    extensions_map = {**http.server.SimpleHTTPRequestHandler.extensions_map, ".js": "text/javascript", ".mjs": "text/javascript",
                      ".glb": "model/gltf-binary", ".wasm": "application/wasm"}

    def __init__(self, *a, **k):
        super().__init__(*a, directory=ROOT, **k)

    def log_message(self, *a):
        pass

    def end_headers(self):  # never let the browser keep an old copy of a lab file
        if not getattr(self, "_nostore_sent", False):
            self.send_header("Cache-Control", "no-store")
        self._nostore_sent = False
        super().end_headers()

    def _reply(self, code, body=b"", ctype="application/json"):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self._nostore_sent = True
        self.end_headers()
        self.wfile.write(body)

    def translate_path(self, path):
        p = path.split("?")[0].split("#")[0]
        if p.startswith("/avatars/"):  # only a plain *.glb name inside AVATAR_DIR, nothing else
            name = os.path.basename(urllib.parse.unquote(p[len("/avatars/"):]))
            full = os.path.join(AVATAR_DIR, name)
            return full if name.lower().endswith(".glb") and os.path.isfile(full) else os.path.join(ROOT, "__missing__")
        return super().translate_path(path)

    def do_GET(self):
        if self.path.split("?")[0] == "/avatars/index.json":
            files = sorted(f for f in os.listdir(AVATAR_DIR) if f.lower().endswith(".glb")) if os.path.isdir(AVATAR_DIR) else []
            return self._reply(200, json.dumps({"files": files, "dir": AVATAR_DIR}).encode())
        if self.path.split("?")[0] == "/api/state":
            if self.headers.get("Host") not in HOSTS:  # blocks DNS-rebinding style reads
                return self._reply(403)
            return self._reply(200, json.dumps(STATE.snapshot()).encode())
        url = urllib.parse.urlsplit(self.path)
        if url.path == "/api/hands":
            if self.headers.get("Host") not in HOSTS:
                return self._reply(403)
            from team import gesture
            jpg = gesture.view_jpeg()
            return self._reply(200, jpg, "image/jpeg") if jpg else self._reply(204)
        if url.path == "/api/face":
            if self.headers.get("Host") not in HOSTS:
                return self._reply(403)
            from team import vision
            return self._reply(200, json.dumps(vision.snapshot()).encode())
        if url.path in ("/api/panel", "/api/audit"):
            if self.headers.get("Host") not in HOSTS:
                return self._reply(403)
            since = urllib.parse.parse_qs(url.query).get("since", ["0"])[0]
            data = BACKEND.audit() if url.path == "/api/audit" else BACKEND.snapshot(int(since) if since.isdigit() else 0)
            return self._reply(200, json.dumps(data).encode())
        super().do_GET()

    def _action(self, name):
        # These run commands, so only our own page may call them: our Host, our Origin, JSON body.
        host = self.headers.get("Host")
        if name not in ACTIONS or host not in HOSTS or self.headers.get("Origin") != f"http://{host}" \
                or self.headers.get("Content-Type") != "application/json":
            return self._reply(403)
        try:
            n = int(self.headers.get("Content-Length") or 0)
            if not 0 < n <= 16384:
                return self._reply(400)
            out = ACTIONS[name](json.loads(self.rfile.read(n)))
        except Exception as e:
            out = {"ok": False, "error": str(e)}
        self._reply(200, json.dumps(out).encode())

    def do_POST(self):
        if self.path.startswith("/api/do/"):
            return self._action(self.path[len("/api/do/"):])
        # Only the local desktop window may report events: loopback client, our own Host, and no browser Origin.
        if self.path != "/api/event" or self.client_address[0] != "127.0.0.1" or self.headers.get("Host") not in HOSTS \
                or self.headers.get("Origin"):
            # read the (small) body before refusing: closing with unread data makes Windows drop the connection, not send the 403
            n = self.headers.get("Content-Length") or ""
            if n.isdigit() and int(n) <= 16384:
                self.rfile.read(int(n))
            return self._reply(403)
        try:
            n = int(self.headers.get("Content-Length") or 0)
            if not 0 < n <= 16384:
                return self._reply(400)
            data = json.loads(self.rfile.read(n))
            STATE.apply(data.get("kind"), data.get("info"))
        except Exception:
            return self._reply(400)
        self._reply(204)


def open_window(url):
    for exe in (r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe", r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
                r"C:\Program Files\Google\Chrome\Application\chrome.exe", shutil.which("msedge"), shutil.which("chrome")):
        if exe and os.path.exists(exe):
            subprocess.Popen([exe, f"--app={url}", "--window-size=1500,900"])
            return
    webbrowser.open(url)


def main():
    # On Windows, address reuse lets a SECOND lab share the port, so two agents listen and talk at once.
    socketserver.TCPServer.allow_reuse_address = os.name != "nt"
    socketserver.TCPServer.request_queue_size = 128
    try:
        srv = socketserver.ThreadingTCPServer(("127.0.0.1", PORT), Handler)
    except OSError:  # already running: just open another window on it
        open_window(f"http://127.0.0.1:{PORT}/")
        return
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{PORT}/"
    print(f"AVENGERS LAB at {url}  (Ctrl+C to stop)")
    report = srv.handle_error
    # A browser dropping a download is normal; do not print its traceback into the chat.
    srv.handle_error = lambda req, addr: None if isinstance(sys.exc_info()[1], ConnectionError) else report(req, addr)
    BACKEND.start()
    try:   # Phase 12: phone remote (off unless AVENGERS_PHONE=1)
        from team import phone_remote
        phone_remote.start(__import__("pathlib").Path.home() / "avengers_data", BACKEND.send)
    except Exception as e:
        print(f"  [phone remote skipped: {e}]")
    open_window(url)
    from team import lab_window
    lab_window.maximize_when_ready()   # always start full size
    start_mini()
    why = None
    try:
        while not why:
            time.sleep(0.5)
            why = LIFE.check() or voice_quit()
    except KeyboardInterrupt:
        why = "Ctrl+C"
    finally:
        BACKEND.stop()   # mic off, voice silenced
        print(f"AVENGERS LAB closed ({why}). Microphone and voice stopped.")
        _quit_now()


MINI_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "mini_app")
MINI_PROC = None


def start_mini():
    """The floating hero window (Electron, see mini_app/). Starts by itself once install_mini.ps1 has been run. AVENGERS_MINI=0 turns it off."""
    global MINI_PROC
    if os.name != "nt" or os.environ.get("AVENGERS_MINI", "1") == "0":
        return
    exe = os.path.join(MINI_DIR, "node_modules", "electron", "dist", "electron.exe")
    if not os.path.isfile(exe):
        print("  [floating hero: not installed yet - run install_mini.ps1 once]")
        return
    try:   # an older mini window (old code) would keep running and make the new one quit: stop it first
        subprocess.run(["powershell", "-NoProfile", "-Command",
                        "Get-CimInstance Win32_Process | Where-Object { $_.ExecutablePath -like '*mini_app*electron*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"],
                       timeout=15, capture_output=True)
        time.sleep(1)
    except Exception:
        pass
    try:
        MINI_PROC = subprocess.Popen([exe, MINI_DIR], cwd=MINI_DIR, env={**os.environ, "AVENGERS_LAB_PORT": str(PORT)})
        print(f"  [floating hero started (log: {os.path.join(os.environ.get('TEMP', '.'), 'avengers_mini.log')})]")

        def watch(proc=MINI_PROC):
            code = proc.wait()
            print(f"  [floating hero closed (exit code {code}); if it was not you, see the log above]")
        threading.Thread(target=watch, daemon=True).start()
    except Exception as e:
        print(f"  [floating hero skipped: {e}]")


def stop_mini():
    try:
        if MINI_PROC and MINI_PROC.poll() is None:
            MINI_PROC.terminate()
    except Exception:
        pass


def _quit_now():
    """Run the exit handlers (they stop the computer service), then leave for good: no thread may keep the process alive."""
    try:
        sys.stdout.flush()
    except Exception:
        pass
    stop_mini()
    try:
        atexit._run_exitfuncs()
    except Exception:
        pass
    os._exit(0)


if __name__ == "__main__":
    sys.exit(main())
