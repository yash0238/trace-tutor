"""
Launcher for TRACE-Tutor that ensures proper paths.

Workaround: on Python 3.13.17 the C accelerator `_asyncio` crashes the
interpreter (access violation in asyncio.current_task) once torch / sklearn
native extensions are loaded. Blocking `_asyncio` makes asyncio fall back to
its pure-Python implementation, which works. Streamlit is run in-process so
the workaround applies to it.
"""
import os
import sys
from pathlib import Path

sys.modules["_asyncio"] = None  # must happen before anything imports asyncio

# A Windows console may use cp1252; never let an emoji in a log line crash a lesson.
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

ROOT = Path(__file__).parent
src_path = ROOT / "src"
sys.path.insert(0, str(src_path))
os.environ["PYTHONPATH"] = str(src_path)

from streamlit.web import cli as stcli  # noqa: E402

port = os.environ.get("TRACE_TUTOR_PORT", "8501")
sys.argv = [
    "streamlit", "run", str(ROOT / "app_smart.py"),
    f"--server.port={port}",
    "--server.headless=false",  # opens the browser; pass --server.headless=true to override
    *sys.argv[1:],
]
sys.exit(stcli.main())
