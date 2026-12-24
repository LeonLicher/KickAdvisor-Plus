from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import threading
import time

import requests

BASE_URL = "https://api.kickbase.com/v4"
_request_lock = threading.Lock()
_next_request = 0.0
_interval = 0.1
_max_retries = 5


def _wait_for_slot():
    """Space out GETs across all player workers and observe shared cooldowns."""
    global _next_request
    while True:
        with _request_lock:
            now = time.monotonic()
            delay = _next_request - now
            if delay <= 0:
                _next_request = now + _interval
                return
        time.sleep(delay)


def _retry_delay(header, attempt):
    if header:
        try:
            return max(1, int(header))
        except ValueError:
            try:
                return max(1, parsedate_to_datetime(header).timestamp() - time.time())
            except (TypeError, ValueError, OverflowError):
                pass
    return 10 * 2 ** attempt


def get_json_with_token(url, token):
    """Retry rate-limited reads without skipping players or retrying writes."""
    global _next_request

    headers = {"Authorization": f"Bearer {token}"}
    for attempt in range(_max_retries + 1):
        _wait_for_slot()
        resp = requests.get(url, headers=headers, timeout=(10, 60))
        if resp.status_code != 429 or attempt == _max_retries:
            resp.raise_for_status()
            return resp.json()
        delay = _retry_delay(resp.headers.get("Retry-After"), attempt)
        with _request_lock:
            _next_request = max(_next_request, time.monotonic() + delay)

def parse_api_datetime(value):
    """Parse a Kickbase timestamp into a timezone-aware UTC datetime.

    The API mixes 'Z'-suffixed and naive ISO timestamps, so comparing them as raw
    strings is unreliable. Naive values are assumed to be UTC. Returns None if the
    value cannot be parsed.
    """

    if value is None:
        return None
    if isinstance(value, datetime):
        dt = value
    else:
        try:
            dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        except ValueError:
            return None

    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)
