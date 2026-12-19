"""Face login and camera vision for AVENGERS (free, local, nothing leaves the laptop).

  * Face login : OpenCV YuNet (finds the face) + SFace (turns it into 128 numbers). Only the numbers are saved in
                 ~/avengers_data/faces.json, never photos. Scan your face -> "Hi boss, what can I do for you?"
  * Camera look: one snapshot goes to a local Ollama vision model (default moondream) that describes it.

The camera is opened ONLY when you ask (a clear phrase, /face, --face) and is released straight away.
Enrolling / forgetting a face always asks permission; if the model (not a rule) wants a snapshot it asks too.
"""
import base64
import json
import os
import re
import time

MATCH_MIN = 0.363          # SFace cosine threshold recommended by OpenCV
ENROLL_SAMPLES = 5
GREETING = os.environ.get("AVENGERS_GREETING", "Hi boss, what can I do for you?")
VISION_MODEL = os.environ.get("AVENGERS_VISION_MODEL", "moondream")
CAMERA = int(os.environ.get("AVENGERS_CAMERA", "0") or 0)
_BASE = "https://github.com/opencv/opencv_zoo/raw/main/models/"
MODEL_FILES = {
    "face_detection_yunet_2023mar.onnx": _BASE + "face_detection_yunet/face_detection_yunet_2023mar.onnx",
    "face_recognition_sface_2021dec.onnx": _BASE + "face_recognition_sface/face_recognition_sface_2021dec.onnx",
}
STATE = {"user": None, "when": 0.0}   # who was recognised last
LAST = {"state": "idle", "name": "", "text": ""}   # newest scan result, shown in the lab panel (idle / scanning / ok / fail / none)


# ------------------------------------------------------------------ pure helpers (unit-tested)
def cosine(a, b):
    import numpy as np
    a, b = np.asarray(a, dtype="float32").ravel(), np.asarray(b, dtype="float32").ravel()
    d = float(np.linalg.norm(a) * np.linalg.norm(b))
    return float(a @ b) / d if d else 0.0


def best_match(emb, db, threshold=MATCH_MIN):
    """db = {name: [embedding, ...]}. -> (name or None, best score)."""
    best, who = -1.0, None
    for name, embs in (db or {}).items():
        for e in embs:
            s = cosine(emb, e)
            if s > best:
                best, who = s, name
    return (who if best >= threshold else None), best


def _db_path(core):
    return core.DATA_DIR / "faces.json"


def load_faces(core):
    try:
        return json.loads(_db_path(core).read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_faces(core, db):
    core.DATA_DIR.mkdir(parents=True, exist_ok=True)
    _db_path(core).write_text(json.dumps(db), encoding="utf-8")


# ------------------------------------------------------------------ camera + models
def _cv2():
    try:
        import cv2
        return cv2
    except ImportError:
        raise RuntimeError("OpenCV is not installed. Run:  pip install opencv-python==4.10.0.84")


def ensure_models(core):
    import urllib.request
    d = core.DATA_DIR / "models"
    d.mkdir(parents=True, exist_ok=True)
    out = []
    for name, url in MODEL_FILES.items():
        p = d / name
        if not p.exists() or p.stat().st_size < 100_000:
            print(f"  [vision] downloading {name} (one time, free) ...")
            tmp = p.with_suffix(".part")
            urllib.request.urlretrieve(url, tmp)
            tmp.replace(p)
        out.append(str(p))
    return out


def _gesture_pause():
    """Hand control (if on) lets go of the camera while the face scan uses it; the returned function gives it back."""
    try:
        from team import gesture
        return gesture.pause_for_camera()
    except Exception:
        return lambda: None


def grab(count=1, gap=0.35):
    """Open the camera, return `count` frames, release the camera."""
    cv2 = _cv2()
    resume = _gesture_pause()
    cap = cv2.VideoCapture(CAMERA, cv2.CAP_DSHOW) if os.name == "nt" else cv2.VideoCapture(CAMERA)
    try:
        if not cap.isOpened():
            raise RuntimeError("I cannot open the camera. Close other apps that use it and check Windows camera privacy settings.")
        for _ in range(8):          # let the exposure settle
            cap.read()
        frames = []
        for i in range(count):
            ok, f = cap.read()
            if ok and f is not None:
                frames.append(f)
            if i < count - 1:
                time.sleep(gap)
        if not frames:
            raise RuntimeError("The camera opened but gave no picture.")
        return frames
    finally:
        cap.release()
        resume()


_NETS = {}

# live picture for the lab hologram: kept in memory only, never written to disk
VIEW = {"phase": "", "text": "", "jpg": "", "box": None, "progress": 0.0, "until": 0.0}


def show(phase, text, progress=0.0, hold=20.0, **kw):
    VIEW.update(phase=phase, text=text, progress=progress, until=time.time() + hold, **kw)


def snapshot():
    if time.time() > VIEW["until"]:
        VIEW.update(phase="", text="", jpg="", box=None)
    return {k: VIEW[k] for k in ("phase", "text", "jpg", "box", "progress")}


def capture(core, need, seconds, phase, text, accept=lambda e: True, gap=0.0, min_time=2.5):
    """Live camera loop: preview each frame, collect up to `need` accepted face embeddings, then release the camera."""
    cv2 = _cv2()
    show(phase, "Starting camera", jpg="", box=None)
    resume = _gesture_pause()
    cap = cv2.VideoCapture(CAMERA, cv2.CAP_DSHOW) if os.name == "nt" else cv2.VideoCapture(CAMERA)
    got, seen, last = [], 0, 0.0
    try:
        if not cap.isOpened():
            raise RuntimeError("I cannot open the camera. Close other apps that use it and check Windows camera privacy settings.")
        for _ in range(8):
            cap.read()
        start = time.time()
        while time.time() - start < seconds and (len(got) < need or time.time() - start < min_time):
            ok, frame = cap.read()
            if not ok or frame is None:
                time.sleep(0.05)
                continue
            emb, face = detect(core, frame)
            if emb is not None:
                seen += 1
                if len(got) < need and time.time() - last >= gap and accept(emb):
                    got.append(emb)
                    last = time.time()
            h, w = frame.shape[:2]
            small = cv2.flip(cv2.resize(frame, (320, int(320 * h / w))), 1)   # mirrored, like a selfie
            box = None if face is None else [1 - float(face[0] + face[2]) / w, float(face[1]) / h, float(face[2]) / w, float(face[3]) / h]
            show(phase, text if face is not None else "Look at the camera", len(got) / need,
                 jpg=base64.b64encode(cv2.imencode(".jpg", small, [cv2.IMWRITE_JPEG_QUALITY, 60])[1].tobytes()).decode(), box=box)
        return got, seen
    finally:
        cap.release()
        resume()


def detect(core, frame):
    """Largest face in the frame -> (128-number embedding, face box), or (None, None)."""
    cv2 = _cv2()
    if "det" not in _NETS:
        det_p, rec_p = ensure_models(core)
        _NETS["det"] = cv2.FaceDetectorYN.create(det_p, "", (320, 320), 0.6, 0.3, 5000)
        _NETS["rec"] = cv2.FaceRecognizerSF.create(rec_p, "")
    h, w = frame.shape[:2]
    _NETS["det"].setInputSize((w, h))
    _, faces = _NETS["det"].detect(frame)
    if faces is None or len(faces) == 0:
        return None, None
    face = max(faces, key=lambda f: f[2] * f[3])
    aligned = _NETS["rec"].alignCrop(frame, face)
    return _NETS["rec"].feature(aligned).ravel().tolist(), face


# ------------------------------------------------------------------ the tools
def make_tools(core):
    def face_scan(via_rule=""):
        """Look at the camera, recognise the boss, greet."""
        if not via_rule and not core.confirm("Turn the camera on for one snapshot to check who is there?"):
            return "DENIED: camera not used."
        db = load_faces(core)
        if not db:
            LAST.update(state="none", name="", text="No face saved yet")
            return "I do not know your face yet. Say: enroll my face"
        names = []

        def mine(emb):
            who = best_match(emb, db)[0]
            if who:
                names.append(who)
            return bool(who)

        LAST.update(state="scanning", name="", text="Scanning")
        got, seen = [], 0
        try:
            for _try in range(2):      # one more go if the first 8 seconds saw nothing (camera still waking up)
                got, seen = capture(core, 3, 8.0, "scan", "Scanning", accept=mine)
                if seen:
                    break
        except RuntimeError as e:
            show("fail", "Camera error", hold=4)
            LAST.update(state="fail", name="", text="Camera error")
            return f"ERROR: {e}"
        if not seen:
            show("fail", "No face found", hold=4)
            LAST.update(state="fail", name="", text="No face found")
            return "I cannot see a face. Look at the camera in good light and try again."
        name = max(set(names), key=names.count) if len(got) >= 3 else None   # 3 matching frames needed
        core.log(f"[vision] face scan -> {name or 'unknown'} ({len(got)}/3 frames)")
        if not name:
            show("fail", "Access denied", hold=4)
            LAST.update(state="fail", name="Unknown", text="Access denied")
            return "I do not recognise you, so I stay locked. (Say 'enroll my face' if you are the boss.)"
        show("ok", "Welcome, " + name, 1.0, hold=4)
        STATE.update(user=name, when=time.time())
        LAST.update(state="ok", name=name, text="Recognised")
        return GREETING

    def face_enroll(name="boss"):
        name = re.sub(r"[^\w .-]", "", str(name or "boss")).strip()[:30] or "boss"
        if not core.confirm(f"Save your face as '{name}'? Only 128 numbers are stored on this laptop (no photos). "
                            "The camera will take 5 quick snapshots."):
            return "DENIED: face not saved."
        try:
            embs = capture(core, ENROLL_SAMPLES, 12.0, "enroll", "Saving your face", gap=0.5)[0]
        except RuntimeError as e:
            show("fail", "Camera error", hold=4)
            return f"ERROR: {e}"
        if len(embs) < 3:
            show("fail", "Not saved", hold=4)
            return "ERROR: I saw your face in too few snapshots. Face the camera in good light and try again."
        show("ok", "Face saved", 1.0, hold=4)
        db = load_faces(core)
        db[name] = embs
        save_faces(core, db)
        core.log(f"[vision] enrolled '{name}' with {len(embs)} samples")
        return f"Done. I saved your face as '{name}'. Say 'scan my face' any time."

    def face_forget(name=""):
        if not core.confirm("Delete the saved face data from this laptop?"):
            return "DENIED: nothing deleted."
        db = load_faces(core)
        if name and name in db:
            db.pop(name)
        else:
            db = {}
        save_faces(core, db)
        STATE.update(user=None, when=0.0)
        return "Deleted. I no longer know your face."

    def camera_look(question="", via_rule=""):
        if not via_rule and not core.confirm("Turn the camera on for one snapshot and describe it?"):
            return "DENIED: camera not used."
        cv2 = _cv2()
        try:
            frame = grab(1)[0]
        except RuntimeError as e:
            return f"ERROR: {e}"
        h, w = frame.shape[:2]
        if max(h, w) > 800:
            k = 800 / max(h, w)
            frame = cv2.resize(frame, (int(w * k), int(h * k)))
        img = base64.b64encode(cv2.imencode(".jpg", frame)[1].tobytes()).decode()
        q = (question or "").strip() or "Describe what you see in this picture in two short sentences."
        import requests
        try:
            r = requests.post(core.OLLAMA_BASE + "/api/chat", timeout=240, json={
                "model": VISION_MODEL, "stream": False,
                "messages": [{"role": "user", "content": q, "images": [img]}]})
        except Exception as e:
            return f"ERROR: Ollama is not reachable ({type(e).__name__}). Start it with: ollama serve"
        if r.status_code == 404:
            return f"ERROR: vision model not installed. Run in another window:  ollama pull {VISION_MODEL}"
        if r.status_code != 200:
            return f"ERROR: vision model failed (HTTP {r.status_code})."
        core.log("[vision] camera_look done")
        return (r.json().get("message", {}).get("content", "") or "ERROR: the vision model returned nothing").strip()

    return face_scan, face_enroll, face_forget, camera_look


S = {"type": "string"}
SPEC = {
    "face_scan": ("Scan the user's face with the laptop camera and greet them if they are the saved boss.", {}, []),
    "face_enroll": ("Save the user's face for face login. Asks permission first.", {"name": S}, []),
    "face_forget": ("Delete the saved face data. Asks permission first.", {}, []),
    "camera_look": ("Take one camera snapshot and describe it, or answer a question about it (what is this, what am I holding).", {"question": S}, []),
}
HEROES = {"IRON_MAN": ["face_scan", "face_enroll", "face_forget", "camera_look"], "BLACK_WIDOW": ["face_scan", "face_enroll", "face_forget"]}
ROUTE_RULES = [
    ("IRON_MAN", r"\b(scan|recogni[sz]e|identify|verify)\b.*\bface\b|\bface (login|scan|id|unlock)\b|^\s*who am i\b"),
    ("IRON_MAN", r"\b(enroll|register|save|forget|delete|remove)\b.*\b(my )?face\b"),
    ("IRON_MAN", r"\bwhat do you see\b|\b(look at|use) (this|me|the camera|camera)\b|\bwhat am i holding\b"),
]

# ------------------------------------------------------------------ strict voice/typed rules (no model, no side effects)
_FACE_SCAN = re.compile(r"^(?:please\s+)?(?:scan|check|recogni[sz]e|identify|verify)\s+(?:me|my face|face)\b|^face\s+(?:login|scan|id|unlock)\b|^who am i\b|^(?:it'?s|this is)\s+me\b", re.I)
_FACE_ENROLL = re.compile(r"^(?:please\s+)?(?:enroll|register|save|learn|remember)\s+(?:my\s+)?face\b", re.I)
_FACE_FORGET = re.compile(r"^(?:please\s+)?(?:forget|delete|remove)\s+(?:my\s+)?face\b", re.I)
_LOOK = re.compile(r"^(?:please\s+)?(?:look at (?:this|me|it)|what do you see|what(?:'s| is) (?:this|that|in my hand|in front of you)|"
                   r"what am i holding|describe (?:this|what you see|the camera)|use (?:the )?camera)\b(.*)$", re.I)


def vision_fast(text):
    t = text.strip(" .!?")
    if _FACE_SCAN.search(t):
        return [("IRON_MAN", "face_scan", {"via_rule": "1"})]
    if _FACE_ENROLL.search(t):
        return [("IRON_MAN", "face_enroll", {"name": "boss"})]
    if _FACE_FORGET.search(t):
        return [("IRON_MAN", "face_forget", {})]
    m = _LOOK.search(t)
    if m:
        q = t if re.match(r"^(what|describe)", t, re.I) else ""
        return [("IRON_MAN", "camera_look", {"question": q, "via_rule": "1"})]
    return None


# ------------------------------------------------------------------ face login at start-up
def face_login(core, tries=3):
    """Used by `--face` and `/face`: scan up to `tries` times, greet in Iron Man's voice. True if the boss was recognised."""
    scan = make_tools(core)[0]
    for i in range(tries):
        msg = scan(via_rule="1")
        if msg == GREETING:
            print(core.paint(f"\n[Iron Man] {msg}", "91"))
            core.emit("route", label="IRON_MAN")
            try:
                core.say("IRON_MAN", msg)
            except Exception:
                pass
            return True
        if msg.startswith(("I do not know", "ERROR", "DENIED")):
            print(f"  {msg}")
            return False
        print(f"  {msg}")
        time.sleep(1)
    return False


def install(core):
    scan, enroll, forget, look = make_tools(core)
    funcs = {"face_scan": scan, "face_enroll": enroll, "face_forget": forget, "camera_look": look}
    for name, (desc, props, req) in SPEC.items():
        core.TOOLS[name] = (funcs[name], core._tool(name, desc, props, req))
    for hero, names in HEROES.items():
        for n in names:
            if hero in core.SPECIALISTS and n not in core.SPECIALISTS[hero]["tools"]:
                core.SPECIALISTS[hero]["tools"].append(n)
    core.SELF_EXPLAINING |= set(SPEC)
    core.DISPLAY_TOOLS |= set(SPEC)    # the tool's own sentence is shown as is (the model cannot reword the greeting)
    for i, rule in enumerate(ROUTE_RULES):
        core.ROUTE_RULES.insert(1 + i, rule)
    core.face_login = lambda tries=3: face_login(core, tries)
