"""Job queue that runs MAA (maa-cli) one job at a time.

Flow per job:
  [ADD-ON] start MuMu if needed -> [MAA] hot-update -> [MAA] maa run <tasks>
Output lines are parsed for progress (sanity, runs, task start/finish, drops) and
pushed to subscribers (the panel's live log WebSocket).

Subprocesses run in threads (not asyncio subprocesses) because uvicorn may use a
selector event loop on Windows, which cannot spawn asyncio subprocesses.
"""
from __future__ import annotations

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
RE_TASK = re.compile(r"INFO \]\s+(\w+) (Start|Completed|Error)\s*$")
RE_DROPS = re.compile(r"Drops:\s*(.+)$")
RE_SCAN = re.compile(r"INFO \]\s+(Depot|OperBox): (\{.*)$")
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
        self.history: deque[Job] = deque(maxlen=20)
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
               task_list: list[dict] | None = None, restart_emulator: bool = False) -> Job:
        if task_list is not None:            # caller built the MAA tasks (e.g. base shifts)
            built_label = label or kind
        else:
            built_label, task_list = task_builders.build(kind, stage, times, drops, potions)
        label = label or built_label
        with self._lock:
            job = Job(next(self._ids), kind, label, task_list, source)
            job.on_done = on_done
            job.restart_emulator = restart_emulator
            self.queue.append(job)
        self._say(f"Queued: {label}  (from {source})")
        self._changed()
        self._wake.set()
        return job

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

    def recruit_report(self) -> dict:
        rep = getattr(self, "_recruit", None)
        if rep is None:
            try:
                rep = json.loads(RECRUIT_FILE.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                rep = {"slots": [], "warnings": [], "t": None}
            self._recruit = rep
        return rep

    def _recruit_line(self, job: Job, line: str) -> None:
        """[ADD-ON] Remember what each recruitment slot showed, and warn about Top Operator."""
        rep = self.recruit_report()
        if rep.get("job") != job.id:
            rep = self._recruit = {"job": job.id, "t": time.time(), "slots": [], "warnings": []}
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
                "history": [j.public() for j in self.history],
            }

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
                self._proc = None
            if job.on_done:
                # e.g. the planner's "scan, then re-plan, then queue farming" step
                try:
                    job.on_done(job)
                except Exception as e:
                    self._say(f"Follow-up after '{job.label}' failed: {e}", "ERROR")
            self._emit({"type": "job_done", "job": job.public()})
            self._changed()

    def _other_maa_running(self) -> bool:
        out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq maa.exe", "/NH"],
                             capture_output=True, text=True, creationflags=NO_WINDOW).stdout
        return "maa.exe" in out.lower()

    def _run_job(self, job: Job) -> None:
        if self._other_maa_running():
            raise RuntimeError("Another MAA run is already going (scheduled daily or a terminal). "
                               "Wait for it to finish or stop it first.")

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
            raise RuntimeError(f"Emulator: {e}") from e
        if self._stop_requested:
            job.state = "stopped"
            return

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
        code = 0
        for kind, part in segments:
            if self._stop_requested or code != 0:
                break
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

        if job.timed_out:
            job.state = "failed"
            job.message = f"Stuck - stopped after {TIMEOUTS.get(job.kind, 0) // 60} min (emulator lag?)"
        elif self._stop_requested:
            job.state = "stopped"
        elif code == 0 and job.state == "running":
            job.state = "done"
            if job.kind in ("farm", "annihilation") and job.runs == 0 and not job.message:
                job.message = f"No runs - not enough sanity ({job.sanity or '?'})"
            job.message = job.message or "Finished"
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
        limit = TIMEOUTS.get(job.kind)
        if limit and job.started:
            def watchdog():
                while proc.poll() is None:
                    if time.time() - job.started > limit:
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
        if job.kind == "recruit" and "Recruit" in line:
            self._recruit_line(job, line)
        if (s := RE_SANITY.search(line)):
            job.sanity = f"{s.group(1)}/{s.group(2)}"
            sanity_store.record(int(s.group(1)), int(s.group(2)))
            self._emit({"type": "sanity"})
            changed = True
        if (s := RE_MISSION.search(line)):
            job.runs += int(s.group(1))
            changed = True
        if (s := RE_DROPS.search(line)):
            job.drops.append(s.group(1).strip().rstrip(","))
        if (s := RE_TASK.search(line)):
            name, what = s.group(1), s.group(2)
            if what == "Start":
                job.step = name
            elif what == "Error":
                job.message = f"{name} failed (e.g. stage not supported or not unlocked)"
                self._emit({"type": "task_error", "task": name, "job": job.public()})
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
