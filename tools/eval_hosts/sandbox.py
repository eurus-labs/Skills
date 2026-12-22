"""Sandbox-path helpers and interpreter discovery shared by eval hosts and the runner."""

import json
import os
import shutil
import site
import subprocess
import sys
import tempfile

SANDBOX_READ = []   # the real paths of the --sandbox-read folders of this invocation
PYTHON_USABLE = {}  # candidate interpreter path -> whether it can be run, asked once per invocation
PYTHON_QUERY = {}   # interpreter path -> [user site-packages, prefix, base prefix], asked once per invocation


def os_family():
    """`windows`, `mac` or `linux` (any other POSIX system counts as Linux)."""
    if os.name == "nt":
        return "windows"
    return "mac" if sys.platform == "darwin" else "linux"


def user_site_packages():
    """The Python user site-packages when it exists: skills such as workflow-slides-blocks import python-pptx there."""
    try:
        path = site.getusersitepackages()
    except Exception:
        return None
    return os.path.realpath(path) if isinstance(path, str) and os.path.isdir(path) else None


def agent_python():
    """The interpreter the agent's Bash will run: the first of `python3`, `python` on PATH that can be run, or None.
    A candidate counts only when `-c` with a trivial query exits 0 within a timeout (no shell); one that cannot be
    run, such as the Microsoft Store `python3` stub on Windows, is skipped for the next. Each candidate is tried once
    per invocation (`PYTHON_USABLE`)."""
    for name in ("python3", "python"):
        found = shutil.which(name)
        if not found:
            continue
        if found not in PYTHON_USABLE:
            try:
                done = subprocess.run([found, "-c", "import sys"], capture_output=True, text=True, timeout=15)
                PYTHON_USABLE[found] = done.returncode == 0
            except (OSError, subprocess.SubprocessError):
                PYTHON_USABLE[found] = False
        if PYTHON_USABLE[found]:
            return found
    return None


def python_prefixes():
    """`site.getusersitepackages()`, `sys.prefix` and `sys.base_prefix` of the agent's interpreter, asked once per
    invocation with one subprocess (no shell, with a timeout). Any failure gives an empty list: those entries are
    left out and it is not an error by itself."""
    python = agent_python()
    if not python:
        return []
    if python not in PYTHON_QUERY:
        code = "import json, site, sys; print(json.dumps([site.getusersitepackages(), sys.prefix, sys.base_prefix]))"
        try:
            done = subprocess.run([python, "-c", code], capture_output=True, text=True, timeout=15)
            found = json.loads(done.stdout.strip().splitlines()[-1]) if done.returncode == 0 else []
            PYTHON_QUERY[python] = [p for p in found if isinstance(p, str) and p]
        except (OSError, subprocess.SubprocessError, ValueError, IndexError):
            PYTHON_QUERY[python] = []
    return PYTHON_QUERY[python]


def home_folder():
    return os.path.realpath(os.path.expanduser("~"))


def is_home_or_parent(path, home=None):
    """True for the home folder itself or a folder that contains it."""
    home = home or home_folder()
    return home == path or home.startswith(path.rstrip(os.sep) + os.sep)


def keep_readable(paths):
    """Real paths of the existing folders in `paths`, in order, without repeats, and never the home folder itself or a
    folder that contains it."""
    home, kept = home_folder(), []
    for path in paths:
        if not path or not os.path.isdir(path):
            continue
        real = os.path.realpath(path)
        if real not in kept and not is_home_or_parent(real, home):
            kept.append(real)
    return kept


def path_folders_under_home():
    """The folders on PATH that exist and lie strictly below the home folder (`~/.local/bin`, an nvm `bin`)."""
    home = home_folder()
    folders = []
    for entry in os.environ.get("PATH", "").split(os.pathsep):
        if entry and os.path.isdir(entry):
            real = os.path.realpath(entry)
            if real.startswith(home + os.sep):
                folders.append(real)
    return folders


_ORIGINALS = {
    "os_family": os_family,
    "user_site_packages": user_site_packages,
    "python_prefixes": python_prefixes,
    "path_folders_under_home": path_folders_under_home,
}


def _resolve(name):
    """Return the active callable for `name`, honouring monkeypatches on `run_eval` as well as on this module."""
    for mod_name in ("run_eval", "tools.run_eval"):
        mod = sys.modules.get(mod_name)
        if mod is not None:
            val = getattr(mod, name, None)
            if val is not None and val is not _ORIGINALS.get(name):
                return val
    return globals()[name]


def current_os_family():
    return _resolve("os_family")()


def sandbox_read_roots():
    """What Bash may read inside the denied home folder besides the workspace: the runner's own user site-packages,
    the agent interpreter's user site-packages, `sys.prefix` and `sys.base_prefix`, the PATH folders below home and the
    `--sandbox-read` folders (plan 49). Whole tool roots such as `~/.local` are never opened."""
    return keep_readable([_resolve("user_site_packages")()] + _resolve("python_prefixes")() +
                         _resolve("path_folders_under_home")() + SANDBOX_READ)


def shared_read_denials():
    """The shared places the sandbox leaves readable by default and a run must not read: the home folder, the system
    temp folder (other runs' workspaces and other apps' files live there) and the mounted drives (`/mnt` and `/media`
    on Linux, where WSL mounts the Windows drives; `/Volumes` on macOS). Only paths that exist are listed, because
    it is not known whether the sandbox tolerates a missing one."""
    extra = {"linux": ["/mnt", "/media"], "mac": ["/Volumes"]}.get(current_os_family(), [])
    paths = [os.path.realpath(tempfile.gettempdir())] + extra
    return ["~/"] + [p for p in dict.fromkeys(paths) if os.path.isdir(p)]
