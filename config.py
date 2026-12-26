import logging
import os
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")
DATA = Path(os.getenv("RAPPEN_DATA") or ROOT / "data")
DATA.mkdir(mode=0o700, parents=True, exist_ok=True)
SHOPS = dict(aldi="ALDI", lidl="Lidl", denner="Denner", migros="Migros", coop="Coop", ottos="OTTO’S")
TZ = ZoneInfo("Europe/Zurich")
ORIGIN = os.getenv("RAPPEN_URL", "http://127.0.0.1:3000").rstrip("/")
INTERVAL = max(3, float(os.getenv("REFRESH_HOURS", "12")))


def now():
    return datetime.now(TZ)


def today():
    return now().date()


logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpx2").setLevel(logging.WARNING)
if "RAPPEN_URL" not in os.environ and os.getenv("CODEX_PREVIEW_HOST"):
    ORIGIN = "https://" + os.environ["CODEX_PREVIEW_HOST"]
