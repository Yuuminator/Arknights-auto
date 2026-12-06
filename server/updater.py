"""[ADD-ON] "Update" button: get the newest version of this project from GitHub.

- Version: the VERSION file in the project root (e.g. 2.0.0).
- Where updates come from: data/update.json {"repo": "owner/name"} (set in Settings), or the
  folder's git remote ("origin") if it's a git clone.
- Channel (Settings -> Updates): "stable" = the main branch (default), "testing" = the dev
  branch. Check reads VERSION from that branch. Testing builds are numbered like 2.4.0-dev.3.
  Switching channel offers that branch's version right away, even if its number is lower.
- Apply:
    git clone  -> `git pull --ff-only`
    ZIP install -> downloads the branch ZIP and copies it over the folder, keeping everything
                   personal: config/*.toml, data/, logs/, tools/, .venv/.
  Then Python packages are refreshed and the server restarts itself (start-server.ps1
  starts it again because it exits with a non-zero code).
"""
from __future__ import annotations

import io
import json
import os
import re
import shutil
import subprocess
import threading
import time
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VERSION_FILE = ROOT / "VERSION"
UPDATE_FILE = ROOT / "data" / "update.json"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
RESTART_CODE = 75        # "restart me" for start-server.ps1 (not 3: uvicorn uses 3 for "port taken")
UA = {"User-Agent": "arknights-auto-daily-updater"}

# never overwritten by an update (personal files and downloads)
KEEP_DIRS = {"data", "logs", "tools", ".venv", ".git", "models", "node_modules"}
REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")


def current_version() -> str:
    try:
        return VERSION_FILE.read_text(encoding="utf-8").strip() or "0.0.0"
    except OSError:
        return "0.0.0"


CHANNELS = {"stable": ("main", "master"), "testing": ("dev",)}


def _vtuple(v: str) -> tuple:
    """Sortable version: 2.4.0-dev.3 < 2.4.0 (a testing build comes before its release)."""
    nums = [int(x) for x in re.findall(r"\d+", v.split("-")[0])[:3]]
    nums += [0] * (3 - len(nums))
    m = re.search(r"-dev\.?(\d*)", v)
    return (*nums, 0, int(m.group(1) or 0)) if m else (*nums, 1, 0)


def _cfg() -> dict:
    try:
        d = json.loads(UPDATE_FILE.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _save_cfg(**changes) -> None:
    d = {**_cfg(), **changes}
    UPDATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    UPDATE_FILE.write_text(json.dumps(d), encoding="utf-8")


def channel() -> str:
    c = _cfg().get("channel")
    return c if c in CHANNELS else "stable"


def set_channel(c: str) -> None:
    if c not in CHANNELS:
        raise ValueError("The channel is stable or testing.")
    _save_cfg(channel=c)


def installed_branch() -> str:
    """The branch this folder came from: the git branch in a clone, else what the last update
    installed (setup-file installs start on main)."""
    if (ROOT / ".git").exists():
        try:
            b = _git("rev-parse", "--abbrev-ref", "HEAD", timeout=10).stdout.strip()
            if b and b != "HEAD":
                return b
        except (OSError, subprocess.SubprocessError):
            pass
    return _cfg().get("branch") or "main"


def _git(*args: str, timeout: float = 60) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True,
                          timeout=timeout, creationflags=NO_WINDOW)


def _git_remote() -> str | None:
    if not (ROOT / ".git").exists():
        return None
    try:
        url = _git("remote", "get-url", "origin", timeout=10).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None
    m = re.search(r"github\.com[:/]+([^/]+/[^/]+?)(?:\.git)?/?$", url)
    return m.group(1) if m else None


def repo() -> str | None:
    r = _cfg().get("repo")
    if r and REPO_RE.match(r):
        return r
    r = _git_remote()
    if r:
        return r
    try:     # put in the folder by the setup file (build-installer.ps1)
        r = (ROOT / "UPDATE_REPO").read_text(encoding="utf-8").strip()
        return r if REPO_RE.match(r) else None
    except OSError:
        return None


def set_repo(r: str) -> None:
    r = (r or "").strip()
    r = re.sub(r"^https?://github\.com/", "", r).removesuffix(".git").strip("/")
    if r and not REPO_RE.match(r):
        raise ValueError("Use the form owner/name, e.g. yourname/arknights-auto-daily.")
    _save_cfg(repo=r)


def _get(url: str, timeout: float = 20) -> bytes:
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def _reachable(r: str) -> bool:
    """The repository itself can be seen (public): its main branch answers."""
    try:
        _get(f"https://raw.githubusercontent.com/{r}/main/VERSION", timeout=10)
        return True
    except Exception:
        return False


def check() -> dict:
    cur = current_version()
    r = repo()
    if not r:
        return {"current": cur, "available": False, "repo": None,
                "message": "Set the GitHub repository in Settings to get updates."}
    last_err = None
    ch = channel()
    here = installed_branch()
    for branch in CHANNELS[ch]:
        try:
            latest = _get(f"https://raw.githubusercontent.com/{r}/{branch}/VERSION").decode().strip()
        except Exception as e:  # 404 on one branch, offline, ...
            last_err = e
            continue
        switching = here not in CHANNELS[ch]       # e.g. on stable, but Testing was picked
        avail = switching or _vtuple(latest) > _vtuple(cur)
        name = "Testing" if ch == "testing" else "Stable"
        msg = (f"Switch to {name}: version {latest}." if switching
               else f"Version {latest} is available." if avail
               else f"You're on the latest {name.lower()} version ({cur}).")
        return {"current": cur, "latest": latest, "available": avail, "repo": r, "branch": branch,
                "channel": ch, "installed_branch": here, "switching": switching, "message": msg}
    if ch == "testing" and "404" in str(last_err) and _reachable(r):
        return {"current": cur, "available": False, "repo": r, "channel": ch,
                "message": f"{r} has no testing (dev) branch right now."}
    if "404" in str(last_err):
        msg = (f"Can't see {r} on GitHub - it's private, renamed or gone. Updates only work while the "
               "repository is public.")
    else:
        msg = f"Couldn't reach GitHub to check for updates. Check your internet connection. ({last_err})"
    return {"current": cur, "available": False, "repo": r, "message": msg}


def _safe_members(z: zipfile.ZipFile, dest: Path):
    for m in z.infolist():
        target = (dest / m.filename).resolve()
        if not str(target).startswith(str(dest.resolve())):
            raise RuntimeError(f"unsafe path in the update: {m.filename}")
        yield m


def _keep(rel: Path) -> bool:
    if not rel.parts:
        return False
    if rel.parts[0] in KEEP_DIRS or "node_modules" in rel.parts or "target" in rel.parts[:3]:
        return True
    # personal settings: config/**/*.toml except the *.example.toml templates
    if rel.parts[0] == "config" and rel.suffix == ".toml" and not rel.name.endswith(".example.toml"):
        return True
    return False


def _apply_zip(r: str, branch: str) -> int:
    data = _get(f"https://codeload.github.com/{r}/zip/refs/heads/{branch}", timeout=120)
    work = ROOT / "tools" / "downloads" / "update"
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        z.extractall(work, members=list(_safe_members(z, work)))
    tops = [p for p in work.iterdir() if p.is_dir()]
    if len(tops) != 1:
        raise RuntimeError("unexpected ZIP layout")
    src = tops[0]
    # the built interface gets new file names every build: drop the old ones instead of piling up
    if (src / "server" / "web" / "assets").is_dir():
        shutil.rmtree(ROOT / "server" / "web" / "assets", ignore_errors=True)
    n = 0
    for f in src.rglob("*"):
        if not f.is_file():
            continue
        rel = f.relative_to(src)
        if _keep(rel):
            continue
        dst = ROOT / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(f, dst)
        n += 1
    shutil.rmtree(work, ignore_errors=True)
    return n


def _refresh_packages() -> str:
    """Install what requirements.txt lists. Returns "" if fine, else the error."""
    uv = ROOT / "tools" / "uv" / "uv.exe"
    py = ROOT / ".venv" / "Scripts" / "python.exe"
    if not (uv.exists() and py.exists()):
        return "uv or the app's Python is missing - run Install.bat"
    env = {**os.environ, "UV_CACHE_DIR": str(ROOT / "tools" / "uv-cache"), "UV_NO_MODIFY_PATH": "1"}
    try:
        p = subprocess.run([str(uv), "pip", "install", "--python", str(py), "-r", str(ROOT / "requirements.txt")],
                           cwd=ROOT, capture_output=True, text=True, timeout=600, env=env, creationflags=NO_WINDOW)
    except Exception as e:
        return str(e)
    return "" if p.returncode == 0 else (p.stderr or p.stdout).strip()[-400:]


def missing_packages() -> list[str]:
    """requirements.txt entries that can't be imported (pip name -> import name where they differ)."""
    import importlib.util
    names = {"pillow": "PIL"}
    out = []
    for line in (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines():
        pkg = re.split(r"[<>=\[ ;#]", line.strip())[0]
        if not pkg or line.lstrip().startswith("#"):
            continue
        mod = names.get(pkg.lower(), pkg.replace("-", "_"))
        if importlib.util.find_spec(mod) is None:
            out.append(pkg)
    return out


def ensure_packages(say) -> None:
    """At start: install packages an update added but that didn't get installed (in the background)."""
    miss = missing_packages()
    if not miss:
        return
    say(f"Installing missing packages: {', '.join(miss)}...", "WARN")

    def work():
        err = _refresh_packages()
        if err:
            say(f"Couldn't install {', '.join(miss)}: {err}", "ERROR")
        elif missing_packages():
            say(f"Still missing after install: {', '.join(missing_packages())}. Run Install.bat.", "ERROR")
        else:
            say("Packages installed. Restarting the panel so they load...")
            restart_soon(2)
    threading.Thread(target=work, daemon=True, name="ensure-packages").start()


def _unlock_exes() -> list[tuple[Path, Path]]:
    """Windows locks a running .exe (the desktop app), but allows renaming it. Move them
    aside so the update can write the new one; leftovers are removed on the next start."""
    moved = []
    for p in ROOT.glob("*.exe"):
        old = p.with_name(p.name + ".old")
        try:
            if old.exists():
                old.unlink()
            p.rename(old)
            moved.append((p, old))
        except OSError:
            pass
    return moved


def cleanup_old_exes() -> None:
    for p in ROOT.glob("*.exe.old"):
        try:
            p.unlink()
        except OSError:
            pass          # still running; next time


def apply() -> dict:
    info = check()
    if not info.get("repo"):
        raise RuntimeError(info["message"])
    if not info.get("available"):
        return {"updated": False, "message": info["message"]}
    branch = info.get("branch", "main")
    moved = _unlock_exes()
    try:
        if (ROOT / ".git").exists() and _git_remote():
            if installed_branch() != branch:           # channel switch in a git clone
                for cmd in (("fetch", "origin", branch), ("switch", branch)):
                    p = _git(*cmd, timeout=300)
                    if p.returncode != 0:
                        raise RuntimeError(f"git {cmd[0]} failed: {(p.stderr or p.stdout).strip()[:300]}")
            p = _git("pull", "--ff-only", "origin", branch, timeout=300)
            if p.returncode != 0:
                raise RuntimeError(f"git pull failed: {(p.stderr or p.stdout).strip()[:300]}")
            how = "git pull"
        else:
            how = f"{_apply_zip(info['repo'], branch)} files"
    finally:
        for exe, old in moved:          # the update had no new exe (or failed): put it back
            if not exe.exists():
                try:
                    old.rename(exe)
                except OSError:
                    pass
    _save_cfg(branch=branch)
    err = _refresh_packages()
    restart_soon()
    if err:
        return {"updated": True, "version": info["latest"],
                "message": f"Updated to {info['latest']} ({how}), but installing packages failed: {err}. "
                           "The panel retries when it starts."}
    return {"updated": True, "version": info["latest"],
            "message": f"Updated to {info['latest']} ({how}). Restarting…"}


STARTED_STAMP = ""        # code_stamp() when this panel started (the window reloads when it changes)


def code_stamp() -> str:
    """What the panel's code is right now: the version plus the git commit (if it's a clone).
    Changes when the files are updated from outside the panel (git pull, the setup file)."""
    stamp = current_version()
    if (ROOT / ".git").exists():
        try:
            p = _git("rev-parse", "HEAD", timeout=15)
            if p.returncode == 0:
                stamp += "@" + p.stdout.strip()
        except Exception:
            pass
    return stamp


def watch_for_updates(busy, say, every: float = 30) -> threading.Thread:
    """[ADD-ON] Restart the panel when its code was updated (git pull, setup file, Update
    button), so the new version always runs. Waits until no job is running."""
    global STARTED_STAMP
    start = STARTED_STAMP = code_stamp()

    def loop():
        told, prev = False, start
        while True:
            time.sleep(every)
            try:
                now = code_stamp()
                settled = now == prev     # same as last check: the pull/commit is finished
                prev = now
                if now == start or not settled:
                    continue
                if busy():
                    if not told:
                        say(f"Update found ({current_version()}). The panel restarts when the current job is done.")
                        told = True
                    continue
                say(f"Updated to {current_version()}. Restarting the panel...")
                restart_soon(1)
                return
            except Exception:
                pass
    t = threading.Thread(target=loop, daemon=True, name="update-watch")
    t.start()
    return t


def restart_soon(delay: float = 1.5, code: int = RESTART_CODE) -> None:
    """Exit after the HTTP reply is sent. start-server.ps1 starts the server again for any
    non-zero exit code; exit code 0 means 'stop'."""
    threading.Thread(target=lambda: (time.sleep(delay), os._exit(code)), daemon=True).start()
