"""Every outside request the build makes goes through here (issue #79).

- A request that fails because the server is slow, busy or briefly down
  (a timeout, a dropped connection, an HTTP 5xx or 429) is tried once more
  after a short pause. Most "the city's GIS was down" days are one request
  that timed out.
- A server that fails twice in one run is skipped for the rest of the run, so
  a server that's really down costs a minute, not the whole build.
- `OFFLINE = True` (build.py --offline) refuses every request at once, as if
  every server were down. The build then runs from its saved copies. The
  tests use it.

Standard library only. Use it in place of urllib.request.urlopen:
    with net.urlopen(request, timeout=30) as response: ...
"""
import os
import socket
import time
import urllib.error
import urllib.parse
import urllib.request

OFFLINE = False
TRIES = 2
PAUSE = float(os.environ.get("SIP_NET_PAUSE", "3"))   # seconds between tries
DOWN_AFTER = 2                                       # failed requests before a server is skipped
_failures = {}                                       # host -> failed requests in a row


def _host(request):
    url = request.full_url if isinstance(request, urllib.request.Request) else str(request)
    return urllib.parse.urlsplit(url).hostname or ""


def _passing(error):
    """True for failures worth another try."""
    if isinstance(error, urllib.error.HTTPError):
        return error.code >= 500 or error.code == 429
    return isinstance(error, (urllib.error.URLError, socket.timeout, TimeoutError, ConnectionError))


def urlopen(request, timeout=30):
    host = _host(request)
    if OFFLINE:
        raise urllib.error.URLError("offline build (--offline): no outside requests")
    if _failures.get(host, 0) >= DOWN_AFTER:
        raise urllib.error.URLError(f"{host} failed {DOWN_AFTER} times this run; not asking again")
    for attempt in range(TRIES):
        try:
            response = urllib.request.urlopen(request, timeout=timeout)
        except Exception as error:  # noqa: BLE001 - sorted below
            if not _passing(error):
                _failures[host] = 0      # the server answered; the request was the problem
                raise
            if attempt + 1 < TRIES:
                time.sleep(PAUSE)
                continue
            _failures[host] = _failures.get(host, 0) + 1
            raise
        _failures[host] = 0
        return response


def reset():
    """Forget which servers failed (for tests)."""
    _failures.clear()
