"""Phase 9 tests: download_file only succeeds when the bytes match the file type.
Run:  python -m unittest tests.test_download_p9 -v"""
import functools
import http.server
import io
import os
import tempfile
import threading
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from tests.test_computer_service import fresh_env

from computer_service.engine import Engine


def _zip_bytes():
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("game.txt", "tetris")
    return b.getvalue()


ZIP = _zip_bytes()
PAGE = b'<!DOCTYPE html><html><head><title>x</title></head><body>Please wait</body></html>'


class _H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype="application/octet-stream", extra=None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        p = self.path
        if p == "/g/tetris-1.4.0.zip/download":   # a page, like sourceforge gives browsers
            self._send(200, PAGE, "text/html")
        elif p == "/g/wait/download":              # a page with a meta refresh to the real file
            page = b'<html><head><meta http-equiv="refresh" content="1; url=/real/file.zip?a=1&amp;b=2"></head></html>'
            self._send(200, page, "text/html")
        elif p.startswith("/real/file.zip"):
            self._send(200, ZIP)
        elif p == "/fake.zip":
            self._send(200, PAGE, "text/html")
        elif p == "/cd":
            self._send(200, ZIP, extra={"Content-Disposition": 'attachment; filename="game-1.0.zip"'})
        elif p == "/noext":
            self._send(200, ZIP)
        elif p == "/cut.zip":
            self._send(200, ZIP[:30])
        elif p == "/page.html":
            self._send(200, PAGE, "text/html")
        else:
            self._send(404, b"no")


class DownloadP9(unittest.TestCase):
    def setUp(self):
        self.home = fresh_env()
        self.e = Engine()
        self.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _H)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.srv.server_address[1]}"
        self.env = mock.patch.dict(os.environ, {"AVENGERS_BROWSER_ALLOW_LOCAL": "1"})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.srv.shutdown()
        self.srv.server_close()

    def go(self, path):
        r = self.e.submit("download_file", {"url": self.base + path}, agent="HULK")
        self.assertEqual(r["status"], "approval_required", r)
        return self.e.approve(r["id"], by="test")

    def downloads(self):
        return sorted(p.name for p in (self.home / "Downloads").glob("*")) if (self.home / "Downloads").exists() else []

    def test_web_page_instead_of_zip_is_a_failure_and_nothing_is_saved(self):
        f = self.go("/g/tetris-1.4.0.zip/download")
        self.assertEqual(f["status"], "failed", f)
        self.assertIn("web page", str(f))
        self.assertEqual(self.downloads(), [])

    def test_page_with_zip_name_that_is_really_html_fails(self):
        f = self.go("/fake.zip")
        self.assertEqual(f["status"], "failed", f)
        self.assertEqual(self.downloads(), [])

    def test_meta_refresh_is_followed_to_the_real_file(self):
        f = self.go("/g/wait/download")
        self.assertEqual(f["status"], "completed", f)
        self.assertEqual(self.downloads(), ["file.zip"])
        self.assertEqual(f["result"]["checked"], "zip")

    def test_filename_comes_from_content_disposition(self):
        f = self.go("/cd")
        self.assertEqual(f["status"], "completed", f)
        self.assertEqual(self.downloads(), ["game-1.0.zip"])

    def test_no_extension_is_named_from_the_file_bytes(self):
        f = self.go("/noext")
        self.assertEqual(f["status"], "completed", f)
        self.assertEqual(self.downloads(), ["noext.zip"])

    def test_cut_short_zip_is_rejected(self):
        f = self.go("/cut.zip")
        self.assertEqual(f["status"], "failed", f)
        self.assertEqual(self.downloads(), [])

    def test_html_is_fine_when_a_page_was_asked_for(self):
        f = self.go("/page.html")
        self.assertEqual(f["status"], "completed", f)

    def test_name_taken_from_segment_before_bare_download(self):
        from computer_service import actions
        _, dest = actions._dl_target({"url": self.base + "/g/tetris-1.4.0.zip/download"})
        self.assertEqual(dest.name, "tetris-1.4.0.zip")


if __name__ == "__main__":
    unittest.main()
