"""Builds MAA task lists for each kind of job the panel can start.

Every task type used here is a built-in MAA task:
https://docs.maa.plus/en-us/protocol/integration.html
"""
from __future__ import annotations

CLIENT = "YoStarEN"


def start_up() -> dict:
    return {"name": "Start game", "type": "StartUp",
            "params": {"client_type": CLIENT, "start_game_enabled": True}}


def fight(stage: str, times: int | None = None, drops: dict[str, int] | None = None,
          potions: int = 0) -> dict:
    params: dict = {
        "stage": stage,          # "" = last stage played
        "medicine": max(0, int(potions)),   # Sanity Potions: only if turned on in the panel
        "stone": 0,              # NEVER use Originite Prime - not configurable on purpose
        "series": 0,             # auto 1-6x repeat
        "server": "US",
        "client_type": CLIENT,
    }
    if times:
        params["times"] = int(times)
    if drops:
        params["drops"] = {str(k): int(v) for k, v in drops.items()}
    label = f"Farm {stage or 'last stage'}" + (f" ×{times}" if times else "") + \
        (" (plan)" if drops else "") + (f" +{potions} potion{'s' if potions > 1 else ''}" if potions else "")
    return {"name": label, "type": "Fight", "params": params}


def mall() -> dict:
    return {"name": "Credit store & friends", "type": "Mall",
            "params": {"visit_friends": True, "shopping": True,
                       "force_shopping_if_credit_full": True}}


def award() -> dict:
    """Daily + weekly mission rewards."""
    return {"name": "Rewards", "type": "Award", "params": {"award": True, "mail": False}}


def mail() -> dict:
    """Collect mail. Its own step, after the rewards: if MAA can't find the mail button, the
    rewards still count and the job still finishes (see is_optional)."""
    return {"name": "Mail", "type": "Award", "params": {"award": False, "mail": True}}


def is_optional(task: dict) -> bool:
    """A step whose failure only gives a warning, not a failed job."""
    p = task.get("params") or {}
    return task.get("type") == "Award" and bool(p.get("mail")) and not p.get("award")


def annihilation(times: int | None = None, potions: int = 0) -> dict:
    """The current Annihilation map (MAA stage name "Annihilation"). One run at a time; uses
    the game's auto-deploy, so you need to have cleared it with 400 kills once by hand."""
    n = int(times or 1)
    return {"name": f"Annihilation ×{n}", "type": "Fight", "params": {
        "stage": "Annihilation", "times": n, "series": 1,
        "medicine": max(0, int(potions)), "stone": 0,        # never Originite Prime
        "server": "US", "client_type": CLIENT}}


RECRUIT_MAX = 999


def recruit_timeout(times: int) -> int:
    """Stuck-job limit for a recruitment batch: 10 min + 1 min per recruit, at least 45 min.
    (One expedited recruit takes ~20-40 s.)"""
    return max(45 * 60, 10 * 60 + int(times) * 60)


def recruit(times: int = 4, expedite: bool = True) -> dict:
    """Recruitment: best tags (5★ if any combination guarantees it, otherwise the best there is),
    9:00 timer. Level 6 (Top Operator) is NOT in the list, so MAA leaves that slot alone and
    reports the tag - the panel warns you. Robot (1★) slots are left alone too. Finished
    recruits are collected first."""
    return {"name": "Recruitment", "type": "Recruit", "params": {
        "refresh": False,
        "select": [3, 4, 5],
        "confirm": [3, 4, 5],
        "times": max(1, int(times)),
        "set_time": True,
        "expedite": bool(expedite),
        "skip_robot": True,
        "recruitment_time": {"3": 540, "4": 540, "5": 540},
        "report_to_penguin": False,
        "server": "US",
    }}


def close_down() -> dict:
    return {"name": "Close game", "type": "CloseDown", "params": {"client_type": CLIENT}}


def build(kind: str, stage: str = "", times: int | None = None,
          drops: dict[str, int] | None = None, potions: int = 0) -> tuple[str, list[dict] | None]:
    """Return (human label, task list) for a job kind.

    A task list of None means "run config/maa/tasks/daily.toml as-is", so the panel's
    Daily button always does exactly what the scheduled daily does.
    """
    if kind == "farm":
        t = fight(stage, times, drops, potions)
        return t["name"], [start_up(), t]
    if kind == "rewards":
        return "Credit store, friends & rewards", [start_up(), mall(), award(), mail()]
    if kind == "recruit":
        return recruit_job(times or 4, True)
    if kind == "award":
        return "Claim daily & weekly rewards", [start_up(), award(), mail()]
    if kind == "mall":
        return "Credit store & friends", [start_up(), mall()]
    if kind == "annihilation":
        t = annihilation(times, potions)
        return t["name"], [start_up(), t]
    if kind == "daily":
        return "Daily routine", None
    if kind == "scan":
        # Read-only: opens the Depot and Operator screens and reads them.
        return "Scan depot & operators", [start_up(), {"name": "Scan depot", "type": "Depot",
                                                        "params": {"enable": True}},
                                           {"name": "Scan operators", "type": "OperBox",
                                            "params": {"enable": True}}]
    if kind == "startup":
        return "Open game", [start_up()]
    if kind == "close":
        return "Close game", [close_down()]
    raise ValueError(f"unknown job kind: {kind}")


EXTRAS = ("annihilation", "mall", "award")


def farm_with_extras(stage: str | None, times: int | None, potions: int, extras: list[str],
                     anni_times: int = 1) -> tuple[str, list[dict]]:
    """Farm plus the boxes ticked on the Farm card, in a sensible order:
    Annihilation first (weekly priority for sanity) -> farm -> credit store -> rewards last
    (so missions finished by farming get claimed too). stage=None: no farming, only the
    ticked boxes (e.g. just Annihilation)."""
    tasks = [start_up()]
    names = []
    if "annihilation" in extras:
        a = annihilation(anni_times, potions)
        tasks.append(a)
        names.append(a["name"])
    if stage is not None:
        f = fight(stage, times, None, potions)
        tasks.append(f)
        names.insert(0, f["name"])
    if "mall" in extras:
        tasks.append(mall())
        names.append("credit store")
    if "award" in extras:
        tasks += [award(), mail()]
        names.append("rewards")
    label = " + ".join(names)
    return (label[:1].upper() + label[1:]), tasks


def recruit_job(times: int = 4, expedite: bool = True) -> tuple[str, list[dict]]:
    t = recruit(times, expedite)
    label = f"Recruitment ×{t['params']['times']}" + (" with Expedited Plans" if expedite else "")
    return label, [start_up(), t]
