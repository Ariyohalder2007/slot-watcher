import hashlib
import json
import os
import sys
from pathlib import Path
import httpx

BOT_TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
CHAT_ID = os.environ["TELEGRAM_CHAT_ID"]
TARGET_URL = os.environ["TARGET_URL"]
STATE_FILE = Path(".state/last_slots.json")


def fetch_slots() -> list[str]:
    headers = {
        "User-Agent": "Mozilla/5.0 (compatible; SlotWatcher/1.0)",
        "Accept": "application/json, text/plain, */*",
    }
    with httpx.Client(timeout=20.0, follow_redirects=True) as client:
        resp = client.get(TARGET_URL, headers=headers)
        resp.raise_for_status()
        data = resp.json()

    # Adapt this extraction to your portal's JSON schema
    slots: list[str] = []
    for item in data if isinstance(data, list) else data.get("slots", []):
        center = item.get("center", "center")
        date = item.get("date")
        if date:
            slots.append(f"{center}: {date}")
    return sorted(set(slots))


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
    slots = fetch_slots()
    fingerprint = hashlib.sha256(json.dumps(slots).encode()).hexdigest()

    previous = {"fingerprint": "", "slots": []}
    if STATE_FILE.exists():
        previous = json.loads(STATE_FILE.read_text())

    new_slots = [s for s in slots if s not in set(previous.get("slots", []))]

    if new_slots:
        msg = "🚨 New booking slots detected:\n" + "\n".join(f"• {s}" for s in new_slots)
        send_telegram(msg)

    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    STATE_FILE.write_text(json.dumps({"fingerprint": fingerprint, "slots": slots}, indent=2))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        # Optional: alert once on repeated failures rather than silently dying
        print(f"Watcher error: {exc}", file=sys.stderr)
        sys.exit(1)
