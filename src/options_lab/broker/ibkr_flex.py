"""
Hardened Read-Only IBKR Flex Web Service v3 Adapter (Pure Python 3.12 Stdlib).

Security controls:
  1. Env-var-only credentials (`IBKR_FLEX_TOKEN`, `IBKR_FLEX_QUERY_ID`) — never saved to disk/SQLite/logs.
  2. Strict pinned IBKR Flex HTTPS host allowlist (`ndcdyn.interactivebrokers.com`, `gdcdyn.interactivebrokers.com`)
     with TLS 1.2+ certificate verification, DNS public-IP check, and zero cross-host redirects.
  3. Redacted URLs in every log and raised exception so `?t=<token>` can never leak.
  4. Hardened XML PullParser (in `ibkr_flex_parser.py`) rejecting DOCTYPE/ENTITY, >5 MB, depth > 24, >100k nodes.
  5. Immediate account ID masking (`U1234567` -> `U***567`) on ingest.
  6. Strictly READ-ONLY — zero order-creation or transmit methods.
"""

from __future__ import annotations

import logging
import os
import re
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from options_lab.broker.ibkr_flex_parser import (
    MAX_FLEX_XML_BYTES as MAX_FLEX_XML_BYTES,
)
from options_lab.broker.ibkr_flex_parser import (
    MAX_XML_DEPTH as MAX_XML_DEPTH,
)
from options_lab.broker.ibkr_flex_parser import (
    MAX_XML_ELEMENTS as MAX_XML_ELEMENTS,
)
from options_lab.broker.ibkr_flex_parser import (
    _check_statement_pending_error,
)
from options_lab.broker.ibkr_flex_parser import (
    _parse_safe_xml as _parse_safe_xml,
)
from options_lab.broker.ibkr_flex_parser import (
    parse_flex_statement_xml as parse_flex_statement_xml,
)
from options_lab.broker.types import BrokerSnapshotDict, BrokerStatusDict
from options_lab.core.http import DEFAULT_USER_AGENT, validate_public_https_url

logger = logging.getLogger(__name__)

ENV_FLEX_TOKEN = "IBKR_FLEX_TOKEN"
ENV_FLEX_QUERY_ID = "IBKR_FLEX_QUERY_ID"

PRIMARY_FLEX_HOST = "ndcdyn.interactivebrokers.com"
LEGACY_FLEX_HOST = "gdcdyn.interactivebrokers.com"
ALLOWED_FLEX_HOSTS = frozenset(
    {
        PRIMARY_FLEX_HOST,
        LEGACY_FLEX_HOST,
    }
)
FLEX_SEND_REQUEST_URL = f"https://{PRIMARY_FLEX_HOST}/AccountManagement/FlexWebService/SendRequest"
FLEX_GET_STATEMENT_URL = f"https://{PRIMARY_FLEX_HOST}/AccountManagement/FlexWebService/GetStatement"
_TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]{10,128}$")
_QUERY_ID_RE = re.compile(r"^[0-9]{1,20}$")
_REF_CODE_RE = re.compile(r"^[0-9A-Za-z_-]{4,64}$")


def _validate_pinned_flex_url(url: str, *, resolve_dns: bool = True) -> str:
    """Enforce HTTPS on the pinned IBKR Flex host allowlist only (blocks SSRF & credential exfil)."""
    clean = validate_public_https_url(url, resolve_dns=resolve_dns)
    if not clean:
        raise ValueError("IBKR Flex URL cannot be empty.")
    parsed = urllib.parse.urlparse(clean)
    host = (parsed.hostname or "").strip().lower().rstrip(".")
    if host not in ALLOWED_FLEX_HOSTS:
        raise ValueError(f"Rejected untrusted IBKR Flex host '{host}'.")
    if parsed.port not in (None, 443):
        raise ValueError(f"Rejected non-443 port on IBKR Flex URL: {parsed.port}.")
    return clean


def _redact_flex_url(url: str) -> str:
    p = urllib.parse.urlparse(url)
    return f"{p.scheme}://{p.netloc}{p.path}" if p.scheme and p.netloc else "<ibkr-flex-url>"


class _PinnedFlexRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Allow redirects ONLY if target remains on the pinned IBKR Flex HTTPS allowlist."""

    def redirect_request(
        self,
        req: urllib.request.Request,
        fp: Any,
        code: int,
        msg: str,
        headers: Any,
        newurl: str,
    ) -> urllib.request.Request | None:
        _validate_pinned_flex_url(newurl, resolve_dns=True)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _flex_https_get_xml(url: str, *, timeout: float = 15.0) -> str:
    """Fetch XML strictly from a pinned IBKR Flex HTTPS endpoint with TLS 1.2+ and redacted errors."""
    _validate_pinned_flex_url(url, resolve_dns=True)
    ctx = ssl.create_default_context()
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.check_hostname = True
    ctx.verify_mode = ssl.CERT_REQUIRED
    opener = urllib.request.build_opener(
        urllib.request.HTTPSHandler(context=ctx),
        _PinnedFlexRedirectHandler(),
    )
    req = urllib.request.Request(
        url,
        headers={"User-Agent": DEFAULT_USER_AGENT, "Accept": "application/xml, text/xml"},
        method="GET",
    )
    safe_target = _redact_flex_url(url)
    try:
        with opener.open(req, timeout=timeout) as resp:
            raw = resp.read(MAX_FLEX_XML_BYTES + 1)
            if len(raw) > MAX_FLEX_XML_BYTES:
                raise ValueError(f"IBKR Flex response exceeded {MAX_FLEX_XML_BYTES} byte safety limit.")
            return bytes(raw).decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"IBKR Flex HTTP {exc.code} from {safe_target}") from None
    except urllib.error.URLError as exc:
        raise RuntimeError(f"IBKR Flex connection failed for {safe_target} ({exc.reason})") from None


def _canonicalize_flex_url(url: str, *, resolve_dns: bool = True) -> str:
    """Validate against the pinned IBKR Flex allowlist and rewrite legacy `gdcdyn` to `ndcdyn`."""
    clean = _validate_pinned_flex_url(url, resolve_dns=False)
    parsed = urllib.parse.urlparse(clean)
    host = (parsed.hostname or "").strip().lower().rstrip(".")
    if host == LEGACY_FLEX_HOST:
        clean = urllib.parse.urlunparse(parsed._replace(netloc=PRIMARY_FLEX_HOST))
    return _validate_pinned_flex_url(clean, resolve_dns=resolve_dns)


def _parse_send_request_response(xml_text: str) -> tuple[str, str]:
    root = _parse_safe_xml(xml_text)
    status = (root.findtext("Status") or "").strip()
    if status.lower() != "success":
        code = (root.findtext("ErrorCode") or "").strip()
        msg = (root.findtext("ErrorMessage") or "Flex SendRequest failed").strip()
        raise RuntimeError(f"IBKR Flex SendRequest error ({code}): {msg}")
    ref_code = (root.findtext("ReferenceCode") or "").strip()
    base_url = (root.findtext("Url") or "").strip() or FLEX_GET_STATEMENT_URL
    if not _REF_CODE_RE.match(ref_code):
        raise ValueError("Invalid ReferenceCode returned by IBKR Flex.")
    canonical_url = _canonicalize_flex_url(base_url, resolve_dns=True)
    return ref_code, canonical_url


class IBKRFlexAdapter:
    """Strictly read-only IBKR Flex Web Service v3 adapter reading secrets from env vars only."""

    def __init__(
        self,
        *,
        poll_attempts: int = 5,
        poll_delay_sec: float = 2.0,
        timeout_sec: float = 15.0,
        fallback_usd_pln: float = 4.0,
    ) -> None:
        self._poll_attempts = max(1, min(10, int(poll_attempts)))
        self._poll_delay_sec = max(0.0, min(10.0, float(poll_delay_sec)))
        self._timeout_sec = max(3.0, min(30.0, float(timeout_sec)))
        self.fallback_usd_pln = max(1.0, float(fallback_usd_pln))

    @property
    def name(self) -> str:
        return "ibkr_flex"

    @property
    def read_only(self) -> bool:
        return True

    def _read_env_credentials(self) -> tuple[str, str]:
        token = os.environ.get(ENV_FLEX_TOKEN, "").strip()
        query_id = os.environ.get(ENV_FLEX_QUERY_ID, "").strip()
        if not token or not query_id:
            missing = [k for k, v in ((ENV_FLEX_TOKEN, token), (ENV_FLEX_QUERY_ID, query_id)) if not v]
            raise ValueError(f"IBKR Flex not configured. Missing env vars: {', '.join(missing)}")
        if not _TOKEN_RE.match(token):
            raise ValueError(f"Invalid format for {ENV_FLEX_TOKEN} environment variable.")
        if not _QUERY_ID_RE.match(query_id):
            raise ValueError(f"Invalid format for {ENV_FLEX_QUERY_ID} (must be numeric Flex Query ID).")
        return token, query_id

    @property
    def is_configured(self) -> bool:
        token = os.environ.get(ENV_FLEX_TOKEN, "").strip()
        query_id = os.environ.get(ENV_FLEX_QUERY_ID, "").strip()
        return bool(_TOKEN_RE.match(token) and _QUERY_ID_RE.match(query_id))

    def get_status(self) -> BrokerStatusDict:
        missing: list[str] = []
        if not _TOKEN_RE.match(os.environ.get(ENV_FLEX_TOKEN, "").strip()):
            missing.append(ENV_FLEX_TOKEN)
        if not _QUERY_ID_RE.match(os.environ.get(ENV_FLEX_QUERY_ID, "").strip()):
            missing.append(ENV_FLEX_QUERY_ID)
        return {
            "configured": not missing,
            "adapter": "ibkr_flex" if not missing else "none",
            "read_only": True,
            "masked_account_id": "",
            "last_sync_at": "never",
            "base_currency": "USD",
            "net_liquidation_base": 0.0,
            "net_liquidation_usd": 0.0,
            "usd_to_base_fx": 1.0,
            "cash_balances": [],
            "missing_env_vars": missing,
        }

    def fetch_snapshot(self) -> BrokerSnapshotDict:
        """Execute two-step IBKR Flex SendRequest -> GetStatement over pinned HTTPS."""
        token, query_id = self._read_env_credentials()
        qs1 = urllib.parse.urlencode({"t": token, "q": query_id, "v": "3"})
        send_xml = _flex_https_get_xml(f"{FLEX_SEND_REQUEST_URL}?{qs1}", timeout=self._timeout_sec)
        ref_code, stmt_base_url = _parse_send_request_response(send_xml)

        qs2 = urllib.parse.urlencode({"q": ref_code, "t": token, "v": "3"})
        stmt_url = f"{stmt_base_url}?{qs2}"
        last_pending_msg = "IBKR Flex statement generation timed out."
        for attempt in range(self._poll_attempts):
            try:
                stmt_xml = _flex_https_get_xml(stmt_url, timeout=self._timeout_sec)
            except RuntimeError as exc:
                if "connection failed" in str(exc).lower() and attempt + 1 < self._poll_attempts:
                    last_pending_msg = str(exc)
                    if self._poll_delay_sec > 0:
                        time.sleep(self._poll_delay_sec)
                    continue
                raise
            root = _parse_safe_xml(stmt_xml)
            pending, pmsg = _check_statement_pending_error(root)
            if not pending:
                return parse_flex_statement_xml(stmt_xml, fallback_usd_pln=self.fallback_usd_pln)
            last_pending_msg = pmsg
            if attempt + 1 < self._poll_attempts and self._poll_delay_sec > 0:
                time.sleep(self._poll_delay_sec)
        raise RuntimeError(last_pending_msg)
