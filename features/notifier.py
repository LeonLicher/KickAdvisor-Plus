"""Responsive HTML email for the daily Kickbase report."""

from datetime import datetime, timedelta
from email.message import EmailMessage
from html import escape
import hmac
import os
import re
import secrets
import smtplib
import time
from zoneinfo import ZoneInfo

import pandas as pd


# Keep the layout at three physical columns even in clients that strip media queries.
BUDGET_FIELDS = (
    ("User", "Total Wealth"),
    ("Budget", "Team Value"),
    ("Available Budget", "Max Negative"),
)
DEBUG_FIELDS = (
    ("Net Trades", "Login"),
    ("Auto Sales", "Awards"),
    ("Point Cash", "Possible extra"),
)
TABLE = '<table width="100%" cellpadding="0" cellspacing="0" style="table-layout:fixed;border-collapse:collapse">'
EMPTY = '<tr><td colspan="3">No entries today.</td></tr>'


def _text(value):
    return "—" if pd.isna(value) or value == "" else escape(str(value))


def _money(value, *, change=False):
    if pd.isna(value):
        return "—"
    amount = round(value)
    sign = "+" if change and amount > 0 else ""
    return sign + f"{amount:,}".replace(",", ".")


def _notes(value):
    # Reformat the signed reconciliation differences embedded in the notes.
    return re.sub(r"[+-]\d{1,3}(?:,\d{3})+", lambda m: m[0].replace(",", "."), _text(value))


def _header(labels):
    cells = "".join(f'<th scope="col" align="{"left" if i == 0 else "right"}">{label}</th>'
                    for i, label in enumerate(labels))
    return f'<thead><tr bgcolor="#17344a" style="color:#ffffff">{cells}</tr></thead>'


def _manager_change(manager):
    if "Squad 1d" not in manager:
        return ""
    change = manager["Squad 1d"]
    color = "#526779" if pd.isna(change) or change == 0 else ("#047456" if change > 0 else "#b33340")
    mark = "*" if manager.get("Partial 1d") else ""
    return (f'<small style="display:block;font-size:11px;color:{color}">'
            f'1d {_money(change, change=True)}{mark}</small>')


def _budget_table(managers, *, debug=False):
    pairs = DEBUG_FIELDS if debug else BUDGET_FIELDS
    labels = [f'<span class="pair">{first if first != "User" else "Manager"}</span>'
              f'<span class="pair secondary" style="display:none">{second}</span>'
              for first, second in pairs]
    rows = []
    for manager in managers:
        if debug:
            notes = manager.get("Notes")
            detail = f'<div class="detail">{_notes(notes)}</div>' if pd.notna(notes) and notes else ""
            rows.append(f'<tr><td colspan="3" class="debug-user"><b>{_text(manager["User"])}</b>'
                        f' &middot; {_text(manager.get("Source"))}{detail}</td></tr>')
        cells = []
        for i, (first, second) in enumerate(pairs):
            value = _text(manager[first]) if first == "User" else _money(manager.get(first))
            cells.append(
                f'<td align="{"left" if i == 0 else "right"}">'
                f'<b class="pair" style="display:block">{value}</b>'
                f'<span class="pair amount" style="display:block">'
                f'<small class="mobile-label" style="display:block">{second}</small>'
                f'{_money(manager.get(second))}'
                f'{_manager_change(manager) if second == "Total Wealth" else ""}</span></td>'
            )
        highlight = ' bgcolor="#e6f7f1"' if not debug and manager.get("Source") == "API" else ""
        rows.append(f'<tr{highlight}>{"".join(cells)}</tr>')
    return f'{TABLE}{_header(labels)}<tbody>{"".join(rows) or EMPTY}</tbody></table>'


def _squad_change(squad):
    if squad.empty:
        return ""
    changes = squad["mv_change_yesterday"].dropna()
    if changes.empty:
        return "Squad value change (1d) unavailable"
    amount = _money(changes.sum(), change=True)
    if len(changes) < len(squad):
        return f"Partial change (1d) · {amount} € · {len(changes)} of {len(squad)} players"
    return f"Squad value change (1d) · {amount} €"


def _predictions(frame, *, market=False):
    rows = []
    for player in frame.to_dict("records"):
        expiry = ""
        if market and pd.notna(player.get("hours_to_exp")):
            hours = f'{player["hours_to_exp"]:.2f}'.replace(".", ",")
            today = " today" if player.get("expiring_today") else ""
            expiry = f'<div class="detail">Expires{today} in {hours} h</div>'
        forecast = player.get("predicted_mv_target")
        color = "flat" if pd.isna(forecast) or not round(forecast) else ("gain" if forecast > 0 else "loss")
        probability = player.get("s_11_prob")
        starter = "" if pd.isna(probability) else f'<div class="detail">XI &middot; {_text(probability)}</div>'
        rows.append(
            f'<tr><td><b>{_text(player["last_name"])}</b>'
            f'<div class="detail">{_text(player["team_name"])}</div>{expiry}</td>'
            f'<td align="right">{_money(player["mv"])}'
            f'<div class="detail">1d {_money(player["mv_change_yesterday"], change=True)}</div></td>'
            f'<td align="right"><b class="{color}">{_money(forecast, change=True)}</b>{starter}</td></tr>'
        )
    header = _header(["Player", "Value", "Forecast"])
    return f'{TABLE}{header}<tbody>{"".join(rows) or EMPTY}</tbody></table>'


def _workflow_url():
    # GitHub sets this to the repository running the job, including forks.
    repository = os.getenv("GITHUB_REPOSITORY", "")
    if re.fullmatch(r"[A-Za-z0-9-]+/[A-Za-z0-9_.-]+", repository):
        return f"https://github.com/{repository}/actions/workflows/actions.yml"
    return None


def _refresh_url():
    origin = os.getenv("REPORT_TRIGGER_URL", "").rstrip("/")
    key = os.getenv("REPORT_TRIGGER_KEY", "")
    if len(key) < 32 or not re.fullmatch(r"https://[a-zA-Z0-9.-]+", origin):
        return None
    expires = int(time.time()) + 48 * 3600
    payload = f"{expires}.{secrets.token_hex(16)}"
    signature = hmac.digest(key.encode(), payload.encode(), "sha256").hex()
    # The browser posts the fragment separately, keeping it out of HTTP request URLs.
    return f"{origin}/#{payload}.{signature}"


def render_report(budget_df, market_df, squad_df, today, *, workflow_url=None, refresh_url=None):
    """Build the report separately from SMTP so it can be previewed offline."""
    managers = budget_df.sort_values("Total Wealth", ascending=False, kind="stable").to_dict("records")
    change_note = ""
    if "Squad 1d" in budget_df:
        change_note = "<br>1d shows the latest market value change of each current squad."
        if any(manager.get("Partial 1d") for manager in managers):
            change_note += " * Partial total."
        if budget_df["Squad 1d"].isna().any():
            change_note += " — Unavailable."
    squad_change = _squad_change(squad_df)
    squad_summary = ""
    if squad_change:
        squad_summary = f"""<div style="background:#eff4f7;padding:12px 10px">
<b style="font-size:16px">{squad_change}</b>
<div class="detail">Latest market value changes for your current squad, including new signings.</div></div>"""
    refresh = ""
    if refresh_url:
        refresh = f"""
<div style="margin:14px 0 20px">
<a href="{escape(refresh_url)}" style="display:inline-block;background:#047456;color:#ffffff;padding:13px 18px;border-radius:6px;font-weight:bold;text-decoration:none">Email me a fresh report</a>
<p>Starts immediately. This private link works once within 48 hours.</p>
</div>"""
    elif workflow_url:
        refresh = f"""
<div style="margin:14px 0 20px">
<a href="{escape(workflow_url)}" style="display:inline-block;background:#047456;color:#ffffff;padding:13px 18px;border-radius:6px;font-weight:bold;text-decoration:none">Open report workflow</a>
<p>For a fresh email, select <b>Run workflow</b> on GitHub and confirm with the default settings.</p>
</div>"""
    return f"""<!doctype html>
<html lang="en"><head>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
body, table {{font-family:Arial,sans-serif;color:#142f42;font-size:14px;line-height:1.35}}
table {{font-variant-numeric:tabular-nums}}
th, td {{padding:10px 7px;vertical-align:top;overflow-wrap:anywhere;word-break:break-word}}
th {{font-size:12px;vertical-align:middle}}
td {{border-bottom:1px solid #dfe7ec}}
h2 {{font-size:18px;margin:26px 0 8px;letter-spacing:-.3px}}
p {{font-size:13px;margin:5px 0 12px;color:#526779}}
.amount {{color:#355065;font-size:13px}}
.mobile-label {{color:#607586;font-size:11px;margin:6px 0 1px}}
.detail {{color:#526779;font-size:12px;margin-top:3px}}
.debug-user {{background:#eff4f7;font-size:13px}}
.gain {{color:#047456}}
.loss {{color:#b33340}}
@media screen and (min-width:680px) {{
  .pair {{display:inline-block !important;width:50%;vertical-align:top}}
  .secondary, .amount {{text-align:right}}
  .mobile-label {{display:none !important}}
}}
@media screen and (max-width:374px) {{
  table, .amount {{font-size:12px}}
  th, td {{padding:9px 3px}}
  th, .detail {{font-size:11px}}
}}
</style></head>
<body style="margin:0;padding:0;background:#ffffff">
<div style="max-width:800px;margin:0 auto;padding:16px 10px">
<div style="border-top:4px solid #058366;padding:14px 0 0">
<div style="font-size:12px;font-weight:bold;letter-spacing:1px;color:#047456">KICKADVISOR PLUS &nbsp; / &nbsp; {escape(today)}</div>
{refresh}
<h1 style="font-size:23px;margin:6px 0 0;letter-spacing:-.6px">Manager budgets</h1>
<p>Ranked by total wealth &middot; All amounts in €</p>
</div>
{_budget_table(managers)}
<p style="margin-top:8px">Your balance is highlighted. Other balances are projections.{change_note}</p>
<h2>Transfer market</h2>
<p>Forecast shows the next change in value. 1d shows the previous change.</p>
{_predictions(market_df, market=True)}
<h2>Your squad</h2>
{squad_summary}
{_predictions(squad_df)}
<h2>Budget details &middot; Debug</h2>
<p>API is your actual balance. Projections assume daily logins. Partial rows have gaps listed below the manager’s name. Possible extra shows unresolved awards excluded from the budget.</p>
{_budget_table(managers, debug=True)}
<p style="text-align:center;margin:24px 0 4px"><a style="color:#526779" href="https://github.com/LeonLicher/KickAdvisor-Plus">KickAdvisor Plus</a>
&middot; Based on <a style="color:#526779" href="https://github.com/LennardFe/Kickbase-Trading-Advisor">LennardFe’s original</a></p>
</div></body></html>"""


def send_mail(budget_df, market_df, squad_df, email):
    if not email:
        print("\nNo email provided, skipping email sending.")
        return

    now = datetime.now(ZoneInfo("Europe/Berlin"))
    date_to_show = now + timedelta(days=1) if now.hour >= 22 else now
    today = date_to_show.strftime("%d-%m-%Y")
    sender = os.getenv("EMAIL_USER")
    msg = EmailMessage()
    msg["Subject"] = f"Kickbase: {today}"
    msg["From"] = sender
    msg["To"] = email
    workflow_url = _workflow_url()
    refresh_url = _refresh_url()
    text = "Open the HTML version to view your KickAdvisor Plus report."
    squad_change = _squad_change(squad_df)
    if squad_change:
        text += f"\n\n{squad_change}"
    if refresh_url:
        text += f"\n\nEmail me a fresh report (private, single use, valid for 48 hours)\n{refresh_url}"
    elif workflow_url:
        text += f"\n\nFor a fresh email, select Run workflow and confirm with the default settings.\n{workflow_url}"
    msg.set_content(text)
    html = render_report(budget_df, market_df, squad_df, today,
                         workflow_url=workflow_url, refresh_url=refresh_url)
    msg.add_alternative(html, subtype="html")

    with smtplib.SMTP("smtp.gmail.com", 587) as smtp:
        smtp.starttls()
        smtp.login(sender, os.getenv("EMAIL_PASS"))
        smtp.send_message(msg)

    print("\nEmail sent successfully!")
