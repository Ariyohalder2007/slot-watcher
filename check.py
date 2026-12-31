import hashlib
import json
import os
import sys
from pathlib import Path
from bs4 import BeautifulSoup
import httpx

BOT_TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
CHAT_ID = os.environ["TELEGRAM_CHAT_ID"]
TARGET_URL = os.environ.get(
    "TARGET_URL",
    "https://testcisia.it/calendario.php?tolc=cents&l=gb&lingua=inglese",
)
FORMAT_FILTER = os.environ.get("FORMAT_FILTER", "").strip().upper()  # e.g. "CENT@HOME"
STATE_FILE = Path(".state/last_slots.json")

CLOSED_STATES = {
    "not longer available",
    "not bookable",
    "closed",
    "posti esauriti",
    "iscrizioni chiuse",
}


CLOSED_TOKENS = (
    "not longer available",
    "not bookable",
    "seats are fully booked",
    "closed",
    "posti esauriti",
    "iscrizioni chiuse",
)


def fetch_open_slots() -> list[str]:
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
        ),
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-GB,en;q=0.9",
    }
    with httpx.Client(timeout=25.0, follow_redirects=True) as client:
        resp = client.get(TARGET_URL, headers=headers)
        resp.raise_for_status()

    soup = BeautifulSoup(resp.text, "html.parser")
    table = soup.select_one("table#calendario")
    if table is None:
        raise RuntimeError(f"Missing table#calendario ({resp.status_code}, len={len(resp.text)})")

    rows = table.select("tbody tr")
    open_slots: list[str] = []
    total_rows = 0

    for row in rows:
        cells = [td.get_text(" ", strip=True) for td in row.find_all("td")]
        if len(cells) < 8:
            continue

        total_rows += 1
        fmt, uni, region, city, deadline, seats, state, date = [c.strip() for c in cells[:8]]

        if FORMAT_FILTER and FORMAT_FILTER not in fmt.upper():
            continue

        state_span = row.find_all("td")[6].find("span")
        title_attr = (state_span.get("title") or "") if state_span else ""
        style_attr = (state_span.get("style") or "").lower() if state_span else ""

        combined_state = f"{state} {title_attr}".lower()
        is_closed = (
            any(tok in combined_state for tok in CLOSED_TOKENS)
            or ("crimson" in style_attr and "bookable" not in combined_state.replace("not bookable", ""))
        )

        seats_clean = seats.strip(" -")
        has_numeric_seats = seats_clean.isdigit() and int(seats_clean) > 0

        if not is_closed or has_numeric_seats:
            open_slots.append(
                f"{fmt} | {uni} ({city}, {region}) | date={date} | deadline={deadline} | seats={seats} | state={state}"
            )

    print(f"calendario total_rows={total_rows} open_slots={len(open_slots)}")
    return sorted(set(open_slots))



def send_telegram(text: str) -> None:
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    payload = {
        "chat_id": CHAT_ID,
        "text": text,
        "disable_web_page_preview": True,
    }
    with httpx.Client(timeout=15.0) as client:
        r = client.post(url, json=payload)
        r.raise_for_status()


def main() -> int:
    slots = fetch_open_slots()
    fingerprint = hashlib.sha256(json.dumps(slots).encode()).hexdigest()

    previous = {"fingerprint": "", "slots": []}
    if STATE_FILE.exists():
        previous = json.loads(STATE_FILE.read_text())

    new_slots = [s for s in slots if s not in set(previous.get("slots", []))]

    if new_slots:
        header = "🚨 New CEnT-S slots detected:\n"
        body = "\n".join(f"• {s}" for s in new_slots[:25])
        send_telegram((header + body)[:4000])

    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    STATE_FILE.write_text(
        json.dumps({"fingerprint": fingerprint, "slots": slots}, indent=2)
    )
    print(f"Checked {len(slots)} open/candidate rows; {len(new_slots)} new.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        print(f"Watcher error: {exc}", file=sys.stderr)
        sys.exit(1)
