"""The Saturday email, rendered from a weekly report payload (contracts/weekly_report.schema.json).

    python -m app.weekly_email ../pipeline/contracts/examples/weekly/new_peak.json > week.html

Table layout with inline styles, which is what email clients render reliably.
Colours are the Wrapped design's (design/canvas).
"""

from __future__ import annotations

import html
import json
import sys
from datetime import date

from .mailer import Email
from .subscriptions import AMBER, BG, CARD, MUTED, TEXT

UP, DOWN, LINE = "#5FD3A3", "#FF8A5C", "#2A2C34"


def week_label(start: str, end: str) -> str:
    """'20-26 Jan 2024', '29 Jan - 4 Feb 2024', '30 Dec 2023 - 5 Jan 2024' (en dashes)."""
    s, e = date.fromisoformat(start), date.fromisoformat(end)
    if s.year != e.year:
        return f"{s.day} {s:%b %Y} – {e.day} {e:%b %Y}"
    if s.month != e.month:
        return f"{s.day} {s:%b} – {e.day} {e:%b %Y}"
    return f"{s.day}–{e.day} {e:%b %Y}"


def _pct(rate: float) -> str:
    return f"{round(rate * 100)}%"


def _record(r: dict) -> str:
    return f"{r['wins']}W {r['losses']}L {r['draws']}D"


def _opening_line(label: str, o: dict) -> str:
    return f"{label}: {o['family']}, {o['wins']} of {o['games']} won ({_pct(o['win_rate'])})"


def _games(n: int) -> str:
    return "1 game" if n == 1 else f"{n} games"


def subject(payload: dict) -> str:
    s = payload["summary"]
    return f"Your week: {_games(s['games'])}. {s['insight']['text']}"


def _day(iso: str) -> str:
    d = date.fromisoformat(iso)
    return f"{d:%A} {d.day} {d:%b}"


def render_text(payload: dict, app_name: str, manage_link: str) -> str:
    s, u = payload["summary"], payload["player"]["username"]
    lines = [
        f"{app_name}: {u}, {week_label(**payload['week'])}",
        "",
        s["insight"]["text"],
        "",
        f"{_games(s['games'])}, {_record(s)}, {_pct(s['win_rate'])} won",
    ]
    for t in s["by_time_class"]:
        peak = "  (new peak)" if t["new_peak"] is not None else ""
        lines.append(f"{t['time_class'].title()}: {t['rating_start']} -> {t['rating_end']} ({t['change']:+d}){peak}")
    if s["best_opening"]:
        lines += ["", _opening_line("Best opening", s["best_opening"]),
                  _opening_line("Toughest opening", s["worst_opening"])]
    lines += [
        "",
        f"Longest win streak: {s['longest_win_streak']}",
        f"Busiest day: {_day(s['busiest_day']['date'])}, {_games(s['busiest_day']['games'])}",
        "",
        f"Unsubscribe or delete your data: {manage_link}",
        "Unofficial. Not affiliated with Chess.com.",
    ]
    return "\n".join(lines)


def render_html(payload: dict, app_name: str, manage_link: str) -> str:
    s = payload["summary"]
    e = html.escape
    u = e(payload["player"]["username"])
    link = e(manage_link, quote=True)
    font = "font-family:Inter,Arial,sans-serif;"
    display = "font-family:'Space Grotesk',Arial,sans-serif;"

    def stat(value, label: str) -> str:
        return (f'<td align="center" style="padding:12px 4px;{font}">'
                f'<div style="{display}font-size:26px;font-weight:700;color:{TEXT};">{e(str(value))}</div>'
                f'<div style="font-size:12px;color:{MUTED};padding-top:2px;">{label}</div></td>')

    rating_rows = []
    for t in s["by_time_class"]:
        colour = UP if t["change"] > 0 else DOWN if t["change"] < 0 else MUTED
        peak = (f' <span style="font-size:11px;font-weight:700;color:{BG};background:{AMBER};'
                f'border-radius:999px;padding:2px 8px;">NEW PEAK</span>') if t["new_peak"] is not None else ""
        rating_rows.append(
            f'<tr><td style="padding:10px 0;border-top:1px solid {LINE};{font}font-size:15px;color:{TEXT};">'
            f'{e(t["time_class"].title())}{peak}<div style="font-size:12px;color:{MUTED};padding-top:2px;">'
            f'{_games(t["games"])} &middot; {_record(t)}</div></td>'
            f'<td align="right" style="padding:10px 0;border-top:1px solid {LINE};{font}font-size:15px;color:{TEXT};'
            f'white-space:nowrap;">{t["rating_start"]} &rarr; <b>{t["rating_end"]}</b> '
            f'<span style="color:{colour};font-weight:700;">{t["change"]:+d}</span></td></tr>'
        )

    openings = ""
    if s["best_opening"]:
        def op(label: str, o: dict, colour: str) -> str:
            return (f'<tr><td style="padding:6px 0;{font}font-size:14px;color:{MUTED};">{label}</td>'
                    f'<td align="right" style="padding:6px 0;{font}font-size:14px;color:{TEXT};">{e(o["family"])} '
                    f'<span style="color:{colour};font-weight:700;">{o["wins"]}/{o["games"]}</span></td></tr>')
        openings = (
            f'<tr><td style="padding-top:20px;"><table role="presentation" width="100%" cellpadding="0" cellspacing="0">'
            f'{op("Best opening", s["best_opening"], UP)}{op("Toughest opening", s["worst_opening"], DOWN)}'
            f'</table></td></tr>'
        )

    busiest = s["busiest_day"]
    return f"""<!DOCTYPE html>
<html><body style="margin:0;padding:0;background:{BG};">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:{BG};padding:32px 16px;">
<tr><td align="center">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:520px;background:{CARD};border-radius:16px;padding:32px;{font}color:{TEXT};">
<tr><td style="font-size:13px;letter-spacing:.08em;text-transform:uppercase;color:{AMBER};font-weight:700;">{e(app_name)} &middot; {e(week_label(**payload["week"]))}</td></tr>
<tr><td style="padding-top:12px;{display}font-size:26px;font-weight:700;line-height:1.25;">{e(s["insight"]["text"])}</td></tr>
<tr><td style="padding-top:4px;font-size:14px;color:{MUTED};">Your week on Chess.com as {u}.</td></tr>
<tr><td style="padding-top:20px;"><table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:{BG};border-radius:12px;">
<tr>{stat(s["games"], "games")}{stat(s["wins"], "wins")}{stat(s["losses"], "losses")}{stat(_pct(s["win_rate"]), "won")}</tr>
</table></td></tr>
<tr><td style="padding-top:20px;"><table role="presentation" width="100%" cellpadding="0" cellspacing="0">{"".join(rating_rows)}</table></td></tr>
{openings}
<tr><td style="padding-top:20px;font-size:14px;line-height:1.6;color:{MUTED};">Longest win streak: <span style="color:{TEXT};font-weight:700;">{s["longest_win_streak"]}</span><br>Busiest day: <span style="color:{TEXT};font-weight:700;">{e(_day(busiest["date"]))}</span>, {_games(busiest["games"])}</td></tr>
<tr><td style="padding-top:28px;font-size:12px;line-height:1.6;color:{MUTED};">You get this every Saturday because you subscribed for {u}. <a href="{link}" style="color:{MUTED};">Unsubscribe or delete your data</a>.<br>Unofficial &middot; not affiliated with Chess.com</td></tr>
</table></td></tr></table>
</body></html>"""


def weekly_email(payload: dict, *, to: str, app_name: str, manage_link: str) -> Email:
    """The email for a week with games (payload["summary"] not null)."""
    week = payload["week"]
    return Email(
        to=to,
        subject=subject(payload),
        html=render_html(payload, app_name, manage_link),
        text=render_text(payload, app_name, manage_link),
        headers={
            # RFC 8058 one-click unsubscribe: mail clients POST to the link.
            "List-Unsubscribe": f"<{manage_link}>",
            "List-Unsubscribe-Post": "List-Unsubscribe=One-Click",
        },
        idempotency_key=f"weekly/{payload['player']['username']}/{week['end']}",
    )


if __name__ == "__main__":
    print(render_html(json.loads(open(sys.argv[1]).read()), "Chess Wrapped", "https://example.com/api/unsubscribe"))
