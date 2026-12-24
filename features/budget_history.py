"""Keep the cash events that disappear from Kickbase's rolling feed."""

import json
import os

from kickbase_api.config import parse_api_datetime
from kickbase_api.league import get_league_activities, get_settled_day
from kickbase_api.others import get_achievements, get_achievement_detail

# Deliberately exclude ordinary trades (15). Manager history has them by ID.
FIELDS = {17: ("day", "i"), 22: ("bn",), 26: ("t",), 32: ("pi", "slr", "trp")}


def _storage(root):
    key = os.getenv("BUDGET_HISTORY_KEY")
    if key:
        from cryptography.fernet import Fernet
        return root / "history.enc", Fernet(key)
    if os.getenv("GITHUB_ACTIONS"):
        print("No BUDGET_HISTORY_KEY. Using only this run's activity history.")
        return None, None
    return root / "history.json", None


def load_history(token, league_id, own_id, managers, start, competition_id, root, *, save=True):
    """Merge overlapping feeds. A missing interval stays visible until backfilled."""
    path, cipher = _storage(root)
    scope = [str(league_id), own_id, start.isoformat()]
    history = {}
    if path and path.exists():
        raw = path.read_bytes()
        history = json.loads(cipher.decrypt(raw) if cipher else raw)
    # Earlier versions stored a single period. Migrate it without losing events.
    if "scope" in history:
        history = {"periods": {period_key(history["scope"]): history}}
    periods = history.get("periods", {})
    history = periods.pop(period_key(scope), {
        "scope": scope, "events": {}, "days": {}, "complete": False,
    })
    history["previous"] = periods

    events = history["events"]
    feed = list(get_league_activities(token, league_id, start))
    if not feed:
        history["complete"] = False
    else:
        oldest = min(parse_api_datetime(item["dt"]) for item in feed)
        if oldest <= start:
            history["complete"] = True
        elif history.get("latest") is None or oldest > parse_api_datetime(history["latest"]):
            history["complete"] = False
        history["latest"] = max(parse_api_datetime(item["dt"]) for item in feed).isoformat()

    for item in feed:
        kind = item["t"]
        if kind == 23 and parse_api_datetime(item["dt"]) == start:
            history["reset_type"] = item["data"].get("t")
        if kind not in FIELDS or parse_api_datetime(item["dt"]) < start:
            continue
        key = str(item["i"])
        data = {field: item["data"][field] for field in FIELDS[kind]}
        if kind == 32:
            # Resolve the display name once, before a manager can rename their account.
            if key in events and events[key].get("seller_id"):
                continue
            seller = data.pop("slr")
            matches = [uid for uid, name in managers.items() if name == seller]
            data["seller_id"] = matches[0] if len(matches) == 1 else None
        events[key] = {"kind": kind, "dt": item["dt"], **data}

    for event in events.values():
        if event["kind"] != 17:
            continue
        day = str(event["day"])
        if day not in history["days"]:
            history["days"][day] = get_settled_day(
                token, league_id, managers, competition_id, int(day)
            )
        history["days"][day]["winner"] = str(event["i"])

    if save:
        save_history(root, history)
    return history


def period_key(scope):
    return json.dumps(scope, separators=(",", ":"))


def save_history(root, history):
    path, cipher = _storage(root)
    if path is None:
        return
    periods = dict(history["previous"])
    periods[period_key(history["scope"])] = {
        key: value for key, value in history.items() if key != "previous"
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = json.dumps({"periods": periods}).encode()
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(cipher.encrypt(raw) if cipher else raw)
    tmp.replace(path)


def refresh_catalogue(token, league_id, history):
    """Refresh descriptions and prices at reset and on changes to the account list."""
    catalogue = history.setdefault("catalogue", {})
    for item in get_achievements(token, league_id):
        key = str(item["t"])
        previous = catalogue.get(key, {})
        if previous.get("summary") != item:
            details = get_achievement_detail(token, league_id, item["t"])
            catalogue[key] = {"summary": item, **details}
    return catalogue
