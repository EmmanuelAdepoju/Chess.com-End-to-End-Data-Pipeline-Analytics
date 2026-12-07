"""Small server-rendered pages for email links (confirm, unsubscribe, delete).

Links open a page with a button instead of acting on GET: mail scanners fetch
links on their own and would otherwise confirm or unsubscribe people. The
frontend (D6) can replace these later; the POST endpoints stay the same.
"""

import html

from .subscriptions import AMBER, BG, CARD, MUTED, TEXT


def _page(title: str, body: str) -> str:
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex"><title>{html.escape(title)}</title>
<style>
body{{margin:0;min-height:100vh;display:grid;place-items:center;background:{BG};color:{TEXT};font-family:Inter,system-ui,Arial,sans-serif}}
main{{max-width:420px;margin:24px;padding:32px;background:{CARD};border-radius:16px}}
h1{{font-family:'Space Grotesk',system-ui,Arial,sans-serif;font-size:24px;margin:0 0 12px}}
p{{color:{MUTED};line-height:1.5}}
button{{font:inherit;font-weight:700;border:0;border-radius:999px;padding:12px 22px;cursor:pointer;background:{AMBER};color:{BG}}}
button.quiet{{background:transparent;color:{MUTED};text-decoration:underline;padding:12px 0}}
form{{margin-top:16px}}small{{color:{MUTED}}}
</style></head><body><main>{body}<p><small>Unofficial &middot; not affiliated with Chess.com</small></p></main></body></html>"""


def _hidden(username: str, token: str) -> str:
    return (f'<input type="hidden" name="u" value="{html.escape(username, quote=True)}">'
            f'<input type="hidden" name="t" value="{html.escape(token, quote=True)}">')


def confirm_form(username: str, token: str) -> str:
    return _page("Confirm your subscription", f"""
<h1>Confirm the weekly review for {html.escape(username)}</h1>
<p>One press and you're in. You can unsubscribe from any email.</p>
<form method="post" action="/api/confirm">{_hidden(username, token)}<button>Confirm</button></form>""")


def confirmed(username: str) -> str:
    return _page("You're subscribed", f"""
<h1>You're in</h1>
<p>We're loading {html.escape(username)}'s games now. Your first review arrives on Saturday.</p>""")


def manage_form(username: str, token: str) -> str:
    return _page("Unsubscribe", f"""
<h1>Stop the weekly review for {html.escape(username)}?</h1>
<form method="post" action="/api/unsubscribe">{_hidden(username, token)}<button>Unsubscribe</button></form>
<form method="post" action="/api/delete-my-data">{_hidden(username, token)}
<button class="quiet">Unsubscribe and delete all my data</button></form>""")


def unsubscribed(username: str) -> str:
    return _page("Unsubscribed", f"""
<h1>Unsubscribed</h1>
<p>No more weekly emails for {html.escape(username)}. Changed your mind? Subscribe again from the site.</p>""")


def deleted() -> str:
    return _page("Data deleted", """
<h1>Deleted</h1>
<p>Your subscription, email address and stored games are gone.</p>""")


def invalid_link() -> str:
    return _page("Link not valid", """
<h1>This link doesn't work</h1>
<p>It may have expired or already been used. Subscribe again from the site to get a new one.</p>""")
