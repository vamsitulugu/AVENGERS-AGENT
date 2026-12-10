"""Playwright browser session. All Playwright calls run on ONE dedicated thread (its sync API is thread-bound)."""
import ipaddress
import os
import queue
import socket
import threading
import time
from urllib.parse import urlparse

from . import paths
from .ui import ActionError

MAX_TEXT = 8000


def url_allowed(url: str):
    """http/https only, and not a loopback/private address (stops a web page from steering the agent at local services)."""
    u = urlparse(str(url or "").strip())
    if u.scheme not in ("http", "https") or not u.hostname:
        raise ActionError("only http and https links are allowed")
    if os.environ.get("AVENGERS_BROWSER_ALLOW_LOCAL") == "1":
        return u.geturl()
    try:
        infos = socket.getaddrinfo(u.hostname, None)
    except OSError:
        raise ActionError(f"cannot resolve {u.hostname}")
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_loopback or ip.is_private or ip.is_link_local or ip.is_reserved:
            raise ActionError("local and private network addresses are blocked")
    return u.geturl()


class BrowserWorker:
    def __init__(self):
        self._q = queue.Queue()
        self._t = None
        self._pw = self._browser = self._page = None
        self._lock = threading.Lock()

    def _loop(self):
        while True:
            fn, box, ev = self._q.get()
            try:
                box["r"] = fn()
            except BaseException as e:  # noqa
                box["e"] = e
            ev.set()

    def run(self, fn, timeout=60):
        with self._lock:
            if self._t is None:
                self._t = threading.Thread(target=self._loop, daemon=True)
                self._t.start()
        box, ev = {}, threading.Event()
        self._q.put((fn, box, ev))
        if not ev.wait(timeout):
            raise ActionError("the browser did not answer in time")
        if "e" in box:
            e = box["e"]
            raise e if isinstance(e, ActionError) else ActionError(f"browser error: {type(e).__name__}: {str(e)[:200]}")
        return box["r"]

    # ---- below: only called through run()
    def _page_or_start(self):
        if self._page is not None:
            return self._page
        try:
            from playwright.sync_api import sync_playwright
        except Exception:
            raise ActionError("Playwright is not installed. Run: pip install playwright  then  playwright install chromium")
        self._pw = sync_playwright().start()
        self._browser = self._pw.chromium.launch(headless=os.environ.get("AVENGERS_BROWSER_HEADED") != "1")
        self._page = self._browser.new_context(accept_downloads=False).new_page()
        self._page.set_default_timeout(15000)
        return self._page

    def open(self, url):
        url = url_allowed(url)

        def go():
            p = self._page_or_start()
            p.goto(url, wait_until="domcontentloaded")
            return {"url": p.url, "title": p.title()[:150]}
        return self.run(go)

    def read(self):
        def rd():
            p = self._page_or_start()
            txt = p.inner_text("body")[:MAX_TEXT]
            return {"url": p.url, "title": p.title()[:150], "text": txt, "untrusted": True}
        return self.run(rd)

    def click(self, selector="", text=""):
        if not (selector or text):
            raise ActionError("give a selector or the visible text")

        def ck():
            p = self._page_or_start()
            (p.locator(selector) if selector else p.get_by_text(text, exact=True)).first.click()
            return {"url": p.url, "title": p.title()[:150]}
        return self.run(ck)

    def type(self, selector, text):
        def ty():
            p = self._page_or_start()
            p.locator(selector).first.fill(text)
            return {"typed_chars": len(text)}
        return self.run(ty)

    def screenshot(self):
        def sc():
            p = self._page_or_start()
            d = paths.data_dir() / "screenshots"
            d.mkdir(exist_ok=True)
            f = d / f"browser_{time.strftime('%Y%m%d_%H%M%S')}.png"
            p.screenshot(path=str(f))
            return {"path": str(f), "url": p.url}
        return self.run(sc)

    def close(self):
        def cl():
            for o in (self._browser, self._pw):
                try:
                    o and (o.close() if o is self._browser else o.stop())
                except Exception:
                    pass
            self._page = self._browser = self._pw = None
            return {"closed": True}
        return self.run(cl)


WORKER = BrowserWorker()
