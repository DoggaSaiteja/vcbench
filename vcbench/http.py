"""One place for every web request: polite User-Agent, on-disk cache, and a
swap-in fetcher so tests never touch the network."""
import hashlib
import ipaddress
import os
import socket
import ssl
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = Path(os.environ.get("VCBENCH_DATA", ROOT / "data"))
CACHE_DIR = DATA / "cache"
UA = "vcbench/2.0 (personal research tool)"
MAX_BYTES = 5_000_000
PUBLIC_ONLY = False  # the shared portal sets this, so nobody can make the server read its own private network
FETCHER = None  # tests set this to a function (url, headers) -> str


CLOSING = threading.Event()


class FetchError(Exception):
    pass


def check_public(url):
    host = urllib.parse.urlparse(url).hostname or ""
    try:
        found = {ipaddress.ip_address(a[4][0].split("%")[0]) for a in socket.getaddrinfo(host, None)}
    except (OSError, ValueError):
        raise FetchError(f"could not find {host}. Check the address")
    if not found or not all(a.is_global for a in found):
        raise FetchError(f"{host} is not a public website")


class _Redirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if PUBLIC_ONLY:
            check_public(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _opener():
    ctx = ssl.create_default_context()
    # Python from python.org on a Mac starts without certificates, and every site would fail. macOS ships its own list.
    if sys.platform == "darwin" and not ctx.cert_store_stats().get("x509_ca") and os.path.exists("/etc/ssl/cert.pem"):
        ctx.load_verify_locations("/etc/ssl/cert.pem")
    return urllib.request.build_opener(urllib.request.HTTPSHandler(context=ctx), _Redirects)


def _explain(e, host):
    s = str(e)
    if "timed out" in s:
        return f"{host} took too long to answer"
    if "getaddrinfo" in s or "Name or service" in s or "nodename" in s:
        return f"could not find {host}. Check the address and your internet connection"
    if "CERTIFICATE" in s:
        return f"{host} has a security certificate problem"
    return f"could not reach {host} ({type(e).__name__})"


def _real_fetch(url, headers, timeout):
    host = url.split("/")[2] if url.count("/") >= 2 else url
    if PUBLIC_ONLY:
        check_public(url)
    req = urllib.request.Request(url, headers=headers)
    try:
        with _opener().open(req, timeout=timeout) as r:
            charset = r.headers.get_content_charset() or "utf-8"
            raw = r.read(MAX_BYTES)
        try:
            return raw.decode(charset, errors="replace")
        except LookupError:
            return raw.decode("utf-8", errors="replace")
    except urllib.error.HTTPError as e:
        why = {403: "refused automated access", 404: "has no such page", 429: "is limiting requests, try later"}
        raise FetchError(f"{host} {why.get(e.code, 'returned an error')} (HTTP {e.code})") from e
    except FetchError:
        raise
    except Exception as e:
        raise FetchError(_explain(e, host)) from e


def pause(seconds):
    """Wait, unless the portal is closing."""
    if CLOSING.wait(max(0, seconds)):
        raise FetchError("the portal is closing")


def cached(url, hours):
    """The saved copy of a page if it is newer than this many hours, otherwise None."""
    path = CACHE_DIR / hashlib.sha1(url.encode()).hexdigest()
    if FETCHER is None and path.exists() and time.time() - path.stat().st_mtime < hours * 3600:
        return path.read_text(encoding="utf-8")


def get(url, headers=None, ttl_hours=6, timeout=20, use_cache=True):
    if not url.lower().startswith(("http://", "https://")):
        raise FetchError(f"only http and https addresses are allowed, got {url[:60]}")
    h = {"User-Agent": os.environ.get("VCBENCH_UA", UA)}
    h.update(headers or {})
    path = CACHE_DIR / hashlib.sha1(url.encode()).hexdigest()
    live = FETCHER is None
    if live and use_cache and path.exists() and time.time() - path.stat().st_mtime < ttl_hours * 3600:
        return path.read_text(encoding="utf-8")
    text = FETCHER(url, h) if FETCHER else _real_fetch(url, h, timeout)
    if live:
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", errors="replace")
    return text
