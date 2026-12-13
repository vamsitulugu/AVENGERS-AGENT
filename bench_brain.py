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


# ---- Brain suite: 48 differently worded commands, the way a person really talks. python bench_brain.py --brain avengers-brain
# (text, tools that are an acceptable FIRST step, regex the arguments must match). An empty tool list means: just answer, no tool.
BRAIN_CASES = [
    ("I need to see what is inside my downloads", ["list_dir", "find_files"], r"download"),
    ("can you tell me how much battery is left", ["system_info"], r""),
    ("launch the calculator", ["open_app"], r"calc"),
    ("what is 15 percent of 2300", ["calc", None], r""),
    ("write down that I need to buy shirts tomorrow", ["add_note", "add_task"], r"shirt"),
    ("remind me to call the bank at 5 pm", ["reminder_add", "add_task", "more_tools"], r"bank"),
    ("find the pdf files about taxes", ["find_files"], r"tax"),
    ("what is the weather in Cuttack", ["research", "web_search"], r"cuttack"),
    ("who is the current prime minister of India", ["research", "web_search"], r"prime minister"),
    ("copy the words good morning to my clipboard", ["clipboard_set", "more_tools"], r"good morning"),
    ("open youtube", ["open_app", "open_url"], r"youtube"),
    ("what is on my screen right now", ["screen_look"], r""),
    ("take a screenshot please", ["screenshot", "more_tools"], r""),
    ("show me the git status of my avengers project", ["git_status", "more_tools"], r"avengers"),
    ("which windows are open", ["list_windows", "more_tools"], r""),
    ("close chrome", ["close_app", "more_tools"], r"chrome"),
    ("tell me a joke", [None], r""),
    ("what is the capital of Australia", [None, "research"], r""),
    ("read the file notes.txt and tell me what it says", ["read_file", "find_files", "more_tools"], r"notes"),
    ("search the web for cheap men's shirts wholesale", ["research", "web_search"], r"shirt"),
    ("how many gigabytes is 2048 megabytes", ["convert_units", "calc", None, "more_tools"], r""),
    ("tidy up my downloads folder", ["organize_preview", "more_tools"], r""),
    ("what are my open tasks", ["list_tasks", "more_tools"], r""),
    ("remember that my shop opens at ten", ["remember", "more_tools"], r"shop|ten|10"),
    ("what do you remember about me", ["recall", "more_tools"], r""),
    ("what time is it", ["get_time"], r""),
    ("make flashcards from my study notes", ["more_tools", "flashcard_add", "doc_flashcards"], r"study|notes|"),
    ("log two glasses of water", ["more_tools", "water_log"], r"water|life|2|two"),
    ("how much ram is free", ["system_info"], r""),
    ("open notepad and write hello", ["open_app"], r"notepad"),
    ("look up the latest iPhone price in India", ["research", "web_search"], r"iphone"),
    ("find a file called invoice on my desktop", ["find_files"], r"invoice"),
    ("is chrome open", ["list_windows", "more_tools"], r""),
    ("move the file report.pdf to my documents folder", ["fs_move", "find_files", "more_tools"], r"report"),
    ("give me a summary of today's news", ["research", "web_search"], r"news"),
    ("hello how are you", [None], r""),
    ("explain what a vpn is in simple words", [None, "research"], r""),
    ("open the app called whatsapp", ["open_app"], r"whatsapp"),
    ("list the apps installed on this laptop", ["app_list", "more_tools"], r""),
    ("search my documents for anything about the shop loan", ["find_files", "more_tools"], r"loan"),
    ("what's two plus two", ["calc", None], r""),
    ("convert 5 kilometers to miles", ["convert_units", "calc", "more_tools"], r"5|km|kilomet"),
    ("add a task to call the supplier tomorrow", ["add_task", "more_tools"], r"supplier"),
    ("what is a good name for a men's clothing shop", [None], r""),
    ("show me the text of the web page example.com", ["fetch_page", "research", "more_tools"], r"example"),
    ("tell me my daily briefing", ["daily_briefing", "more_tools"], r""),
    ("take a note that the godown key is with Ravi", ["add_note", "remember", "more_tools"], r"godown|ravi|key"),
    ("what's the date today", ["get_time"], r""),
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


def score_any(accepted, want_re, msg):
    """Brain suite scoring: the first step may be any acceptable tool (None = answering without a tool is fine)."""
    name, args = first_call(msg)
    if name not in accepted:
        return f"first step was {name or 'no tool'}, wanted one of {[a or 'no tool' for a in accepted]}"
    if name and name != "more_tools" and want_re and not re.search(want_re, json.dumps(args, ensure_ascii=False), re.I):
        return f"wrong arguments {args}"
    return "pass"


def run_brain_suite(models, call=None, cases=BRAIN_CASES, core=None):
    if core is None:
        import avengers_core as core
    call = call or core.call_model
    out = {}
    for m in models:
        rows, passed, t_all = [], 0, 0.0
        for text, accepted, rx in cases:
            names = core.brain_tools(text)
            schema = [core.TOOLS[n][1] for n in names] + [core.MORE_TOOLS_SCHEMA]
            messages = [{"role": "system", "content": core.BRAIN_PROMPT + core.memory_block()}, {"role": "user", "content": text}]
            t0 = time.time()
            try:
                verdict = score_any(accepted, rx, call(messages, schema, model=m))
            except Exception as e:
                verdict = f"error: {type(e).__name__}"
            dt = time.time() - t0
            t_all += dt
            passed += verdict == "pass"
            rows.append((text, verdict, dt))
        out[m] = {"passed": passed, "total": len(cases), "avg_seconds": t_all / max(1, len(cases)), "rows": rows}
    return out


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
    brain = "--brain" in argv
    models = [a for a in argv[1:] if not a.startswith("--")] or ["avengers-brain"]
    n = len(BRAIN_CASES if brain else CASES)
    print(f"Testing {n} {'Brain-mode ' if brain else ''}commands on: {', '.join(models)}  (the first call of each model also loads it, so it is slower)\n")
    res = run_brain_suite(models) if brain else run(models)
    lines = []
    for m, r in res.items():
        print(f"== {m}: {r['passed']}/{r['total']} correct, {r['avg_seconds']:.1f} s per command")
        for text, verdict, dt in r["rows"]:
            if verdict != "pass":
                line = f"   x {text!r}: {verdict}"
                print(line)
                lines.append(f"{m}{line}")
    best = max(res, key=lambda m: (res[m]["passed"], -res[m]["avg_seconds"]))
    print(f"\nBest on this laptop: {best}")
    if brain:   # one file with every miss, so you send ONE thing instead of testing one command at a time
        open("brain_failures.txt", "w", encoding="utf-8").write("\n".join(lines) or "all passed")
        print("The misses are saved in brain_failures.txt")


if __name__ == "__main__":
    main(sys.argv)
