"""Shared stdlib HTTP client with SSRF protection, redirect re-validation, byte caps, and retries."""

from __future__ import annotations

import ipaddress
import json
import logging
import socket
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

logger = logging.getLogger(__name__)

DEFAULT_USER_AGENT = "OptionsLab/1.0 (+local-research-desk)"
DEFAULT_MAX_BYTES = 2 * 1024 * 1024  # 2 MB cap for remote JSON/XML feeds
RETRYABLE_STATUS_CODES = frozenset({429, 500, 502, 503, 504})


def _is_non_public_ip(ip_str: str) -> bool:
    try:
        ip_obj = ipaddress.ip_address(ip_str)
    except ValueError:
        return False
    return not ip_obj.is_global


def validate_public_https_url(url: str, *, resolve_dns: bool = False) -> str:
    """
    Validate that a URL is HTTPS and does not target localhost, loopback, link-local,
    RFC 1918 private networks, IPv6 ULA, or reserved IP space.
    When resolve_dns=True (used immediately before opening a socket), also validates all
    DNS-resolved destination IPs to prevent DNS-rebinding SSRF.
    """
    u = str(url or "").strip()
    if not u:
        return ""
    parsed = urllib.parse.urlparse(u)
    if parsed.scheme.lower() != "https" or not parsed.netloc:
        raise ValueError("URL must start with https:// and include a valid host.")
    if parsed.username or parsed.password:
        raise ValueError("Embedded credentials in URL are not allowed.")
    host = (parsed.hostname or "").strip().lower().rstrip(".")
    if not host:
        raise ValueError("URL must include a valid hostname.")
    if host in ("localhost", "localhost.localdomain") or host.endswith(".local") or host.endswith(".internal"):
        raise ValueError("Local/private URLs are not allowed.")
    if _is_non_public_ip(host):
        raise ValueError("Private, loopback, or reserved IP URLs are not allowed.")
    if resolve_dns:
        port = parsed.port or 443
        try:
            infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
        except OSError:
            # Let caller's network request report normal connection/DNS error
            infos = []
        for info in infos:
            addr = info[4][0]
            if _is_non_public_ip(str(addr)):
                raise ValueError(f"Host '{host}' resolved to non-public IP address.")
    return u


class _SafeHTTPSRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Re-validate every HTTP 30x redirect target against public-HTTPS SSRF rules."""

    def __init__(self, *, resolve_dns: bool = True) -> None:
        super().__init__()
        self._resolve_dns = resolve_dns

    def redirect_request(
        self,
        req: urllib.request.Request,
        fp: Any,
        code: int,
        msg: str,
        headers: Any,
        newurl: str,
    ) -> urllib.request.Request | None:
        validate_public_https_url(newurl, resolve_dns=self._resolve_dns)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _read_capped(resp: Any, max_bytes: int) -> bytes:
    data = resp.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise ValueError(f"Remote response exceeded maximum allowed size ({max_bytes} bytes).")
    return bytes(data)


def _redact_url_for_log(url: str) -> str:
    """Strip query strings and fragments before logging URLs so API keys/tokens never leak to logs."""
    p = urllib.parse.urlparse(url)
    return f"{p.scheme}://{p.netloc}{p.path}" if p.scheme and p.netloc else "<url>"


def safe_http_get_bytes(
    url: str,
    *,
    headers: dict[str, str] | None = None,
    timeout: float = 12.0,
    max_bytes: int = DEFAULT_MAX_BYTES,
    retries: int = 2,
    backoff_sec: float = 0.5,
    enforce_public_https: bool = True,
) -> bytes:
    """Perform a bounded, SSRF-checked HTTPS GET with retries on transient 429/5xx errors."""
    if enforce_public_https:
        if not validate_public_https_url(url, resolve_dns=True):
            raise ValueError("URL must not be empty.")
        opener = urllib.request.build_opener(_SafeHTTPSRedirectHandler(resolve_dns=True))
    else:
        opener = urllib.request.build_opener()

    hdrs = {"User-Agent": DEFAULT_USER_AGENT}
    if headers:
        hdrs.update(headers)

    last_exc: Exception | None = None
    attempts = max(1, retries + 1)
    for attempt in range(attempts):
        req = urllib.request.Request(url, headers=hdrs, method="GET")
        try:
            with opener.open(req, timeout=timeout) as resp:
                return _read_capped(resp, max_bytes)
        except urllib.error.HTTPError as exc:
            last_exc = exc
            if exc.code in RETRYABLE_STATUS_CODES and attempt + 1 < attempts:
                wait = backoff_sec * (2**attempt)
                retry_after = exc.headers.get("Retry-After") if exc.headers else None
                if retry_after and retry_after.isdigit():
                    wait = min(10.0, float(retry_after))
                logger.warning("HTTP %s for %s; retrying in %.1fs", exc.code, _redact_url_for_log(url), wait)
                time.sleep(wait)
                continue
            raise
        except urllib.error.URLError as exc:
            last_exc = exc
            if attempt + 1 < attempts:
                wait = backoff_sec * (2**attempt)
                logger.warning("Network error for %s (%s); retrying in %.1fs", _redact_url_for_log(url), exc.reason, wait)
                time.sleep(wait)
                continue
            raise
    assert last_exc is not None
    raise last_exc


def safe_http_get_text(
    url: str,
    *,
    headers: dict[str, str] | None = None,
    timeout: float = 12.0,
    max_bytes: int = DEFAULT_MAX_BYTES,
    retries: int = 2,
    enforce_public_https: bool = True,
) -> str:
    raw = safe_http_get_bytes(
        url,
        headers=headers,
        timeout=timeout,
        max_bytes=max_bytes,
        retries=retries,
        enforce_public_https=enforce_public_https,
    )
    return raw.decode("utf-8", errors="replace")


def safe_http_get_json(
    url: str,
    *,
    headers: dict[str, str] | None = None,
    timeout: float = 12.0,
    max_bytes: int = DEFAULT_MAX_BYTES,
    retries: int = 2,
    enforce_public_https: bool = True,
) -> Any:
    """Perform a bounded, SSRF-checked HTTPS GET and decode the response as JSON."""
    raw = safe_http_get_bytes(
        url,
        headers=headers,
        timeout=timeout,
        max_bytes=max_bytes,
        retries=retries,
        enforce_public_https=enforce_public_https,
    )
    return json.loads(raw.decode("utf-8"))


def safe_http_post_json(
    url: str,
    payload: dict[str, Any],
    *,
    timeout: float = 8.0,
    max_bytes: int = 262_144,
) -> bytes:
    """Perform an SSRF-checked HTTPS JSON POST with bounded response reading."""
    if not validate_public_https_url(url, resolve_dns=True):
        raise ValueError("URL must not be empty.")
    opener = urllib.request.build_opener(_SafeHTTPSRedirectHandler(resolve_dns=True))
    body = json.dumps(payload, allow_nan=False).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": "application/json", "User-Agent": DEFAULT_USER_AGENT},
        method="POST",
    )
    with opener.open(req, timeout=timeout) as resp:
        return _read_capped(resp, max_bytes)
