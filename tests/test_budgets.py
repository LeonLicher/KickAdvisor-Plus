import json
import os
import unittest
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from cryptography.fernet import Fernet

from features.achievements import one_time_awards, record_validation
from features.budget_history import load_history, refresh_catalogue, save_history
from features.squad_history import record_squad_values
from features.budgets import (
    assumed_login_bonus, calc_manager_budgets, matchday_ledger, public_awards, transfer_ledger,
)
from kickbase_api.config import parse_api_datetime as dt
from kickbase_api.league import get_league_activities, get_league_id, get_settled_day
from kickbase_api.manager import get_manager_transfers

START = dt("2026-12-23T10:00:27+01:00")
NOW = dt("2026-12-24T11:00:00Z")


def event(key, kind, when, **data):
    return {"i": key, "t": kind, "dt": when.isoformat(), "data": data}


def trade(player, direction, price, when=NOW, **kwargs):
    return {"pi": player, "tty": direction, "trp": price, "dt": when.isoformat(), **kwargs}


class LedgerTests(unittest.TestCase):
    def test_calendar_days_include_dst_and_cap_at_ten(self):
        self.assertEqual(assumed_login_bonus(START, START), 0)
        self.assertEqual(assumed_login_bonus(START, dt("2026-12-23T23:00Z")), 10_000)
        self.assertEqual(assumed_login_bonus(START, dt("2027-01-03T08:00Z")), 650_000)
        self.assertEqual(assumed_login_bonus(dt("2026-03-28T22:30Z"), dt("2026-03-29T22:01Z")), 30_000)

    @patch("kickbase_api.manager.get_json_with_token")
    def test_manager_history_pages_overlap_and_reset_instant_is_inclusive(self, api):
        a, b = trade(1, 1, 10), trade(2, 2, 20, START)
        old = trade(3, 2, 30, dt("2026-12-23T09:00:26Z"))
        api.side_effect = [{"it": [a]}, {"it": [a, b, old]}]
        self.assertEqual(get_manager_transfers("token", 1, 2, START), [a, b])
        self.assertIn("start=1", api.call_args.args[0])

    @patch("kickbase_api.manager.get_json_with_token")
    def test_stalled_page_fails_instead_of_double_counting(self, api):
        api.return_value = {"it": [trade(1, 1, 10)]}
        with self.assertRaises(RuntimeError):
            get_manager_transfers("token", 1, 2, START)

    @patch("kickbase_api.league.get_json_with_token")
    def test_feed_overlap(self, api):
        first = event(1, 22, NOW, bn=10_000)
        second = event(2, 23, START)
        api.side_effect = [{"af": [first]}, {"af": [first, second]}, {"af": []}]
        self.assertEqual(list(get_league_activities("token", 1, START)), [first, second])

    @patch("kickbase_api.league.get_leagues_infos")
    def test_no_fallback_to_unrelated_league(self, leagues):
        leagues.return_value = [{"name": "another", "id": 1}]
        with self.assertRaises(ValueError):
            get_league_id("token", "intended")

    def test_allocations_direct_deals_and_forced_sales(self):
        trades = [
            trade(1, 2, 6_000_000), trade(1, 1, 1_000_000, START),
            trade(2, 2, 7_000_000), trade(2, 1, 1_000_000, START, othnm="manager"),
            trade(3, 2, 10_000_000),
        ]
        auto = [trade(4, 2, 2_500_000), trades[4]]
        self.assertEqual(transfer_ledger(trades, auto),
                         (21_000_000, 2_500_000, 6, Counter({701: 1, 702: 1})))

    def test_forced_sale_profit_boundaries_and_same_player_repurchase(self):
        for gain, count in [(2_999_999, 0), (3_000_000, 1), (5_000_000, 2),
                            (10_000_000, 3), (25_000_000, 4)]:
            sale = trade(1, 2, 1_000_000 + gain)
            purchase = trade(1, 1, 1_000_000, START)
            net, forced, events, awards = transfer_ledger([purchase], [sale, sale])
            self.assertEqual((net, forced, events), (-1_000_000, 1_000_000 + gain, 2))
            self.assertEqual(awards, Counter(range(701, 701 + count)))
            self.assertEqual(transfer_ledger([sale, purchase], [sale])[3], awards)
        later = [
            trade(1, 2, 12_000_000, dt("2026-12-26T14:00Z")),
            trade(1, 1, 11_000_000, dt("2026-12-25T14:00Z")),
            purchase,
        ]
        self.assertEqual(transfer_ledger(later, [trade(1, 2, 6_000_000)])[3], Counter([701, 702]))
        direct = [trade(1, 1, 1_000_000, START, othnm="manager")]
        self.assertFalse(transfer_ledger(direct, [sale])[3])

    @patch("features.squad_history.get_player_market_value")
    @patch("features.squad_history.get_manager_squad")
    def test_reverse_trades_around_berlin_valuation(self, squad, prices):
        squad.return_value = {"2": 1_000_000}
        prices.return_value = [{"date": "2026-12-23", "mv": 125_000_000}]
        history = {}
        trades = [trade(1, 2, 30_000_000, dt("2026-12-23T21:15Z"), forced=True),
                  trade(2, 1, 2_000_000, NOW)]
        snapshots = record_squad_values("t", 1, "a", 1, START, NOW, 50_000_000,
                                        trades, history, set())
        self.assertEqual(snapshots["2026-12-23"], {
            "value": 125_000_000, "players": ["1"], "cash_before_bonuses": 50_000_000,
        })
        record_squad_values("t", 1, "a", 1, START, NOW, 50_000_000, trades, history, set())
        squad.assert_called_once()

    @patch("features.budget_history.get_achievement_detail")
    @patch("features.budget_history.get_achievements")
    def test_catalogue_uses_single_payout_and_refreshes_when_count_changes(self, listing, detail):
        listing.return_value = [{"t": 701, "ac": 31}]
        detail.return_value = {"t": 701, "er": 250_000, "isrp": True}
        h = {}
        refresh_catalogue("t", 1, h)
        self.assertEqual(refresh_catalogue("t", 1, h)["701"]["er"], 250_000)
        detail.assert_called_once()
        listing.return_value = [{"t": 701, "ac": 32}]
        refresh_catalogue("t", 1, h)
        self.assertEqual(detail.call_count, 2)

    def test_validation_retains_changes_without_duplicating_same_run(self):
        h = {}
        for actual in [500, 500, 550]:
            record_validation(h, NOW, actual, 450, 500, 50, Counter(), Counter(), 0, 0)
            h = json.loads(json.dumps(h))
        log = h["validation"]["2026-12-24"]
        self.assertEqual([x["unexplained"] for x in log], [0, 50])

    @patch("kickbase_api.league.get_json_with_token")
    def test_settlement_and_stacked_thresholds(self, api):
        api.side_effect = [
            {"day": 14, "us": [{"i": "a", "mdp": 1705, "sp": 16219}]},
            {"lp": [
                {"i": 1, "p": 327, "k": [1, 1]}, {"i": 2, "p": 307}, {"i": 3},
            ]},
            {"day": 14, "it": [{"pi": 1, "p": 327}]},
        ]
        day = get_settled_day("token", 1, ["a"], 1, 14)
        day["winner"] = "b"
        day["results"]["b"] = {"goals": 4}
        issues = set()
        pts, wins, awards = matchday_ledger("a", {"14": day}, issues)
        self.assertEqual((pts, wins), (1705, 0))
        result = public_awards({"tp": 16219, "t": 251}, 5, Counter(), wins, awards, issues)
        self.assertEqual(result, Counter([101, 102, 300, 301, 5001, 202, 502]))
        self.assertFalse(issues)

    def test_signed_in_account_cash_after_soft_reset(self):
        trades = [
            trade(1, 1, 573_401), trade(2, 2, 5_848_951),
            trade(3, 2, 3_915_820), trade(4, 2, 2_552_002),
        ]
        net, forced, count, awards = transfer_ledger(trades, [])
        self.assertEqual((forced, count, awards), (0, 4, Counter()))
        self.assertEqual(50_000_000 + net + 10_000, 61_753_372)

    def test_hard_reset_starts_counters_over(self):
        info = {"t": 1, "tp": 1200, "mdw": 1}
        self.assertEqual(public_awards(info, 1, Counter(), 1, Counter(), set()),
                         Counter([500]))

    def test_unavailable_mvp_and_tied_goals_are_not_guessed(self):
        row = {"goals": 2, "season_points": 100, "points": 100, "best": 150, "players": ["1"]}
        day = {"results": {"a": row, "b": row}, "mvp": None, "winner": "b"}
        issues = set()
        self.assertEqual(matchday_ledger("a", {"1": day}, issues), (100, 0, Counter()))
        self.assertEqual(len(issues), 2)


class ReplayTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        env = patch.dict(os.environ, {"GITHUB_ACTIONS": "", "BUDGET_HISTORY_KEY": ""})
        env.start()
        self.addCleanup(env.stop)

    @patch("features.budget_history.get_league_activities")
    def test_encrypted_cache_survives_rollover_and_detects_gaps_and_resets(self, feed):
        os.environ["BUDGET_HISTORY_KEY"] = Fernet.generate_key().decode()

        def run(start=START):
            return load_history("token", "league", "a", {"a": "Me"}, start, 1, self.root)

        first = event("1", 32, NOW, pi="5", trp=12345678, slr="Me")
        feed.return_value = [first, event("0", 23, START)]
        self.assertEqual(run()["events"]["1"]["seller_id"], "a")
        self.assertNotIn(b"12345678", (self.root / "history.enc").read_bytes())
        second = event("2", 22, dt("2026-12-25T02:00Z"), bn=20_000)
        feed.return_value = [second, first]
        self.assertTrue(run()["complete"])
        feed.return_value = [event("3", 3, dt("2027-02-01T04:00Z"))]
        incomplete = run()
        self.assertFalse(incomplete["complete"])
        self.assertEqual(len(incomplete["events"]), 2)
        feed.return_value = [event("4", 23, dt("2027-02-02T00:00Z"))]
        self.assertEqual(run(dt("2027-02-02T00:00Z"))["events"], {})

    @patch("features.budget_history.get_league_activities")
    def test_qualifications_persist_separately_from_cash_and_by_manager(self, feed):
        feed.return_value = [event("1", 23, START, t=2)]
        h = load_history("t", 1, "me", {}, START, 1, self.root)
        h["managers"] = {"a": {"qualified": [400, 401, 700]}}
        save_history(self.root, h)
        feed.return_value = [event("2", 23, NOW, t=2)]
        h = load_history("t", 1, "me", {}, NOW, 1, self.root)
        self.assertFalse(h["events"])
        snapshots = {"day": {"value": 150_000_000, "cash_before_bonuses": 10, "players": []}}
        def check(uid, fresh=False):
            return one_time_awards(h, uid, [1], snapshots, fresh, set())[1:]
        self.assertEqual(check("a"), (Counter(), Counter()))
        self.assertEqual(check("b"), (Counter(), Counter([400, 401, 700])))
        self.assertEqual(check("b", True), (Counter([400, 401, 700]), Counter()))
        h["reset_type"] = 1
        self.assertEqual(check("a"), (Counter(), Counter([401])))
        snapshots["day"]["cash_before_bonuses"] = -1
        self.assertEqual(check("b", True), (Counter([700]), Counter([400, 401])))

    @patch("features.budget_history.get_league_activities")
    def test_forced_sale_uses_both_prices_without_paying_uncertain_one_time_award(self, feed):
        feed.return_value = [
            event("2", 32, NOW, slr="Seller", pi=7, trp=6_000_000),
            event("1", 23, START, t=2),
        ]
        overview = {"start_date": START, "start_budget": 50_000_000, "competition_id": 1,
                    "was_reset": True}
        catalogue = {"700": {"er": 100_000}, "701": {"er": 250_000}, "702": {"er": 500_000}}
        with (
            patch("features.budgets.get_league_overview", return_value=overview),
            patch("features.budgets.get_user_id", return_value="me"),
            patch("features.budgets.get_managers", return_value=[("Me", "me"), ("Seller", "other")]),
            patch("features.budgets.get_manager_info", return_value={"tv": 99_000_000, "t": 61}),
            patch("features.budgets.get_manager_transfers", side_effect=[[], [trade(7, 1, 1_000_000, START)]]),
            patch("features.budgets.refresh_catalogue", return_value=catalogue),
            patch("features.budgets.record_squad_values", return_value={}),
            patch("features.budgets.get_budget", return_value=50_010_000),
        ):
            rows = calc_manager_budgets("token", 1, now=NOW, history_dir=self.root).set_index("User")
        self.assertEqual(rows.loc["Seller", "Awards"], 750_000)
        self.assertEqual(rows.loc["Seller", "Possible extra"], 100_000)
        self.assertEqual(rows.loc["Seller", "Budget"], 55_760_000)

    @patch("features.budget_history.get_league_activities")
    def test_account_replay_does_not_scale_or_multiply_awards(self, feed):
        feed.return_value = [
            event("4", 26, NOW, t=701), event("3", 26, NOW, t=701),
            event("2", 22, NOW, bn=10_000), event("1", 23, START),
            event("0", 17, dt("2026-12-21T17:57:55Z"), day=14, i="other"),
        ]
        overview = {"start_date": START, "start_budget": 50_000_000, "competition_id": 1}
        with (
            patch("features.budgets.get_league_overview", return_value=overview),
            patch("features.budgets.get_user_id", return_value="me"),
            patch("features.budgets.get_managers", return_value=[("Same", "me"), ("Same", "other")]),
            patch("features.budgets.get_manager_info", return_value={"tv": 99_000_000, "tp": 16219}),
            patch("features.budgets.get_manager_transfers", return_value=[]),
            patch("features.budgets.refresh_catalogue", return_value={"701": {"er": 250_000}}),
            patch("features.budgets.record_squad_values", return_value={}),
            patch("features.budgets.get_budget", return_value=50_510_001),
        ):
            rows = calc_manager_budgets("token", 1, now=NOW, history_dir=self.root)
            self.assertEqual(rows["Source"].to_dict(), {"me": "API", "other": "Projected"})
            rows = rows.set_index("Source")
        period = next(iter(json.loads((self.root / "history.json").read_text())["periods"].values()))
        audit = period["validation"]["2026-12-24"][0]
        self.assertEqual(audit["public_gap"], 500_001)
        self.assertEqual(audit["award_delta"], 500_000)
        self.assertEqual(audit["unexplained"], 1)
        self.assertEqual(audit["missed_awards"], {"701": 2})
        self.assertEqual(rows.loc["API", "Awards"], 500_000)
        self.assertIn("+1", rows.loc["API", "Notes"])
        self.assertEqual(rows.loc["Projected", "Budget"], 50_010_000)
        self.assertEqual(rows["Point Cash"].sum(), 0)
