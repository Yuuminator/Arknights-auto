"""Job queue that runs MAA (maa-cli) one job at a time.

Flow per job:
  [ADD-ON] start MuMu if needed -> [MAA] hot-update -> [MAA] maa run <tasks>
Output lines are parsed for progress (sanity, runs, task start/finish, drops) and
pushed to subscribers (the panel's live log WebSocket).

Subprocesses run in threads (not asyncio subprocesses) because uvicorn may use a
selector event loop on Windows, which cannot spawn asyncio subprocesses.
"""
from __future__ import annotations

import copy
import itertools
import json
import os
import re
import subprocess
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from addons.emulator.emulators import get_emulator
from addons.emulator.mumu import EmulatorError, write_maa_profile
from addons.planner.inventory import save_scan

from server import sanity as sanity_store
from server import progress

from . import core_update, events
from . import tasks as task_builders

ROOT = Path(__file__).resolve().parents[2]
TASK_DIR = ROOT / "config" / "maa" / "tasks"
PANEL_TASK = "_panel"          # written to config/maa/tasks/_panel.json (gitignored)
LOG_DIR = ROOT / "logs"
NO_WINDOW = subprocess.CREATE_NO_WINDOW

_panel_log_lock = threading.Lock()


def panel_log(event: dict) -> None:
    """Keep panel messages (not every MAA line - those are in the per-job logs) in
    logs/panel.log, so you can see later what happened while you were away."""
    if event.get("source") == "MAA" and event.get("level", "INFO") == "INFO":
        return
    try:
        LOG_DIR.mkdir(exist_ok=True)
        f = LOG_DIR / "panel.log"
        line = "{} [{}] {}: {}\n".format(
            time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(event.get("t") or time.time())),
            event.get("level", "INFO"), event.get("source", "ADD-ON"), event.get("text", ""))
        with _panel_log_lock:
            if f.exists() and f.stat().st_size > 2_000_000:
                f.replace(LOG_DIR / "panel.old.log")
            with f.open("a", encoding="utf-8") as fh:
                fh.write(line)
    except OSError:
        pass


RE_RECRUIT_RESULT = re.compile(r"RecruitResult:\s*(★+)\s*(.*)$")
RE_RECRUIT_PICK = re.compile(r"RecruitTagsSelected:\s*(.*)$")
RE_RECRUIT_SPECIAL = re.compile(r"RecruitSpecialTag:\s*(.*)$")
TOP_OPERATOR = ("Top Operator", "高级资深干员")
RECRUIT_FILE = ROOT / "data" / "recruit.json"
HISTORY_FILE = ROOT / "data" / "jobs.json"      # [ADD-ON] "Recent" survives a server restart
HISTORY_MAX = 20
# [ADD-ON] Longest a job may run before it's treated as stuck and MAA is stopped.
# A base shift normally takes 3-5 minutes; MAA can loop forever when the emulator lags
# (e.g. tapping "Collect All" thousands of times), so every job gets a limit.
TIMEOUTS = {
    "base": 25 * 60, "recruit": 45 * 60, "scan": 30 * 60, "award": 15 * 60, "mall": 20 * 60,
    "rewards": 30 * 60, "startup": 10 * 60, "close": 5 * 60, "annihilation": 90 * 60,
    "farm": 4 * 3600, "daily": 4 * 3600,
}

RE_SANITY = re.compile(r"Current sanity:\s*(\d+)\s*/\s*(\d+)")
RE_MISSION = re.compile(r"Mission started \((\d+) times?")
RE_TASK = re.compile(r"(?:INFO|WARN|ERROR)\s*\]\s+(\w+) (Start|Completed|Error)\s*$")
RE_DROPS = re.compile(r"Drops:\s*(.+)$")
RE_SCAN = re.compile(r"INFO \]\s+(Depot|OperBox): (\{.*)$")
RE_RECONNECT = re.compile(r"Reconnect (\d+) times?")
FREEZE_RECONNECTS = 3        # "Reconnect 2 times" = 3rd try in a row: MuMu isn't answering
FREEZE_SCREENCAPS = 3        # ScreencapFailed this many times: MAA can't see the game
SILENCE_LIMIT = 15 * 60      # no output at all for this long: frozen (fights log every few min)
RE_LEVEL = re.compile(r"\]?\s*\[[\d\- :]+\s+(INFO|WARN|ERROR|DEBUG|TRACE)\s*\]")


@dataclass
class Job:
    id: int
    kind: str
    label: str
    tasks: list[dict] | None
    source: str = "panel"            # panel | voice | typed
    state: str = "queued"            # queued | running | done | failed | stopped
    created: float = field(default_factory=time.time)
    started: float | None = None
    ended: float | None = None
    step: str = ""
    sanity: str | None = None
    runs: int = 0
    drops: list[str] = field(default_factory=list)
    message: str = ""
    on_done: Callable[["Job"], None] | None = field(default=None, repr=False)
    restart_emulator: bool = False   # restart the emulator first (retry after a stuck run)
    timed_out: bool = False
    timeout: int | None = None       # stuck-job limit (s); None = TIMEOUTS[kind]
    frozen: str = ""                 # why we think the emulator froze ("" = it didn't)
    warnings: list = field(default_factory=list)   # optional steps that failed (e.g. mail)
    is_retry: bool = False
    # progress, so a retry only redoes what's left
    task_state: list[str] = field(default_factory=list)   # per started MAA task: running|done|error
    task_runs: int = 0               # fights started in the current task
    task_recruits: int = 0           # recruits started in the current task
    reconnects: int = 0
    screencap_fails: int = 0
    last_output: float = 0.0

    @property
    def limit(self) -> int | None:
        return self.timeout or TIMEOUTS.get(self.kind)

    def public(self) -> dict:
        return {k: getattr(self, k) for k in
                ("id", "kind", "label", "source", "state", "created", "started", "ended",
                 "step", "sanity", "runs", "drops", "message")}


class Runner:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._ids = itertools.count(1)
        self.queue: deque[Job] = deque()
        self.current: Job | None = None
        self.finishing = False      # a job just ended; its follow-ups (on_done, closing MuMu) still run
        self.history: deque[Job] = deque(maxlen=HISTORY_MAX)
        self._past = self._load_history()          # finished jobs from before this start
        self.log: deque[dict] = deque(maxlen=400)
        self._proc: subprocess.Popen | None = None
        self._stop_requested = False
        self.emulator = None          # last emulator status (ADB address) for add-on steps
        self._subs: list[Callable[[dict], None]] = []
        self._wake = threading.Event()
        threading.Thread(target=self._worker, daemon=True, name="maa-runner").start()

    # ---------------------------------------------------------------- subscribers
    def subscribe(self, fn: Callable[[dict], None]) -> Callable[[], None]:
        with self._lock:
            self._subs.append(fn)
        return lambda: self._subs.remove(fn) if fn in self._subs else None

    def _emit(self, event: dict) -> None:
        event.setdefault("t", time.time())
        if event.get("type") == "log":
            self.log.append(event)
            panel_log(event)
        for fn in list(self._subs):
            try:
                fn(event)
            except Exception:
                pass

    def _say(self, text: str, level: str = "INFO", source: str = "ADD-ON") -> None:
        self._emit({"type": "log", "level": level, "source": source, "text": text})

    def _changed(self) -> None:
        self._emit({"type": "status", "status": self.status()})

    # ---------------------------------------------------------------- public API
    def submit(self, kind: str, stage: str = "", times: int | None = None,
               drops: dict[str, int] | None = None, source: str = "panel",
               potions: int = 0, label: str | None = None,
               on_done: Callable[[Job], None] | None = None,
               task_list: list[dict] | None = None, restart_emulator: bool = False,
               timeout: int | None = None, front: bool = False, is_retry: bool = False) -> Job:
        if task_list is not None:            # caller built the MAA tasks (e.g. base shifts)
            built_label = label or kind
        else:
            built_label, task_list = task_builders.build(kind, stage, times, drops, potions)
        label = label or built_label
        with self._lock:
            job = Job(next(self._ids), kind, label, task_list, source)
            job.on_done = on_done
            job.restart_emulator = restart_emulator
            job.timeout = timeout
            job.is_retry = is_retry
            (self.queue.appendleft if front else self.queue.append)(job)
        self._say(f"Queued: {label}  (from {source})")
        self._changed()
        self._wake.set()
        return job

    def active_kinds(self) -> set[str]:
        """Kinds of the running and queued jobs."""
        with self._lock:
            return {j.kind for j in ([self.current] if self.current else []) + list(self.queue)}

    def stop(self) -> bool:
        """Stop the running job and clear the queue."""
        with self._lock:
            had = bool(self.current or self.queue)
            for j in self.queue:
                j.state, j.ended = "stopped", time.time()
                self.history.appendleft(j)
            self.queue.clear()
            self._stop_requested = True
            proc = self._proc
        if proc and proc.poll() is None:
            # /T kills maa.exe and anything it started
            subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                           capture_output=True, creationflags=NO_WINDOW)
        if had:
            self._say("Stop requested - MAA stopped and queue cleared.", "WARN")
        self._changed()
        return had

    # ---------------------------------------------------------------- job history
    @staticmethod
    def _load_history() -> list[dict]:
        try:
            past = json.loads(HISTORY_FILE.read_text(encoding="utf-8"))
            return [j for j in past if isinstance(j, dict)][:HISTORY_MAX]
        except (OSError, ValueError):
            return []

    def _history(self) -> list[dict]:
        now = [j.public() for j in self.history]
        return (now + getattr(self, "_past", []))[:HISTORY_MAX]

    def _save_history(self) -> None:
        try:
            HISTORY_FILE.parent.mkdir(parents=True, exist_ok=True)
            HISTORY_FILE.write_text(json.dumps(self._history(), ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass

    def recruit_report(self) -> dict:
        rep = getattr(self, "_recruit", None)
        if rep is None:
            try:
                rep = json.loads(RECRUIT_FILE.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                rep = {"slots": [], "warnings": [], "t": None}
            self._recruit = rep
        return rep

    @staticmethod
    def _has_recruit(job: Job) -> bool:
        """Does this job recruit? (No task list = config/maa/tasks/daily.toml, which may.)"""
        return job.tasks is None or any(t.get("type") == "Recruit" for t in job.tasks)

    def _recruit_line(self, job: Job, line: str) -> None:
        """[ADD-ON] Remember what each recruitment slot showed, and warn about Top Operator."""
        rep = self.recruit_report()
        # job ids restart at 1 with the panel, so the id alone could match an old report
        # (older files hold just the id, which never matches)
        key = f"{job.id}-{job.created}"
        if rep.get("job") != key:
            rep = {"job": key, "t": time.time(), "slots": [], "warnings": []}
        changed = False
        if (m := RE_RECRUIT_RESULT.search(line)):
            slot = {"level": len(m.group(1)), "tags": [t.strip() for t in m.group(2).split(",") if t.strip()],
                    "picked": [], "left": False}
            last = rep["slots"][-1] if rep["slots"] else None
            if last and last.get("pending"):            # the Top Operator alert came first
                slot["left"] = True
                rep["slots"][-1] = slot
            else:
                rep["slots"].append(slot)
            changed = True
        elif (m := RE_RECRUIT_PICK.search(line)) and rep["slots"]:
            rep["slots"][-1]["picked"] = [t.strip() for t in m.group(1).split(",") if t.strip()]
            changed = True
        elif (m := RE_RECRUIT_SPECIAL.search(line)):
            tag = m.group(1).strip()
            if any(x in tag for x in TOP_OPERATOR):
                msg = ("Top Operator tag! That slot was left alone - pick the tags yourself "
                       "(Top Operator, 9:00) to get a 6★.")
                rep["warnings"].append(msg)
                # MAA sends this before the slot's result line; the result fills this in
                rep["slots"].append({"level": 6, "tags": [tag], "picked": [], "left": True, "pending": True})
                self._say(msg, "WARN")
                changed = True
        if changed:
            self._recruit = rep      # only now: a run that saw no slots keeps the last report
            rep["t"] = time.time()
            try:
                RECRUIT_FILE.parent.mkdir(parents=True, exist_ok=True)
                RECRUIT_FILE.write_text(json.dumps(rep, ensure_ascii=False), encoding="utf-8")
            except OSError:
                pass
            self._emit({"type": "recruit"})

    @property
    def stop_requested(self) -> bool:
        return self._stop_requested

    def status(self) -> dict:
        with self._lock:
            return {
                "current": self.current.public() if self.current else None,
                "queue": [j.public() for j in self.queue],
                "history": self._history(),
            }

    # ---------------------------------------------------------------- frozen emulator
    def _freeze(self, job: Job, why: str) -> None:
        """MuMu froze or dropped: stop MAA now (instead of waiting for the time limit)."""
        if job.frozen or self._stop_requested:
            return
        job.frozen = why
        self._say(f"'{job.label}': {why}. Stopping it.", "ERROR")
        proc = self._proc
        if proc and proc.poll() is None:
            subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                           capture_output=True, creationflags=NO_WINDOW)

    @staticmethod
    def _current_task(job: Job) -> dict | None:
        """The MAA task that's running now (the task list in the order MAA starts them).
        Our own [ADD-ON] steps aren't MAA tasks, so they don't count."""
        i = len(job.task_state) - 1
        tasks = Runner._maa_tasks(job) if job.tasks is not None else []
        return tasks[i] if 0 <= i < len(tasks) else None

    @staticmethod
    def _with_sanity_read(job: Job, segments: list) -> list:
        """Jobs that don't farm (base shifts, recruitment, rewards...): stop right after the game
        opens (main menu) to read sanity, then carry on. Farming jobs get it from MAA anyway."""
        if any(t.get("type") == "Fight" for t in (job.tasks or [])):
            return segments
        for i, (kind, part) in enumerate(segments):
            if kind == "maa" and part and part[0].get("type") == "StartUp":
                rest = part[1:]
                return (segments[:i] + [("maa", part[:1]), ("sanity", None)]
                        + ([("maa", rest)] if rest else []) + segments[i + 1:])
        return segments

    def _read_sanity(self, job: Job) -> None:
        """[ADD-ON] One screenshot of the main menu -> sanity tracker. Never fails the job."""
        st = self.emulator
        if not getattr(st, "adb_address", None):
            return
        try:
            from addons.base.formations import Device
            from server import sanity_read
            time.sleep(2)                      # let the main menu finish drawing
            got = sanity_read.read(Device(st.adb_path or "adb", st.adb_address).shot())
        except Exception as e:                 # no OCR language, adb hiccup, ...
            self._say(f"Couldn't read sanity from the main menu ({e}).", "WARN")
            return
        if got:
            sanity_store.record(*got)
            self._emit({"type": "sanity"})
            self._say(f"Sanity on the main menu: {got[0]}/{got[1]}.")

    @staticmethod
    def _maa_tasks(job: Job) -> list[dict]:
        if job.tasks is None:                 # the Daily button runs daily.toml as it is
            try:
                import tomllib
                return tomllib.loads((TASK_DIR / "daily.toml").read_text(encoding="utf-8")).get("tasks", [])
            except (OSError, ValueError):
                return []
        return [t for t in job.tasks if t.get("type") != "AddOn"]

    def _current_is_optional(self, job: Job) -> bool:
        tasks = self._maa_tasks(job)
        i = len(job.task_state) - 1
        return 0 <= i < len(tasks) and task_builders.is_optional(tasks[i])

    def _only_optional_failed(self, job: Job) -> bool:
        tasks = self._maa_tasks(job)
        errs = [i for i, s in enumerate(job.task_state) if s == "error"]
        return (bool(errs) and all(i < len(tasks) and task_builders.is_optional(tasks[i]) for i in errs)
                and all(s == "done" or i in errs for i, s in enumerate(job.task_state))
                and len(job.task_state) >= len(tasks))

    @staticmethod
    def remaining_tasks(job: Job) -> list[dict] | None:
        """What a retry still has to do: tasks that didn't finish, with fights / recruits
        already done taken off. Game start-up is always kept (the emulator restarts)."""
        if job.tasks is None:
            return None
        left = []
        i = -1                       # index among MAA tasks only (task_state has no add-on steps)
        for t in job.tasks:
            if t.get("type") == "AddOn":
                left.append(t)       # our own steps look at the screen first, so redoing them is safe
                continue
            i += 1
            state = job.task_state[i] if i < len(job.task_state) else "todo"
            if t.get("type") == "StartUp":
                left.append(t)
                continue
            if state == "done":
                continue
            t = copy.deepcopy(t)
            if state == "running":
                params = t.get("params", {})
                if t.get("type") in ("Fight", "Recruit") and params.get("times"):
                    params["times"] -= job.task_runs if t["type"] == "Fight" else job.task_recruits
                    if params["times"] <= 0:
                        continue
            left.append(t)
        return left

    def _retry_if_frozen(self, job: Job) -> bool:
        """Any job (base shifts have their own retry) that failed because the emulator froze
        or got stuck: restart the emulator and try once more with what's left."""
        if (job.kind == "base" or job.is_retry or job.state != "failed"
                or not (job.frozen or job.timed_out) or self._stop_requested):
            return False
        tasks = self.remaining_tasks(job)
        if tasks is not None and not any(t.get("type") != "StartUp" for t in tasks):
            return False                   # everything got done before it froze
        self._say(f"Retrying '{job.label}' once with a restarted emulator"
                  + (" (only what's left)" if job.task_state else "") + ".", "WARN")
        self.submit(job.kind, label=f"{job.label} (retry)", source=job.source, on_done=job.on_done,
                    task_list=tasks, restart_emulator=True, timeout=job.timeout,
                    front=True, is_retry=True)
        return True

    # ---------------------------------------------------------------- worker
    def _worker(self) -> None:
        while True:
            self._wake.wait()
            with self._lock:
                if not self.queue:
                    self._wake.clear()
                    continue
                job = self.queue.popleft()
                self.current = job
                self._stop_requested = False
            job.state, job.started = "running", time.time()
            self._changed()
            try:
                self._run_job(job)
            except Exception as e:  # never let the worker die
                job.state, job.message = "failed", str(e)
                self._say(f"Job failed: {e}", "ERROR")
            job.ended = time.time()
            with self._lock:
                self.history.appendleft(job)
                self.current = None
                self.finishing = True
                self._proc = None
                self._save_history()
            if self._retry_if_frozen(job):
                pass                       # the retry carries on_done
            elif job.on_done:
                # e.g. the planner's "scan, then re-plan, then queue farming" step
                try:
                    job.on_done(job)
                except Exception as e:
                    self._say(f"Follow-up after '{job.label}' failed: {e}", "ERROR")
            self._emit({"type": "job_done", "job": job.public()})
            self._changed()
            try:
                self._maybe_close_emulator(job)
            finally:
                self.finishing = False

    def _maybe_close_emulator(self, job: Job) -> None:
        """[ADD-ON] After an automatic job (auto-farm, base auto-rotate), close MuMu entirely -
        but only once nothing else is queued (a retry or the next job still needs it)."""
        if job.source != "auto" or self._stop_requested:
            return
        try:
            from server import settings
            if not settings.get()["close_emulator_after_auto"]:
                return
        except Exception:
            return
        with self._lock:
            if self.current or self.queue:
                return
        try:
            get_emulator().shutdown(log=lambda s: self._say(s))
            self._say("Closed MuMu (automatic run finished).")
        except Exception as e:      # not supported / already off
            self._say(f"Couldn't close MuMu ({e}).", "WARN")

    def _other_maa_running(self) -> bool:
        out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq maa.exe", "/NH"],
                             capture_output=True, text=True, creationflags=NO_WINDOW).stdout
        return "maa.exe" in out.lower()

    def _run_job(self, job: Job) -> None:
        if self._other_maa_running():
            raise RuntimeError("Another MAA run is already going (scheduled daily or a terminal). "
                               "Wait for it to finish or stop it first.")

        if job.kind == core_update.KIND or core_update.needs_repair():
            self._update_maa(job)
            if self._stop_requested:
                job.state = "stopped"
                return
            if job.kind == core_update.KIND:
                return

        # [ADD-ON] emulator
        job.step = "Starting emulator"
        self._changed()
        self._say("Making sure the emulator is running...")
        try:
            if job.restart_emulator:
                self._say("Restarting the emulator first (the last try got stuck)...", "WARN")
                try:
                    get_emulator().shutdown(log=lambda s: self._say(s))
                except Exception as e:      # not supported / already off
                    self._say(f"Couldn't close the emulator ({e}); continuing.", "WARN")
                time.sleep(5)
            st = get_emulator().ensure_running(log=lambda s: self._say(s))
            write_maa_profile(st)
            self.emulator = st
        except EmulatorError as e:
            job.frozen = f"the emulator didn't start ({e})"
            raise RuntimeError(f"Emulator: {e}") from e
        if self._stop_requested:
            job.state = "stopped"
            return
        watcher = self._ad_watcher(st)
        try:
            self._run_steps(job)
        finally:
            watcher.stop()

    def _update_maa(self, job: Job) -> None:
        """[ADD-ON] Install the newest MAA: the job you get by answering "Update" (kind maaupdate),
        or finishing such an update that was cut off, before the next job."""
        job.step = "Updating MAA"
        self._changed()
        start = time.time()
        ok = core_update.install(lambda cmd: self._run_update(job, cmd), self._say, lambda: self._stop_requested)
        events._core_version = None              # which event stages MAA knows depends on it
        self._emit({"type": "maa_update"})
        if job.started:
            job.started += time.time() - start   # a slow download isn't a stuck job
        if job.kind == core_update.KIND and not self._stop_requested:
            job.state = "done" if ok else "failed"
            job.message = "Finished" if ok else "The update didn't work, MAA stays on the old version"

    def _run_update(self, job: Job, cmd: list[str]) -> int:
        LOG_DIR.mkdir(exist_ok=True)
        stamp = time.strftime("%Y-%m-%d_%H-%M-%S")
        with open(LOG_DIR / f"panel-{job.id}-{stamp}-maa-update.log", "ab") as lf:
            proc = subprocess.Popen(cmd, stdout=lf, stderr=subprocess.STDOUT, cwd=ROOT,
                                    env=os.environ.copy(), creationflags=NO_WINDOW)
            with self._lock:
                self._proc = proc                # the Stop button works here too
            try:
                return proc.wait(timeout=core_update.LIMIT)
            except subprocess.TimeoutExpired:
                subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                               capture_output=True, creationflags=NO_WINDOW)
                return proc.wait() or 1

    def _ad_watcher(self, st):
        """[ADD-ON] Taps the X on ads some setups draw over the game, for the whole job."""
        from addons.base.formations import Device
        from addons.emulator.ads import Watcher, block_overlays
        if not getattr(st, "adb_address", None):
            return Watcher(None)                   # nothing to watch (never started)
        dev = Device(st.adb_path or "adb", st.adb_address)
        try:
            block_overlays(dev, say=self._say)     # stops MuMu's store ads at the source
        except Exception as e:
            self._say(f"Couldn't check MuMu's ad apps ({e}).", "WARN")
        return Watcher(dev, say=self._say).start()  # and taps X on any ad that still shows

    def _run_steps(self, job: Job) -> None:
        # [MAA] resources
        job.step = "Updating MAA data"
        self._changed()
        self._run_cmd(job, ["maa", "hot-update", "--batch"], quiet_fail=True)
        if self._stop_requested:
            job.state = "stopped"
            return

        # [MAA] the actual tasks. A task list may also hold our own [ADD-ON] steps
        # ({"type": "AddOn", "run": fn}); MAA runs the parts between them.
        if job.tasks is None:
            segments = [("maa", None)]
        else:
            segments = []
            for t in job.tasks:
                if t.get("type") == "AddOn":
                    segments.append(("addon", t))
                elif segments and segments[-1][0] == "maa":
                    segments[-1][1].append(t)
                else:
                    segments.append(("maa", [t]))
            segments = self._with_sanity_read(job, segments)
        code = 0
        for kind, part in segments:
            if self._stop_requested or code != 0:
                break
            if kind == "sanity":
                self._read_sanity(job)
                continue
            if kind == "addon":
                job.step = part.get("name", "ADD-ON step")
                self._changed()
                try:
                    part["run"](self)
                except Exception as e:
                    job.state, job.message = "failed", f"{job.step}: {e}"
                    self._say(job.message, "ERROR")
                    code = 1
                continue
            if part is None:
                task_name = "daily"
            else:
                task_name = PANEL_TASK
                (TASK_DIR / f"{PANEL_TASK}.json").write_text(
                    json.dumps({"tasks": part}, indent=2), encoding="utf-8")
            job.step = "Running MAA"
            self._changed()
            self._say(f"Running: {job.label}", source="MAA")
            code = self._run_cmd(job, ["maa", "run", task_name, "--batch", "-v"], parse=True)

        if job.frozen:
            job.state = "failed"
            job.message = f"Emulator froze - {job.frozen}"
        elif job.timed_out:
            job.state = "failed"
            job.message = f"Stuck - stopped after {(job.limit or 0) // 60} min (emulator lag?)"
        elif self._stop_requested:
            job.state = "stopped"
        elif code == 0 and job.state == "running":
            job.state = "done"
            if job.kind == "daily":
                progress.record_daily()
                self._emit({"type": "progress"})
            if job.kind in ("farm", "annihilation") and job.runs == 0 and not job.message:
                job.message = f"No runs - not enough sanity ({job.sanity or '?'})"
            job.message = job.message or "Finished"
        elif job.state == "running" and self._only_optional_failed(job):
            job.state = "done"                    # e.g. only the mail step failed
            job.message = "Finished, but " + " and ".join(job.warnings)
        elif job.state == "running":
            job.state = "failed"
            job.message = job.message or f"MAA exited with code {code}"
        job.step = ""

    def _run_cmd(self, job: Job, cmd: list[str], parse: bool = False, quiet_fail: bool = False) -> int:
        stamp = time.strftime("%Y-%m-%d_%H-%M-%S")
        logfile = LOG_DIR / f"panel-{job.id}-{stamp}.log"
        LOG_DIR.mkdir(exist_ok=True)
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                cwd=ROOT, env=os.environ.copy(), creationflags=NO_WINDOW)
        with self._lock:
            self._proc = proc
        limit = job.limit
        job.last_output = time.time()
        if job.started:
            def watchdog():
                while proc.poll() is None:
                    if parse and time.time() - job.last_output > SILENCE_LIMIT:
                        self._freeze(job, f"MAA printed nothing for {SILENCE_LIMIT // 60} min")
                        return
                    if limit and time.time() - job.started > limit:
                        job.timed_out = True
                        self._say(f"'{job.label}' has run {limit // 60} min, far longer than normal - "
                                  "MAA looks stuck (the emulator may be lagging). Stopping it.", "ERROR")
                        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                                       capture_output=True, creationflags=NO_WINDOW)
                        return
                    time.sleep(5)
            threading.Thread(target=watchdog, daemon=True, name="maa-watchdog").start()
        with open(logfile, "a", encoding="utf-8") as lf:
            for raw in iter(proc.stdout.readline, b""):
                line = raw.decode("utf-8", errors="replace").rstrip()
                if not line:
                    continue
                job.last_output = time.time()
                lf.write(line + "\n")
                if parse:
                    self._parse(job, line)
                elif not quiet_fail:
                    self._say(line, source="MAA")
        code = proc.wait()
        if quiet_fail and code != 0:
            self._say("MAA data update failed - using cached data.", "WARN", "MAA")
        return code

    def _capture_scan(self, job: Job, line: str) -> bool:
        """Collect MAA's multi-line `Depot: {...}` / `OperBox: {...}` JSON. True = line consumed."""
        buf = getattr(self, "_scan", None)
        if buf is None:
            m = RE_SCAN.search(line)
            if not m:
                return False
            start = m.group(2)
            buf = self._scan = {"kind": m.group(1), "lines": [start],
                                "depth": start.count("{") - start.count("}")}
        else:
            buf["lines"].append(line)
            buf["depth"] += line.count("{") - line.count("}")
        if buf["depth"] <= 0:
            self._scan = None
            try:
                payload = json.loads("\n".join(buf["lines"]))
                if save_scan(buf["kind"], payload):
                    what = "inventory" if buf["kind"] == "Depot" else "operator list"
                    self._say(f"Saved your {what} from MAA's scan.")
                    self._emit({"type": "inventory"})
            except ValueError:
                self._say(f"Couldn't read MAA's {buf['kind']} result.", "WARN")
        return True

    def _parse(self, job: Job, line: str) -> None:
        if self._capture_scan(job, line):
            return
        m = RE_LEVEL.search(line)
        level = m.group(1) if m else "INFO"
        if level in ("DEBUG", "TRACE"):
            return
        text = RE_LEVEL.sub("", line).strip() if m else line
        changed = False
        if "Recruit" in line and self._has_recruit(job):
            self._recruit_line(job, line)
        if (s := RE_SANITY.search(line)):
            job.sanity = f"{s.group(1)}/{s.group(2)}"
            sanity_store.record(int(s.group(1)), int(s.group(2)))
            self._emit({"type": "sanity"})
            changed = True
        if (s := RE_MISSION.search(line)):
            job.runs += int(s.group(1))
            job.task_runs += int(s.group(1))
            changed = True
            cur = self._current_task(job)
            if cur and cur.get("type") == "Fight" and cur.get("params", {}).get("stage") == "Annihilation":
                progress.record_annihilation(int(s.group(1)))
                self._emit({"type": "progress"})
        if RE_RECRUIT_PICK.search(line):
            job.task_recruits += 1
        if (s := RE_RECONNECT.search(line)):
            job.reconnects = int(s.group(1)) + 1
            if job.reconnects >= FREEZE_RECONNECTS:
                self._freeze(job, f"MAA lost the connection to the emulator ({job.reconnects} reconnects)")
        elif "ReconnectSuccess" in line:
            job.reconnects = 0
        if "ScreencapFailed" in line:
            job.screencap_fails += 1
            if job.screencap_fails >= FREEZE_SCREENCAPS:
                self._freeze(job, "MAA can't take screenshots of the emulator")
        elif "Disconnected" in line and level == "WARN":
            self._freeze(job, "the emulator disconnected")
        if (s := RE_DROPS.search(line)):
            job.drops.append(s.group(1).strip().rstrip(","))
        if (s := RE_TASK.search(line)):
            name, what = s.group(1), s.group(2)
            if what == "Start":
                job.step = name
                job.task_state.append("running")
                job.task_runs = job.task_recruits = 0
            elif job.task_state and job.task_state[-1] == "running":
                job.task_state[-1] = "done" if what == "Completed" else "error"
            if what == "Completed" and name == "Award":
                progress.record_rewards()
                self._emit({"type": "progress"})
            if what == "Error" and name == "StartUp":
                self._freeze(job, "the game didn't open")
            elif what == "Error" and name == "Fight":
                job.message = f"{name} failed (e.g. stage not supported or not unlocked)"
                self._emit({"type": "task_error", "task": name, "job": job.public()})
            elif what == "Error" and self._current_is_optional(job):
                job.warnings.append("couldn't collect the mail")
                self._say("Couldn't collect the mail (MAA didn't find the mail button). The rest still counts.", "WARN")
            elif what == "Error":
                job.message = job.message or f"{name} failed"
            changed = True
        if "Global resource" in text and "already set" in text:
            return  # harmless maa-cli warning
        self._emit({"type": "log", "level": level, "source": "MAA", "text": text})
        if changed:
            self._changed()


runner: Runner | None = None


def get_runner() -> Runner:
    global runner
    if runner is None:
        runner = Runner()
    return runner
