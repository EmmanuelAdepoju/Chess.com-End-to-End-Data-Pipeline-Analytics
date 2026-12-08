"""Record real Chess.com responses for tests. Not run in CI.

    CHESSCOM_CONTACT=you@example.com python tests/record_chesscom.py
    CHESSCOM_CONTACT=you@example.com python tests/record_chesscom.py --months 2024-02 2024-03

Without --months it re-records the responses the extract tests replay. Each
fixture is {"url", "status", "headers", "body"}. The archive month is trimmed to
its first 3 games to keep the repo small, and the player profile to its
identifiers.

With --months it saves whole archive months of the player's games to
dev_files/Data/YYYY-MM/games.json, the layout run_local.py and the stats tests
read (the folder name is the archive month, the partition key).

Either way: one request at a time, with the same User-Agent (and contact
address from CHESSCOM_CONTACT) the live service sends.
"""

import argparse
import json
import sys
import time
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from chess_pipeline.extract import BASE_URL, ChessComClient  # noqa: E402

OUT = Path(__file__).parent / "fixtures" / "chesscom"
DATA = Path(__file__).resolve().parents[2] / "dev_files" / "Data"
USER = "rhythmbear1"
MISSING = "zz-no-such-user-xq9"

CALLS = {
    "player_ok": f"{BASE_URL}/player/{USER}",
    "player_404": f"{BASE_URL}/player/{MISSING}",
    "archives_ok": f"{BASE_URL}/player/{USER}/games/archives",
    "archives_404": f"{BASE_URL}/player/{MISSING}/games/archives",
    "month_2024_01": f"{BASE_URL}/player/{USER}/games/2024/01",
}


def record_responses() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    with ChessComClient() as client:
        ua = client._http.headers["User-Agent"]
    with httpx.Client(headers={"User-Agent": ua}, timeout=30) as http:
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


def record_months(months: list[str]) -> None:
    with ChessComClient() as client:
        for ym in months:
            year, month = ym.split("-")
            result = client.fetch_month(f"{BASE_URL}/player/{USER}/games/{year}/{month}")
            path = DATA / ym / "games.json"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(result.games, indent=4) + "\n")
            print(f"{len(result.games)} games -> {path.relative_to(DATA.parents[1])}")
            time.sleep(1)  # one at a time, politely


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--months", nargs="+", metavar="YYYY-MM", help="save these whole archive months")
    args = ap.parse_args()
    if args.months:
        record_months(args.months)
    else:
        record_responses()
