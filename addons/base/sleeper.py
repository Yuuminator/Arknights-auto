"""[ADD-ON] "Sleep between shifts": the PC sleeps between base shifts and Windows wakes it
for the next one.

- Wake-up: a Windows scheduled task with "Wake the computer to run this task", set for
  WAKE_EARLY seconds before the next shift. Its action only makes sure the panel server
  runs (start-server.ps1 exits at once if it already does); the server's own auto-rotate
  loop then runs the shift.
- Never sleeps while you use the PC:
    1. only if the app woke the PC (it resumed within RESUME_MATCH of our wake time),
    2. only if there was no mouse/keyboard input for `idle_minutes`,
    3. only if no job is running or queued,
    4. after a 60 s countdown that any input (or Cancel in the app) stops.
"""
from __future__ import annotations

import ctypes
import subprocess
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TASK = "Arknights Auto Daily - wake for base shift"
WAKE_EARLY = 120             # wake 2 min before the shift is due
RESUME_MATCH = 10 * 60       # a resume this close to our wake time = we woke the PC
COUNTDOWN = 60
WAKE_INPUT_GRACE = 180       # Windows counts the wake-up itself as input; ignore input this
                             # soon after the resume (it isn't a person)
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


# ------------------------------------------------------------------------------ Windows bits
def idle_seconds() -> float:
    """Seconds since the last mouse/keyboard input (includes time spent asleep)."""
    try:
        class LASTINPUTINFO(ctypes.Structure):
            _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]
        lii = LASTINPUTINFO()
        lii.cbSize = ctypes.sizeof(LASTINPUTINFO)
        if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(lii)):
            return 0.0
        now = ctypes.windll.kernel32.GetTickCount() & 0xFFFFFFFF
        return ((now - lii.dwTime) & 0xFFFFFFFF) / 1000.0
    except Exception:
        return 0.0                # unknown -> treat as "in use" (never sleep)


def wake_timers_allowed() -> bool | None:
    """Power plan setting 'Allow wake timers' (plugged in). None = couldn't tell.
    0 = Disable, 1 = Enable, 2 = Important wake timers only. Only 1 lets our scheduled task
    wake the PC: 'Important only' blocks it (common Windows 11 default)."""
    try:
        out = subprocess.run(["powercfg", "/q", "SCHEME_CURRENT", "SUB_SLEEP", "RTCWAKE"],
                             capture_output=True, text=True, timeout=15, creationflags=NO_WINDOW).stdout
    except Exception:
        return None
    for line in out.splitlines():
        if "Current AC Power Setting Index" in line:
            return int(line.split(":")[-1].strip(), 16) == 1
    return None


def _ps(script: str, timeout: float = 30) -> subprocess.CompletedProcess:
    return subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
                          capture_output=True, text=True, timeout=timeout, creationflags=NO_WINDOW)


def schedule_wake(when: float) -> bool:
    """Create/replace the wake task for `when` (epoch seconds)."""
    at = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(when))
    script = ROOT / "start-server.ps1"
    # conhost --headless: PowerShell runs with no console window at all (-WindowStyle Hidden
    # alone still flashes one for a moment when Task Scheduler starts it).
    ps = (
        f"$a = New-ScheduledTaskAction -Execute 'conhost.exe' -Argument "
        f"'--headless powershell.exe -NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File \"{script}\"' "
        f"-WorkingDirectory '{ROOT}';"
        f"$t = New-ScheduledTaskTrigger -Once -At ([datetime]'{at}');"
        "$s = New-ScheduledTaskSettingsSet -WakeToRun -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries "
        "-StartWhenAvailable -ExecutionTimeLimit (New-TimeSpan -Minutes 10);"
        f"Register-ScheduledTask -TaskName '{TASK}' -Action $a -Trigger $t -Settings $s "
        "-Description 'Wakes the PC for the next Arknights base shift (Arknights Auto Daily).' -Force | Out-Null"
    )
    try:
        return _ps(ps).returncode == 0
    except Exception:
        return False


def clear_wake() -> None:
    try:
        _ps(f"Unregister-ScheduledTask -TaskName '{TASK}' -Confirm:$false -ErrorAction SilentlyContinue")
    except Exception:
        pass


def sleep_now() -> None:
    """S3 sleep (not hibernate): SetSuspendState(Hibernate=False, Force=False, DisableWake=False)."""
    ctypes.windll.powrprof.SetSuspendState(False, False, False)


def _hm(t: float) -> str:
    """'5:14 PM', with the day added when it isn't today ('Mon 7:56 AM')."""
    lt = time.localtime(t)
    s = time.strftime("%I:%M %p", lt).lstrip("0")
    return s if time.strftime("%Y%m%d", lt) == time.strftime("%Y%m%d") else time.strftime("%a ", lt) + s


# ------------------------------------------------------------------------------ the logic
class Sleeper:
    def __init__(self):
        self.scheduled: float | None = None      # wake time of the current task
        self.resumed_at: float | None = None
        self.woke_for: float | None = None       # our wake time that matched the last resume
        self.cancelled = False
        self.counting = False
        self._lock = threading.Lock()
        self.log = lambda text, level="INFO": None    # set by the panel (writes panel.log)
        self._failed_for: float | None = None         # don't repeat the same "couldn't set" every minute

    # --- resume detection: the clock jumps when the PC wakes from sleep
    def start_monitor(self) -> None:
        def loop():
            last = time.time()
            while True:
                time.sleep(5)
                now = time.time()
                if now - last > 60:               # we were suspended
                    self.note_resume(now)
                last = now
        threading.Thread(target=loop, daemon=True, name="resume-monitor").start()

    def note_resume(self, now: float) -> None:
        """Remember right away whether OUR wake task woke the PC. The task is moved to the
        next shift soon after (when this shift starts), so this can't be checked later."""
        self.resumed_at = now
        w = self.scheduled
        self.woke_for = w if (w and abs(now - w) <= RESUME_MATCH) else None
        if self.woke_for:
            self.log("Wake-up: the PC woke for the scheduled wake-up (set for " + _hm(w) + ").")
        elif w and w < now - RESUME_MATCH:
            self.log("Wake-up: the PC woke at " + _hm(now) + ", but the wake-up set for " + _hm(w)
                     + " never woke it. Windows missed it (the PC stayed asleep).", "WARN")
        else:
            self.log("Wake-up: the PC woke at " + _hm(now) + " (not by the app"
                     + (", next wake-up " + _hm(w) if w else ", no wake-up was set") + ").")

    def woke_by_us(self, now: float | None = None) -> bool:
        now = now or time.time()
        r = self.resumed_at
        return bool(r and self.woke_for and now - r < 3600)

    # --- keep the wake task in step with the plan
    def ensure(self, next_due: float | None, enabled: bool) -> None:
        """next_due = when the next shift is due (None = auto-rotate off)."""
        want = None
        if enabled and next_due:
            want = next_due - WAKE_EARLY
            now = time.time()
            if want <= now + 60:
                # The shift is due now (or overdue, e.g. the game isn't open yet). This code is
                # running, so the PC is awake: there's nothing to wake it for. Rescheduling the
                # task for "a minute from now" on every check made it fire (and flash a window)
                # every minute. Keep a wake-up that's still ahead; drop one that already passed.
                if self.scheduled is not None and self.scheduled <= now:
                    clear_wake()
                    self.scheduled = None
                return
        if want is None:
            if self.scheduled is not None:
                clear_wake()
                self.scheduled = None
                self.log("Wake-up removed (nothing to wake the PC for).")
            return
        if self.scheduled is None or abs(self.scheduled - want) > 30:
            if schedule_wake(want):
                self.scheduled = want
                self._failed_for = None
                self.log("Wake-up set: Windows wakes the PC at " + _hm(want) + ".")
            elif self._failed_for != want:
                self._failed_for = want
                self.log("Wake-up: couldn't set the Windows wake-up task for " + _hm(want)
                         + ". The PC won't wake by itself. Retrying every minute.", "WARN")

    # --- after a shift: maybe go back to sleep
    def after_shift(self, plan: dict, busy, say, emit) -> None:
        if not plan.get("sleep_between"):
            return
        if not self.woke_by_us():
            say("Sleep: you were already using the PC, so it stays on.")
            return
        threading.Thread(target=self._countdown, args=(plan, busy, say, emit), daemon=True,
                         name="sleep-countdown").start()

    def _countdown(self, plan, busy, say, emit) -> None:
        with self._lock:
            if self.counting:
                return
            self.counting, self.cancelled = True, False
        try:
            need = max(1, int(plan.get("sleep_idle_minutes") or 10)) * 60
            force = bool(plan.get("force"))   # setting: sleep again even if someone used the PC
            idle = idle_seconds()
            if force or self._untouched_since_wake(idle):
                idle = need               # nobody touched it since we woke it (or it doesn't matter)
            if idle < need:
                say(f"Sleep: someone used the PC {int(idle // 60)} min ago, so it stays on.")
                return
            if busy():
                say("Sleep: a job is still running or queued, so the PC stays on.")
                return
            say(f"Going to sleep in {COUNTDOWN} s. Press Cancel in the app to stop."
                if force else f"Going to sleep in {COUNTDOWN} s (no one is using the PC). Move the mouse or press Cancel to stop.")
            emit({"type": "sleep_countdown", "seconds": COUNTDOWN})
            start = time.time()
            while time.time() - start < COUNTDOWN:
                time.sleep(1)
                touched = not force and idle_seconds() < time.time() - start + 1
                if self.cancelled or touched or busy():
                    say("Sleep cancelled - the PC stays on.")
                    emit({"type": "sleep_cancelled"})
                    return
            emit({"type": "sleep_now"})
            say("Going to sleep now. Windows wakes the PC for the next automatic run.")
            time.sleep(2)
            self.resumed_at = self.woke_for = None
            sleep_now()
        finally:
            self.counting = False

    def _untouched_since_wake(self, idle: float) -> bool:
        """True if the last 'input' was only the wake-up itself (no one used the PC since)."""
        r = self.resumed_at
        if not (r and self.woke_for):
            return False
        last_input = time.time() - idle
        return last_input <= r + WAKE_INPUT_GRACE

    def cancel(self) -> bool:
        was = self.counting
        self.cancelled = True
        return was


SLEEPER = Sleeper()
