"""Re-record the Chess.com responses the extract tests replay. Not run in CI.

    python tests/record_chesscom.py

Each fixture is {"url", "status", "headers", "body"}. The archive month is
trimmed to its first 3 games to keep the repo small, and the player profile to
its identifiers.
"""

import json
import time
from pathlib import Path

import httpx

OUT = Path(__file__).parent / "fixtures" / "chesscom"
BASE = "https://api.chess.com/pub"
USER = "rhythmbear1"
MISSING = "zz-no-such-user-xq9"

CALLS = {
    "player_ok": f"{BASE}/player/{USER}",
    "player_404": f"{BASE}/player/{MISSING}",
    "archives_ok": f"{BASE}/player/{USER}/games/archives",
    "archives_404": f"{BASE}/player/{MISSING}/games/archives",
    "month_2024_01": f"{BASE}/player/{USER}/games/2024/01",
}


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    with httpx.Client(headers={"User-Agent": "chess-wrapped-fixtures/1.0"}, timeout=30) as http:
        for name, url in CALLS.items():
            resp = http.get(url)
            body = resp.json()
            if name.startswith("month_"):
                body["games"] = body["games"][:3]
            if name == "player_ok":  # keep identifiers only, not profile details
                body = {k: body[k] for k in ("@id", "player_id", "username")}
            fixture = {
                "url": url,
                "status": resp.status_code,
                "headers": {k: resp.headers[k] for k in ("etag", "content-type") if k in resp.headers},
                "body": body,
            }
            (OUT / f"{name}.json").write_text(json.dumps(fixture, indent=1) + "\n")
            print(f"{resp.status_code} {name}")
            time.sleep(1)  # one at a time, politely


if __name__ == "__main__":
    main()
