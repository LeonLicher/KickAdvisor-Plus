"""Reconstruct Classic league cash since the latest reset, in integer euros."""

from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from features.achievements import one_time_awards, print_achievements, record_validation
from features.budget_history import load_history, refresh_catalogue, save_history
from features.squad_history import BERLIN, record_squad_values
from kickbase_api.config import parse_api_datetime
from kickbase_api.league import get_league_overview
from kickbase_api.manager import get_managers, get_manager_info, get_manager_transfers
from kickbase_api.user import get_budget, get_user_id

POINT_BONUS_PER_POINT = 1_000


def assumed_login_bonus(start, now):
    """Assume one login per Berlin calendar day starting the day after reset."""
    days = (now.astimezone(BERLIN).date() - start.astimezone(BERLIN).date()).days
    ramp = min(days, 10)
    return 10_000 * ramp * (ramp + 1) // 2 + max(0, days - 10) * 100_000


def _tiers(counts, first_id, thresholds, value, previous=0):
    for award, threshold in enumerate(thresholds, first_id):
        if previous < threshold <= value:
            counts[award] += 1


def combine_transfers(transfers, auto_sales):
    """Treat forced sales as market sales, with each disposal recorded once."""
    def identity(row):
        return str(row["pi"]), row["trp"], parse_api_datetime(row["dt"])

    sales = {identity(t) for t in transfers if t["tty"] == 2}
    combined = list(transfers)
    for sale in auto_sales:
        if identity(sale) not in sales:
            combined.append({**sale, "tty": 2, "forced": True})
            sales.add(identity(sale))
    return sorted(combined, key=lambda row: parse_api_datetime(row["dt"]))


def transfer_ledger(transfers, auto_sales, *, profits=None):
    """A forced sale consumes the previous purchase, including on a later rebuy."""
    net = forced = 0
    purchases = {}
    counts = Counter()
    trades = combine_transfers(transfers, auto_sales)
    for trade in trades:
        player, price = str(trade["pi"]), trade["trp"]
        if trade["tty"] == 1:
            net -= price
            purchases[player] = None if trade.get("othnm") else price
            continue
        if trade.get("forced"):
            forced += price
        else:
            net += price
        paid = purchases.pop(player, None)
        if paid is None or trade.get("othnm"):
            continue
        profit = price - paid
        _tiers(counts, 701, (3_000_000, 5_000_000, 10_000_000, 25_000_000), profit)
        if profits is not None and profit >= 1_000_000:
            profits.append({"player": player, "date": trade["dt"], "profit": profit,
                            "forced": trade.get("forced", False)})
    return net, forced, len(trades), counts


def matchday_ledger(uid, days, issues, possible=None):
    points = wins = 0
    counts = Counter()
    for number, day in days.items():
        results = day["results"]
        if uid not in results:
            issues.add(f"missing day {number}")
            continue
        row = results[uid]
        score = row["points"]
        if score < 0:
            issues.add("negative point payout unverified")
        else:
            points += score
        if uid == day["winner"]:
            wins += 1
            counts[5] += 1
        _tiers(counts, 101, (1000, 1500, 2000), score)
        # Read the standings at settlement, never a later live season total.
        total = row["season_points"]
        _tiers(counts, 200, (1000, 5000, 15000, 30000, 40000), total, total - score)
        # Each tier is awarded once per matchday even with several top scorers.
        _tiers(counts, 300, (200, 300, 400, 500), row["best"])
        if day["mvp"] is None:
            issues.add(f"MVP unknown day {number}")
        elif day["mvp"] in row["players"]:
            counts[5001] += 1
        goals = row["goals"]
        if goals and goals == max(team["goals"] for team in results.values()):
            if sum(team["goals"] == goals for team in results.values()) == 1:
                counts[7502] += 1
            else:
                issues.add(f"goal tie day {number}")
                if possible is not None:
                    possible[7502] += 1
    return points, wins, counts


def public_awards(info, trade_count, trade_awards, wins, match_awards, issues):
    """Apply season milestones crossed since reset, including retained counters."""
    counts = trade_awards + match_awards
    for field, delta, first_id, tiers in (
        ("t", trade_count, 500, (1, 50, 250, 500, 1000)),
        ("mdw", wins, 1, (3, 5, 10, 25)),
    ):
        if not delta:
            continue
        total = info.get(field)
        if total is None or total < delta:
            issues.add(f"unverified {field} milestones")
            continue
        _tiers(counts, first_id, tiers, total, total - delta)
    return counts


def calc_manager_budgets(token, league_id, league_start_date=None, start_budget=None, *,
                         now=None, history_dir=".budget-history", rewards_enabled=True,
                         show_achievements=False):
    """Return actual own cash and itemized opponent projections, never scaled by rank."""
    overview = get_league_overview(token, league_id)
    start = parse_api_datetime(overview["start_date"] if league_start_date is None else league_start_date)
    opening = overview["start_budget"] if start_budget is None else start_budget
    now = now or datetime.now(timezone.utc)
    if start is None or start > now or not isinstance(opening, int):
        raise ValueError("Invalid league reset date or opening cash")
    print(f"Reset {start.astimezone(BERLIN).isoformat()} | Opening cash {opening:,} EUR")

    own_id = str(get_user_id(token))
    managers = {str(uid): name for name, uid in get_managers(token, league_id)}
    if own_id not in managers:
        raise ValueError("Signed-in account missing from the league ranking")
    history = load_history(token, league_id, own_id, managers, start,
                           overview["competition_id"], Path(history_dir), save=False)
    events = list(history["events"].values())
    sales = [e for e in events if e["kind"] == 32]
    login = sum(e["bn"] for e in events if e["kind"] == 22)
    own_awards = Counter(e["t"] for e in events if e["kind"] == 26)

    catalogue = refresh_catalogue(token, league_id, history)
    fresh = (overview.get("was_reset") is False and not overview.get("reset_count")
             and start == overview["start_date"] and "reset_type" not in history)
    assumed_login = assumed_login_bonus(start, now)
    rows = []
    for uid, name in managers.items():
        info = get_manager_info(token, league_id, uid)
        transfers = get_manager_transfers(token, league_id, uid, start)
        auto = [sale for sale in sales if sale["seller_id"] == uid]
        profits = []
        net, forced, trade_count, trade_awards = transfer_ledger(transfers, auto, profits=profits)
        issues = set()
        if any(s["forced"] and s["profit"] >= 3_000_000 for s in profits) and rewards_enabled:
            issues.add("forced sale bonus inferred")
        if not history["complete"]:
            issues.add("activity history gap")
        if any(sale["seller_id"] is None for sale in sales):
            issues.add("unidentified forced sale")
        snapshots = record_squad_values(
            token, league_id, uid, overview["competition_id"], start, now, opening,
            combine_transfers(transfers, auto), history, issues,
        )
        qualified, once, possible = one_time_awards(
            history, uid, profits, snapshots, fresh, issues
        )
        points, wins, match_awards = matchday_ledger(uid, history["days"], issues, possible)
        inferred = public_awards(info, trade_count, trade_awards, wins, match_awards, issues) + once

        def amount(counts):
            if not rewards_enabled:
                return 0
            value = 0
            for award, count in counts.items():
                price = catalogue.get(str(award), {}).get("er")
                if price is None:
                    issues.add(f"missing payout {award}")
                else:
                    value += price * count
            return value

        public_prizes = amount(inferred)
        possible_extra = amount(possible)
        payout = points * POINT_BONUS_PER_POINT
        base = opening + net + forced + payout
        projected = base + assumed_login + public_prizes
        history.setdefault("managers", {})[uid] = {
            "inferred": dict(inferred), "qualified": qualified, "possible": dict(possible),
            "profits": profits, "public_projection": projected,
            "net_trades": net, "auto_sales": forced, "point_cash": payout,
            "assumed_login": assumed_login, "public_award_cash": public_prizes,
        }
        if uid == own_id:
            prizes, daily = amount(own_awards), login
            replay = base + daily + prizes
            cash = get_budget(token, league_id)
            check = record_validation(
                history, now.astimezone(BERLIN), cash, projected, replay, login - assumed_login,
                inferred, own_awards, public_prizes, prizes,
            )
            print(f"Own account | API {cash:,} EUR | public projection {projected:,} EUR "
                  f"| private replay {replay:,} EUR")
            print(f"API minus public {check['public_gap']:+,} EUR | login {check['login_delta']:+,} "
                  f"| awards {check['award_delta']:+,} | unexplained {check['unexplained']:+,}")
            status = "API"
            possible_extra = 0
            if cash != replay:
                issues.add(f"API minus replay {cash-replay:+,}")
            if projected != cash:
                issues.add(f"API minus public {cash-projected:+,}")
        else:
            cash, daily, prizes = projected, assumed_login, public_prizes
            status = "Projected" if not issues else "Partial"
        rows.append({
            "Manager ID": uid, "User": name, "Budget": cash, "Team Value": int(info["tv"]),
            "Total Wealth": int(info["tv"]) + cash, "Source": status,
            "Net Trades": net, "Auto Sales": forced, "Point Cash": payout,
            "Login": daily, "Awards": prizes, "Possible extra": possible_extra,
            "Notes": ", ".join(sorted(issues)),
        })

    save_history(Path(history_dir), history)
    if show_achievements:
        print_achievements(catalogue, history, managers)
    # Keep a stable key for the squad lookup even when two managers share a name.
    result = pd.DataFrame(rows).set_index("Manager ID")
    result["Max Negative"] = -(result["Total Wealth"] * 33 // 100)
    result["Available Budget"] = result["Budget"] - result["Max Negative"]
    return result.sort_values("Total Wealth", ascending=False)
