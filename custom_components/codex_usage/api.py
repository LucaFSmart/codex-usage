"""OpenAI authentication and Codex usage API client.

The HTTP contract in this module mirrors the official open-source Codex client.
Keeping it isolated makes backend changes easier to accommodate.
"""

from __future__ import annotations

import base64
import binascii
import json
import math
import time
import zlib
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any

import aiohttp
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import aiohttp_client

from .const import (
    ACCOUNTS_API_URL,
    CARD_VERSION,
    DEVICE_CODE_URL,
    DEVICE_TOKEN_URL,
    DEVICE_VERIFICATION_URL,
    OAUTH_CLIENT_ID,
    OAUTH_DEVICE_REDIRECT_URI,
    OAUTH_TOKEN_URL,
    PROFILE_API_URL,
    RESET_CREDITS_API_URL,
    SUBSCRIPTIONS_API_URL,
    USAGE_API_URL,
)
from .retry import retry_deadline

REQUEST_TIMEOUT = aiohttp.ClientTimeout(total=20)
USER_AGENT = f"HomeAssistant-CodexUsage/{CARD_VERSION}"
MAX_ADDITIONAL_RATE_LIMITS = 50

_REQUEST_HEADERS = {"User-Agent": USER_AGENT, "Accept-Encoding": "gzip, deflate"}
# Device and OAuth replies are small. Usage/profile/reset replies contain metadata;
# account discovery can return a much larger list of workspaces.
_TOKEN_RESPONSE_BYTES = 64 * 1024
_USAGE_RESPONSE_BYTES = 512 * 1024
_PROFILE_RESPONSE_BYTES = 512 * 1024
_ACCOUNTS_RESPONSE_BYTES = 2 * 1024 * 1024
_RESET_RESPONSE_BYTES = 512 * 1024
_SUBSCRIPTION_RESPONSE_BYTES = 64 * 1024
_QUOTA_RESPONSE_BYTES = 16 * 1024
_COMPRESSED_OVERHEAD_BYTES = 4 * 1024
_RESPONSE_CHUNK_BYTES = 8 * 1024
_MAX_COMPRESSED_MEMBERS = 1024


@callback
def async_create_openai_session(
    hass: HomeAssistant, *, auto_cleanup: bool = True
) -> aiohttp.ClientSession:
    """Create an isolated session using Home Assistant's verified TLS connector."""
    return aiohttp_client.async_create_clientsession(
        hass,
        auto_cleanup=auto_cleanup,
        cookie_jar=aiohttp.DummyCookieJar(),
        trust_env=False,
    )


# Error codes the official Codex client treats as quota/credit/spend exhaustion
# rather than an ordinary, retryable rate limit (openai/codex#44492).
_QUOTA_ERROR_CODES = frozenset(
    {
        "insufficient_quota",
        "credit_balance_exhausted",
        "organization_spend_limit_exceeded",
        "project_spend_limit_exceeded",
        "organization_usage_limit_exceeded",
    }
)


class CodexApiError(Exception):
    """Base error raised by the Codex API client."""


class CodexHttpError(CodexApiError):
    """A safe HTTP status and provider retry deadline, without response contents."""

    def __init__(self, status: int, retry_at: datetime, quota_exceeded: bool = False) -> None:
        super().__init__(f"Codex request failed ({status})")
        self.status = status
        self.retry_at = retry_at
        self.quota_exceeded = quota_exceeded


async def _async_decode_json(response: aiohttp.ClientResponse, max_bytes: int) -> Any:
    """Read bounded JSON, including when an upstream response is compressed."""
    encoding = response.headers.get("Content-Encoding", "identity").strip().lower()
    window_bits = {"gzip": zlib.MAX_WBITS | 16, "deflate": zlib.MAX_WBITS}.get(encoding)
    if window_bits is None and encoding not in ("", "identity"):
        raise CodexApiError("OpenAI returned an unsupported response encoding")

    # Allow for compression overhead when a valid body is incompressible.
    wire_limit = max_bytes + _COMPRESSED_OVERHEAD_BYTES if window_bits is not None else max_bytes
    try:
        declared_size = int(response.headers.get("Content-Length", "0"))
    except ValueError:
        declared_size = 0
    if declared_size > wire_limit:
        raise CodexApiError("OpenAI response exceeds the size limit")

    body = bytearray()
    wire_size = members = 0
    decoder = None
    async for chunk in response.content.iter_chunked(_RESPONSE_CHUNK_BYTES):
        wire_size += len(chunk)
        if wire_size > wire_limit:
            raise CodexApiError("OpenAI response exceeds the size limit")
        if window_bits is None:
            body.extend(chunk)
            continue
        if decoder is None and chunk and encoding == "deflate" and chunk[0] & 0x0F != 8:
            # Preserve aiohttp's tolerance for deflate without a zlib header.
            window_bits = -zlib.MAX_WBITS
        while chunk:
            if decoder is None or decoder.eof:
                members += 1
                if members > _MAX_COMPRESSED_MEMBERS:
                    raise CodexApiError("OpenAI response exceeds the compressed stream limit")
                decoder = zlib.decompressobj(window_bits)
            # One extra byte detects overflow without inflating the rest of the chunk.
            try:
                decoded = decoder.decompress(chunk, max_bytes - len(body) + 1)
            except zlib.error:
                raise CodexApiError("OpenAI returned invalid response encoding") from None
            if len(body) + len(decoded) > max_bytes:
                raise CodexApiError("OpenAI response exceeds the size limit")
            body.extend(decoded)
            chunk = decoder.unused_data
    if window_bits is not None and (decoder is None or not decoder.eof):
        raise CodexApiError("OpenAI returned incomplete response encoding")

    try:
        return json.loads(body)
    except ValueError, RecursionError:
        raise CodexApiError("OpenAI returned invalid JSON") from None


async def _is_quota_exceeded(response: aiohttp.ClientResponse) -> bool:
    """Best-effort check for a recognized quota/credit/spend-exhaustion 429 body.

    Falls back to False (an ordinary rate limit) whenever the body is missing,
    unparseable, or does not match a known code. This is not yet confirmed for
    every Codex backend endpoint, so a non-matching body must never change
    existing retry behavior.
    """
    try:
        payload = await _async_decode_json(response, _QUOTA_RESPONSE_BYTES)
    except aiohttp.ClientError, CodexApiError, TimeoutError:
        return False
    if not isinstance(payload, dict):
        return False
    error = payload.get("error")
    if not isinstance(error, dict):
        return False
    code = error.get("code")
    return (isinstance(code, str) and code in _QUOTA_ERROR_CODES) or error.get(
        "type"
    ) == "insufficient_quota"


async def _check_retry(response: aiohttp.ClientResponse) -> None:
    if response.status in (429, 503):
        headers = getattr(response, "headers", {})
        quota_exceeded = response.status == 429 and await _is_quota_exceeded(response)
        raise CodexHttpError(
            response.status,
            retry_deadline(
                headers.get("Retry-After"),
                server_date=headers.get("Date"),
                now=datetime.now(UTC),
                floor_seconds=60,
            ),
            quota_exceeded=quota_exceeded,
        )


class CodexAuthenticationError(CodexApiError):
    """Authentication failed and reauthentication is required."""


class CodexConnectionError(CodexApiError):
    """The OpenAI service could not be reached."""


class CodexProfileUnavailable(CodexApiError):
    """The optional profile statistics endpoint is unavailable."""


class CodexOptionalEndpointUnavailable(CodexApiError):
    """An optional read-only Codex endpoint is unavailable."""


class DeviceAuthorizationPending(CodexApiError):
    """The user has not completed device authorization yet."""


class DeviceAuthorizationUnavailable(CodexApiError):
    """Device authorization is disabled for this account or workspace."""


@dataclass(frozen=True, slots=True)
class DeviceCode:
    """Pending device authorization."""

    device_auth_id: str
    user_code: str
    interval: int
    verification_url: str = DEVICE_VERIFICATION_URL


@dataclass(frozen=True, slots=True)
class CodexCredentials:
    """Credentials stored by the Home Assistant config entry."""

    access_token: str
    refresh_token: str
    id_token: str
    expires_at: float
    account_id: str
    user_id: str | None = None
    email: str | None = None
    plan_type: str | None = None
    fedramp: bool = False


@dataclass(frozen=True, slots=True)
class RateLimitWindow:
    """One rolling rate-limit window."""

    used_percent: float
    window_minutes: int | None
    resets_at: datetime | None

    @property
    def remaining_percent(self) -> float:
        """Return the remaining percentage, clamped to 0..100."""
        return max(0.0, min(100.0, 100.0 - self.used_percent))

    @property
    def duration_key(self) -> str:
        """Return a stable identifier derived from the actual window duration."""
        if self.window_minutes is None:
            return "unknown"
        if _approximately(self.window_minutes, 5 * 60):
            return "five_hour"
        if _approximately(self.window_minutes, 7 * 24 * 60):
            return "weekly"
        return f"{self.window_minutes}m"

    @property
    def duration_label(self) -> str:
        """Return a concise human-readable label for this duration."""
        if self.duration_key == "five_hour":
            return "5-hour"
        if self.duration_key == "weekly":
            return "Weekly"
        if self.window_minutes is None:
            return "Unknown window"
        if self.window_minutes == 24 * 60:
            return "Daily"
        if self.window_minutes % (24 * 60) == 0:
            return f"{self.window_minutes // (24 * 60)}-day"
        if self.window_minutes % 60 == 0:
            return f"{self.window_minutes // 60}-hour"
        return f"{self.window_minutes}-minute"


@dataclass(frozen=True, slots=True)
class RateLimit:
    """A named Codex rate limit."""

    limit_id: str
    name: str
    allowed: bool | None
    limit_reached: bool | None
    primary: RateLimitWindow | None
    secondary: RateLimitWindow | None
    normal_model_slug: str | None = None

    @property
    def windows(self) -> tuple[tuple[str, RateLimitWindow], ...]:
        """Return available backend windows in their original order."""
        return tuple(
            (position, window)
            for position, window in (
                ("primary", self.primary),
                ("secondary", self.secondary),
            )
            if window is not None
        )


@dataclass(frozen=True, slots=True)
class CreditStatus:
    """ChatGPT credit status."""

    has_credits: bool | None
    unlimited: bool | None
    balance: Decimal | None
    overage_limit_reached: bool | None


@dataclass(frozen=True, slots=True)
class SpendLimit:
    """Workspace or individual spend control."""

    source: str | None
    limit: Decimal | None
    used: Decimal | None
    remaining: Decimal | None
    used_percent: float | None
    remaining_percent: float | None
    resets_at: datetime | None


@dataclass(frozen=True, slots=True)
class CodexUsageData:
    """Normalized response returned to Home Assistant entities."""

    plan_type: str
    main_limit: RateLimit
    additional_limits: tuple[RateLimit, ...]
    credits: CreditStatus | None
    spend_limit: SpendLimit | None
    spend_limit_reached: bool | None
    blocker_reason: str | None
    available_reset_credits: int | None
    duplicate_limit_ids: int = 0
    conflicting_windows: int = 0

    def _main_window(self, duration_key: str) -> RateLimitWindow | None:
        return next(
            (
                window
                for _, window in self.main_limit.windows
                if window.duration_key == duration_key
            ),
            None,
        )

    @property
    def five_hour_window(self) -> RateLimitWindow | None:
        """Return the five-hour window regardless of backend position."""
        return self._main_window("five_hour")

    @property
    def weekly_window(self) -> RateLimitWindow | None:
        """Return the weekly window regardless of backend position."""
        return self._main_window("weekly")


@dataclass(frozen=True, slots=True)
class CodexProfileStats:
    """Privacy-safe aggregate statistics from the Codex profile endpoint."""

    lifetime_tokens: int | None
    peak_daily_tokens: int | None
    current_streak_days: int | None
    longest_streak_days: int | None
    total_threads: int | None
    longest_running_turn_sec: int | None
    fast_mode_usage_percentage: float | None
    total_skills_used: int | None
    unique_skills_used: int | None
    most_used_reasoning_effort: str | None
    most_used_reasoning_effort_percentage: float | None


@dataclass(frozen=True, slots=True)
class CodexSubscription:
    """Read-only subscription metadata, excluding billing and payment details."""

    active_until: datetime | None
    will_renew: bool | None


@dataclass(frozen=True, slots=True)
class AvailableAccount:
    """One ChatGPT workspace available to the authenticated user."""

    account_id: str
    name: str | None
    structure: str | None


@dataclass(frozen=True, slots=True)
class ResetCredit:
    """Privacy-safe read-only reset-credit metadata."""

    reset_type: str
    status: str
    granted_at: datetime | None
    expires_at: datetime | None


@dataclass(frozen=True, slots=True)
class ResetCredits:
    """Aggregated reset-credit status."""

    available_count: int | None
    total_earned_count: int | None
    credits: tuple[ResetCredit, ...]
    details_present: bool = True
    malformed_rows: int = 0


def _decode_jwt_payload(token: str) -> dict[str, Any]:
    """Decode JWT claims without treating them as independently trusted input."""
    try:
        parts = token.split(".")
        if len(parts) != 3:
            raise ValueError("invalid JWT")
        payload = parts[1] + "=" * (-len(parts[1]) % 4)
        decoded = base64.urlsafe_b64decode(payload.encode("ascii"))
        value = json.loads(decoded)
    except ValueError, UnicodeDecodeError, json.JSONDecodeError, binascii.Error:
        raise CodexAuthenticationError("OpenAI returned an invalid token") from None
    if not isinstance(value, dict):
        raise CodexAuthenticationError("OpenAI returned invalid token claims")
    return value


def _claims_from_tokens(id_token: str, access_token: str) -> dict[str, Any]:
    """Extract the same identity fields used by the official Codex client."""
    id_claims = _decode_jwt_payload(id_token)
    access_claims = _decode_jwt_payload(access_token)
    profile = id_claims.get("https://api.openai.com/profile") or {}
    auth = id_claims.get("https://api.openai.com/auth") or {}
    if not isinstance(profile, dict):
        profile = {}
    if not isinstance(auth, dict):
        auth = {}
    account_id = (
        access_claims.get("chatgpt_account_id")
        or id_claims.get("chatgpt_account_id")
        or auth.get("chatgpt_account_id")
    )
    if not account_id:
        raise CodexAuthenticationError("No ChatGPT workspace was present in the token")
    raw_expiry = access_claims.get("exp", time.time() + 3600)
    expires_at = _float(raw_expiry)
    if isinstance(raw_expiry, bool) or expires_at is None:
        raise CodexAuthenticationError("OpenAI returned an invalid token expiry")
    return {
        "account_id": str(account_id),
        "user_id": auth.get("chatgpt_user_id") or auth.get("user_id"),
        "email": id_claims.get("email") or profile.get("email"),
        "plan_type": auth.get("chatgpt_plan_type"),
        "fedramp": bool(auth.get("chatgpt_account_is_fedramp", False)),
        "expires_at": expires_at,
    }


def credentials_from_token_response(
    payload: dict[str, Any], previous: CodexCredentials | None = None
) -> CodexCredentials:
    """Create credentials from an OAuth token or refresh response."""
    if not isinstance(payload, dict):
        raise CodexAuthenticationError("OpenAI returned an invalid token response")
    access_token = payload.get("access_token") or (previous.access_token if previous else None)
    refresh_token = payload.get("refresh_token") or (previous.refresh_token if previous else None)
    id_token = payload.get("id_token") or (previous.id_token if previous else None)
    if not all(
        isinstance(value, str) and value for value in (access_token, refresh_token, id_token)
    ):
        raise CodexAuthenticationError("OpenAI returned an incomplete token response")
    claims = _claims_from_tokens(id_token, access_token)
    return CodexCredentials(
        access_token=access_token,
        refresh_token=refresh_token,
        id_token=id_token,
        expires_at=claims["expires_at"],
        account_id=previous.account_id if previous else claims["account_id"],
        user_id=(
            str(claims["user_id"])
            if claims["user_id"]
            else (previous.user_id if previous else None)
        ),
        email=str(claims["email"]) if claims["email"] else None,
        plan_type=str(claims["plan_type"]) if claims["plan_type"] else None,
        fedramp=claims["fedramp"],
    )


def _timestamp(value: Any) -> datetime | None:
    try:
        return datetime.fromtimestamp(float(value), tz=UTC) if value is not None else None
    except ValueError, TypeError, OSError, OverflowError:
        return None


def _date_time(value: Any) -> datetime | None:
    """Parse an epoch or ISO timestamp without raising."""
    if isinstance(value, str):
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(UTC)
        except ValueError, OverflowError, OSError:
            return None
    return _timestamp(value)


def _decimal(value: Any) -> Decimal | None:
    try:
        result = Decimal(str(value)) if value is not None else None
    except InvalidOperation, ValueError:
        return None
    return result if result is None or result.is_finite() else None


def _float(value: Any) -> float | None:
    try:
        result = float(value) if value is not None else None
    except TypeError, ValueError, OverflowError:
        return None
    return result if result is None or math.isfinite(result) else None


def _approximately(value: int, expected: int) -> bool:
    """Match the official Codex client's five-percent duration tolerance."""
    return expected * 0.95 <= value <= expected * 1.05


def _non_negative_int(value: Any) -> int | None:
    """Return a backend integer count without accepting booleans or coercions."""
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None


def _positive_int(value: Any) -> int | None:
    """Return a positive backend integer without coercing booleans or strings."""
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else None


def _positive_seconds(value: Any) -> int | None:
    """Return a positive whole-second duration from compatible JSON numbers."""
    if isinstance(value, bool):
        return None
    result = _float(value)
    if result is None or result <= 0 or not result.is_integer():
        return None
    return int(result)


def _display_text(value: Any, *, max_length: int = 120) -> str | None:
    """Return a bounded backend label without coercing structured values."""
    if not isinstance(value, str):
        return None
    result = value.strip()
    return result if result and len(result) <= max_length else None


def _percentage(value: Any) -> float | None:
    """Return a finite percentage in the inclusive 0..100 range."""
    if isinstance(value, bool):
        return None
    result = _float(value)
    return result if result is not None and 0 <= result <= 100 else None


def _relative_seconds(value: Any) -> float | None:
    """Return a non-negative offset in seconds from a compatible JSON number."""
    if isinstance(value, bool):
        return None
    result = _float(value)
    return result if result is not None and result >= 0 else None


def _reset_time(payload: dict[str, Any], *, observed_at: datetime | None = None) -> datetime | None:
    """Return the reset time, preferring the absolute backend timestamp.

    Responses may supply `reset_at`, `reset_after_seconds`, both, or neither.
    The relative value is usable when the absolute one is missing or invalid;
    if both are absent, the reset remains unknown until the provider reports it.
    """
    resets_at = _timestamp(payload.get("reset_at"))
    if resets_at is not None:
        return resets_at
    offset = _relative_seconds(payload.get("reset_after_seconds"))
    if offset is None:
        return None
    try:
        return (observed_at if observed_at is not None else datetime.now(UTC)) + timedelta(
            seconds=offset
        )
    except OverflowError:
        return None


def _window(payload: Any, *, observed_at: datetime) -> RateLimitWindow | None:
    if not isinstance(payload, dict) or payload.get("used_percent") is None:
        return None
    seconds = payload.get("limit_window_seconds")
    seconds_value = _positive_seconds(seconds) if seconds is not None else None
    used_percent = _percentage(payload["used_percent"])
    if used_percent is None:
        return None
    minutes = (
        (seconds_value + 59) // 60 if seconds_value is not None and seconds_value > 0 else None
    )
    return RateLimitWindow(
        used_percent=used_percent,
        window_minutes=minutes,
        resets_at=_reset_time(payload, observed_at=observed_at),
    )


def _reported_reached_reason(value: Any) -> str | None:
    """Normalize both historical object and current scalar reached-type shapes."""
    if isinstance(value, dict):
        value = value.get("type")
    return _blocker_reason(value)


def _rate_limit(
    limit_id: str,
    name: str,
    payload: Any,
    *,
    observed_at: datetime,
    reached_reason: str | None = None,
    normal_model_slug: str | None = None,
) -> RateLimit:
    details = payload if isinstance(payload, dict) else {}
    allowed = details.get("allowed") if isinstance(details.get("allowed"), bool) else None
    reported_reached = (
        details.get("limit_reached") if isinstance(details.get("limit_reached"), bool) else None
    )
    reached_by_type = (
        reached_reason == "usage_limit"
        or _reported_reached_reason(details.get("rate_limit_reached_type")) == "usage_limit"
    )
    return RateLimit(
        limit_id=limit_id,
        name=name,
        allowed=allowed,
        limit_reached=True if allowed is False or reached_by_type else reported_reached,
        primary=_window(details.get("primary_window"), observed_at=observed_at),
        secondary=_window(details.get("secondary_window"), observed_at=observed_at),
        normal_model_slug=normal_model_slug,
    )


def parse_usage(payload: dict[str, Any]) -> CodexUsageData:
    """Normalize the Codex usage response."""
    observed_at = datetime.now(UTC)
    main_reached_reason = _reported_reached_reason(payload.get("rate_limit_reached_type"))
    main = _rate_limit(
        "codex",
        "Codex",
        payload.get("rate_limit"),
        observed_at=observed_at,
        reached_reason=main_reached_reason,
    )
    additional: list[RateLimit] = []

    for position, window in main.windows:
        if window.duration_key in ("five_hour", "weekly"):
            continue
        duration_id = (
            f"unknown_{position}" if window.duration_key == "unknown" else window.duration_key
        )
        additional.append(
            RateLimit(
                limit_id=f"codex_{duration_id}",
                name="Codex",
                allowed=main.allowed,
                limit_reached=main.limit_reached,
                primary=window if position == "primary" else None,
                secondary=window if position == "secondary" else None,
            )
        )

    raw_additional = payload.get("additional_rate_limits")
    if not isinstance(raw_additional, list):
        raw_additional = []
    parsed_additional: list[RateLimit] = []
    for item in raw_additional[:MAX_ADDITIONAL_RATE_LIMITS]:
        if not isinstance(item, dict):
            continue
        limit_id = (
            _display_text(item.get("metered_feature"), max_length=80)
            or _display_text(item.get("limit_name"), max_length=80)
            or "additional"
        )
        reported_name = _display_text(item.get("limit_name"))
        name = (
            "Luna Reserve"
            if limit_id == "base_model_inference"
            and reported_name
            and reported_name.casefold() == "gpt-reserve"
            else reported_name or limit_id.replace("_", " ").title()
        )
        parsed_additional.append(
            _rate_limit(
                limit_id,
                name,
                item.get("rate_limit"),
                observed_at=observed_at,
                normal_model_slug=_display_text(item.get("normal_model_slug"), max_length=80),
            )
        )

    # The current backend schema reports code review through
    # `additional_rate_limits`. This dedicated key is an older response shape
    # that is kept so accounts still served it do not lose the limit.
    code_review_payload = payload.get("code_review_rate_limit")
    if isinstance(code_review_payload, dict):
        details = code_review_payload.get("rate_limit", code_review_payload)
        parsed_additional.append(
            _rate_limit("code_review", "Code review", details, observed_at=observed_at)
        )

    duplicates = 0
    conflicts = 0
    by_id: dict[str, RateLimit] = {}
    ambiguous_windows: set[tuple[str, str]] = set()
    ambiguous_model_slugs: set[str] = set()
    for limit in parsed_additional:
        previous = by_id.get(limit.limit_id)
        if previous is None:
            by_id[limit.limit_id] = limit
            continue
        duplicates += 1
        primary_conflict = (
            previous.primary is not None
            and limit.primary is not None
            and previous.primary != limit.primary
        )
        secondary_conflict = (
            previous.secondary is not None
            and limit.secondary is not None
            and previous.secondary != limit.secondary
        )
        if primary_conflict:
            ambiguous_windows.add((limit.limit_id, "primary"))
        if secondary_conflict:
            ambiguous_windows.add((limit.limit_id, "secondary"))
        primary = (
            None
            if (limit.limit_id, "primary") in ambiguous_windows
            else (previous.primary or limit.primary)
        )
        secondary = (
            None
            if (limit.limit_id, "secondary") in ambiguous_windows
            else (previous.secondary or limit.secondary)
        )
        if primary_conflict or secondary_conflict:
            conflicts += 1
        restrictive = previous.limit_reached is True or limit.limit_reached is True
        allowed_false = previous.allowed is False or limit.allowed is False
        allowed = (
            False
            if allowed_false
            else (True if previous.allowed is True and limit.allowed is True else None)
        )
        reached = (
            True
            if restrictive or allowed_false
            else (
                False if previous.limit_reached is False and limit.limit_reached is False else None
            )
        )
        slug_conflict = (
            previous.normal_model_slug is not None
            and limit.normal_model_slug is not None
            and previous.normal_model_slug != limit.normal_model_slug
        )
        if slug_conflict:
            ambiguous_model_slugs.add(limit.limit_id)
        normal_model_slug = (
            None
            if limit.limit_id in ambiguous_model_slugs
            else previous.normal_model_slug or limit.normal_model_slug
        )
        name = (
            previous.name
            if previous.name == limit.name
            else limit.limit_id.replace("_", " ").title()
        )
        by_id[limit.limit_id] = RateLimit(
            limit.limit_id,
            name,
            allowed,
            reached,
            primary,
            secondary,
            normal_model_slug,
        )
    additional.extend(by_id.values())

    credits_payload = payload.get("credits")
    credits = None
    if isinstance(credits_payload, dict):
        credits = CreditStatus(
            has_credits=(
                credits_payload.get("has_credits")
                if isinstance(credits_payload.get("has_credits"), bool)
                else None
            ),
            unlimited=(
                credits_payload.get("unlimited")
                if isinstance(credits_payload.get("unlimited"), bool)
                else None
            ),
            balance=_decimal(credits_payload.get("balance")),
            overage_limit_reached=(
                credits_payload.get("overage_limit_reached")
                if isinstance(credits_payload.get("overage_limit_reached"), bool)
                else None
            ),
        )

    spend_payload = payload.get("spend_control")
    spend_limit = None
    spend_signals = [
        value
        for value in (
            payload.get("spend_limit_reached"),
            payload.get("spend_control_reached"),
        )
        if isinstance(value, bool)
    ]
    spend_reached = True if True in spend_signals else (False if False in spend_signals else None)
    if isinstance(spend_payload, dict):
        nested_spend_reached = (
            spend_payload.get("reached") if isinstance(spend_payload.get("reached"), bool) else None
        )
        spend_reached = (
            True
            if spend_reached is True or nested_spend_reached is True
            else (False if spend_reached is False or nested_spend_reached is False else None)
        )
        item = spend_payload.get("individual_limit")
        if isinstance(item, dict):
            spend_limit = SpendLimit(
                source=_display_text(item.get("source"), max_length=80),
                limit=_decimal(item.get("limit")),
                used=_decimal(item.get("used")),
                remaining=_decimal(item.get("remaining")),
                used_percent=_percentage(item.get("used_percent")),
                remaining_percent=_percentage(item.get("remaining_percent")),
                resets_at=_reset_time(item),
            )

    blocker_reason = main_reached_reason or _blocker_reason(payload.get("blocker_reason"))
    if blocker_reason is None and spend_reached is True:
        blocker_reason = "spend"
    if blocker_reason is None and credits is not None and credits.overage_limit_reached is True:
        blocker_reason = "credits"
    if blocker_reason is None and main.limit_reached is True:
        blocker_reason = "usage_limit"
    reset_credits_payload = payload.get("rate_limit_reset_credits")
    available_reset_credits = (
        _non_negative_int(reset_credits_payload.get("available_count"))
        if isinstance(reset_credits_payload, dict)
        else None
    )
    return CodexUsageData(
        plan_type=_display_text(payload.get("plan_type"), max_length=80) or "unknown",
        main_limit=main,
        additional_limits=tuple(additional),
        credits=credits,
        spend_limit=spend_limit,
        spend_limit_reached=spend_reached,
        blocker_reason=blocker_reason,
        available_reset_credits=available_reset_credits,
        duplicate_limit_ids=duplicates,
        conflicting_windows=conflicts,
    )


def _blocker_reason(value: Any) -> str | None:
    """Map raw backend blocker strings to a safe stable enum."""
    if not isinstance(value, str) or not value:
        return None
    normalized = value.casefold()
    if "spend" in normalized:
        return "spend"
    if "credit" in normalized:
        return "credits"
    if "usage" in normalized or "rate_limit" in normalized or "rate-limit" in normalized:
        return "usage_limit"
    return "unknown"


def parse_accounts(payload: dict[str, Any]) -> tuple[AvailableAccount, ...]:
    """Normalize supported account-check response shapes."""
    raw_accounts = payload.get("accounts")
    candidates: list[tuple[str | None, Any]] = []
    if isinstance(raw_accounts, list):
        candidates.extend((None, item) for item in raw_accounts)
    elif isinstance(raw_accounts, dict):
        ordering = payload.get("account_ordering")
        ordered_keys: list[str] = []
        if isinstance(ordering, list):
            ordered_keys.extend(
                key for key in ordering if isinstance(key, str) and key in raw_accounts
            )
        ordered_keys.extend(str(key) for key in raw_accounts if str(key) not in ordered_keys)
        candidates.extend((key, raw_accounts[key]) for key in ordered_keys)

    accounts: list[AvailableAccount] = []
    seen: set[str] = set()
    for fallback_id, item in candidates:
        if not isinstance(item, dict):
            continue
        # Session access belongs to the wrapper in ChatGPT's map response,
        # whereas deactivation belongs to the nested account. Older responses
        # omit both fields, so only explicit restrictions exclude a workspace.
        if item.get("can_access_with_session") is False:
            continue
        nested = item.get("account")
        if isinstance(nested, dict):
            item = nested
        if item.get("is_deactivated") is True:
            continue
        account_id = item.get("id") or item.get("account_id") or fallback_id
        if not isinstance(account_id, str) or not account_id or account_id in seen:
            continue
        seen.add(account_id)
        name = item.get("name")
        structure = item.get("structure")
        accounts.append(
            AvailableAccount(
                account_id=account_id,
                name=name if isinstance(name, str) and name else None,
                structure=structure if isinstance(structure, str) and structure else None,
            )
        )
    return tuple(accounts)


def parse_reset_credits(payload: dict[str, Any]) -> ResetCredits:
    """Normalize reset-credit metadata and discard private descriptions and IDs."""
    available_count = _non_negative_int(payload.get("available_count"))
    total_earned_count = _non_negative_int(payload.get("total_earned_count"))
    credits: list[ResetCredit] = []
    raw_credits = payload.get("credits")
    details_present = isinstance(raw_credits, list)
    malformed_rows = 0
    if details_present:
        for item in raw_credits:
            if not isinstance(item, dict):
                malformed_rows += 1
                continue
            reset_type = item.get("reset_type")
            status = item.get("status")
            if not isinstance(reset_type, str) or not isinstance(status, str):
                malformed_rows += 1
                continue
            credits.append(
                ResetCredit(
                    reset_type=reset_type,
                    status=status,
                    granted_at=_date_time(item.get("granted_at")),
                    expires_at=_date_time(item.get("expires_at")),
                )
            )
    return ResetCredits(
        available_count, total_earned_count, tuple(credits), details_present, malformed_rows
    )


def parse_subscription(payload: dict[str, Any]) -> CodexSubscription:
    """Keep only an explicitly timezone-aware date and a boolean renewal flag."""
    active_until = None
    raw_date = payload.get("active_until")
    if isinstance(raw_date, str):
        try:
            parsed = datetime.fromisoformat(raw_date.replace("Z", "+00:00"))
            if parsed.tzinfo is not None:
                active_until = parsed.astimezone(UTC)
        except ValueError, OverflowError, OSError:
            pass
    will_renew = payload.get("will_renew")
    return CodexSubscription(
        active_until,
        will_renew if isinstance(will_renew, bool) else None,
    )


def parse_profile(payload: dict[str, Any]) -> CodexProfileStats:
    """Normalize privacy-safe aggregate Codex profile statistics."""
    stats = payload.get("stats")
    values = stats if isinstance(stats, dict) else {}
    effort = values.get("most_used_reasoning_effort")
    return CodexProfileStats(
        lifetime_tokens=_non_negative_int(values.get("lifetime_tokens")),
        peak_daily_tokens=_non_negative_int(values.get("peak_daily_tokens")),
        current_streak_days=_non_negative_int(values.get("current_streak_days")),
        longest_streak_days=_non_negative_int(values.get("longest_streak_days")),
        total_threads=_non_negative_int(values.get("total_threads")),
        longest_running_turn_sec=_non_negative_int(values.get("longest_running_turn_sec")),
        fast_mode_usage_percentage=_percentage(values.get("fast_mode_usage_percentage")),
        total_skills_used=_non_negative_int(values.get("total_skills_used")),
        unique_skills_used=_non_negative_int(values.get("unique_skills_used")),
        most_used_reasoning_effort=(effort if isinstance(effort, str) and effort else None),
        most_used_reasoning_effort_percentage=_percentage(
            values.get("most_used_reasoning_effort_percentage")
        ),
    )


class CodexApiClient:
    """Async client for the OpenAI device flow and Codex usage endpoint."""

    def __init__(self, session: aiohttp.ClientSession) -> None:
        self._session = session

    async def async_request_device_code(self) -> DeviceCode:
        """Start device authorization."""
        try:
            async with self._session.post(
                DEVICE_CODE_URL,
                json={"client_id": OAUTH_CLIENT_ID},
                headers=_REQUEST_HEADERS,
                timeout=REQUEST_TIMEOUT,
                allow_redirects=False,
                auto_decompress=False,
            ) as response:
                if response.status in (403, 404):
                    raise DeviceAuthorizationUnavailable
                if response.status >= 400:
                    raise CodexApiError(f"Device authorization failed ({response.status})")
                payload = await _async_decode_json(response, _TOKEN_RESPONSE_BYTES)
        except DeviceAuthorizationUnavailable:
            raise
        except aiohttp.ClientError, TimeoutError:
            raise CodexConnectionError("Unable to contact OpenAI") from None
        if not isinstance(payload, dict):
            raise CodexApiError("OpenAI returned an invalid device code response")
        device_auth_id = payload.get("device_auth_id")
        user_code = payload.get("user_code") or payload.get("usercode")
        interval = _relative_seconds(payload.get("interval", 5))
        if (
            not all(isinstance(value, str) and value for value in (device_auth_id, user_code))
            or interval is None
            or not interval.is_integer()
        ):
            raise CodexApiError("OpenAI returned an invalid device code response")
        return DeviceCode(
            device_auth_id=device_auth_id,
            user_code=user_code,
            interval=max(1, int(interval)),
        )

    async def async_poll_device_code(self, code: DeviceCode) -> dict[str, str]:
        """Poll once for completion of a device authorization."""
        try:
            async with self._session.post(
                DEVICE_TOKEN_URL,
                json={"device_auth_id": code.device_auth_id, "user_code": code.user_code},
                headers=_REQUEST_HEADERS,
                timeout=REQUEST_TIMEOUT,
                allow_redirects=False,
                auto_decompress=False,
            ) as response:
                if response.status in (403, 404):
                    raise DeviceAuthorizationPending
                if response.status >= 400:
                    raise CodexAuthenticationError(
                        f"Device authorization failed ({response.status})"
                    )
                payload = await _async_decode_json(response, _TOKEN_RESPONSE_BYTES)
        except DeviceAuthorizationPending, CodexAuthenticationError:
            raise
        except aiohttp.ClientError, TimeoutError:
            raise CodexConnectionError("Unable to contact OpenAI") from None
        required = ("authorization_code", "code_verifier")
        if not isinstance(payload, dict) or not all(
            isinstance(payload.get(key), str) and payload[key] for key in required
        ):
            raise CodexApiError("OpenAI returned an invalid authorization response")
        return payload

    async def async_exchange_device_code(self, payload: dict[str, str]) -> CodexCredentials:
        """Exchange a completed device code for OAuth tokens."""
        data = {
            "grant_type": "authorization_code",
            "code": payload["authorization_code"],
            "redirect_uri": OAUTH_DEVICE_REDIRECT_URI,
            "client_id": OAUTH_CLIENT_ID,
            "code_verifier": payload["code_verifier"],
        }
        try:
            async with self._session.post(
                OAUTH_TOKEN_URL,
                data=data,
                headers=_REQUEST_HEADERS,
                timeout=REQUEST_TIMEOUT,
                allow_redirects=False,
                auto_decompress=False,
            ) as response:
                if response.status >= 400:
                    raise CodexAuthenticationError(f"Token exchange failed ({response.status})")
                token_payload = await _async_decode_json(response, _TOKEN_RESPONSE_BYTES)
        except CodexAuthenticationError:
            raise
        except aiohttp.ClientError, TimeoutError:
            raise CodexConnectionError("Unable to contact OpenAI") from None
        return credentials_from_token_response(token_payload)

    async def async_refresh_credentials(self, credentials: CodexCredentials) -> CodexCredentials:
        """Refresh ChatGPT OAuth credentials."""
        try:
            async with self._session.post(
                OAUTH_TOKEN_URL,
                json={
                    "client_id": OAUTH_CLIENT_ID,
                    "grant_type": "refresh_token",
                    "refresh_token": credentials.refresh_token,
                },
                headers=_REQUEST_HEADERS,
                timeout=REQUEST_TIMEOUT,
                allow_redirects=False,
                auto_decompress=False,
            ) as response:
                if response.status in (400, 401, 403):
                    raise CodexAuthenticationError("The OpenAI session can no longer be refreshed")
                await _check_retry(response)
                if response.status >= 400:
                    raise CodexApiError(f"Token refresh failed ({response.status})")
                payload = await _async_decode_json(response, _TOKEN_RESPONSE_BYTES)
        except CodexAuthenticationError, CodexApiError:
            raise
        except aiohttp.ClientError, TimeoutError:
            raise CodexConnectionError("Unable to contact OpenAI") from None
        return credentials_from_token_response(payload, credentials)

    async def async_get_usage(
        self, credentials: CodexCredentials
    ) -> tuple[CodexUsageData, CodexCredentials]:
        """Fetch current usage, refreshing credentials as needed."""
        current = credentials
        if current.expires_at <= time.time() + 300:
            current = await self._async_refresh_for_usage(current)
        status, payload = await self._async_usage_request(current)
        if status == 401:
            current = await self._async_refresh_for_usage(current)
            status, payload = await self._async_usage_request(current)
        if status in (401, 403):
            raise CodexAuthenticationError("OpenAI rejected the stored credentials")
        # 429/503 already raised as CodexHttpError inside _async_usage_request.
        if status >= 400:
            raise CodexApiError(f"Codex usage request failed ({status})")
        if not isinstance(payload, dict):
            raise CodexApiError("OpenAI returned an invalid usage response")
        return parse_usage(payload), current

    async def async_get_profile(self, credentials: CodexCredentials) -> CodexProfileStats:
        """Fetch privacy-safe aggregate profile statistics without mutating account state."""
        headers = {
            "Authorization": f"Bearer {credentials.access_token}",
            "ChatGPT-Account-Id": credentials.account_id,
            **_REQUEST_HEADERS,
            "Cache-Control": "no-store",
        }
        if credentials.fedramp:
            headers["X-OpenAI-Fedramp"] = "true"
        try:
            async with self._session.get(
                PROFILE_API_URL,
                headers=headers,
                timeout=REQUEST_TIMEOUT,
                allow_redirects=False,
                auto_decompress=False,
            ) as response:
                await _check_retry(response)
                if response.status in (403, 404):
                    raise CodexProfileUnavailable
                if response.status == 401:
                    raise CodexAuthenticationError("OpenAI rejected the profile request")
                # 429/503 already raised as CodexHttpError by _check_retry above.
                if response.status >= 400:
                    raise CodexApiError(f"Codex profile request failed ({response.status})")
                payload = await _async_decode_json(response, _PROFILE_RESPONSE_BYTES)
        except CodexProfileUnavailable, CodexAuthenticationError, CodexApiError:
            raise
        except aiohttp.ClientError, TimeoutError:
            raise CodexConnectionError("Unable to contact OpenAI") from None
        if not isinstance(payload, dict):
            raise CodexApiError("OpenAI returned an invalid profile response")
        return parse_profile(payload)

    async def async_get_accounts(
        self, credentials: CodexCredentials
    ) -> tuple[AvailableAccount, ...]:
        """Fetch the workspaces available to the authenticated user."""
        payload = await self._async_readonly_request(
            ACCOUNTS_API_URL, credentials, _ACCOUNTS_RESPONSE_BYTES
        )
        return parse_accounts(payload)

    async def async_get_reset_credits(self, credentials: CodexCredentials) -> ResetCredits:
        """Fetch read-only reset-credit metadata."""
        payload = await self._async_readonly_request(
            RESET_CREDITS_API_URL, credentials, _RESET_RESPONSE_BYTES
        )
        return parse_reset_credits(payload)

    async def async_get_subscription(self, credentials: CodexCredentials) -> CodexSubscription:
        """Read subscription dates using the existing account-scoped OAuth session."""
        payload = await self._async_readonly_request(
            SUBSCRIPTIONS_API_URL,
            credentials,
            _SUBSCRIPTION_RESPONSE_BYTES,
            params={"account_id": credentials.account_id},
        )
        return parse_subscription(payload)

    async def _async_readonly_request(
        self,
        url: str,
        credentials: CodexCredentials,
        max_response_bytes: int,
        *,
        params: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        headers = {
            "Authorization": f"Bearer {credentials.access_token}",
            "ChatGPT-Account-Id": credentials.account_id,
            **_REQUEST_HEADERS,
            "Cache-Control": "no-store",
        }
        if credentials.fedramp:
            headers["X-OpenAI-Fedramp"] = "true"
        try:
            async with self._session.get(
                url,
                params=params,
                headers=headers,
                timeout=REQUEST_TIMEOUT,
                allow_redirects=False,
                auto_decompress=False,
            ) as response:
                await _check_retry(response)
                if response.status in (403, 404):
                    raise CodexOptionalEndpointUnavailable
                if response.status == 401:
                    raise CodexAuthenticationError("OpenAI rejected the read-only request")
                # 429/503 already raised as CodexHttpError by _check_retry above.
                if response.status >= 400:
                    raise CodexApiError(f"Codex read-only request failed ({response.status})")
                payload = await _async_decode_json(response, max_response_bytes)
        except CodexOptionalEndpointUnavailable, CodexAuthenticationError, CodexApiError:
            raise
        except aiohttp.ClientError, TimeoutError:
            raise CodexConnectionError("Unable to contact OpenAI") from None
        if not isinstance(payload, dict):
            raise CodexApiError("OpenAI returned an invalid read-only response")
        return payload

    async def _async_usage_request(self, credentials: CodexCredentials) -> tuple[int, Any]:
        headers = {
            "Authorization": f"Bearer {credentials.access_token}",
            "ChatGPT-Account-Id": credentials.account_id,
            **_REQUEST_HEADERS,
        }
        if credentials.fedramp:
            headers["X-OpenAI-Fedramp"] = "true"
        try:
            async with self._session.get(
                USAGE_API_URL,
                headers=headers,
                timeout=REQUEST_TIMEOUT,
                allow_redirects=False,
                auto_decompress=False,
            ) as response:
                status = response.status
                await _check_retry(response)
                if status >= 400:
                    return status, None
                return status, await _async_decode_json(response, _USAGE_RESPONSE_BYTES)
        except aiohttp.ClientError, TimeoutError:
            raise CodexConnectionError("Unable to contact OpenAI") from None

    on_credentials_refresh: Callable[[CodexCredentials], None] | None = None

    async def _async_refresh_for_usage(self, credentials: CodexCredentials) -> CodexCredentials:
        current = await self.async_refresh_credentials(credentials)
        if self.on_credentials_refresh is not None:
            self.on_credentials_refresh(current)
        return current
