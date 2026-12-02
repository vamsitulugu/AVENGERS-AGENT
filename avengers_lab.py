"""
AVENGERS 3D Lab (Phase 1)  -  run:  python avengers_lab.py

Serves the ./lab folder on localhost and opens it in its own app-style window (Edge/Chrome --app),
falling back to your default browser. Pure standard library: nothing to install, nothing is sent online.
It does not import or change avengers_core.py, so the agents and voice commands are unaffected.
"""
import http.server
import os
import shutil
import socketserver
import subprocess
import sys
import threading
import webbrowser

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "lab")
PORT = int(os.environ.get("AVENGERS_LAB_PORT", "8765"))


class Handler(http.server.SimpleHTTPRequestHandler):
    extensions_map = {**http.server.SimpleHTTPRequestHandler.extensions_map, ".js": "text/javascript", ".mjs": "text/javascript"}

    def __init__(self, *a, **k):
        super().__init__(*a, directory=ROOT, **k)

    def log_message(self, *a):
        pass


def open_window(url):
    for exe in (r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe", r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
                r"C:\Program Files\Google\Chrome\Application\chrome.exe", shutil.which("msedge"), shutil.which("chrome")):
        if exe and os.path.exists(exe):
            subprocess.Popen([exe, f"--app={url}", "--window-size=1500,900"])
            return
    webbrowser.open(url)


def main():
    socketserver.TCPServer.allow_reuse_address = True
    try:
        srv = socketserver.ThreadingTCPServer(("127.0.0.1", PORT), Handler)
    except OSError:  # already running: just open another window on it
        open_window(f"http://127.0.0.1:{PORT}/")
        return
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{PORT}/"
    print(f"AVENGERS LAB at {url}  (Ctrl+C to stop)")
    open_window(url)
    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    sys.exit(main())
