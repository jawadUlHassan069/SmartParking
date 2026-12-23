"""
SmartPark - start everything with one command.

Windows: double-click start.bat
Anywhere: python run.py        (Python 3.13)

The first run sets the project up, which needs internet: it creates the Python
environment, installs packages, creates backend/.env, loads the dataset and
builds the website. Later runs skip whatever is already done and work offline.

One server then runs at http://127.0.0.1:8000 and serves both the website and
the API. Press Ctrl+C to stop it.
"""

import csv
import hashlib
import os
import secrets
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BACKEND = ROOT / "backend"
FRONTEND = ROOT / "frontend"
DIST = FRONTEND / "dist"
VENV = BACKEND / "venv"
PYTHON = VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")

PORT = 8000
URL = f"http://127.0.0.1:{PORT}"


def say(text):
    print(f"[SmartPark] {text}", flush=True)


def stop(text):
    say(text)
    sys.exit(1)


def run(command, folder, failed):
    if subprocess.run([str(part) for part in command], cwd=folder).returncode != 0:
        stop(failed)


def prepare_python():
    """Create the environment, or rebuild one copied from another computer."""
    try:
        works = subprocess.run([str(PYTHON), "-c", ""], capture_output=True).returncode == 0
    except OSError:
        works = False
    if not works:
        say("Creating the Python environment")
        run([sys.executable, "-m", "venv", "--clear", VENV], BACKEND,
            "Could not create the Python environment.")

    requirements = BACKEND / "requirements.txt"
    wanted = hashlib.sha256(requirements.read_bytes()).hexdigest()
    done = VENV / "installed.txt"
    if not done.exists() or done.read_text() != wanted:
        say("Installing Python packages. The first time takes a few minutes")
        run([PYTHON, "-m", "pip", "install", "--disable-pip-version-check",
             "-r", requirements], BACKEND,
            "Could not install the packages. Check the internet connection and try again.")
        done.write_text(wanted)


def prepare_env():
    env = BACKEND / ".env"
    text = env.read_text(encoding="utf-8") if env.exists() else ""
    if not any(line.strip().startswith("SECRET_KEY=") for line in text.splitlines()):
        say("Creating a secret key in backend/.env")
        if text and not text.endswith("\n"):
            text += "\n"
        env.write_text(f"{text}SECRET_KEY={secrets.token_hex(32)}\n", encoding="utf-8")


def prepare_data():
    dataset = BACKEND / "data" / "dataset.csv"
    if not (BACKEND / "data" / "smartpark_model.joblib").exists():
        say("No trained model in backend/data. Forecasts will use a straight line")
    if not dataset.exists():
        say("No dataset.csv in backend/data. The car parks page needs it")
        return

    with dataset.open(newline="", encoding="utf-8") as file:
        expected = len({row["SystemCodeNumber"] for row in csv.DictReader(file)})

    count = subprocess.run(
        [str(PYTHON), "-c",
         "from db import SessionLocal, create_all_tables\n"
         "from models import ParkingFacility\n"
         "create_all_tables()\n"
         "print(SessionLocal().query(ParkingFacility).count())"],
        cwd=BACKEND, capture_output=True, text=True)
    if count.returncode != 0:
        print(count.stderr)
        stop("Could not open the database. Check DATABASE_URL in backend/.env.")

    if int(count.stdout.split()[-1]) < expected:
        say("Loading the dataset")
        run([PYTHON, "load_data.py"], BACKEND, "Could not load the dataset.")


def website_is_current():
    page = DIST / "index.html"
    if not page.exists():
        return False
    sources = [FRONTEND / name for name in ("index.html", "package-lock.json", "vite.config.js")]
    for folder in ("src", "public"):
        sources += [path for path in (FRONTEND / folder).rglob("*") if path.is_file()]
    return max(path.stat().st_mtime for path in sources) <= page.stat().st_mtime


def prepare_website():
    if website_is_current():
        return
    npm = shutil.which("npm")
    if npm is None:
        if (DIST / "index.html").exists():
            say("Node.js is not installed, so the website may miss the latest changes")
            return
        stop("Install Node.js from https://nodejs.org, then run this again.")

    installed = FRONTEND / "node_modules" / ".package-lock.json"
    lock = FRONTEND / "package-lock.json"
    if not installed.exists() or installed.stat().st_mtime < lock.stat().st_mtime:
        say("Installing website packages")
        run([npm, "ci", "--no-audit", "--no-fund"], FRONTEND,
            "Could not install the website packages. Check the internet connection and try again.")
    say("Building the website")
    run([npm, "run", "build"], FRONTEND, "Could not build the website.")


def answer():
    """What is on our port: 'smartpark', 'other' or None."""
    try:
        with urllib.request.urlopen(URL, timeout=2) as reply:
            return "smartpark" if b"<title>SmartPark</title>" in reply.read() else "other"
    except urllib.error.HTTPError:
        return "other"
    except OSError:
        return None


def open_when_ready():
    for _ in range(120):
        if answer() == "smartpark":
            say(f"Running at {URL}. Press Ctrl+C here to stop")
            if "--no-browser" not in sys.argv:
                webbrowser.open(URL)
            return
        time.sleep(0.5)


def main():
    if sys.version_info[:2] != (3, 13):
        stop(f"This needs Python 3.13, and this is {sys.version.split()[0]}.")

    running = answer()
    if running == "smartpark":
        say(f"Already running at {URL}")
        if "--no-browser" not in sys.argv:
            webbrowser.open(URL)
        return
    if running == "other":
        stop(f"Another program is using port {PORT}. If it is an older SmartPark "
             "terminal, press Ctrl+C there, then run this again.")

    prepare_python()
    prepare_env()
    prepare_data()
    prepare_website()

    say("Starting")
    threading.Thread(target=open_when_ready, daemon=True).start()
    try:
        code = subprocess.run(
            [str(PYTHON), "-m", "uvicorn", "main:app",
             "--port", str(PORT), "--log-level", "warning"], cwd=BACKEND).returncode
    except KeyboardInterrupt:
        code = 0
        say("Stopped")
    sys.exit(code)


if __name__ == "__main__":
    main()
