r"""Phase 12 - PHONE REMOTE: talk or type to your agent from your phone (same Wi-Fi), off by default.

Turn it on:   $env:AVENGERS_PHONE="1"; .\start_avengers_lab.bat
The Lab window prints:   PHONE REMOTE  http://192.168.x.x:8766/?t=<secret>
Open that link on your phone (or scan it later as a QR). A small page appears with a text box and the phone's own mic button
(the keyboard's microphone key does the speaking, so no extra speech software is needed).

SAFETY (on purpose):
  * Off unless AVENGERS_PHONE=1. Only reachable from your home network (private addresses only), never from the internet.
  * Every request needs the secret token, which is random, saved in ~/avengers_data/phone_token.txt and compared in constant time.
    After 8 wrong tries from one address it refuses that address for 5 minutes.
  * The phone can only SEND TEXT to the agent, exactly like typing in the Lab. Permission questions (Approve / Deny) still appear
    on the laptop, so a stolen link cannot delete a file or send a message by itself.
  * Say "phone remote off" is not needed: close the Lab and the server stops. Delete phone_token.txt to make a new secret.
"""
import hmac
import http.server
import ipaddress
import json
import os
import secrets
import socket
import threading
import time
import urllib.parse

PORT = int(os.environ.get("AVENGERS_PHONE_PORT", "8766"))
MAX_BODY = 2048
MAX_FAILS = 8
LOCK_SECONDS = 300

PAGE = """<!doctype html><html><head><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<title>AVENGERS remote</title><style>
body{font-family:system-ui,sans-serif;background:#10131a;color:#eee;margin:0;padding:16px}
h1{font-size:20px;margin:0 0 12px}textarea{width:100%;box-sizing:border-box;height:110px;font-size:18px;padding:10px;border-radius:10px;border:1px solid #445;background:#1b2030;color:#fff}
button{width:100%;margin-top:10px;padding:16px;font-size:18px;border:0;border-radius:10px;background:#d4202c;color:#fff}
#log{margin-top:14px;font-size:15px;color:#9fb0c8;white-space:pre-wrap}</style></head><body>
<h1>AVENGERS remote</h1><textarea id=t placeholder="Type, or tap the keyboard mic and speak..." autofocus></textarea>
<button onclick=go()>Send to my laptop</button><div id=log></div>
<script>
const tok=new URLSearchParams(location.search).get('t')||'';
async function go(){const v=document.getElementById('t').value.trim();if(!v)return;
const r=await fetch('/say',{method:'POST',headers:{'Content-Type':'application/json','X-Token':tok},body:JSON.stringify({text:v})});
const j=await r.json().catch(()=>({}));const l=document.getElementById('log');
l.textContent=(j.ok?'Sent: ':'Not sent ('+(j.error||r.status)+'): ')+v+'\\n'+l.textContent;if(j.ok)document.getElementById('t').value='';}
</script></body></html>"""


# ------------------------------------------------------------------ pure helpers (unit-tested)
def is_private_ip(addr):
    try:
        ip = ipaddress.ip_address(str(addr).split("%")[0])
    except ValueError:
        return False
    return ip.is_private or ip.is_loopback


def token_ok(given, real):
    return bool(given) and bool(real) and hmac.compare_digest(str(given).encode(), str(real).encode())


class Limiter:
    """Wrong-token counter per address."""
    def __init__(self, now=time.time):
        self.now, self.fails = now, {}

    def blocked(self, addr):
        n, until = self.fails.get(addr, (0, 0))
        return n >= MAX_FAILS and self.now() < until

    def fail(self, addr):
        n, _ = self.fails.get(addr, (0, 0))
        self.fails[addr] = (n + 1, self.now() + LOCK_SECONDS)

    def ok(self, addr):
        self.fails.pop(addr, None)


def load_token(data_dir):
    path = data_dir / "phone_token.txt"
    try:
        tok = path.read_text(encoding="utf-8").strip()
        if len(tok) >= 20:
            return tok
    except Exception:
        pass
    tok = secrets.token_urlsafe(24)
    data_dir.mkdir(parents=True, exist_ok=True)
    path.write_text(tok, encoding="utf-8")
    return tok


def lan_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))   # no packet is sent; it only picks the right network card
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


def make_handler(token, send, limiter):
    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _out(self, code, body=b"", ctype="application/json"):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _guard(self, given):
            addr = self.client_address[0]
            if not is_private_ip(addr):
                self._out(403)
                return False
            if limiter.blocked(addr):
                self._out(429)
                return False
            if not token_ok(given, token):
                limiter.fail(addr)
                self._out(401, b'{"ok":false,"error":"bad token"}')
                return False
            limiter.ok(addr)
            return True

        def do_GET(self):
            u = urllib.parse.urlparse(self.path)
            if u.path != "/":
                return self._out(404)
            given = (urllib.parse.parse_qs(u.query).get("t") or [""])[0]
            if self._guard(given):
                self._out(200, PAGE.encode(), "text/html; charset=utf-8")

        def do_POST(self):
            if self.path != "/say":
                return self._out(404)
            if not self._guard(self.headers.get("X-Token", "")):
                return
            try:
                n = int(self.headers.get("Content-Length") or 0)
                if not 0 < n <= MAX_BODY:
                    return self._out(400, b'{"ok":false,"error":"bad size"}')
                text = str(json.loads(self.rfile.read(n)).get("text", "")).strip()[:600]
            except Exception:
                return self._out(400, b'{"ok":false,"error":"bad request"}')
            if not text:
                return self._out(400, b'{"ok":false,"error":"empty"}')
            try:
                res = send(text) or {}
            except Exception as e:
                res = {"ok": False, "error": type(e).__name__}
            self._out(200, json.dumps({"ok": bool(res.get("ok")), "error": res.get("error", "")}).encode())
    return H


def start(core_data_dir, send, port=None, announce=print):
    """Starts the server in a background thread. `send(text)` is Backend.send. -> (server, url) or (None, '')."""
    if os.environ.get("AVENGERS_PHONE", "0") != "1":
        return None, ""
    token = load_token(core_data_dir)
    try:
        srv = http.server.ThreadingHTTPServer(("0.0.0.0", port or PORT), make_handler(token, send, Limiter()))
    except OSError as e:
        announce(f"  [phone remote not started: {e}]")
        return None, ""
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://{lan_ip()}:{srv.server_address[1]}/?t={token}"
    announce(f"PHONE REMOTE  {url}")
    return srv, url
