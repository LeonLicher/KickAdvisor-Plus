import unittest
from unittest.mock import patch

import pandas as pd

from features.predictions.predictions import join_current_squad


class SquadTests(unittest.TestCase):
    def setUp(self):
        self.history = pd.DataFrame([
            (1, "Owner", "2026-12-24", 1_000_000),
            (1, "Owner", "2026-12-25", 980_000),
            (1, "Owner", "2026-12-26", None),
            (2, "New", "2026-12-24", 800_000),
            (2, "New", "2026-12-25", 920_000),
            (2, "New", "2026-12-25", 920_000),
            (3, "Sold", "2026-12-24", 500_000),
            (3, "Sold", "2026-12-25", 1_500_000),
        ], columns=["player_id", "last_name", "date", "mv"]).assign(team_name="Club")
        self.forecasts = pd.DataFrame([
            ("1", "2026-12-24", 300_000),
            ("1", "2026-12-25", 10_000),
            ("3", "2026-12-25", 99_000),
        ], columns=["player_id", "date", "predicted_mv_target"])

    @patch("features.predictions.predictions.get_players_in_squad")
    def test_current_roster_counts_new_signing_without_forecast_once(self, roster):
        roster.return_value = {"it": [{"i": "1", "prob": 1}, {"i": "2", "mv": 920_000}, {"i": "2"}]}
        squad = join_current_squad("token", "league", self.forecasts, self.history)
        self.assertEqual(squad["last_name"].tolist(), ["Owner", "New"])
        self.assertEqual(squad["mv_change_yesterday"].tolist(), [-20_000, 120_000])
        self.assertEqual(squad["predicted_mv_target"][0], 10_000)
        self.assertTrue(pd.isna(squad["predicted_mv_target"][1]))

    @patch("features.predictions.predictions.get_players_in_squad")
    def test_missing_day_and_missing_history_keep_players_without_inventing_change(self, roster):
        roster.return_value = {"it": [{"i": "1"}, {"i": "4", "ln": "Other", "mv": 750_000}]}
        self.history.loc[0, "date"] = "2026-12-23"
        squad = join_current_squad("token", "league", self.forecasts, self.history)
        self.assertEqual(squad["last_name"].tolist(), ["Owner", "Other"])
        self.assertEqual(squad["mv"].tolist(), [980_000, 750_000])
        self.assertTrue(squad["mv_change_yesterday"].isna().all())

    @patch("features.predictions.predictions.get_players_in_squad", return_value={"it": []})
    def test_empty_squad(self, roster):
        squad = join_current_squad("token", "league", self.forecasts, self.history)
        self.assertTrue(squad.empty)
