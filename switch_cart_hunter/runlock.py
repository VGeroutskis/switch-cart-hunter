import fcntl
import http.client
import time
import urllib.error
import urllib.request
from contextlib import contextmanager

from switch_cart_hunter import config

RETRY_SECONDS = 5.0


class RunBusy(Exception):
    """Another catalog/price run holds the lock."""


@contextmanager
def run_lock(path=None, wait_seconds: float = 0):
    """Exclusive cross-process lock (flock). Retries every RETRY_SECONDS until wait_seconds, then raises RunBusy."""
    deadline = time.monotonic() + wait_seconds
    with open(path or config.LOCK_PATH, "a") as fh:
        while True:
            try:
                fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise RunBusy("Τρέχει ήδη σάρωση.") from None
                time.sleep(min(RETRY_SECONDS, remaining))
        try:
            yield
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)


def app_is_running(port: int) -> bool:
    """True if anything answers HTTP on 127.0.0.1:port (flock does not cross the Docker bind-mount boundary)."""
    try:
        urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=2).close()
    except (urllib.error.HTTPError, http.client.HTTPException):  # something answered, just not with a clean 2xx
        return True
    except OSError:
        return False
    return True
