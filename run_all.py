#!/usr/bin/env python3
"""One command: python run_all.py   (creates .venv, installs deps, starts all 3 services, opens the browser)."""
import os
import shutil
import subprocess
import sys
import time
import urllib.request
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VENV = ROOT / ".venv"
VPY = VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
SERVICES = [("Knowledge Brain (Task 1)", 8001, "/health"), ("Inbox Agent (Task 2)", 8002, "/api/health"), ("Meeting to Scope (Task 3)", 8003, "/health")]


def bootstrap() -> None:
    if sys.version_info < (3, 10):
        sys.exit("Python 3.10+ is required.")
    in_venv = Path(sys.prefix).resolve() == VENV.resolve()
    if not in_venv:
        if not VPY.exists():
            print("Creating virtual environment (.venv) ...")
            subprocess.check_call([sys.executable, "-m", "venv", str(VENV)])
        marker = VENV / ".deps_ok"
        if not marker.exists() or marker.stat().st_mtime < (ROOT / "requirements.txt").stat().st_mtime:
            print("Installing Python packages (first run only) ...")
            subprocess.check_call([str(VPY), "-m", "pip", "install", "-q", "-r", str(ROOT / "requirements.txt")])
            marker.write_text("ok")
        sys.exit(subprocess.call([str(VPY), str(Path(__file__).resolve()), *sys.argv[1:]]))
    npm = shutil.which("npm")
    if not npm:
        sys.exit("Node.js 18+ (with npm) is required for Task 2. Install it from https://nodejs.org and re-run.")
    t2 = ROOT / "task2-inbox-agent"
    if not (t2 / "node_modules").exists():
        print("Installing Node packages for Task 2 (first run only) ...")
        subprocess.check_call([npm, "install", "--no-audit", "--no-fund"], cwd=t2)


def wait(port: int, path: str, tries: int = 60) -> bool:
    for _ in range(tries):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", timeout=2)
            return True
        except Exception:
            time.sleep(1)
    return False


def main() -> None:
    bootstrap()
    if not (ROOT / ".env").exists():
        shutil.copy(ROOT / ".env.example", ROOT / ".env")
        print("Created .env - add your free LLM_API_KEY there (see .env.example) for real AI answers. Running in MOCK mode until then.\n")
    py, npm = sys.executable, shutil.which("npm")
    procs = [
        subprocess.Popen([py, "-m", "uvicorn", "kb.main:app", "--app-dir", "task1-knowledge-brain", "--port", "8001", "--log-level", "warning"], cwd=ROOT),
        subprocess.Popen([npm, "start", "--silent"], cwd=ROOT / "task2-inbox-agent"),
        subprocess.Popen([py, "-m", "uvicorn", "scope.main:app", "--app-dir", "task3-meeting-to-scope", "--port", "8003", "--log-level", "warning"], cwd=ROOT),
    ]
    try:
        ok = True
        for name, port, path in SERVICES:
            up = wait(port, path)
            ok &= up
            print(f"  {'OK  ' if up else 'FAIL'} {name:28s} http://127.0.0.1:{port}")
        if not ok:
            print("A service failed to start - see messages above.")
        else:
            print("\nAll services running. Press Ctrl+C to stop.")
            if "--no-browser" not in sys.argv:
                for _, port, _ in SERVICES:
                    webbrowser.open(f"http://127.0.0.1:{port}")
        while all(p.poll() is None for p in procs):
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        for p in procs:
            p.terminate()
        for p in procs:
            try:
                p.wait(5)
            except Exception:
                p.kill()


if __name__ == "__main__":
    main()
