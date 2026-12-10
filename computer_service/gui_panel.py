"""Approvals panel for the AVENGERS desktop window: pending requests (Approve / Reject), running actions (Cancel),
EMERGENCY STOP, and the audit history. All decisions go to the service; the service enforces them."""
import threading
import tkinter as tk

from . import client
from .panel_logic import fmt_audit, fmt_pending, fmt_running, new_pending

BG, PANEL, CARD, FG, MUTED = "#0d1117", "#161b22", "#1c2330", "#e6edf3", "#8b949e"
OK, BAD, WARN = "#238636", "#da3633", "#e3b341"


def _bg(fn, *a):
    threading.Thread(target=lambda: _safe(fn, *a), daemon=True).start()


def _safe(fn, *a):
    try:
        fn(*a)
    except Exception:
        pass


class ApprovalPanel:
    def __init__(self, parent, root, on_new=None, on_message=None):
        self.root, self.on_new, self.on_message = root, on_new, on_message
        self.seen, self.popups, self.stopped = set(), {}, False
        self.frame = tk.Frame(parent, bg=PANEL)
        self.frame.pack(fill="x", padx=0, pady=0)
        top = tk.Frame(self.frame, bg=PANEL)
        top.pack(fill="x", padx=12, pady=(12, 2))
        tk.Label(top, text="Approvals", bg=PANEL, fg=FG, font=("Segoe UI", 11, "bold")).pack(side="left")
        self.status = tk.Label(top, text="service: starting", bg=PANEL, fg=MUTED, font=("Segoe UI", 8))
        self.status.pack(side="right")
        row = tk.Frame(self.frame, bg=PANEL)
        row.pack(fill="x", padx=12, pady=(0, 4))
        self.stop_btn = tk.Button(row, text="EMERGENCY STOP", bg=BAD, fg="white", relief="flat", font=("Segoe UI", 9, "bold"),
                                  activebackground="#b62324", activeforeground="white", command=self._toggle_stop)
        self.stop_btn.pack(side="left", fill="x", expand=True, ipady=3)
        tk.Button(row, text="Audit", bg=CARD, fg=FG, relief="flat", font=("Segoe UI", 9), activebackground=PANEL,
                  activeforeground=FG, command=self.show_audit).pack(side="left", padx=(6, 0), ipady=3, ipadx=6)
        self.cards = tk.Frame(self.frame, bg=PANEL)
        self.cards.pack(fill="x", padx=12, pady=(0, 6))

    # ---------------------------------------------------------------- called on the Tk thread
    def update(self, snap):
        self.stopped = bool(snap.get("stopped"))
        online = snap.get("online", False)
        self.status.config(text="service: online" if online else "service: offline", fg="#3fb950" if online else BAD)
        self.stop_btn.config(text="RESUME (stopped)" if self.stopped else "EMERGENCY STOP",
                             bg=WARN if self.stopped else BAD, fg="black" if self.stopped else "white")
        for p in new_pending(self.seen, snap):
            self.seen.add(p["id"])
            if self.on_new:
                self.on_new(p)
            self._popup(p)
        live = {p["id"] for p in snap.get("pending", [])}
        for pid in [k for k in self.popups if k not in live]:
            self._close_popup(pid)
        for w in self.cards.winfo_children():
            w.destroy()
        if not snap.get("pending") and not snap.get("running"):
            tk.Label(self.cards, text="Nothing waiting.", bg=PANEL, fg=MUTED, font=("Segoe UI", 9), anchor="w").pack(fill="x")
        for p in snap.get("pending", []):
            self._card(p)
        for r in snap.get("running", []):
            f = tk.Frame(self.cards, bg=CARD)
            f.pack(fill="x", pady=3)
            tk.Label(f, text=fmt_running(r), bg=CARD, fg=FG, font=("Segoe UI", 9), anchor="w").pack(side="left", padx=6, pady=4)
            tk.Button(f, text="Cancel", bg=BAD, fg="white", relief="flat", font=("Segoe UI", 8),
                      command=lambda i=r["id"]: _bg(client.cancel, i, "user:gui")).pack(side="right", padx=6)

    def _card(self, p):
        f = tk.Frame(self.cards, bg=CARD)
        f.pack(fill="x", pady=3)
        tk.Label(f, text=fmt_pending(p), bg=CARD, fg=WARN, font=("Segoe UI", 9), justify="left", wraplength=235, anchor="w"
                 ).pack(fill="x", padx=8, pady=(6, 2))
        b = tk.Frame(f, bg=CARD)
        b.pack(fill="x", padx=8, pady=(0, 6))
        tk.Button(b, text="Approve", bg=OK, fg="white", relief="flat", font=("Segoe UI", 9, "bold"),
                  command=lambda i=p["id"]: self._decide(i, True)).pack(side="left", fill="x", expand=True, padx=(0, 3))
        tk.Button(b, text="Reject", bg=BAD, fg="white", relief="flat", font=("Segoe UI", 9, "bold"),
                  command=lambda i=p["id"]: self._decide(i, False)).pack(side="left", fill="x", expand=True, padx=(3, 0))

    def _decide(self, rid, yes):
        self._close_popup(rid)
        if yes:
            _bg(client.approve, rid, "user:gui", False)
        else:
            _bg(client.reject, rid, "user:gui")

    def _toggle_stop(self):
        if self.stopped:
            _bg(client.resume)
        else:
            _bg(client.stop)
            if self.on_message:
                self.on_message("EMERGENCY STOP pressed: running commands killed, pending requests dropped, all actions refused until you press RESUME.")

    # ---------------------------------------------------------------- permission pop-up
    def _popup(self, p):
        try:
            w = tk.Toplevel(self.root)
            w.title("AVENGERS needs your permission")
            w.configure(bg=PANEL)
            w.attributes("-topmost", True)
            w.geometry("+%d+%d" % (self.root.winfo_rootx() + 220, self.root.winfo_rooty() + 120))
            tk.Label(w, text=fmt_pending(p), bg=PANEL, fg=FG, font=("Segoe UI", 10), justify="left", wraplength=460, anchor="w"
                     ).pack(fill="x", padx=16, pady=(14, 8))
            b = tk.Frame(w, bg=PANEL)
            b.pack(fill="x", padx=16, pady=(0, 14))
            tk.Button(b, text="Approve", bg=OK, fg="white", relief="flat", width=12, font=("Segoe UI", 10, "bold"),
                      command=lambda: self._decide(p["id"], True)).pack(side="left")
            tk.Button(b, text="Reject", bg=BAD, fg="white", relief="flat", width=12, font=("Segoe UI", 10, "bold"),
                      command=lambda: self._decide(p["id"], False)).pack(side="left", padx=8)
            w.protocol("WM_DELETE_WINDOW", lambda: self._close_popup(p["id"]))   # X only hides it; the card stays
            self.popups[p["id"]] = w
            w.lift()
        except Exception:
            pass

    def _close_popup(self, rid):
        w = self.popups.pop(rid, None)
        if w is not None:
            try:
                w.destroy()
            except Exception:
                pass

    # ---------------------------------------------------------------- audit history
    def show_audit(self):
        w = tk.Toplevel(self.root)
        w.title("AVENGERS audit history")
        w.configure(bg=BG)
        w.geometry("980x520")
        txt = tk.Text(w, bg=CARD, fg=FG, font=("Consolas", 9), wrap="none", relief="flat")
        txt.pack(fill="both", expand=True, padx=8, pady=(8, 0))

        def fill():
            try:
                rows = client.audit(200)
                body = "\n".join(fmt_audit(r) for r in reversed(rows)) or "(nothing recorded yet)"
            except Exception as e:
                body = f"Cannot read the audit log: {e}"
            txt.config(state="normal")
            txt.delete("1.0", "end")
            txt.insert("1.0", body)
            txt.config(state="disabled")
        tk.Button(w, text="Refresh", bg=CARD, fg=FG, relief="flat", command=fill).pack(pady=6)
        fill()
