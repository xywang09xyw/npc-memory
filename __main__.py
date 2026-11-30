"""Install this NPC Memory release into an existing WSL project and launch it."""

import argparse
import os
import shutil
import sqlite3
import subprocess
import sys
from contextlib import closing
from datetime import datetime
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory, mkdtemp
from zipfile import ZipFile

FILES = ("npc_storage.py", "npc_system.py", "npc_excel.py", "npc_import_dialogs.py",
         "window_demo.py", "test_npc_system.py", "README_VSCode.md")
DATABASE = "npc_memory.sqlite3"
OLD_SAMPLE_NAME = "NPC_Import_Template.xlsx"
OLD_SAMPLE_SHA256 = "e0836090c90203e426cecf2662651cd0fe0f4a19515d72a09185632fe876815d"


def is_project(folder):
    return all((folder / name).is_file() for name in ("window_demo.py", "npc_system.py"))


def is_original_sample(path):
    try:
        return (not path.is_symlink() and path.is_file() and path.stat().st_size == 4013
                and sha256(path.read_bytes()).hexdigest() == OLD_SAMPLE_SHA256)
    except FileNotFoundError:
        return False


def excel_interpreter(project):
    project_python = project / ".venv" / "bin" / "python"
    python = project_python if project_python.is_file() else Path(sys.executable)
    check = subprocess.run([str(python), "-c", "import openpyxl, xlrd"], capture_output=True)
    if check.returncode == 0:
        return python
    if not project_python.is_file() and sys.prefix == sys.base_prefix:
        subprocess.run([str(python), "-m", "venv", "--system-site-packages", str(project / ".venv")], check=True)
        python = project_python
    with TemporaryDirectory(prefix="npc-excel-") as wheels, ZipFile(sys.argv[0]) as bundle:
        for item in bundle.namelist():
            if item.startswith("wheels/") and item.endswith(".whl"):
                (Path(wheels) / Path(item).name).write_bytes(bundle.read(item))
        subprocess.run([str(python), "-m", "pip", "--isolated", "--disable-pip-version-check",
                        "install", "--no-input", "--no-index", "--find-links", wheels, "openpyxl", "xlrd"],
                       check=True)
    subprocess.run([str(python), "-c", "import openpyxl, xlrd"], check=True)
    return python


def install(project, state):
    with ZipFile(sys.argv[0]) as bundle:
        release = {name: bundle.read(name) for name in FILES}
    for name, contents in release.items():
        if name.endswith(".py"):
            compile(contents, str(project / name), "exec")

    changed = []
    for name, contents in release.items():
        current = project / name
        if not current.is_file() or current.read_bytes() != contents:
            changed.append(name)
    old_sample = project / OLD_SAMPLE_NAME
    if not changed and not is_original_sample(old_sample):
        print("Project already has Control panel v2.2.", flush=True)
        return

    backups = state / "backups"
    backups.mkdir(exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-")
    backup = Path(mkdtemp(prefix=stamp, dir=backups))
    print(f"Backup: {backup}", flush=True)
    for name in FILES:
        src = project / name
        if src.is_file():
            shutil.copy2(src, backup / name)
    db = project / DATABASE
    if db.is_file():
        with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as src, \
             closing(sqlite3.connect(backup / DATABASE)) as dst:
            src.backup(dst)

    with TemporaryDirectory(prefix=".npc-update-", dir=project) as staging:
        staging = Path(staging)
        for name in changed:
            target = project / name
            path = staging / name
            path.write_bytes(release[name])
            if target.is_file():
                shutil.copymode(target, path)
        installed = []
        try:
            for name in changed:
                os.replace(staging / name, project / name)
                installed.append(name)
            for name, contents in release.items():
                if (project / name).read_bytes() != contents:
                    raise OSError(f"Installed file did not match the release: {name}")
            if is_original_sample(old_sample):
                shutil.move(str(old_sample), str(backup / old_sample.name))
        except BaseException:
            for name in reversed(installed):
                original = backup / name
                if original.is_file():
                    shutil.copy2(original, staging / name)
                    os.replace(staging / name, project / name)
                else:
                    (project / name).unlink(missing_ok=True)
            raise
    print("Installed Control panel v2.2.", flush=True)


def main():
    import fcntl  # WSL/Linux directory update lock

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", nargs="?", type=Path, help="existing npc-memory project folder")
    parser.add_argument("--install-only", action="store_true", help="update files without opening the game")
    args = parser.parse_args()
    project = (args.project or Path.cwd()).resolve()
    if args.project is None and not is_project(project):
        project = Path(sys.argv[0]).resolve().parent
    if not is_project(project):
        parser.exit(2, "Open the npc-memory project terminal or pass its folder as an argument.\n")
    state = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state") / "npc-memory"
    state.mkdir(parents=True, exist_ok=True)
    with (state / "update.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        python = excel_interpreter(project)
        install(project, state)
    print(f"Project: {project}\nSQLite database: {project / DATABASE}", flush=True)
    if not args.install_only:
        os.chdir(project)
        os.execv(str(python), [str(python), str(project / "window_demo.py")])


if __name__ == "__main__":
    try:
        main()
    except (OSError, sqlite3.Error, subprocess.CalledProcessError) as exc:
        raise SystemExit(f"Update failed: {exc}") from None
