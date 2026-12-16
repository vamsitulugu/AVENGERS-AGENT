"""Can AVENGERS see inside WhatsApp?   python -m team.wa_check      Reads only. Prints counts, never names or messages."""
import collections

from team import messaging_plus as mp


def main():
    ui = mp.UI()
    windows = [w for w in ui.windows() if mp.WA_TITLE.match(str(w.get("title", "")).strip())]
    if not windows:
        print("No WhatsApp window found. Open web.whatsapp.com, keep that tab in front, and run this again.")
        return
    nodes = ui.tree(windows[0]["hwnd"])
    kinds = collections.Counter(n.type for n in nodes)
    edits = [n for n in nodes if n.type == "Edit"]
    print("controls seen:", len(nodes))
    print("by type:", ", ".join(f"{k} {v}" for k, v in kinds.most_common()))
    print("search box:", "yes" if any(mp.re.search(mp.SEARCH_BOX, n.name or "", mp.re.I) for n in edits) else "NO")
    print("chat rows:", sum(1 for n in nodes if n.type in ("ListItem", "DataItem", "Button", "Group") and mp.re.search(r"\d{1,2}:\d{2}|Yesterday", n.name or "")))


if __name__ == "__main__":
    main()
