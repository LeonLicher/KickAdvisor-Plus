from kickbase_api.league import get_league_players_on_market
from kickbase_api.manager import get_manager_squad
from kickbase_api.user import get_players_in_squad
from requests import RequestException
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
import pandas as pd
import numpy as np

def live_data_predictions(today_df, model, features):
    """Make live data predictions for today_df using the trained model"""

    # Set features and copy df
    today_df_features = today_df[features]
    today_df_results = today_df.copy()

    # Predict mv_target
    today_df_results["predicted_mv_target"] = np.round(model.predict(today_df_features), 2)

    # Sort by predicted_mv_target descending
    today_df_results = today_df_results.sort_values("predicted_mv_target", ascending=False)

    # Filter date to today or yesterday if before 22:15, because mv is updated around 22:15
    now = datetime.now(ZoneInfo("Europe/Berlin"))
    cutoff_time = now.replace(hour=22, minute=15, second=0, microsecond=0)
    date = (now - timedelta(days=1)) if now <= cutoff_time else now
    date = date.date()

    # Drop rows where NaN mv
    today_df_results = today_df_results.dropna(subset=["mv"])

    # Keep only relevant columns
    today_df_results = today_df_results[["player_id", "first_name", "last_name", "position", "team_name", "date", "mv_change_1d", "mv_trend_1d", "mv", "predicted_mv_target"]]

    return today_df_results


def latest_player_values(player_df):
    """Compare the same two market updates for everyone, including players without forecasts."""
    prices = player_df.loc[player_df["mv"] > 0, ["player_id", "last_name", "team_name", "date", "mv"]].copy()
    prices["player_id"] = prices["player_id"].astype(str)
    prices["date"] = pd.to_datetime(prices["date"])
    prices = prices.drop_duplicates(["player_id", "date"]).set_index("player_id")
    # A newly listed player can already have a quote for the next update.
    latest = prices.groupby(level=0)["date"].max().mode().max()
    current = prices[prices["date"] == latest].copy()
    previous = prices[prices["date"] == latest - pd.Timedelta(days=1)]
    current["mv_change_yesterday"] = current["mv"] - previous["mv"]
    return current


def join_current_squad(token, league_id, today_df_results, values):
    """Price today's roster at both updates, regardless of purchase date or forecast availability."""
    players = get_players_in_squad(token, league_id)["it"]
    squad = pd.DataFrame(players, columns=["i", "ln", "mv", "prob"]).rename(
        columns={"i": "player_id", "mv": "live_mv", "prob": "s_11_prob"}
    )
    squad["player_id"] = squad["player_id"].astype(str)
    squad = squad.drop_duplicates("player_id").set_index("player_id")

    latest = values["date"].max()
    squad = squad.join(values)
    squad["last_name"] = squad["last_name"].fillna(squad["ln"])
    squad["mv"] = squad["mv"].fillna(squad["live_mv"])

    forecasts = today_df_results.loc[pd.to_datetime(today_df_results["date"]) == latest,
                                     ["player_id", "predicted_mv_target"]].copy()
    forecasts["player_id"] = forecasts["player_id"].astype(str)
    squad = squad.join(forecasts.drop_duplicates("player_id").set_index("player_id"))
    columns = ["last_name", "team_name", "mv", "mv_change_yesterday", "predicted_mv_target", "s_11_prob"]
    return squad[columns].sort_values("predicted_mv_target", ascending=False, kind="stable").reset_index(drop=True)


def add_manager_squad_changes(token, league_id, budgets, values, own_squad):
    """Sum current holdings, independent of trades and changes to cash balances."""
    totals, partial = [], []
    for uid, manager in budgets.iterrows():
        if manager["Source"] == "API":
            changes = own_squad["mv_change_yesterday"]
        else:
            try:
                roster = get_manager_squad(token, league_id, uid)
            except (RequestException, KeyError, TypeError, ValueError):
                # An unavailable roster should not suppress the rest of the report.
                totals.append(None)
                partial.append(False)
                continue
            changes = values["mv_change_yesterday"].reindex(roster.keys())
        total = changes.sum(min_count=1)
        if changes.empty and manager["Team Value"] == 0:
            total = 0
        totals.append(total)
        partial.append(pd.notna(total) and changes.isna().any())
    return budgets.assign(**{"Squad 1d": totals, "Partial 1d": partial})


# TODO Add fail-safe check before player expires if the prob (starting 11) is still high, so no injuries or anything. if it dropped. dont bid / reccommend
def join_current_market(token, league_id, today_df_results):
    """Join the live predictions with the current market data to get bid recommendations"""

    players_on_market = get_league_players_on_market(token, league_id)

    # players_on_market to DataFrame
    market_df = pd.DataFrame(players_on_market)
    
    # Sort market_df by the merge key "id" before merging
    market_df = market_df.sort_values("id")

    # Join market_df ("id") with today_df ("player_id")
    bid_df = (
        pd.merge(today_df_results, market_df, left_on="player_id", right_on="id")
        .drop(columns=["id"])
    )

    # exp contains seconds until expiration
    bid_df["hours_to_exp"] = np.round((bid_df["exp"] / 3600), 2)

    # check if current sysdate + hours_to_exp is after the next 22:00
    now = datetime.now(ZoneInfo("Europe/Berlin"))
    next_22 = now.replace(hour=22, minute=0, second=0, microsecond=0)
    diff = np.round((next_22 - now).total_seconds() / 3600, 2)

    # If hours_to_exp < diff then it expires today
    bid_df["expiring_today"] = bid_df["hours_to_exp"] < diff

    # Drop rows where predicted_mv_target is less than 5000
    bid_df = bid_df[bid_df["predicted_mv_target"] > 5000]

    # Sort by predicted_mv_target descending
    bid_df = bid_df.sort_values("predicted_mv_target", ascending=False)

    # Rename prob to s_11_prob for better understanding
    if "prob" not in bid_df.columns:
        bid_df["prob"] = np.nan  # Placeholder for non-pro users
    bid_df = bid_df.rename(columns={"prob": "s_11_prob"})

    # Rename mv_change_1d to mv_change_yesterday for better understanding
    bid_df = bid_df.rename(columns={"mv_change_1d": "mv_change_yesterday"})

    # Keep only relevant columns
    bid_df = bid_df[["last_name", "team_name", "mv", "mv_change_yesterday", "predicted_mv_target", "s_11_prob", "hours_to_exp", "expiring_today"]]

    return bid_df
