import unittest
from unittest.mock import patch

import pandas as pd
from requests import HTTPError

from features.predictions.predictions import add_manager_squad_changes, join_current_squad, latest_player_values
from features.predictions.preprocessing import preprocess_player_data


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

    def test_forecast_uses_only_the_common_update_before_and_after_publication(self):
        history = self.history.assign(team_id=1, t1=1, t2=2, md="2026-12-27")
        for date, expected in [("2026-12-25", [1, 2, 3]), ("2026-12-26", [1, 2])]:
            with self.subTest(date=date):
                if date == "2026-12-26":
                    history.loc[2, "mv"] = 1_200_000
                    history.loc[len(history)] = history.iloc[2].to_dict() | {"player_id": 2}
                values = latest_player_values(history)
                training, forecast = preprocess_player_data(history, values["date"].max())
                self.assertEqual(forecast["player_id"].tolist(), expected)
                self.assertTrue((forecast["date"] == pd.Timestamp(date)).all())
                self.assertTrue((training["date"] < pd.Timestamp(date)).all())

    @patch("features.predictions.predictions.get_players_in_squad")
    def test_current_roster_counts_new_signing_without_forecast_once(self, roster):
        roster.return_value = {"it": [{"i": "1", "prob": 1}, {"i": "2", "mv": 920_000}, {"i": "2"}]}
        squad = join_current_squad("token", "league", self.forecasts, latest_player_values(self.history))
        self.assertEqual(squad["last_name"].tolist(), ["Owner", "New"])
        self.assertEqual(squad["mv_change_yesterday"].tolist(), [-20_000, 120_000])
        self.assertEqual(squad["predicted_mv_target"][0], 10_000)
        self.assertTrue(pd.isna(squad["predicted_mv_target"][1]))

    @patch("features.predictions.predictions.get_players_in_squad")
    def test_missing_day_and_missing_history_keep_players_without_inventing_change(self, roster):
        roster.return_value = {"it": [{"i": "1"}, {"i": "4", "ln": "Other", "mv": 750_000}]}
        self.history.loc[0, "date"] = "2026-12-23"
        squad = join_current_squad("token", "league", self.forecasts, latest_player_values(self.history))
        self.assertEqual(squad["last_name"].tolist(), ["Owner", "Other"])
        self.assertEqual(squad["mv"].tolist(), [980_000, 750_000])
        self.assertTrue(squad["mv_change_yesterday"].isna().all())

    @patch("features.predictions.predictions.get_players_in_squad", return_value={"it": []})
    def test_empty_squad(self, roster):
        squad = join_current_squad("token", "league", self.forecasts, latest_player_values(self.history))
        self.assertTrue(squad.empty)

    @patch("features.predictions.predictions.get_manager_squad")
    def test_manager_totals_use_current_rosters_by_id_and_one_common_update(self, roster):
        self.history.loc[2, "mv"] = 1_200_000  # isolated quote for the next day
        values = latest_player_values(self.history)
        budgets = pd.DataFrame({
            "User": ["Same", "Same", "Me"], "Source": ["Projected", "Partial", "API"],
            "Team Value": [1_900_000, 1_500_000, 2_000_000],
        }, index=["b", "a", "own"])
        roster.side_effect = [{"1": 980_000, "2": 920_000}, {"3": 1_500_000}]
        own = pd.DataFrame({"mv_change_yesterday": [-50_000, 10_000]})
        result = add_manager_squad_changes("token", "league", budgets, values, own)
        self.assertEqual([call.args[-1] for call in roster.call_args_list], ["b", "a"])
        self.assertEqual(result["Squad 1d"].to_dict(), {"b": 100_000, "a": 1_000_000, "own": -40_000})
        self.assertFalse(result["Partial 1d"].any())
        pd.testing.assert_frame_equal(result[budgets.columns], budgets)

    @patch("features.predictions.predictions.get_manager_squad")
    def test_missing_roster_partial_total_and_empty_squad_are_distinct(self, roster):
        budgets = pd.DataFrame({"Source": ["Projected"] * 4, "Team Value": [1, 2, 3, 0]})
        roster.side_effect = [HTTPError(), {"1": 980_000, "4": 500_000}, {"4": 500_000}, {}]
        result = add_manager_squad_changes("t", "league", budgets, latest_player_values(self.history), None)
        self.assertTrue(pd.isna(result.loc[0, "Squad 1d"]))
        self.assertEqual(result.loc[1, "Squad 1d"], -20_000)
        self.assertTrue(pd.isna(result.loc[2, "Squad 1d"]))
        self.assertEqual(result.loc[3, "Squad 1d"], 0)
        self.assertEqual(result["Partial 1d"].tolist(), [False, True, False, False])
