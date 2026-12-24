import os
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
        full = render_report(pd.concat([self.budgets] * 5), pd.concat([self.market] * 40),
                             pd.concat([self.squad] * 25), "25-12-2026")
        self.assertLess(len(full.encode("utf-8")), 100_000)

    @patch.dict(os.environ, {"EMAIL_USER": "sender@example.org", "EMAIL_PASS": "dummy"})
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
        self.assertNotIn("overflow-x", html)
