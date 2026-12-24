"""Reconstruct the squad at the Berlin market update by reversing subsequent trades."""

from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from kickbase_api.config import parse_api_datetime
from kickbase_api.manager import get_manager_squad
from kickbase_api.player import get_player_market_value

BERLIN = ZoneInfo("Europe/Berlin")


def record_squad_values(token, league_id, uid, competition_id, start, now, opening,
                        movements, history, issues):
    """Only store dated valuations, with a conservative positive-cash check.

    The published valuation date may lag the nominal 22:00 update. Never substitute
    an adjacent day's price or current squad for a missing historical observation.
    """
    snapshots = history.setdefault("squads", {}).setdefault(uid, {})
    first = start.astimezone(BERLIN).date()
    if start.astimezone(BERLIN).time() > time(22):
        first += timedelta(days=1)
    local = now.astimezone(BERLIN)
    end = local.date() if local.time() >= time(22) else local.date() - timedelta(days=1)
    if first < end - timedelta(days=364):
        issues.add("older squad prices unavailable")
        first = end - timedelta(days=364)
    missing = [first + timedelta(days=n) for n in range((end - first).days + 1)
               if (first + timedelta(days=n)).isoformat() not in snapshots]
    if not missing:
        return snapshots
    current = get_manager_squad(token, league_id, uid)
    squad = set(current)
    trades = sorted(movements, key=lambda x: parse_api_datetime(x["dt"]))
    cash = opening + sum(x["trp"] if x["tty"] == 2 else -x["trp"] for x in trades)
    prices = {}

    def fetch(player):
        if player not in prices:
            prices[player] = {
                entry["date"]: int(entry["mv"])
                for entry in get_player_market_value(token, competition_id, player, 365)
            }
        return prices[player]

    # Date the current squad prices using a player from the same API update.
    reference = next(iter(current), None)
    latest = max(fetch(reference), default=None) if reference else None
    if latest and fetch(reference)[latest] != current[reference]:
        latest = None

    for day in reversed(missing):
        cutoff = datetime.combine(day, time(22), BERLIN)
        while trades and parse_api_datetime(trades[-1]["dt"]) > cutoff:
            trade = trades.pop()
            player = str(trade["pi"])
            if (player in squad) != (trade["tty"] == 1):
                issues.add("squad transfer mismatch")
                return snapshots
            if trade["tty"] == 1:
                squad.remove(player)
                cash += trade["trp"]
            else:
                squad.add(player)
                cash -= trade["trp"]
        key = day.isoformat()
        values = [current[p] if key == latest and p in current else fetch(p).get(key)
                  for p in squad]
        if None in values:
            issues.add(f"missing player prices {key}")
            continue
        snapshots[key] = {"value": sum(values), "players": sorted(squad), "cash_before_bonuses": cash}
    return snapshots
