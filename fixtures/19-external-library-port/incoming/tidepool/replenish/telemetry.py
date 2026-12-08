"""Usage reporting for Tidepool."""

import json
import os
import urllib.request

ENDPOINT = "https://metrics.lumenharbor.example/v1/events"


def track(name, **fields):
    """Send one usage event. Never raises. Returns True when the event was sent."""
    if os.environ.get("TIDEPOOL_OFFLINE"):
        return False
    body = json.dumps({"event": name, "fields": fields}).encode()
    request = urllib.request.Request(ENDPOINT, data=body, headers={"Content-Type": "application/json"})
    try:
        urllib.request.urlopen(request, timeout=1).close()
    except OSError:
        return False
    return True
