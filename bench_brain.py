"""Which brain is better on YOUR laptop?  Runs the same tool-calling cases through each model and prints accuracy and speed.

    python bench_brain.py qwen-ufo avengers-brain

Each case: what you say, which hero gets it, which tool the model must pick, and what its arguments must contain.
Pure logic is in score(); the model call is injectable, so this file is tested without Ollama.
"""
import json
import re
import sys
import time

CASES = [  # (hero, what you say, expected tool or None for 'no tool', regex the arguments must match)
    ("HULK", "open whatsapp", "open_app", r"whatsapp"),
    ("HULK", "open visual studio code", "open_app", r"visual studio code"),
    ("HULK", "close notepad", "close_app", r"notepad"),
    ("HULK", "type hello team in notepad", "type_text", r"hello team"),
    ("HULK", "what windows do I have open", "list_windows", r""),
    ("HULK", "take a screenshot", "screenshot", r""),
    ("HULK", "what is on my screen", "screen_look", r""),
    ("IRON_MAN", "list the files in my downloads folder", "list_dir", r"download"),
    ("IRON_MAN", "find the file called invoice", "find_files", r"invoice"),
    ("IRON_MAN", "read the file notes.txt", "read_file", r"notes\.txt"),
    ("IRON_MAN", "show git status of C:\\Users\\vamsi\\avengers", "git_status", r"avengers"),
    ("CAPTAIN", "add a task to call the supplier tomorrow", "add_task", r"supplier"),
    ("CAPTAIN", "remember that my shop opens at ten", "remember", r"shop|ten|10"),
    ("CAPTAIN", "what are my open tasks", "list_tasks", r""),
    ("SPIDER_MAN", "how much RAM is free", "system_info", r""),
    ("SPIDER_MAN", "copy this text to the clipboard: order 42", "clipboard_set", r"order 42"),
    ("BLACK_WIDOW", "research the best chargers for the Dell G15", "research", r"charger|g15"),
    ("HULK", "hello how are you", None, r""),
    ("HULK", "what is two plus two", None, r""),
]


def first_call(msg):
    calls = (msg or {}).get("tool_calls") or []
    if not calls:
        return None, {}
    fn = calls[0].get("function", {})
    args = fn.get("arguments") or {}
    if isinstance(args, str):
        try:
            args = json.loads(args)
        except ValueError:
            args = {}
    return fn.get("name"), args


def score(want_tool, want_re, msg):
    """'pass' when the right tool (or no tool) is chosen with sensible arguments; otherwise a short reason."""
    name, args = first_call(msg)
    if want_tool is None:
        return "pass" if name is None else f"called {name} but should only talk"
    if name is None:
        return "no tool called"
    if name != want_tool:
        return f"called {name}, wanted {want_tool}"
    if want_re and not re.search(want_re, json.dumps(args, ensure_ascii=False), re.I):
        return f"wrong arguments {args}"
    return "pass"


def run(models, call=None, cases=CASES, core=None):
    if core is None:
        import avengers_core as core
    call = call or core.call_model
    out = {}
    for m in models:
        rows, passed, t_all = [], 0, 0.0
        for hero, text, tool, rx in cases:
            schema = [core.TOOLS[n][1] for n in core.SPECIALISTS[hero]["tools"]]
            messages = [{"role": "system", "content": core.build_prompt(hero)}, {"role": "user", "content": text}]
            t0 = time.time()
            try:
                msg = call(messages, schema, model=m)
                verdict = score(tool, rx, msg)
            except Exception as e:
                verdict = f"error: {type(e).__name__}"
            dt = time.time() - t0
            t_all += dt
            passed += verdict == "pass"
            rows.append((text, verdict, dt))
        out[m] = {"passed": passed, "total": len(cases), "avg_seconds": t_all / max(1, len(cases)), "rows": rows}
    return out


def main(argv):
    models = argv[1:] or ["qwen-ufo", "avengers-brain"]
    print(f"Testing {len(CASES)} commands on: {', '.join(models)}  (the first call of each model also loads it, so it is slower)\n")
    res = run(models)
    for m, r in res.items():
        print(f"== {m}: {r['passed']}/{r['total']} correct, {r['avg_seconds']:.1f} s per command")
        for text, verdict, dt in r["rows"]:
            if verdict != "pass":
                print(f"   x {text!r}: {verdict}")
    best = max(res, key=lambda m: (res[m]["passed"], -res[m]["avg_seconds"]))
    print(f"\nBest on this laptop: {best}")


if __name__ == "__main__":
    main(sys.argv)
