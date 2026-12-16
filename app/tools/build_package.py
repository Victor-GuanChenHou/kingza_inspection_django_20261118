"""Build the delivery zip for IT: app source + offline wheels.

    python tools/build_package.py      ->  dist/kingza_inspection_django_YYYYMMDD.zip

Also refreshes frontend/ from ../worker/public (the front end is shared with
the Cloudflare trial version).
"""
import datetime as dt
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SHARED_FRONTEND = ROOT.parent / "worker" / "public"
WHEELS = ROOT / "wheels"
DIST = ROOT / "dist"

# Never ship secrets, local data or build output
EXCLUDE_DIRS = {".venv", "__pycache__", "data", "staticfiles", "wheels", "dist", ".git"}
EXCLUDE_FILES = {".env"}
TEXT_SUFFIXES = {".py", ".html", ".js", ".md", ".txt", ".conf", ".service", ".example", ".gitignore", ".css"}


def sync_frontend():
    if SHARED_FRONTEND.is_dir():
        shutil.rmtree(ROOT / "frontend", ignore_errors=True)
        shutil.copytree(SHARED_FRONTEND, ROOT / "frontend")
        print("frontend/ synced from", SHARED_FRONTEND)


def download_wheels():
    shutil.rmtree(WHEELS, ignore_errors=True)
    target = ["-d", str(WHEELS), "--only-binary=:all:", "--platform", "manylinux2014_x86_64",
              "--python-version", "3.10", "--implementation", "py"]
    pip = [sys.executable, "-m", "pip", "download", "-q"]
    subprocess.run(pip + ["-r", str(ROOT / "requirements.txt")] + target, check=True)
    # pip evaluates environment markers against *this* Python, so add what a
    # Linux / Python 3.10 server needs and drop the Windows-only package
    subprocess.run(pip + ["typing_extensions>=4"] + target, check=True)
    for wheel in WHEELS.glob("tzdata-*.whl"):
        wheel.unlink()
    print("wheels:", ", ".join(p.name for p in sorted(WHEELS.glob("*.whl"))))


def files_to_ship():
    for path in sorted(ROOT.rglob("*")):
        rel = path.relative_to(ROOT)
        if path.is_file() and not (set(rel.parts) & EXCLUDE_DIRS) and path.name not in EXCLUDE_FILES:
            yield path, rel


def build_zip():
    DIST.mkdir(exist_ok=True)
    out = DIST / f"kingza_inspection_django_{dt.date.today():%Y%m%d}.zip"
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for path, rel in files_to_ship():
            data = path.read_bytes()
            if (path.suffix in TEXT_SUFFIXES or path.name.startswith(".")) and "vendor" not in rel.parts:
                data = data.replace(b"\r\n", b"\n")  # Linux line endings
            z.writestr(f"app/{rel.as_posix()}", data)
        for wheel in sorted(WHEELS.glob("*.whl")):
            z.write(wheel, f"wheels/{wheel.name}")
    print("built", out, f"({out.stat().st_size / 1048576:.1f} MB)")
    return out


if __name__ == "__main__":
    sync_frontend()
    download_wheels()
    build_zip()
