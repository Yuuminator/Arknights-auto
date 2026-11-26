"""[ADD-ON] Turns a typed or spoken sentence into a job.

Used by the panel's command box. No AI service:
just patterns. Returns a Command; kind "unknown" means we didn't understand.

Examples:
  "farm 1-7"                    -> farm 1-7 until out of sanity
  "farm one seven three times"  -> farm 1-7, 3 runs
  "farm CE 6 x5"                -> farm CE-6, 5 runs
  "farm the event stage"        -> farm the last stage of the current event
  "farm last stage"             -> stage ""
  "do my dailies" / "rewards" / "stop" / "status"
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

NUM_WORDS = {
    "zero": 0, "oh": 0, "one": 1, "won": 1, "two": 2, "to": 2, "too": 2, "three": 3,
    "four": 4, "for": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "ate": 8,
    "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14,
    "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19,
    "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "once": 1, "twice": 2,
}
# Resource stages people say out loud
PREFIXES = ["CE", "LS", "SK", "AP", "CA", "PR-A", "PR-B", "PR-C", "PR-D", "H"]
SPOKEN_PREFIX = {
    "see e": "CE", "c e": "CE", "ce": "CE", "cash": "CE", "lmd": "CE",
    "l s": "LS", "ls": "LS", "exp": "LS", "s k": "SK", "sk": "SK",
    "a p": "AP", "ap": "AP", "c a": "CA", "ca": "CA",
}
WAKE = re.compile(r"^\s*(?:(?:hey|hi|ayo|ao|ayy|aye|yo|ok|okay|oi)[\s,]+)?(?:jarvis|jervis|travis|service)[\s,.!:]*", re.I)
# "farm" plus words speech-to-text tends to hear instead of it
VERB = re.compile(r"\b(farm|farms|farming|farmed|firm|form|fam|finish|run|grind|do|play|clear)\b(.*)", re.I)
# An explicit stage code like 1-7, H8-4, CE-6, TD-8, PR-A-2
DASHED_STAGE = re.compile(r"\b(?:h?\d{1,2}|[a-z]{2,4}(?:-[a-d])?)\s*-\s*\d{1,2}\b", re.I)
FILLER = re.compile(r"\b(please|for me|pls|plz|can you|could you|would you|go|and|then|now|the stage|stage)\b", re.I)


@dataclass
class Command:
    kind: str                     # farm | daily | rewards | stop | status | startup | close | unknown
    stage: str = ""
    times: int | None = None
    event: bool = False           # "farm the event" -> resolve to current event stage
    text: str = ""
    reply: str = ""
    extras: dict = field(default_factory=dict)


def _words_to_digits(s: str) -> str:
    # "twenty four" -> "24"; "one seven" -> "1 7"
    tokens = re.split(r"(\s+|-)", s)
    out: list[str] = []
    for tok in tokens:
        low = tok.lower()
        if low in NUM_WORDS:
            n = NUM_WORDS[low]
            # merge "twenty" + "four"
            prev = next((i for i in range(len(out) - 1, -1, -1) if out[i].strip()), None)
            if prev is not None and out[prev].isdigit() and int(out[prev]) % 10 == 0 \
                    and int(out[prev]) >= 20 and n < 10:
                out[prev] = str(int(out[prev]) + n)
                continue
            out.append(str(n))
        else:
            out.append(tok)
    return "".join(out)


def normalize_stage(raw: str) -> str | None:
    """'1-7', '1 7', 'one dash seven', 'ce6', 'see e 6', 'td 8', 'h 8 4' -> canonical code."""
    s = raw.strip().lower()
    s = re.sub(r"\b(dash|minus|hyphen|tack)\b", "-", s)
    for spoken, code in sorted(SPOKEN_PREFIX.items(), key=lambda kv: -len(kv[0])):
        s = re.sub(rf"\b{re.escape(spoken)}\b", code.lower(), s)
    s = _words_to_digits(s)
    s = re.sub(r"\s*-\s*", "-", s).strip()

    # main story: "1 7", "1-7", "10-6", "h8-4"
    m = re.fullmatch(r"(h)?\s*(\d{1,2})[\s-]+(\d{1,2})", s)
    if m:
        return f"{'H' if m.group(1) else ''}{m.group(2)}-{m.group(3)}"
    # letter prefixes: "ce6", "ce 6", "pr-a 2", "td 8", "sv-8"
    m = re.fullmatch(r"([a-z]{1,4}(?:-[a-d])?)[\s-]*(\d{1,2})", s)
    if m:
        return f"{m.group(1).upper()}-{m.group(2)}"
    return None


# Words that join two commands: "open the game and farm 1-7, then collect rewards"
SPLIT = re.compile(r"\s*(?:,?\s*\band then\b|,?\s*\bthen\b|\bafter that\b|\bafterwards\b|"
                   r"\band also\b|;|,\s*and\b|\band\b|,)\s*", re.I)
QUEUED_KINDS = {"farm", "daily", "rewards", "annihilation", "scan", "plan", "close", "base"}


def parse_many(text: str) -> list[Command]:
    """Split a sentence into several commands, in order.

    - "open the game" is dropped when another job follows (every job opens the game anyway)
    - the same command twice in a row ("credit store and friends") counts once
    - small leftover bits ("please", "thanks") are ignored; longer unknown bits are kept
      as 'unknown' so the reply can say what wasn't understood
    """
    t = WAKE.sub("", text).strip()
    parts = [p for p in SPLIT.split(t) if p and p.strip(" .!?")]
    cmds: list[Command] = []
    for p in parts:
        c = parse(p)
        if c.kind == "unknown":
            if len(re.findall(r"[a-z0-9-]+", p.lower())) < 3 or not cmds and len(parts) == 1:
                if len(parts) == 1:
                    cmds.append(c)
                continue
        if cmds and cmds[-1].kind == c.kind and c.kind in ("rewards", "daily", "status", "stop", "startup", "close") :
            continue
        cmds.append(c)
    if any(c.kind in QUEUED_KINDS for c in cmds):
        cmds = [c for c in cmds if c.kind != "startup"]
    return cmds or [Command("unknown", text=text, reply="Didn't catch that.")]


def parse(text: str) -> Command:
    original = text
    t = WAKE.sub("", text).strip()
    t = re.sub(r"[?!.,]", " ", t)
    low = t.lower()

    if re.search(r"\b(stop|cancel|abort|halt|quit)\b", low):
        return Command("stop", text=original, reply="Stopping.")
    if re.search(r"\b(status|what are you doing|what'?s up|progress|how much sanity|sanity left)\b", low):
        return Command("status", text=original)
    if re.search(r"\b(dail(y|ies)|daily routine|do everything)\b", low):
        return Command("daily", text=original, reply="Running your daily routine.")
    if re.search(r"\b(annihilations?|annihilate|anni)\b", low):
        m = re.search(r"\b(\d{1,2})\s*(times?|x|runs?)\b", _words_to_digits(low))
        n = int(m.group(1)) if m else 1
        return Command("annihilation", times=n, text=original,
                       reply=f"Running Annihilation {n} time{'s' if n > 1 else ''}.")
    if re.search(r"\b(rewards?|missions?|credit (store|shop)|friends?)\b", low) and "farm" not in low:
        return Command("rewards", text=original, reply="Collecting rewards, credit store and friends.")
    if re.search(r"\b(close|exit) (the )?game\b", low):
        return Command("close", text=original, reply="Closing the game.")
    if re.search(r"\bshifts?\b|\bshift change\b|\brotat(e|ion)\b", low) and \
            re.search(r"\b(next|change|swap|switch|rotate|rotation|do|run|base|shift \d+)\b", _words_to_digits(low)):
        m = re.search(r"\bshift (\d{1,2})\b", _words_to_digits(low))
        n = int(m.group(1)) if m else None
        return Command("base", times=n, text=original,
                       reply=f"Changing the base to shift {n}." if n else "Changing to the next base shift.")
    if re.search(r"\b(my|the) plan\b|\bplanner\b", low) and re.search(r"\b(farm|firm|form|run|do|start)\b", low):
        return Command("plan", text=original, reply="Farming your plan.")
    if re.search(r"\b(scan|check|read|update)\b.*\b(depot|inventory|operators?|materials)\b", low):
        return Command("scan", text=original, reply="Scanning your depot and operators.")
    if re.search(r"\b(open|start|launch) (the )?(game|arknights)\b", low):
        return Command("startup", text=original, reply="Opening the game.")

    m = VERB.search(low)
    rest = m.group(2) if m else None
    if rest is None and DASHED_STAGE.search(low):
        rest = low                      # "1-7 three times" with no (or a misheard) verb
    if rest is not None:
        rest = FILLER.sub(" ", rest)
        # times: "x5", "5x", "5 times", "five times", "twice"
        rest = re.sub(r"\bonce\b", " 1 times ", rest)
        rest = re.sub(r"\btwice\b", " 2 times ", rest)
        rest = _words_to_digits(rest)
        times = None
        tm = re.search(r"(?:\bx\s*(\d+)\b|\b(\d+)\s*x\b|\b(\d+)\s*(?:times?|runs?)\b)", rest)
        if tm:
            times = int(next(g for g in tm.groups() if g))
            rest = rest[:tm.start()] + " " + rest[tm.end():]
        if re.search(r"\buntil\b|\bout of sanity\b|\ball (my )?sanity\b", rest):
            rest = re.sub(r"until.*|out of sanity|all (my )?sanity", " ", rest)

        if re.search(r"\b(last|previous|same|current)\b", rest):
            return Command("farm", "", times, text=original,
                           reply=_farm_reply("the last stage", times))
        if re.search(r"\bevent\b", rest):
            return Command("farm", "", times, event=True, text=original,
                           reply=_farm_reply("the event stage", times))
        stage = normalize_stage(rest)
        if not stage and (d := DASHED_STAGE.search(rest)):
            stage = normalize_stage(d.group(0))   # ignore leftover words around "1-7"
        if stage:
            return Command("farm", stage, times, text=original, reply=_farm_reply(stage, times))
        return Command("unknown", text=original, reply="Which stage? Try 'farm 1-7'.")

    return Command("unknown", text=original, reply="Didn't catch that.")


def _farm_reply(stage: str, times: int | None) -> str:
    return f"Farming {stage}, {times} run{'s' if times != 1 else ''}." if times \
        else f"Farming {stage} until sanity runs out."
