from kickbase_api.config import BASE_URL, get_json_with_token, parse_api_datetime

# All functions related to manager data

def get_managers(token, league_id):
    """Get a list of all managers in the league with their IDs and names."""

    url = f"{BASE_URL}/leagues/{league_id}/ranking"
    data = get_json_with_token(url, token)

    user_info = [(user["n"], user["i"]) for user in data["us"]]

    return user_info

def get_manager_info(token, league_id, manager_id):
    """Get detailed information about a specific manager in the league."""

    url = f"{BASE_URL}/leagues/{league_id}/managers/{manager_id}/dashboard"
    data = get_json_with_token(url, token)

    return data

def get_manager_transfers(token, league_id, manager_id, start):
    """Return post-reset purchases (1) and sales (2), newest first, by manager ID."""
    url = f"{BASE_URL}/leagues/{league_id}/managers/{manager_id}/transfer"
    transfers = []
    offset = 0
    seen = set()
    while True:
        page = get_json_with_token(f"{url}?start={offset}", token)["it"]
        if not page:
            break
        previous = len(seen)
        for trade in page:
            timestamp = parse_api_datetime(trade["dt"])
            if timestamp is None:
                raise ValueError("Invalid transfer date")
            if timestamp < start:
                return transfers
            if trade["tty"] not in (1, 2) or not isinstance(trade["trp"], int):
                raise ValueError("Unknown transfer direction or price")
            key = (timestamp, trade["pi"], trade["tty"], trade["trp"])
            if key not in seen:
                seen.add(key)
                transfers.append(trade)
        if len(seen) == previous:
            raise RuntimeError("Manager transfer pagination stopped advancing")
        offset += len(page)
    return transfers


def get_manager_squad(token, league_id, manager_id):
    url = f"{BASE_URL}/leagues/{league_id}/managers/{manager_id}/squad"
    return {str(p["pi"]): int(p["mv"]) for p in get_json_with_token(url, token)["it"]}
