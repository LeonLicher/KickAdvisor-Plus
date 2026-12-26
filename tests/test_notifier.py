import hmac
import os
import re
import unittest
from unittest.mock import patch

import pandas as pd

from features.notifier import render_report, send_mail


class ReportTests(unittest.TestCase):
    def setUp(self):
        manager = {
            "User": "User <A>", "Budget": 53_010_000, "Team Value": 99_302_596,
            "Total Wealth": 152_312_596, "Max Negative": -50_263_156,
            "Available Budget": 103_273_156, "Source": "Projected",
            "Squad 1d": 1_234_567, "Partial 1d": False,
            "Net Trades": 2_500_000, "Auto Sales": 0, "Point Cash": 0,
            "Login": 10_000, "Awards": 500_000, "Possible extra": 0, "Notes": "",
        }
        self.budgets = pd.DataFrame([
            {**manager, "User": "Owner", "Source": "API", "Total Wealth": 99_000_000,
             "Notes": "API minus public +3,123,456"},
            manager,
        ])
        self.market = pd.DataFrame([{
            "last_name": "A & B", "team_name": "Example FC", "mv": 11_250_000.0,
            "mv_change_yesterday": -15_000.0, "predicted_mv_target": 12_345.67,
            "s_11_prob": None, "hours_to_exp": 1.25, "expiring_today": True,
        }])
        self.squad = self.market.drop(columns=["hours_to_exp", "expiring_today"])

    def test_daily_fields_debug_separation_sorting_and_euros(self):
        html = render_report(self.budgets, self.market, self.squad, "25-12-2026")
        main, market, squad, debug = [s.split("</table>")[0] for s in html.split("<table ")[1:]]
        for table in (main, debug):
            self.assertLess(table.index("User &lt;A&gt;"), table.index("Owner"))
            self.assertNotIn("<A>", table)
        for amount in ("53.010.000", "99.302.596", "152.312.596", "-50.263.156", "103.273.156"):
            self.assertIn(amount, main)
        for field in ("Projected", "Net Trades", "Auto Sales", "Point Cash", "Login",
                      "Awards", "Possible extra", "API minus public +3.123.456", "2.500.000"):
            self.assertIn(field, debug)
            self.assertNotIn(field, main)
        for table in (market, squad):
            for value in ("A &amp; B", "11.250.000", "-15.000", "+12.346"):
                self.assertIn(value, table)
            self.assertNotIn("None", table)
        self.assertIn("1,25 h", market)
        self.assertNotIn("Expires", squad)
        self.assertEqual(self.budgets.iloc[0]["User"], "Owner")

    def test_empty_predictions_and_gmail_size(self):
        html = render_report(self.budgets, pd.DataFrame(), pd.DataFrame(), "25-12-2026")
        self.assertEqual(html.count("No entries today."), 2)
        self.assertNotIn("Squad value change", html)
        full = render_report(pd.concat([self.budgets] * 5), pd.concat([self.market] * 40),
                             pd.concat([self.squad] * 25), "25-12-2026",
                             refresh_url="https://example.netlify.app/#" + "a" * 108)
        self.assertLess(len(full.encode("utf-8")), 100_000)

    def test_manager_changes_stay_in_wealth_cells_and_out_of_debug(self):
        budgets = self.budgets.copy()
        budgets["Squad 1d"] = [-65_000, 1_234_567]
        budgets["Partial 1d"] = [True, False]
        html = render_report(budgets, self.market, self.squad, "25-12-2026")
        main, debug = html.split("<table ")[1::3]
        first, second = main.split("<tbody>")[1].split("</tbody>")[0].split("</tr>")[:2]
        for row, amount, color in [(first, "+1.234.567", "#047456"), (second, "-65.000*", "#b33340")]:
            self.assertEqual(row.count("<td "), 3)
            wealth = row.split("</td>")[0].split("Total Wealth")[1]
            self.assertIn(f"1d {amount}", wealth)
            self.assertIn(color, wealth)
            self.assertNotIn(f"1d {amount}", debug)
        self.assertIn("* Partial total", main)
        budgets["Squad 1d"] = [None, 0]
        budgets["Partial 1d"] = False
        html = render_report(budgets, self.market, self.squad, "25-12-2026")
        self.assertIn("1d —", html)
        self.assertIn("1d 0", html)
        self.assertNotIn("* Partial total", html)

    def test_squad_net_change_and_missing_prices(self):
        for changes, expected in [
            ([120_000, -15_000, 0], "Squad value change (1d) · +105.000 €"),
            ([15_000, -15_000], "Squad value change (1d) · 0 €"),
            ([-15_000, None], "Partial change (1d) · -15.000 € · 1 of 2 players"),
            ([None], "Squad value change (1d) unavailable"),
        ]:
            with self.subTest(changes=changes):
                squad = pd.concat([self.squad] * len(changes)).assign(mv_change_yesterday=changes)
                html = render_report(self.budgets, self.market, squad, "25-12-2026")
                summary = html.split("<h2>Your squad</h2>")[1].split("<table")[0]
                self.assertIn(expected, summary)

    @patch.dict(os.environ, {"EMAIL_USER": "sender@example.org", "EMAIL_PASS": "dummy",
                             "GITHUB_REPOSITORY": "example/my-fork", "REPORT_TRIGGER_KEY": ""})
    @patch("features.notifier.smtplib.SMTP")
    def test_mail_contains_responsive_html(self, smtp):
        send_mail(self.budgets, self.market, self.squad, "recipient@example.org")
        client = smtp.return_value.__enter__.return_value
        client.send_message.assert_called_once()
        message = client.send_message.call_args.args[0]
        self.assertEqual(message["To"], "recipient@example.org")
        html = message.get_body(preferencelist=("html",)).get_content()
        self.assertIn('name="viewport"', html)
        self.assertIn("table-layout:fixed", html)
        self.assertIn("53.010.000", html)
        for part in message.iter_parts():
            self.assertIn("Squad value change (1d) · -15.000 €", part.get_content())
        self.assertNotIn("overflow-x", html)
        url = "https://github.com/example/my-fork/actions/workflows/actions.yml"
        self.assertIn(f'href="{url}"', html)
        self.assertLess(html.index(url), html.index("Manager budgets"))
        self.assertIn("Run workflow", html)
        self.assertIn(url, message.get_body(preferencelist=("plain",)).get_content())

    @patch.dict(os.environ, {"EMAIL_USER": "sender@example.org", "EMAIL_PASS": "dummy",
                             "REPORT_TRIGGER_KEY": "k" * 64, "REPORT_TRIGGER_URL": "https://example.netlify.app/",
                             "GITHUB_REPOSITORY": "example/my-fork"})
    @patch("features.notifier.smtplib.SMTP")
    def test_one_click_mail_uses_same_signed_link_in_both_parts(self, smtp):
        with patch("features.notifier.time.time", return_value=1800000000):
            send_mail(self.budgets, self.market, self.squad, "recipient@example.org")
        message = smtp.return_value.__enter__.return_value.send_message.call_args.args[0]
        html = message.get_body(preferencelist=("html",)).get_content()
        self.assertIn("Email me a fresh report", html)
        self.assertNotIn("Run workflow", html)
        self.assertNotIn("k" * 64, html)
        url = re.search(r'href="(https://example\.netlify\.app/#[^"]+)"', html)[1]
        self.assertIn(url, message.get_body(preferencelist=("plain",)).get_content())
        payload, signature = url.split("#")[1].rsplit(".", 1)
        self.assertRegex(payload, r"^1800172800\.[0-9a-f]{32}$")
        self.assertEqual(signature, hmac.digest(b"k" * 64, payload.encode(), "sha256").hex())

    @patch.dict(os.environ, {"EMAIL_USER": "sender@example.org", "EMAIL_PASS": "dummy",
                             "REPORT_TRIGGER_KEY": ""})
    @patch("features.notifier.smtplib.SMTP")
    def test_mail_omits_workflow_without_valid_repository(self, smtp):
        os.environ.pop("GITHUB_REPOSITORY", None)
        for repository in (None, 'example/fork" onclick="bad'):
            with self.subTest(repository=repository):
                if repository:
                    os.environ["GITHUB_REPOSITORY"] = repository
                send_mail(self.budgets, self.market, self.squad, "recipient@example.org")
                message = smtp.return_value.__enter__.return_value.send_message.call_args.args[0]
                for part in message.iter_parts():
                    self.assertNotIn("/actions/workflows/", part.get_content())
                    self.assertNotIn("Run workflow", part.get_content())
