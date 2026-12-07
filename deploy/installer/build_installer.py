"""Build "ESSA Server Setup.exe": ESSA for a client's server PC with no source code.

    backend\\.venv\\Scripts\\python.exe deploy\\installer\\build_installer.py

What goes into the installer (C:\\Program Files\\ESSA on the client):
  - ESSA, the Store/POS app, the migration and the server/backup tools as
    compiled .pyc files only — every .py is compiled and then left out;
  - the screens, already built (frontend\\dist);
  - its own Python runtime + every package ESSA needs, placed where run.bat and
    the deploy\\*.bat helpers already look for it (backend\\.venv\\Scripts), so
    nothing has to be installed on the client and the existing start-up, setup,
    repair and backup paths work unchanged;
  - ESSA.exe (the desktop app) for the server PC itself.

Steps: stage -> compile -> strip source -> patch the .bat helpers to run .pyc ->
Inno Setup (ISCC) -> dist\\ESSA Server Setup.exe.
"""
from __future__ import annotations

import compileall
import os
import re
import shutil
import subprocess
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
HERE = os.path.dirname(os.path.abspath(__file__))
STAGE = os.path.join(HERE, "build", "ESSA")
VENV_SITE = os.path.join(ROOT, "backend", ".venv", "Lib", "site-packages")
ISCC_CANDIDATES = [
    os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "Inno Setup 6", "ISCC.exe"),
    r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe",
    r"C:\Program Files\Inno Setup 6\ISCC.exe",
]

# ---- what of the project ships (as the client package did) -------------------
KEEP_TOP = ("backend/", "migration/", "Textile Retail Shop/", "deploy/", "run.bat", ".env.example")
DROP = [
    r"(^|/)test_[^/]*\.py$", r"_test\.py$", r"^backend/tools/", r"^backend/tests?/",
    r"^deploy/server/owners-before-adopt-", r"\.log$",
    r"^deploy/desktop/(?!essa_desktop\.py$)", r"^deploy/nginx/", r"^deploy/installer/",
    r"^Textile Retail Shop/(Start Textile Shop\.command|start\.sh|start\.bat)$",
    r"(^|/)\.gitignore$", r"\.md$", r"(^|/)README", r"^migration/tqa/load_json\.bat$",
]
SECRET = re.compile(r"(^|/)\.env($|\.(?!example))|\.db($|-)|\.venv|__pycache__|db_connections\.json"
                    r"|settings\.json$|/uploads/(?!\.gitkeep)")

# stdlib folders the server never needs
STDLIB_SKIP = {"test", "idlelib", "ensurepip", "lib2to3", "turtledemo", "site-packages", "__pycache__",
               "pydoc_data", "venv"}


def log(msg: str) -> None:
    print(msg, flush=True)


def project_files() -> list[str]:
    out = subprocess.run(["git", "ls-files", "--cached", "--others", "--exclude-standard"],
                         cwd=ROOT, capture_output=True, text=True, check=True).stdout.splitlines()
    files = [f for f in out if f.startswith(KEEP_TOP) and not any(re.search(p, f) for p in DROP)
             and os.path.isfile(os.path.join(ROOT, f))]
    for base, _, names in os.walk(os.path.join(ROOT, "frontend", "dist")):
        for n in names:
            files.append(os.path.relpath(os.path.join(base, n), ROOT).replace("\\", "/"))
    bad = [f for f in files if SECRET.search(f)]
    if bad:
        sys.exit(f"refusing to package secrets/local state: {bad[:5]}")
    return sorted(set(files))


def copy_project() -> None:
    files = project_files()
    for f in files:
        dst = os.path.join(STAGE, f)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copy2(os.path.join(ROOT, f), dst)
    log(f"  project: {len(files)} files")


def copy_runtime() -> None:
    """A standalone Python in backend\\.venv\\Scripts — where every helper looks."""
    base = sys.base_prefix
    rt = os.path.join(STAGE, "backend", ".venv", "Scripts")
    os.makedirs(rt, exist_ok=True)
    for n in os.listdir(base):
        p = os.path.join(base, n)
        if os.path.isfile(p) and n.lower().endswith((".exe", ".dll")):
            shutil.copy2(p, rt)
    shutil.copytree(os.path.join(base, "DLLs"), os.path.join(rt, "DLLs"))
    shutil.copytree(os.path.join(base, "tcl"), os.path.join(rt, "tcl"))      # popups in the server tools

    def skip(d, names):
        return [n for n in names if n in STDLIB_SKIP or n.endswith((".pyc",))]
    shutil.copytree(os.path.join(base, "Lib"), os.path.join(rt, "Lib"), ignore=skip)
    shutil.copytree(VENV_SITE, os.path.join(rt, "Lib", "site-packages"),
                    ignore=shutil.ignore_patterns("__pycache__", "pip", "pip-*", "PyInstaller", "pyinstaller*",
                                                  "_pyinstaller_hooks_contrib*", "altgraph*", "pefile*",
                                                  "pywin32_ctypes*"))
    log("  runtime: Python " + sys.version.split()[0])


def compile_and_strip() -> None:
    """Compile every .py of ESSA in place (legacy layout: x.pyc next to where x.py
    was, so imports and `python x.pyc` both work) and delete the source."""
    targets = [os.path.join(STAGE, d) for d in ("backend", "migration", "Textile Retail Shop", "deploy")]
    runtime = os.path.join(STAGE, "backend", ".venv")
    n = 0
    for t in targets:
        for base, dirs, names in os.walk(t):
            if os.path.commonpath([base, runtime]) == runtime:
                continue
            for name in names:
                if name.endswith(".py"):
                    src = os.path.join(base, name)
                    if not compileall.compile_file(src, legacy=True, quiet=1, optimize=0):
                        sys.exit(f"compile failed: {src}")
                    os.remove(src)
                    n += 1
    # the runtime's own stdlib/site-packages: compiled for start-up speed, source kept
    compileall.compile_dir(os.path.join(runtime, "Scripts", "Lib"), quiet=1, workers=0)
    log(f"  compiled ESSA: {n} files, no source left")
    left = [os.path.join(b, x) for t in targets for b, _, ns in os.walk(t)
            if os.path.commonpath([b, runtime]) != runtime for x in ns if x.endswith(".py")]
    if left:
        sys.exit(f"source still present: {left[:5]}")


def patch_helpers() -> None:
    """The .bat helpers name foo.py; in the package it is foo.pyc."""
    for base, _, names in os.walk(STAGE):
        if os.path.join("backend", ".venv") in base:
            continue
        for name in names:
            if not name.lower().endswith(".bat"):
                continue
            p = os.path.join(base, name)
            s = open(p, encoding="utf-8", errors="replace").read()
            t = re.sub(r'([\w\\/%~.:-]+)\.py(?=["\s])', r"\1.pyc", s)
            t = t.replace(r"app\seed.pyc", r"app\seed.pyc")
            if t != s:
                open(p, "w", encoding="utf-8", newline="").write(t)
    # setup.bat is for a source copy: the package has nothing to install.
    for junk in ("setup.bat",):
        p = os.path.join(STAGE, junk)
        if os.path.exists(p):
            os.remove(p)


def add_extras() -> None:
    shutil.copy2(os.path.join(ROOT, "deploy", "desktop", "essa.ico"), os.path.join(STAGE, "essa.ico"))
    exe = os.path.join(ROOT, "deploy", "desktop", "dist", "ESSA.exe")
    if os.path.isfile(exe):
        shutil.copy2(exe, os.path.join(STAGE, "ESSA.exe"))
    shutil.copy2(os.path.join(ROOT, "deploy", "CLIENT-INSTALL-WS2016-PG12.txt"),
                 os.path.join(STAGE, "READ-ME-FIRST.txt"))


def inno() -> str:
    iscc = next((c for c in ISCC_CANDIDATES if os.path.isfile(c)), None)
    if not iscc:
        sys.exit("Inno Setup 6 (ISCC.exe) not found")
    os.makedirs(os.path.join(HERE, "dist"), exist_ok=True)
    subprocess.run([iscc, "/Q", f"/DStage={STAGE}", f"/DOut={os.path.join(HERE, 'dist')}",
                    os.path.join(HERE, "essa_server.iss")], check=True)
    return os.path.join(HERE, "dist", "ESSA Server Setup.exe")


def main() -> int:
    if os.path.isdir(STAGE):
        shutil.rmtree(STAGE)
    os.makedirs(STAGE)
    log("staging ESSA ...")
    copy_project()
    copy_runtime()
    log("compiling ...")
    compile_and_strip()
    patch_helpers()
    add_extras()
    if "--stage-only" in sys.argv:
        log("staged at " + STAGE)
        return 0
    log("building the installer ...")
    out = inno()
    log(f"done: {out} ({os.path.getsize(out) / 1e6:.0f} MB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
