from kickbase_api.config import BASE_URL, get_json_with_token, parse_api_datetime

# All functions related to league data

def get_league_id(token, league_name):
    """Get the league ID based on the league name."""

    league_infos = get_leagues_infos(token)

    matches = [league for league in league_infos if not league_name or league["name"] == league_name]
    if len(matches) != 1:
        raise ValueError(f"Expected one matching league for {league_name!r}, found {len(matches)}")
    return matches[0]["id"]

def get_leagues_infos(token):
    """Get information about all leagues the user is part of."""

    url = f"{BASE_URL}/leagues/selection"
    data = get_json_with_token(url, token)

    result = []

    for item in data.get("it", []):
        result.append({
            "id": item.get("i"),
            "name": item.get("n")
        })

    return result

def get_league_overview(token, league_id):
    """Get league metadata, including when the league last started/reset and its start budget.

    'dt' is the timestamp of the league creation or, if the league has been reset, of the
    most recent reset. Deriving it from the API keeps budget calculations correct after a
    reset without anyone having to update a hardcoded date.
    """

    url = f"{BASE_URL}/leagues/{league_id}/overview"
    data = get_json_with_token(url, token)

    return {
        "name": data.get("lnm"),
        "start_date": parse_api_datetime(data.get("dt")),
        "start_budget": data.get("b"),
        "was_reset": bool(data.get("isr", False)),
        "reset_count": data.get("rsn", 0),
        "competition_id": data.get("cpi"),
    }

def get_league_activities(token, league_id, start):
    """Read the newest-first feed through the reset, including a boundary marker.

    The server can retain less than a season even with very large page sizes.
    Ordinary transfers are retrieved independently from manager histories.
    """
    seen = set()
    offset = 0
    while True:
        url = f"{BASE_URL}/leagues/{league_id}/activitiesFeed?start={offset}&max=5000"
        page = get_json_with_token(url, token)["af"]
        if not page:
            return
        previous = len(seen)
        for event in page:
            if event["i"] in seen:
                continue
            seen.add(event["i"])
            timestamp = parse_api_datetime(event["dt"])
            if timestamp is None:
                raise ValueError("Invalid activity date")
            yield event
            if timestamp < start:
                return
        if len(seen) == previous:
            raise RuntimeError("Activity feed pagination stopped advancing")
        offset += len(page)


def get_settled_day(token, league_id, manager_ids, competition_id, day):
    """Fetch the settled lineups. The competition leaderboard only serves its latest day."""
    ranking = get_json_with_token(f"{BASE_URL}/leagues/{league_id}/ranking?dayNumber={day}", token)
    if int(ranking["day"]) != day:
        raise ValueError(f"Unexpected ranking for matchday {day}")
    standings = {str(user["i"]): user for user in ranking["us"]}
    results = {}
    for manager_id in manager_ids:
        url = f"{BASE_URL}/leagues/{league_id}/users/{manager_id}/teamcenter?dayNumber={day}"
        data = get_json_with_token(url, token)
        team = standings.get(manager_id)
        if team is None:
            continue
        lineup = data["lp"]
        results[manager_id] = {
            "points": team["mdp"],
            "season_points": team["sp"],
            "best": max((p["p"] for p in lineup if p.get("p") is not None), default=0),
            "goals": sum(player.get("k", []).count(1) for player in lineup),
            "players": [str(player["i"]) for player in lineup],
        }
    leaderboard = get_json_with_token(f"{BASE_URL}/competitions/{competition_id}/players", token)
    mvp = None
    if int(leaderboard["day"]) == day and leaderboard["it"]:
        best = max(player["p"] for player in leaderboard["it"])
        leaders = [str(p["pi"]) for p in leaderboard["it"] if p["p"] == best]
        if len(leaders) == 1:
            mvp = leaders[0]
    return {"results": results, "mvp": mvp}


def get_league_players_on_market(token, league_id):
    """Get all players currently available on the market in the league."""

    url = f"{BASE_URL}/leagues/{league_id}/market"
    data = get_json_with_token(url, token)

    result = []

    for player in data.get('it', []):
        result.append({
            'id': player.get('i'),
            'prob': player.get('prob'),
            "exp": player.get("exs"),
        })

    return result

def get_league_ranking(token, league_id):
    """Get the overall league ranking."""
    
    url = f"{BASE_URL}/leagues/{league_id}/ranking"
    data = get_json_with_token(url, token)

    players = [(user["n"], user["sp"]) for user in data["us"]]

    # Sort by score (descending)
    ranked = sorted(players, key=lambda x: x[1], reverse=True)

    return ranked