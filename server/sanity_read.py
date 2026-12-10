"""[ADD-ON] Read sanity from the game's main menu (top right: "115  Sanity /210").

Every job opens the game first (MAA's StartUp ends on the main menu). For jobs that don't farm
- base shifts, recruitment, rewards - the runner calls read() right then: one screenshot, the
sanity box is cut out and read with Windows' built-in OCR (server/ocr.ps1, no download).
Nothing is tapped. If the screen isn't the main menu, or the text doesn't look like
"<number> ... /<number>", nothing is recorded.
"""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OCR_SCRIPT = Path(__file__).with_name("ocr.ps1")
TMP = ROOT / "data" / "sanity-read.png"
BOX = (1090, 180, 1350, 410)          # sanity box on the main menu, 1920x1080
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def parse(text: str) -> tuple[int, int] | None:
    """'115\\nsanity /210' -> (115, 210). None if it doesn't look like the sanity box."""
    if "sanity" not in text.lower():
        return None
    m = re.search(r"/\s*(\d{2,3})\b", text)
    if not m:
        return None
    mx = int(m.group(1))
    before = text[:m.start()]
    nums = [n for n in re.findall(r"\d+", before)]
    if not nums or not 50 <= mx <= 400:
        return None
    # The "+" button left of the number is sometimes read as its own digit ("9 45", "0 45"),
    # and stray marks can add a short one after it ("45 1"). The sanity number is the
    # longest; on a tie it's the later one (the "+" is always on the left).
    cur = max(reversed(nums), key=len)
    # the "+" next to the number is sometimes read as a digit: drop leading digits until it fits
    while len(cur) > 1 and int(cur) > mx * 4:
        cur = cur[1:]
    cur = int(cur)
    return (cur, mx) if 0 <= cur <= mx * 4 else None


def ocr(image: Path, timeout: float = 30) -> str:
    p = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(OCR_SCRIPT), str(image)],
                       capture_output=True, text=True, timeout=timeout, creationflags=NO_WINDOW)
    return p.stdout if p.returncode == 0 else ""


def read(shot) -> tuple[int, int] | None:
    """shot = a 1920x1080 PIL image of the screen. Returns (current, max) or None."""
    TMP.parent.mkdir(parents=True, exist_ok=True)
    shot.crop(BOX).save(TMP)
    try:
        return parse(ocr(TMP))
    finally:
        TMP.unlink(missing_ok=True)
