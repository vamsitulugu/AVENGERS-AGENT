r"""Run once from the avengers folder:  .\.venv\Scripts\python.exe fix_names.py
Makes 'hi widow', 'hi spidey', 'hi natasha', 'hi tony' reach the right hero."""
import io
p = "avengers_core.py"
s = io.open(p, encoding="utf-8").read()
old = '"hulk": "HULK", "blackwidow": "BLACK_WIDOW"}'
new = ('"hulk": "HULK", "blackwidow": "BLACK_WIDOW",\n'
       '                "widow": "BLACK_WIDOW", "natasha": "BLACK_WIDOW", "spidey": "SPIDER_MAN", "tony": "IRON_MAN"}')
if '"natasha": "BLACK_WIDOW", "spidey"' in s:
    print("Already fixed.")
elif old not in s:
    print("Could not find the line; nothing changed.")
else:
    io.open(p, "w", encoding="utf-8", newline="").write(s.replace(old, new, 1))
    print("Fixed. Restart the Avengers window.")
