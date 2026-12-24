"""Separate evidence of qualifying for an award from confirmation of payment."""

from collections import Counter


def prior_qualifications(history, uid):
    """The public model must not learn from the signed-in user's private awards."""
    scope = history["scope"]
    earlier = sorted(
        (period for period in history["previous"].values()
         if period["scope"][:2] == scope[:2] and period["scope"][2] < scope[2]),
        key=lambda period: period["scope"][2],
    )
    seen = set()
    for period in earlier + [history]:
        # A soft reset (type 2) preserves achievements. Hard-reset rules for
        # silver and higher team values conflict in the help centre.
        if period.get("reset_type") != 2:
            seen.difference_update(range(401, 405))
        if period is not history:
            seen.update(period.get("managers", {}).get(uid, {}).get("qualified", []))
    return seen


def one_time_awards(history, uid, profits, snapshots, fresh_league, issues):
    """Return qualifying IDs, inferred first awards and unresolved candidates."""
    seen = prior_qualifications(history, uid)
    qualified = set()
    possible = Counter()
    if profits:
        qualified.add(700)
    for day in history["days"].values():
        result = day["results"].get(uid)
        if result and result["points"] >= 500:
            qualified.add(100)
    for snapshot in snapshots.values():
        if len(snapshot["players"]) >= 25:
            qualified.add(3000)
        for tier, millions in enumerate((125, 150, 200, 250, 350), 400):
            if snapshot["value"] < millions * 1_000_000 or tier in seen:
                continue
            if snapshot["cash_before_bonuses"] > 0:
                qualified.add(tier)
            else:
                # The login and award timing at valuation is private.
                possible[tier] = 1

    earned = Counter()
    for award in qualified:
        possible.pop(award, None)
        if award in seen:
            continue
        if fresh_league and history["complete"]:
            earned[award] = 1
        else:
            possible[award] = 1
    if possible:
        issues.add("unverified eligibility " + "/".join(map(str, sorted(possible))))
    return sorted(qualified), earned, possible


def record_validation(history, now, actual, projected, replay, login_delta,
                      public_awards, confirmed_awards, public_prizes, paid_prizes):
    """Keep distinct checks within a day while making identical reruns idempotent."""
    check = {
        "api": actual, "public_projection": projected, "private_replay": replay,
        "public_gap": actual - projected, "login_delta": login_delta,
        "award_delta": paid_prizes - public_prizes, "unexplained": actual - replay,
        "missed_awards": {str(k): v for k, v in (confirmed_awards - public_awards).items()},
        "unconfirmed_awards": {str(k): v for k, v in (public_awards - confirmed_awards).items()},
    }
    log = history.setdefault("validation", {}).setdefault(now.date().isoformat(), [])
    if not log or any(log[-1].get(k) != v for k, v in check.items()):
        log.append({"at": now.isoformat(), **check})
    return check


def print_achievements(catalogue, history, managers):
    """Show the league's active reward definitions and supporting evidence."""
    print("\nAchievement catalogue (EUR per occurrence)")
    for item in sorted(catalogue.values(), key=lambda row: row["t"]):
        price = f"{item['er']:,}" if item.get("er") is not None else "unknown"
        print(f"{item['t']:>4}  {item['n']:<30} {price:>10}  {item.get('d', '')}")
    print("\nPublic award breakdown since reset")
    for uid, name in managers.items():
        manager = history["managers"][uid]
        for field in ("inferred", "possible"):
            for award, count in manager[field].items():
                item = catalogue.get(str(award), {})
                label = item.get("n", str(award))
                print(f"{name} | {field} | {count} x {label}")
