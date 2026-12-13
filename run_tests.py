"""Runs the AVENGERS tests only (not the older tests of the framework underneath).  Use:  python run_tests.py
Needs pytest once:  pip install pytest"""
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OURS = re.compile(r"avengers|lab_backend|voice_engine|from team|import team|computer_service|lab_bridge|bench_brain")

files = [str(p) for p in sorted((ROOT / "tests").glob("test_*.py")) if OURS.search(p.read_text(encoding="utf-8", errors="ignore"))]
sys.exit(subprocess.call([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", *files], cwd=ROOT))
