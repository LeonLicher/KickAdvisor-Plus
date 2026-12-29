from kickbase_api.league import get_league_id
from kickbase_api.user import login
from features.budgets import calc_manager_budgets
from dotenv import load_dotenv
import os
import sys
import pandas as pd

# Load environment variables from .env file
load_dotenv()

# ----------------- Notes & TODOs -----------------

# TODO Fix the UTC timezone problems in the github actions scheduling
# TODO Add prediction of 3, 7 days, to give more context
# TODO Based upon the overpay of the other users, calculate a max price to pay for a player
# TODO Add features like starting 11 probability, injuries, ...

# ----------------- SYSTEM PARAMETERS -----------------
# Should be left unchanged unless you know what you're doing

last_mv_values = 365    # in days, max 365
last_pfm_values = 50    # in matchdays, max idk

# which features to use for training and prediction
features = [
    "p", "mv", "days_to_next", 
    "mv_change_1d", "mv_trend_1d", 
    "mv_change_3d", "mv_vol_3d",
    "mv_trend_7d", "market_divergence"
]

# what column to learn and predict on
target = "mv_target_clipped"

# Set dot as thousands separator for better readability
pd.options.display.float_format = lambda x: '{:,.0f}'.format(x).replace(',', '.')

# Show all columns when displaying dataframes
pd.set_option("display.max_columns", None)
pd.set_option("display.max_rows", None)
pd.set_option("display.width", 1000)

# ----------------- USER SETTINGS -----------------
# Adjust these settings to your preferences

competition_ids = [1]                   # 1 = Bundesliga, 2 = 2. Bundesliga, 3 = La Liga
league_name = "Kegelbrüder OS"  # Name of your league, must be exact match, can be done via env or hardcoded
email = os.getenv("EMAIL_USER")         # Email to send recommendations to, can be the same as EMAIL_USER or different

# The league start date (or date of the last reset) and the start budget are read from the
# Kickbase API, so nothing has to be updated by hand when the league is reset. Only override
# these if the API reports something wrong for your league.
start_budget = None
league_start_date = None

# ---------------------------------------------------

# Load environment variables and login to kickbase
USERNAME = os.getenv("KICK_USER") # DO NOT CHANGE THIS, YOU MUST SET THOSE IN GITHUB SECRETS OR A .env FILE
PASSWORD = os.getenv("KICK_PASS") # DO NOT CHANGE THIS, YOU MUST SET THOSE IN GITHUB SECRETS OR A .env FILE
token = login(USERNAME, PASSWORD)
print("\nLogged in to Kickbase.")

# Get league ID
league_id = get_league_id(token, league_name)

# Reconcile the signed-in account before training or sending mail.
show_achievements = "--achievements" in sys.argv
manager_budgets_df = calc_manager_budgets(
    token, league_id, league_start_date, start_budget, show_achievements=show_achievements
)
print("\n=== Manager Budgets ===")
print(manager_budgets_df.to_string(index=False))
print("Projected rows assume daily logins. Possible extra lists unresolved award amounts excluded from cash. Other gaps may remain.")
if show_achievements or "--budgets-only" in sys.argv:
    sys.exit(0)

from IPython.display import display
from features.predictions.predictions import (
    add_manager_squad_changes, join_current_market, join_current_squad,
    latest_player_values, live_data_predictions,
)
from features.predictions.preprocessing import preprocess_player_data, split_data
from features.predictions.modeling import train_model, evaluate_model
from features.notifier import send_mail
from features.predictions.data_handler import (
    create_player_data_table,
    check_if_data_reload_needed,
    save_player_data_to_db,
    load_player_data_from_db,
)

# Data handling
create_player_data_table()
reload_data = check_if_data_reload_needed()
save_player_data_to_db(token, competition_ids, last_mv_values, last_pfm_values, reload_data)
player_df = load_player_data_from_db()
print("\nData loaded from database.")

# Use the same market update for forecasts and squad changes.
values = latest_player_values(player_df)
proc_player_df, today_df = preprocess_player_data(player_df, values["date"].max())
X_train, X_test, y_train, y_test = split_data(proc_player_df, features, target)
print("\nData preprocessed.")

# Train and evaluate the model
model = train_model(X_train, y_train)
signs_percent, rmse, mae, r2 = evaluate_model(model, X_test, y_test)
print(f"\nModel evaluation:\nSigns correct: {signs_percent:.2f}%\nRMSE: {rmse:.2f}\nMAE: {mae:.2f}\nR2: {r2:.2f}")

# Make live data predictions
live_predictions_df = live_data_predictions(today_df, model, features)

# Join with current available players on the market
market_recommendations_df = join_current_market(token, league_id, live_predictions_df)
print("\n=== Market Recommendations ===")
display(market_recommendations_df)

# Join with current players on the team
squad_recommendations_df = join_current_squad(token, league_id, live_predictions_df, values)
manager_budgets_df = add_manager_squad_changes(
    token, league_id, manager_budgets_df, values, squad_recommendations_df
)
print("\n=== Squad Recommendations ===")
display(squad_recommendations_df)

# Send email with recommendations
send_mail(manager_budgets_df, market_recommendations_df, squad_recommendations_df, email)
