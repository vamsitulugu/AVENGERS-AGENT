"""The lab server may hand out only plain *.glb files from the avatar folder (read-only), plus a file list."""
import http.client
import json
import os
import socketserver
import tempfile
import threading
import unittest

import avengers_lab


class AvatarRoute(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.old = avengers_lab.AVATAR_DIR
        avengers_lab.AVATAR_DIR = cls.tmp.name
        with open(os.path.join(cls.tmp.name, "hulk.glb"), "wb") as f:
            f.write(b"glTF-test")
        with open(os.path.join(cls.tmp.name, "notes.txt"), "w") as f:
            f.write("secret")
        cls.srv = socketserver.ThreadingTCPServer(("127.0.0.1", 0), avengers_lab.Handler)
        cls.port = cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()
        avengers_lab.AVATAR_DIR = cls.old
        cls.tmp.cleanup()

    def get(self, path):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=3)
        c.request("GET", path)
        r = c.getresponse()
        return r.status, r.getheader("Content-Type"), r.read()

    def test_index_lists_only_glb(self):
        code, _, body = self.get("/avatars/index.json")
        self.assertEqual(code, 200)
        self.assertEqual(json.loads(body)["files"], ["hulk.glb"])
        self.assertEqual(json.loads(body)["dir"], self.tmp.name)

    def test_glb_is_served(self):
        code, ctype, body = self.get("/avatars/hulk.glb")
        self.assertEqual((code, ctype, body), (200, "model/gltf-binary", b"glTF-test"))

    def test_other_files_and_traversal_are_refused(self):
        self.assertEqual(self.get("/avatars/notes.txt")[0], 404)
        self.assertEqual(self.get("/avatars/..%2favengers_lab.py")[0], 404)
        self.assertEqual(self.get("/avatars/%2e%2e/%2e%2e/avengers_lab.py")[0], 404)

    def test_missing_folder_gives_empty_list(self):
        avengers_lab.AVATAR_DIR = os.path.join(self.tmp.name, "nope")
        try:
            self.assertEqual(json.loads(self.get("/avatars/index.json")[2])["files"], [])
        finally:
            avengers_lab.AVATAR_DIR = self.tmp.name


if __name__ == "__main__":
    unittest.main()
