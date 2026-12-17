"""Real alert delivery for the Dispatch agent: SMS (Aakash SMS, Sparrow SMS, Twilio) or Telegram.

Configure in a .env file at the project root (see .env.example) or as environment variables:
    SENTINEL_SMS_PROVIDER   aakash | sparrow | twilio | telegram | console   (default: console = dry run, nothing sent)
    SENTINEL_SMS_TO         comma-separated recipients, e.g. 98XXXXXXXX,97XXXXXXXX  (not needed for telegram)
    SENTINEL_SMS_ALLOW_CUSTOM  1 lets the dashboard type extra numbers (demo: text a judge). Default 0.

    aakash:   AAKASH_TOKEN
    sparrow:  SPARROW_TOKEN, SPARROW_FROM (your approved sender ID)
    twilio:   TWILIO_SID, TWILIO_TOKEN, TWILIO_FROM (+1...)
    telegram: TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID

Guard rails: max 3 recipients per send, one send per plant every 20 s, 30 sends per hour in total.
Tokens are never logged or returned to the browser.
"""
import logging
import os
import re
import threading
import time
from pathlib import Path

import requests

log = logging.getLogger("sentinel.notify")
ROOT = Path(__file__).resolve().parents[1]


def _load_env():
    """Tiny .env reader (KEY=VALUE per line) so we don't need python-dotenv. Real env vars win."""
    f = ROOT / ".env"
    if not f.exists():
        return
    for line in f.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


_load_env()

NP_MOBILE = re.compile(r"^(?:\+?977[- ]?)?(9[678]\d{8})$")
NAMES = {"aakash": "Aakash SMS", "sparrow": "Sparrow SMS", "twilio": "Twilio", "telegram": "Telegram", "console": "dry run"}
_lock = threading.Lock()
_last_plant: dict[str, float] = {}
_recent: list[float] = []


class SendError(Exception):
    pass


def provider() -> str:
    p = os.getenv("SENTINEL_SMS_PROVIDER", "console").strip().lower()
    return p if p in NAMES else "console"


def _need(*keys):
    missing = [k for k in keys if not os.getenv(k)]
    if missing:
        raise SendError(f"{NAMES[provider()]} is selected but {', '.join(missing)} is not set in .env")
    return [os.getenv(k) for k in keys]


def normalize(num: str) -> str:
    m = NP_MOBILE.match(re.sub(r"[\s-]", "", num or ""))
    if not m:
        raise SendError(f"'{num}' isn't a Nepali mobile number (98XXXXXXXX, 97XXXXXXXX or 96XXXXXXXX)")
    return m.group(1)


def mask(num: str) -> str:
    return num[:2] + "\u2022\u2022\u2022\u2022\u2022" + num[-3:] if len(num) >= 6 else "\u2022\u2022\u2022"


def default_recipients() -> list[str]:
    out = []
    for n in os.getenv("SENTINEL_SMS_TO", "").split(","):
        if n.strip():
            try:
                out.append(normalize(n))
            except SendError as e:
                log.warning("ignoring SENTINEL_SMS_TO entry: %s", e)
    return out


def status() -> dict:
    p = provider()
    rec = [] if p == "telegram" else [mask(n) for n in default_recipients()]
    configured = p != "console"
    hint = None
    try:
        if p == "aakash": _need("AAKASH_TOKEN")
        elif p == "sparrow": _need("SPARROW_TOKEN", "SPARROW_FROM")
        elif p == "twilio": _need("TWILIO_SID", "TWILIO_TOKEN", "TWILIO_FROM")
        elif p == "telegram": _need("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID")
    except SendError as e:
        configured, hint = False, str(e)
    if p not in ("console", "telegram") and not rec and configured:
        hint = "Set SENTINEL_SMS_TO in .env, or type a number in the dashboard"
    return {"provider": p, "provider_name": NAMES[p], "configured": configured, "recipients": rec,
            "allow_custom": os.getenv("SENTINEL_SMS_ALLOW_CUSTOM", "0") == "1", "hint": hint}


def _rate_check(key: str):
    now = time.time()
    with _lock:
        _recent[:] = [t for t in _recent if now - t < 3600]
        if len(_recent) >= 30:
            raise SendError("Hourly send limit reached (30). Protects your SMS credit.")
        if now - _last_plant.get(key, 0) < 20:
            raise SendError("This alert was just sent. Wait 20 seconds before sending it again.")
        _last_plant[key] = now
        _recent.append(now)


def _aakash(text, to):
    (tok,) = _need("AAKASH_TOKEN")
    r = requests.post("https://sms.aakashsms.com/sms/v3/send",
                      data={"auth_token": tok, "to": ",".join(to), "text": text}, timeout=15)
    j = r.json()
    if j.get("error"):
        raise SendError("Aakash SMS: " + str(j.get("message")))
    valid = (j.get("data") or {}).get("valid") or []
    if not valid:
        raise SendError("Aakash SMS rejected every number: " + str((j.get("data") or {}).get("invalid")))
    return {"detail": j.get("message"), "ids": [v.get("id") for v in valid],
            "networks": sorted({v.get("network") for v in valid if v.get("network")})}


def _sparrow(text, to):
    tok, frm = _need("SPARROW_TOKEN", "SPARROW_FROM")
    r = requests.post("http://api.sparrowsms.com/v2/sms/",
                      data={"token": tok, "from": frm, "to": ",".join(to), "text": text}, timeout=15)
    j = r.json()
    if r.status_code != 200 or j.get("response_code") not in (200, "200"):
        raise SendError("Sparrow SMS: " + str(j.get("response") or j))
    return {"detail": j.get("response"), "ids": []}


def _twilio(text, to):
    sid, tok, frm = _need("TWILIO_SID", "TWILIO_TOKEN", "TWILIO_FROM")
    ids = []
    for n in to:
        r = requests.post(f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json",
                          data={"From": frm, "To": "+977" + n, "Body": text}, auth=(sid, tok), timeout=15)
        j = r.json()
        if r.status_code >= 300:
            raise SendError("Twilio: " + str(j.get("message")))
        ids.append(j.get("sid"))
    return {"detail": "queued", "ids": ids}


def _telegram(text, _to):
    tok, chat = _need("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID")
    r = requests.post(f"https://api.telegram.org/bot{tok}/sendMessage", json={"chat_id": chat, "text": text}, timeout=15)
    j = r.json()
    if not j.get("ok"):
        raise SendError("Telegram: " + str(j.get("description")))
    return {"detail": "delivered to Telegram", "ids": [j["result"]["message_id"]]}


SENDERS = {"aakash": _aakash, "sparrow": _sparrow, "twilio": _twilio, "telegram": _telegram}


def send(text: str, key: str, extra_to: list[str] | None = None) -> dict:
    p = provider()
    to = default_recipients()
    if extra_to:
        if os.getenv("SENTINEL_SMS_ALLOW_CUSTOM", "0") != "1":
            raise SendError("Typing numbers in the dashboard is off. Set SENTINEL_SMS_ALLOW_CUSTOM=1 in .env")
        to += [normalize(n) for n in extra_to]
    to = list(dict.fromkeys(to))[:3]
    if p not in ("console", "telegram") and not to:
        raise SendError("No recipient. Set SENTINEL_SMS_TO in .env or type a number in the dashboard")
    text = text.strip()[:459]
    _rate_check(key)
    if p == "console":
        log.info("DRY RUN (no SMS sent) to %s: %s", [mask(n) for n in to], text)
        return {"ok": True, "sent": False, "provider": p, "provider_name": NAMES[p], "to": [mask(n) for n in to],
                "detail": "Dry run: set SENTINEL_SMS_PROVIDER in .env to send for real", "chars": len(text)}
    try:
        r = SENDERS[p](text, to)
    except Exception as e:
        with _lock:  # a failed send doesn't count against the limits, so Retry works at once
            _last_plant.pop(key, None)
            if _recent:
                _recent.pop()
        if isinstance(e, SendError):
            raise
        if isinstance(e, requests.RequestException):
            raise SendError(f"{NAMES[p]} unreachable: {type(e).__name__}")
        if isinstance(e, ValueError):
            raise SendError(f"{NAMES[p]} sent a reply that isn't JSON")
        raise
    log.info("sent via %s to %s", p, [mask(n) for n in to])
    return {"ok": True, "sent": True, "provider": p, "provider_name": NAMES[p],
            "to": [] if p == "telegram" else [mask(n) for n in to], "chars": len(text), **r}
