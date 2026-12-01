"""Tests for Codex response normalization."""

import asyncio
import base64
import gzip
import json
import time
import zlib
from dataclasses import fields
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from aiohttp import ClientPayloadError, ClientSession, web
from aiohttp.test_utils import TestServer

from custom_components.codex_usage.api import (
    AvailableAccount,
    CodexApiClient,
    CodexApiError,
    CodexAuthenticationError,
    CodexConnectionError,
    CodexCredentials,
    CodexHttpError,
    CodexOptionalEndpointUnavailable,
    CodexProfileUnavailable,
    CodexSubscription,
    DeviceCode,
    ResetCredits,
    credentials_from_token_response,
    parse_accounts,
    parse_profile,
    parse_reset_credits,
    parse_subscription,
    parse_usage,
)
from custom_components.codex_usage.binary_sensor import BINARY_SENSORS, _limit_reached
from custom_components.codex_usage.sensor import SENSORS


def _jwt(payload: dict[str, object]) -> str:
    encoded = base64.urlsafe_b64encode(json.dumps(payload).encode()).rstrip(b"=").decode()
    return f"header.{encoded}.signature"


class _FakeResponse:
    def __init__(self, status: int, payload: object) -> None:
        self.status = status
        self.headers: dict[str, str] = {}
        self.body = json.dumps(payload).encode()
        self.body_error: Exception | None = None
        self.content = SimpleNamespace(iter_chunked=self.iter_chunked)

    async def __aenter__(self) -> _FakeResponse:
        return self

    async def __aexit__(self, *args: object) -> None:
        return None

    async def iter_chunked(self, size: int):
        if self.body_error is not None:
            raise self.body_error
        for offset in range(0, len(self.body), size):
            yield self.body[offset : offset + size]


@pytest.mark.parametrize(
    ("encoding", "compress"),
    [("identity", bytes), ("gzip", gzip.compress), ("deflate", zlib.compress)],
)
@pytest.mark.parametrize("declared_length", [None, "1"])
def test_openai_usage_applies_decoded_body_limit(encoding, compress, declared_length):
    credentials = CodexCredentials("synthetic-access", "synthetic-refresh", "id", 9e9, "space")
    payload = b'{"plan_type":"plus"}'
    response = _FakeResponse(200, None)
    response.headers["Content-Encoding"] = encoding
    if declared_length is not None:
        response.headers["Content-Length"] = declared_length
    response.body = compress(payload)
    session = _FakeSession(response)
    client = CodexApiClient(session)

    with patch("custom_components.codex_usage.api._USAGE_RESPONSE_BYTES", len(payload)):
        usage, _ = asyncio.run(client.async_get_usage(credentials))
        assert usage.plan_type == "plus"
        assert session.last_kwargs["auto_decompress"] is False
        assert session.last_headers["Accept-Encoding"] == "gzip, deflate"
        response.body = compress(payload + b" ")
        with pytest.raises(CodexApiError, match="response exceeds the size limit"):
            asyncio.run(client.async_get_usage(credentials))


@pytest.mark.parametrize("separate_chunks", [False, True])
def test_usage_bounds_concatenated_gzip_members(separate_chunks):
    payload = b'{"plan_type":"plus"}'
    first = gzip.compress(payload[:8])
    second = gzip.compress(payload[8:])
    response = _FakeResponse(200, None)
    response.headers["Content-Encoding"] = "gzip"
    response.body = first + second
    client = CodexApiClient(_FakeSession(response))
    credentials = CodexCredentials("synthetic-access", "synthetic-refresh", "id", 9e9, "space")

    with patch(
        "custom_components.codex_usage.api._RESPONSE_CHUNK_BYTES",
        len(first) if separate_chunks else len(response.body),
    ):
        with patch("custom_components.codex_usage.api._USAGE_RESPONSE_BYTES", len(payload)):
            usage, _ = asyncio.run(client.async_get_usage(credentials))
            assert usage.plan_type == "plus"
            with (
                patch("custom_components.codex_usage.api._MAX_COMPRESSED_MEMBERS", 1),
                pytest.raises(CodexApiError, match="compressed stream limit"),
            ):
                asyncio.run(client.async_get_usage(credentials))
        with (
            patch("custom_components.codex_usage.api._USAGE_RESPONSE_BYTES", len(payload) - 1),
            pytest.raises(CodexApiError, match="response exceeds the size limit"),
        ):
            asyncio.run(client.async_get_usage(credentials))


def test_usage_bounds_chunked_gzip_over_aiohttp():
    payload = b'{"plan_type":"plus"}'

    async def scenario() -> None:
        async def send_usage(request):
            assert request.headers.get("Accept-Encoding") == "gzip, deflate"
            response = web.StreamResponse(headers={"Content-Encoding": "gzip"})
            response.enable_chunked_encoding()
            await response.prepare(request)
            for part in (payload[:8], payload[8:]):
                await response.write(gzip.compress(part))
            await response.write_eof()
            return response

        app = web.Application()
        app.router.add_get("/usage", send_usage)
        credentials = CodexCredentials("synthetic-access", "synthetic-refresh", "id", 9e9, "space")
        async with TestServer(app) as server, ClientSession() as session:
            with patch(
                "custom_components.codex_usage.api.USAGE_API_URL", server.make_url("/usage")
            ):
                client = CodexApiClient(session)
                usage, _ = await client.async_get_usage(credentials)
                assert usage.plan_type == "plus"
                with (
                    patch(
                        "custom_components.codex_usage.api._USAGE_RESPONSE_BYTES", len(payload) - 1
                    ),
                    pytest.raises(CodexApiError, match="response exceeds the size limit"),
                ):
                    await client.async_get_usage(credentials)

    asyncio.run(scenario())


def test_usage_accepts_legacy_raw_deflate():
    response = _FakeResponse(200, {"plan_type": "plus"})
    response.headers["Content-Encoding"] = "deflate"
    raw_deflate = zlib.compressobj(wbits=-zlib.MAX_WBITS)
    response.body = raw_deflate.compress(response.body) + raw_deflate.flush()
    credentials = CodexCredentials("synthetic-access", "synthetic-refresh", "id", 9e9, "space")
    usage, _ = asyncio.run(CodexApiClient(_FakeSession(response)).async_get_usage(credentials))
    assert usage.plan_type == "plus"


@pytest.mark.parametrize("error", [ClientPayloadError("synthetic body failure"), TimeoutError()])
def test_usage_body_read_failure_is_a_safe_connection_error(error):
    response = _FakeResponse(200, None)
    response.body_error = error
    client = CodexApiClient(_FakeSession(response))
    credentials = CodexCredentials("synthetic-access", "synthetic-refresh", "id", 9e9, "space")
    with pytest.raises(CodexConnectionError, match="Unable to contact OpenAI") as caught:
        asyncio.run(client.async_get_usage(credentials))
    assert caught.value.__suppress_context__


def test_declared_oversized_usage_body_is_not_read():
    response = _FakeResponse(200, {})
    response.headers["Content-Length"] = "513"
    response.body_error = AssertionError("The oversized response should be rejected before reading")
    client = CodexApiClient(_FakeSession(response))
    credentials = CodexCredentials("synthetic-access", "synthetic-refresh", "id", 9e9, "space")
    with (
        patch("custom_components.codex_usage.api._USAGE_RESPONSE_BYTES", 512),
        pytest.raises(CodexApiError, match="response exceeds the size limit"),
    ):
        asyncio.run(client.async_get_usage(credentials))


@pytest.mark.parametrize("encoding", ["gzip", "deflate", "unsupported"])
def test_openai_usage_rejects_broken_or_unsupported_content_encodings(encoding):
    response = _FakeResponse(200, None)
    response.headers["Content-Encoding"] = encoding
    response.body = gzip.compress(b'{"plan_type":"plus"}')[:-4] if encoding == "gzip" else b"{}"
    client = CodexApiClient(_FakeSession(response))
    credentials = CodexCredentials("synthetic-access", "synthetic-refresh", "id", 9e9, "space")
    with pytest.raises(CodexApiError, match="response encoding") as caught:
        asyncio.run(client.async_get_usage(credentials))
    assert caught.value.__cause__ is None


def test_oversized_429_body_preserves_backoff():
    response = _FakeResponse(429, {"error": {"code": "insufficient_quota"}})
    response.headers["Retry-After"] = "86400"
    client = CodexApiClient(_FakeSession(response))
    credentials = CodexCredentials("synthetic-access", "synthetic-refresh", "id", 9e9, "space")
    before = datetime.now(UTC)
    with (
        patch("custom_components.codex_usage.api._QUOTA_RESPONSE_BYTES", 16),
        pytest.raises(CodexHttpError) as caught,
    ):
        asyncio.run(client.async_get_usage(credentials))
    assert caught.value.status == 429
    assert caught.value.retry_at >= before + timedelta(days=1)
    assert caught.value.quota_exceeded is False


class _FakeSession:
    def __init__(self, response: _FakeResponse) -> None:
        self.response = response
        self.last_url: str | None = None
        self.last_headers: dict[str, str] | None = None
        self.last_kwargs: dict[str, object] | None = None

    def get(self, url: str, **kwargs: object) -> _FakeResponse:
        self.last_url = url
        self.last_headers = kwargs.get("headers")  # type: ignore[assignment]
        self.last_kwargs = kwargs
        return self.response

    def post(self, url: str, **kwargs: object) -> _FakeResponse:
        self.last_url = url
        self.last_headers = kwargs.get("headers")
        self.last_kwargs = kwargs
        return self.response


class _TimeoutSession:
    """A session whose requests always time out before a response arrives."""

    def get(self, url: str, **kwargs: object) -> _TimeoutResponse:
        return _TimeoutResponse()

    def post(self, url: str, **kwargs: object) -> _TimeoutResponse:
        return _TimeoutResponse()


class _TimeoutResponse:
    async def __aenter__(self) -> _TimeoutResponse:
        raise TimeoutError

    async def __aexit__(self, *args: object) -> None:
        return None


@pytest.mark.parametrize(
    "make_call",
    [
        lambda client, credentials: client.async_get_usage(credentials),
        lambda client, credentials: client.async_get_profile(credentials),
        lambda client, credentials: client.async_get_reset_credits(credentials),
        lambda client, credentials: client.async_get_subscription(credentials),
    ],
)
def test_request_timeout_is_reported_as_connection_error(make_call) -> None:
    credentials = CodexCredentials("access", "refresh", "id", 9_999_999_999, "workspace")
    client = CodexApiClient(_TimeoutSession())

    with pytest.raises(CodexConnectionError):
        asyncio.run(make_call(client, credentials))


@pytest.mark.parametrize("status", [429, 503, 200])
def test_rotated_credentials_are_saved_before_failed_resource_request(status):
    from dataclasses import replace
    from unittest.mock import AsyncMock

    from custom_components.codex_usage.api import CodexApiError

    credentials = CodexCredentials("old", "old-refresh", "id", 0, "workspace")
    rotated = replace(credentials, access_token="new", refresh_token="new-refresh", expires_at=9e9)
    saved = []
    response = _FakeResponse(status, None)
    response.headers = {"Retry-After": "86400"}
    session = _FakeSession(response)
    client = CodexApiClient(session)
    client.on_credentials_refresh = saved.append
    client.async_refresh_credentials = AsyncMock(return_value=rotated)
    with pytest.raises(CodexApiError):
        asyncio.run(client.async_get_usage(credentials))
    assert saved == [rotated]
    assert session.last_headers["Authorization"] == "Bearer new"


@pytest.mark.parametrize("will_renew", [True, False, None])
def test_subscription_parser_preserves_date_and_explicit_renewal(will_renew) -> None:
    subscription = parse_subscription(
        {
            "active_until": "2026-12-31T17:57:37.123+02:00",
            "will_renew": will_renew,
            "payment_details": {"private": "discard"},
        }
    )
    assert subscription.active_until == datetime(2026, 12, 31, 15, 57, 37, 123000, tzinfo=UTC)
    assert subscription.will_renew is will_renew
    assert {field.name for field in fields(subscription)} == {"active_until", "will_renew"}


@pytest.mark.parametrize(
    "date", [None, "", "invalid", "2026-12-31", "2026-12-31T12:00:00", 1800000000, True, {}]
)
def test_subscription_parser_does_not_invent_date_or_timezone(date) -> None:
    subscription = parse_subscription({"active_until": date, "will_renew": False})
    assert subscription.active_until is None
    assert subscription.will_renew is False


@pytest.mark.parametrize("flag", [None, "false", "true", 0, 1, [], {}])
def test_subscription_parser_does_not_coerce_renewal_flags(flag) -> None:
    assert parse_subscription({"will_renew": flag}).will_renew is None


@pytest.mark.parametrize("account_id", ["workspace-1", "workspace-2"])
def test_subscription_request_uses_existing_credentials_and_account_query(account_id) -> None:
    session = _FakeSession(
        _FakeResponse(200, {"active_until": "2026-12-31T15:57:37Z", "will_renew": False})
    )
    credentials = CodexCredentials("access", "refresh", "id", 9e9, account_id)
    subscription = asyncio.run(CodexApiClient(session).async_get_subscription(credentials))
    assert session.last_url == "https://chatgpt.com/backend-api/subscriptions"
    assert session.last_kwargs["params"] == {"account_id": account_id}
    assert session.last_kwargs["allow_redirects"] is False
    assert session.last_headers["Authorization"] == "Bearer access"
    assert session.last_headers["ChatGPT-Account-Id"] == account_id
    assert subscription == CodexSubscription(datetime(2026, 12, 31, 15, 57, 37, tzinfo=UTC), False)


@pytest.mark.parametrize(
    ("status", "error"),
    [
        (401, CodexAuthenticationError),
        (403, CodexOptionalEndpointUnavailable),
        (404, CodexOptionalEndpointUnavailable),
        (429, CodexHttpError),
        (503, CodexHttpError),
        (500, CodexApiError),
    ],
)
def test_subscription_request_reports_safe_errors(status, error) -> None:
    client = CodexApiClient(_FakeSession(_FakeResponse(status, {"private": "billing data"})))
    credentials = CodexCredentials("access", "refresh", "id", 9e9, "workspace")
    with pytest.raises(error) as caught:
        asyncio.run(client.async_get_subscription(credentials))
    assert "billing data" not in str(caught.value)
    assert "access" not in str(caught.value)


@pytest.mark.parametrize("payload", [None, [], "invalid"])
def test_subscription_request_rejects_non_object_response(payload) -> None:
    client = CodexApiClient(_FakeSession(_FakeResponse(200, payload)))
    credentials = CodexCredentials("access", "refresh", "id", 9e9, "workspace")
    with pytest.raises(CodexApiError):
        asyncio.run(client.async_get_subscription(credentials))


def test_parse_full_usage_response() -> None:
    payload = {
        "plan_type": "plus",
        "rate_limit": {
            "allowed": True,
            "limit_reached": False,
            "primary_window": {
                "used_percent": 25,
                "limit_window_seconds": 18_001,
                "reset_after_seconds": 100,
                "reset_at": 1_800_000_000,
            },
            "secondary_window": {
                "used_percent": 40,
                "limit_window_seconds": 604_800,
                "reset_after_seconds": 200,
                "reset_at": 1_800_086_400,
            },
        },
        "credits": {"has_credits": True, "unlimited": False, "balance": "12.50"},
        "spend_control": {
            "reached": False,
            "individual_limit": {
                "source": "user",
                "limit": "100",
                "used": "25",
                "remaining": "75",
                "used_percent": 25,
                "remaining_percent": 75,
                "reset_at": 1_800_000_000,
            },
        },
        "additional_rate_limits": [
            {
                "limit_name": "Image generation",
                "metered_feature": "image_generation",
                "rate_limit": {
                    "allowed": True,
                    "limit_reached": False,
                    "primary_window": {
                        "used_percent": 10,
                        "limit_window_seconds": 3600,
                        "reset_after_seconds": 10,
                        "reset_at": 1_800_000_000,
                    },
                },
            }
        ],
    }

    data = parse_usage(payload)

    assert data.plan_type == "plus"
    assert data.main_limit.primary is not None
    assert data.main_limit.primary.used_percent == 25
    assert data.main_limit.primary.remaining_percent == 75
    assert data.main_limit.primary.window_minutes == 301
    assert data.main_limit.primary.resets_at == datetime.fromtimestamp(1_800_000_000, tz=UTC)
    assert data.main_limit.secondary is not None
    assert data.main_limit.secondary.window_minutes == 10_080
    assert data.credits is not None
    assert data.credits.balance == Decimal("12.50")
    assert data.spend_limit is not None
    assert data.spend_limit.remaining == Decimal("75")
    assert data.additional_limits[0].limit_id == "image_generation"


def test_parse_sparse_usage_response() -> None:
    data = parse_usage({"plan_type": "free", "rate_limit": None})

    assert data.plan_type == "free"
    assert data.main_limit.primary is None
    assert data.main_limit.secondary is None
    assert data.additional_limits == ()
    assert data.credits is None
    assert data.spend_limit is None


def test_luna_reserve_metadata_is_preserved_and_named_for_people() -> None:
    data = parse_usage(
        {
            "rate_limit": {"allowed": False, "limit_reached": True},
            "additional_rate_limits": [
                {
                    "metered_feature": "base_model_inference",
                    "limit_name": "gpt-reserve",
                    "normal_model_slug": "gpt-5.6-luna",
                    "rate_limit": {
                        "allowed": True,
                        "limit_reached": False,
                        "primary_window": {
                            "used_percent": 20,
                            "limit_window_seconds": 18_000,
                        },
                    },
                }
            ],
        }
    )

    reserve = data.additional_limits[0]
    assert reserve.limit_id == "base_model_inference"
    assert reserve.name == "Luna Reserve"
    assert reserve.normal_model_slug == "gpt-5.6-luna"


def test_luna_reserve_model_metadata_is_bounded_and_type_safe() -> None:
    invalid = parse_usage(
        {
            "additional_rate_limits": [
                {
                    "metered_feature": "base_model_inference",
                    "limit_name": "gpt-reserve",
                    "normal_model_slug": {"private": "value"},
                }
            ]
        }
    )
    bounded = parse_usage(
        {
            "additional_rate_limits": [
                {
                    "metered_feature": "base_model_inference",
                    "limit_name": "gpt-reserve",
                    "normal_model_slug": "x" * 200,
                }
            ]
        }
    )

    assert invalid.additional_limits[0].normal_model_slug is None
    assert bounded.additional_limits[0].normal_model_slug is None


def test_reserve_label_requires_the_official_id_and_alias_pair() -> None:
    wrong_id = parse_usage(
        {
            "additional_rate_limits": [
                {"metered_feature": "future_quota", "limit_name": "gpt-reserve"}
            ]
        }
    )
    wrong_alias = parse_usage(
        {
            "additional_rate_limits": [
                {
                    "metered_feature": "base_model_inference",
                    "limit_name": "future-quota",
                }
            ]
        }
    )

    assert wrong_id.additional_limits[0].name == "gpt-reserve"
    assert wrong_alias.additional_limits[0].name == "future-quota"


def test_negative_credit_balance_is_preserved() -> None:
    data = parse_usage(
        {
            "credits": {
                "has_credits": False,
                "unlimited": False,
                "balance": "-5.25",
            }
        }
    )

    assert data.credits is not None
    assert data.credits.has_credits is False
    assert data.credits.balance == Decimal("-5.25")


@pytest.mark.parametrize(
    "plan",
    [
        "guest",
        "free",
        "go",
        "plus",
        "pro",
        "prolite",
        "free_workspace",
        "team",
        "self_serve_business_usage_based",
        "business",
        "enterprise_cbp_usage_based",
        "education",
        "quorum",
        "k12",
        "enterprise",
        "edu",
        "unknown",
        "future-plan",
    ],
)
def test_plan_labels_never_control_reported_capabilities(plan: str) -> None:
    data = parse_usage(
        {
            "plan_type": plan,
            "rate_limit": {
                "primary_window": {
                    "used_percent": 23,
                    "limit_window_seconds": 2_592_000,
                }
            },
        }
    )

    assert data.plan_type == plan
    assert data.main_limit.primary is not None
    assert data.main_limit.primary.window_minutes == 43_200
    assert data.additional_limits[0].limit_id == "codex_43200m"


def test_weekly_only_primary_window_is_resolved_by_duration() -> None:
    data = parse_usage(
        {
            "plan_type": "plus",
            "rate_limit": {
                "allowed": True,
                "limit_reached": False,
                "primary_window": {
                    "used_percent": 17,
                    "limit_window_seconds": 604_800,
                    "reset_at": 1_800_000_000,
                },
                "secondary_window": None,
            },
        }
    )

    assert data.five_hour_window is None
    assert data.weekly_window is not None
    assert data.weekly_window.used_percent == 17
    assert data.weekly_window.duration_key == "weekly"


def test_windows_are_resolved_independently_of_backend_position() -> None:
    data = parse_usage(
        {
            "rate_limit": {
                "primary_window": {
                    "used_percent": 40,
                    "limit_window_seconds": 604_800,
                },
                "secondary_window": {
                    "used_percent": 25,
                    "limit_window_seconds": 18_001,
                },
            }
        }
    )

    assert data.five_hour_window is not None
    assert data.five_hour_window.used_percent == 25
    assert data.weekly_window is not None
    assert data.weekly_window.used_percent == 40


def test_parse_new_read_only_usage_fields_and_unknown_windows() -> None:
    data = parse_usage(
        {
            "rate_limit": {
                "primary_window": {
                    "used_percent": 12,
                    "limit_window_seconds": 86_400,
                }
            },
            "code_review_rate_limit": {
                "allowed": True,
                "limit_reached": False,
                "primary_window": {
                    "used_percent": 8,
                    "limit_window_seconds": 604_800,
                },
            },
            "credits": {
                "has_credits": True,
                "unlimited": False,
                "balance": "5",
                "overage_limit_reached": True,
            },
            "rate_limit_reset_credits": {"available_count": 2},
        }
    )

    assert data.available_reset_credits == 2
    assert data.credits is not None
    assert data.credits.overage_limit_reached is True
    assert {limit.limit_id for limit in data.additional_limits} == {
        "codex_1440m",
        "code_review",
    }
    code_review = next(limit for limit in data.additional_limits if limit.limit_id == "code_review")
    assert code_review.name == "Code review"
    assert code_review.primary is not None
    assert code_review.primary.duration_key == "weekly"
    unknown = next(limit for limit in data.additional_limits if limit.limit_id == "codex_1440m")
    assert unknown.primary is not None
    assert unknown.primary.duration_label == "Daily"


def test_additional_rate_limits_are_capped_to_a_sane_count() -> None:
    payload = {
        "rate_limit": {"primary_window": {"used_percent": 5, "limit_window_seconds": 18_000}},
        "additional_rate_limits": [
            {
                "metered_feature": f"feature_{index}",
                "rate_limit": {
                    "primary_window": {"used_percent": 1, "limit_window_seconds": 18_000}
                },
            }
            for index in range(500)
        ],
    }

    data = parse_usage(payload)

    assert len(data.additional_limits) <= 50


@pytest.mark.parametrize("additional_rate_limits", [{"not": "a list"}, "not-a-list", 42])
def test_non_list_additional_rate_limits_is_ignored(additional_rate_limits: object) -> None:
    data = parse_usage(
        {
            "rate_limit": {"primary_window": {"used_percent": 5, "limit_window_seconds": 18_000}},
            "additional_rate_limits": additional_rate_limits,
        }
    )

    assert data.additional_limits == ()


def test_static_entities_use_resolved_windows_and_new_read_only_fields() -> None:
    data = parse_usage(
        {
            "rate_limit": {
                "primary_window": {
                    "used_percent": 17,
                    "limit_window_seconds": 604_800,
                    "reset_at": 1_800_000_000,
                }
            },
            "credits": {
                "has_credits": True,
                "unlimited": False,
                "overage_limit_reached": False,
            },
            "rate_limit_reset_credits": {"available_count": 3},
        }
    )
    sensors = {description.key: description for description in SENSORS}
    binary_sensors = {description.key: description for description in BINARY_SENSORS}

    assert sensors["five_hour_usage"].value_fn(data) is None
    assert sensors["weekly_usage"].value_fn(data) == 17
    assert sensors["available_reset_credits"].value_fn(data) == 3
    assert binary_sensors["credits_overage_limit_reached"].value_fn(data) is False


@pytest.mark.parametrize("value", [-1, 1.5, True, "invalid", None])
def test_invalid_reset_credit_counts_are_unavailable(value: object) -> None:
    data = parse_usage({"rate_limit_reset_credits": {"available_count": value}})

    assert data.available_reset_credits is None


def test_parse_invalid_optional_numbers_as_unavailable() -> None:
    data = parse_usage(
        {
            "plan_type": "business",
            "spend_control": {
                "reached": False,
                "individual_limit": {
                    "limit": "invalid",
                    "used": None,
                    "remaining": "20",
                    "used_percent": "invalid",
                    "remaining_percent": 20,
                },
            },
        }
    )

    assert data.spend_limit is not None
    assert data.spend_limit.limit is None
    assert data.spend_limit.used_percent is None
    assert data.spend_limit.remaining_percent == 20


def test_malformed_display_labels_never_stringify_raw_backend_objects() -> None:
    data = parse_usage(
        {
            "plan_type": {"private": "plan"},
            "additional_rate_limits": [
                {
                    "metered_feature": {"private": "id"},
                    "limit_name": {"private": "name"},
                    "rate_limit": {
                        "primary_window": {
                            "used_percent": 10,
                            "limit_window_seconds": 604_800,
                        }
                    },
                }
            ],
            "spend_control": {"individual_limit": {"source": {"private": "scope"}, "limit": "10"}},
        }
    )

    assert data.plan_type == "unknown"
    assert data.additional_limits[0].limit_id == "additional"
    assert data.additional_limits[0].name == "Additional"
    assert data.spend_limit is not None and data.spend_limit.source is None
    assert "private" not in repr(data)


def test_parse_non_finite_numbers_as_unavailable() -> None:
    data = parse_usage(
        {
            "credits": {"has_credits": True, "unlimited": False, "balance": "NaN"},
            "rate_limit": {
                "primary_window": {
                    "used_percent": "Infinity",
                    "limit_window_seconds": 300,
                    "reset_at": 1_800_000_000,
                }
            },
        }
    )

    assert data.credits is not None
    assert data.credits.balance is None
    assert data.main_limit.primary is None


@pytest.mark.parametrize("value", [-1, 101, True, "Infinity", "NaN", 10**400])
def test_rate_limit_percentages_are_bounded(value: object) -> None:
    data = parse_usage(
        {
            "rate_limit": {
                "primary_window": {
                    "used_percent": value,
                    "limit_window_seconds": 604_800,
                }
            }
        }
    )

    assert data.main_limit.primary is None


def test_unknown_duration_main_window_is_preserved() -> None:
    data = parse_usage(
        {
            "rate_limit": {
                "primary_window": {
                    "used_percent": 42,
                    "limit_window_seconds": None,
                }
            }
        }
    )

    assert data.main_limit.primary is not None
    assert data.main_limit.primary.duration_key == "unknown"
    assert any(limit.limit_id == "codex_unknown_primary" for limit in data.additional_limits)


@pytest.mark.parametrize("duration", [-1, 0, "invalid", float("inf"), 10**400])
def test_invalid_window_duration_keeps_valid_usage(duration: object) -> None:
    data = parse_usage(
        {
            "rate_limit": {
                "primary_window": {
                    "used_percent": 42,
                    "limit_window_seconds": duration,
                }
            }
        }
    )

    assert data.main_limit.primary is not None
    assert data.main_limit.primary.used_percent == 42
    assert data.main_limit.primary.window_minutes is None


def test_integral_float_window_duration_is_accepted() -> None:
    data = parse_usage(
        {
            "rate_limit": {
                "primary_window": {
                    "used_percent": 42,
                    "limit_window_seconds": 604_800.0,
                }
            }
        }
    )

    assert data.weekly_window is not None


@pytest.mark.parametrize("reset_at", [float("inf"), float("-inf"), 10**100])
def test_invalid_reset_timestamp_is_ignored(reset_at: object) -> None:
    data = parse_usage(
        {
            "rate_limit": {
                "primary_window": {
                    "used_percent": 42,
                    "limit_window_seconds": 604_800,
                    "reset_at": reset_at,
                }
            }
        }
    )

    assert data.weekly_window is not None
    assert data.weekly_window.resets_at is None


def test_window_reset_falls_back_to_relative_seconds() -> None:
    before = datetime.now(UTC)
    data = parse_usage(
        {
            "rate_limit": {
                "primary_window": {
                    "used_percent": 42,
                    "limit_window_seconds": 604_800,
                    "reset_after_seconds": 3_600,
                }
            }
        }
    )

    assert data.weekly_window is not None
    assert data.weekly_window.resets_at is not None
    assert before + timedelta(seconds=3_600) <= data.weekly_window.resets_at
    assert data.weekly_window.resets_at <= datetime.now(UTC) + timedelta(seconds=3_600)


def test_absolute_reset_timestamp_wins_over_relative_seconds() -> None:
    data = parse_usage(
        {
            "rate_limit": {
                "primary_window": {
                    "used_percent": 42,
                    "limit_window_seconds": 604_800,
                    "reset_at": 1_800_000_000,
                    "reset_after_seconds": 3_600,
                }
            }
        }
    )

    assert data.weekly_window is not None
    assert data.weekly_window.resets_at == datetime.fromtimestamp(1_800_000_000, tz=UTC)


@pytest.mark.parametrize(
    "reset_after_seconds",
    [True, -1, None, float("inf"), "not-a-number", {"seconds": 60}, 10**100, 10**400],
)
def test_invalid_relative_reset_offsets_are_ignored(reset_after_seconds: object) -> None:
    data = parse_usage(
        {
            "rate_limit": {
                "primary_window": {
                    "used_percent": 42,
                    "limit_window_seconds": 604_800,
                    "reset_after_seconds": reset_after_seconds,
                }
            }
        }
    )

    assert data.weekly_window is not None
    assert data.weekly_window.resets_at is None


def test_spend_limit_reset_falls_back_to_relative_seconds() -> None:
    before = datetime.now(UTC)
    data = parse_usage(
        {
            "rate_limit": {"allowed": True, "limit_reached": False},
            "spend_control": {
                "reached": False,
                "individual_limit": {
                    "source": "user",
                    "limit": "100",
                    "used": "25",
                    "remaining": "75",
                    "used_percent": 25,
                    "remaining_percent": 75,
                    "reset_after_seconds": 900,
                },
            },
        }
    )

    assert data.spend_limit is not None
    assert data.spend_limit.resets_at is not None
    assert before + timedelta(seconds=900) <= data.spend_limit.resets_at
    assert data.spend_limit.resets_at <= datetime.now(UTC) + timedelta(seconds=900)


def test_allowed_false_sets_safe_blocker_reason() -> None:
    data = parse_usage(
        {
            "rate_limit": {"allowed": False, "limit_reached": False},
            "rate_limit_reached_type": {"type": "workspace_spend_limit_reached"},
        }
    )

    assert _limit_reached(data) is True
    assert data.blocker_reason == "spend"


def test_explicit_spend_limit_signal_sets_safe_blocker_reason() -> None:
    data = parse_usage({"spend_control": {"reached": True}})

    assert data.blocker_reason == "spend"


def test_current_spend_control_reached_signal_sets_safe_blocker_reason() -> None:
    data = parse_usage({"spend_control_reached": True})

    assert data.spend_limit_reached is True
    assert data.blocker_reason == "spend"


@pytest.mark.parametrize(
    ("top_level", "nested", "expected"),
    (
        (True, None, True),
        (True, False, True),
        (False, True, True),
        (False, None, False),
        (None, False, False),
        (None, None, None),
    ),
)
def test_spend_restriction_combines_explicit_sources_with_true_precedence(
    top_level: bool | None, nested: bool | None, expected: bool | None
) -> None:
    payload: dict[str, object] = {"spend_control": {}}
    if top_level is not None:
        payload["spend_limit_reached"] = top_level
    if nested is not None:
        payload["spend_control"] = {"reached": nested}

    data = parse_usage(payload)

    assert data.spend_limit_reached is expected
    assert data.blocker_reason == ("spend" if expected is True else None)


def test_explicit_credit_limit_signal_sets_safe_blocker_reason() -> None:
    data = parse_usage(
        {
            "credits": {
                "has_credits": True,
                "unlimited": False,
                "overage_limit_reached": True,
            }
        }
    )

    assert data.blocker_reason == "credits"


def test_parse_accounts_accepts_list_and_map_shapes() -> None:
    list_result = parse_accounts(
        {
            "accounts": [
                {"id": "workspace-a", "name": "Alpha", "structure": "personal"},
                {"account_id": "workspace-b", "name": "Beta", "structure": "workspace"},
            ]
        }
    )
    map_result = parse_accounts(
        {"accounts": {"workspace-c": {"name": "Gamma", "structure": "business"}}}
    )

    assert list_result == (
        AvailableAccount("workspace-a", "Alpha", "personal"),
        AvailableAccount("workspace-b", "Beta", "workspace"),
    )
    assert map_result == (AvailableAccount("workspace-c", "Gamma", "business"),)


def test_parse_accounts_accepts_nested_map_and_backend_ordering() -> None:
    result = parse_accounts(
        {
            "accounts": {
                "lookup-a": {
                    "account": {
                        "account_id": "workspace-a",
                        "name": "Alpha",
                        "structure": "personal",
                        "profile_picture_url": "https://example.invalid/private.png",
                    }
                },
                "lookup-b": {
                    "account": {
                        "account_id": "workspace-b",
                        "name": "Beta",
                        "structure": "business",
                    }
                },
            },
            "account_ordering": ["lookup-b", "lookup-a"],
        }
    )

    assert result == (
        AvailableAccount("workspace-b", "Beta", "business"),
        AvailableAccount("workspace-a", "Alpha", "personal"),
    )
    assert "profile_picture" not in repr(result)


@pytest.mark.parametrize("nested", [False, True])
@pytest.mark.parametrize(
    "restriction", [{"is_deactivated": True}, {"can_access_with_session": False}]
)
def test_parse_accounts_excludes_explicitly_inaccessible_workspaces(
    nested: bool, restriction: dict[str, bool]
) -> None:
    unavailable = {"account_id": "unavailable", "name": "Unavailable"}
    if nested:
        entry = {"account": unavailable}
        if "is_deactivated" in restriction:
            unavailable.update(restriction)
        else:
            entry.update(restriction)
        payload = {"accounts": {"unavailable": entry, "active": {"account": {"id": "active"}}}}
    else:
        unavailable.update(restriction)
        payload = {"accounts": [unavailable, {"id": "active"}]}

    assert parse_accounts(payload) == (AvailableAccount("active", None, None),)


@pytest.mark.parametrize("access", [None, True, "false", 0])
@pytest.mark.parametrize("deactivated", [None, False, "true", 1])
def test_parse_accounts_does_not_infer_restrictions_from_non_boolean_flags(
    access: object, deactivated: object
) -> None:
    result = parse_accounts(
        {
            "accounts": {
                "active": {
                    "can_access_with_session": access,
                    "account": {"id": "active", "is_deactivated": deactivated},
                }
            }
        }
    )

    assert result == (AvailableAccount("active", None, None),)


def test_parse_reset_credits_discards_private_fields() -> None:
    result = parse_reset_credits(
        {
            "available_count": 1,
            "total_earned_count": 2,
            "credits": [
                {
                    "id": "private-credit-id",
                    "reset_type": "weekly",
                    "status": "available",
                    "granted_at": "2026-07-01T00:00:00Z",
                    "expires_at": "2026-08-01T00:00:00Z",
                    "title": "Private title",
                    "description": "Private description",
                }
            ],
        }
    )

    assert isinstance(result, ResetCredits)
    assert result.available_count == 1
    assert result.total_earned_count == 2
    assert result.credits[0].reset_type == "weekly"
    assert result.credits[0].expires_at == datetime(2026, 8, 1, tzinfo=UTC)
    assert set(result.credits[0].__dataclass_fields__) == {
        "reset_type",
        "status",
        "granted_at",
        "expires_at",
    }


@pytest.mark.parametrize("timestamp", ["0001-01-01T00:00:00+01:00", "9999-12-31T23:59:59-01:00"])
def test_reset_credit_out_of_range_timestamp_does_not_break_optional_data(timestamp):
    details = parse_reset_credits(
        {
            "available_count": 1,
            "credits": [{"reset_type": "weekly", "status": "available", "expires_at": timestamp}],
        }
    )
    assert details.available_count == 1
    assert details.credits[0].expires_at is None


def test_credentials_extract_workspace_and_user() -> None:
    expires_at = int(time.time()) + 3600
    credentials = credentials_from_token_response(
        {
            "access_token": _jwt({"chatgpt_account_id": "workspace-1", "exp": expires_at}),
            "refresh_token": "refresh",
            "id_token": _jwt(
                {
                    "email": "user@example.com",
                    "https://api.openai.com/auth": {
                        "chatgpt_user_id": "user-1",
                        "chatgpt_plan_type": "plus",
                    },
                }
            ),
        }
    )

    assert credentials.account_id == "workspace-1"
    assert credentials.user_id == "user-1"
    assert credentials.email == "user@example.com"
    assert credentials.plan_type == "plus"
    assert credentials.expires_at == expires_at


def test_credentials_reject_missing_workspace() -> None:
    with pytest.raises(CodexAuthenticationError):
        credentials_from_token_response(
            {
                "access_token": _jwt({"exp": int(time.time()) + 3600}),
                "refresh_token": "refresh",
                "id_token": _jwt({"email": "user@example.com"}),
            }
        )


@pytest.mark.parametrize("payload", [[], "not-a-dict", 42, None])
def test_credentials_reject_non_dict_token_response(payload: object) -> None:
    with pytest.raises(CodexAuthenticationError):
        credentials_from_token_response(payload)  # type: ignore[arg-type]


@pytest.mark.parametrize("expiry", [None, True, "invalid", [], float("nan"), float("inf")])
def test_credentials_reject_malformed_expiry_as_authentication_error(expiry: object) -> None:
    with pytest.raises(CodexAuthenticationError):
        credentials_from_token_response(
            {
                "access_token": _jwt({"chatgpt_account_id": "workspace", "exp": expiry}),
                "refresh_token": "refresh",
                "id_token": _jwt({}),
            }
        )


@pytest.mark.parametrize(
    "payload",
    [
        None,
        [],
        {"device_auth_id": None, "user_code": "code"},
        {"device_auth_id": "id", "user_code": 123},
        {"device_auth_id": "", "user_code": "code"},
        {"device_auth_id": "id", "user_code": "code", "interval": float("inf")},
    ],
)
def test_device_code_rejects_malformed_response_as_safe_api_error(payload: object) -> None:
    client = CodexApiClient(_FakeSession(_FakeResponse(200, payload)))
    with pytest.raises(CodexApiError, match="invalid device code response"):
        asyncio.run(client.async_request_device_code())


@pytest.mark.parametrize("invalid", [True, 123, ["value"], {"private": "value"}])
def test_device_poll_rejects_non_string_authorization_values(invalid: object) -> None:
    client = CodexApiClient(
        _FakeSession(_FakeResponse(200, {"authorization_code": invalid, "code_verifier": "v"}))
    )
    with pytest.raises(CodexApiError, match="invalid authorization response"):
        asyncio.run(client.async_poll_device_code(DeviceCode("id", "code", 5)))


def test_device_code_request_disables_redirects() -> None:
    session = _FakeSession(
        _FakeResponse(200, {"device_auth_id": "d1", "user_code": "u1", "interval": 5})
    )

    asyncio.run(CodexApiClient(session).async_request_device_code())  # type: ignore[arg-type]

    assert session.last_kwargs is not None
    assert session.last_kwargs.get("allow_redirects") is False


def test_device_code_poll_disables_redirects() -> None:
    session = _FakeSession(_FakeResponse(200, {"authorization_code": "a", "code_verifier": "v"}))
    code = DeviceCode(device_auth_id="d1", user_code="u1", interval=5)

    asyncio.run(CodexApiClient(session).async_poll_device_code(code))  # type: ignore[arg-type]

    assert session.last_kwargs is not None
    assert session.last_kwargs.get("allow_redirects") is False


def test_device_code_exchange_disables_redirects() -> None:
    token_payload = {
        "access_token": _jwt({"chatgpt_account_id": "workspace-1", "exp": int(time.time()) + 3600}),
        "refresh_token": "refresh",
        "id_token": _jwt({"email": "user@example.com"}),
    }
    session = _FakeSession(_FakeResponse(200, token_payload))

    asyncio.run(
        CodexApiClient(session).async_exchange_device_code(  # type: ignore[arg-type]
            {"authorization_code": "a", "code_verifier": "v"}
        )
    )

    assert session.last_kwargs is not None
    assert session.last_kwargs.get("allow_redirects") is False


def test_credentials_refresh_disables_redirects() -> None:
    token_payload = {
        "access_token": _jwt({"chatgpt_account_id": "workspace-1", "exp": int(time.time()) + 3600}),
        "refresh_token": "refresh",
        "id_token": _jwt({"email": "user@example.com"}),
    }
    session = _FakeSession(_FakeResponse(200, token_payload))
    credentials = CodexCredentials(
        access_token="old-access",
        refresh_token="old-refresh",
        id_token="old-id",
        expires_at=0,
        account_id="workspace-1",
    )

    asyncio.run(CodexApiClient(session).async_refresh_credentials(credentials))  # type: ignore[arg-type]

    assert session.last_kwargs is not None
    assert session.last_kwargs.get("allow_redirects") is False


@pytest.mark.parametrize(
    ("method", "payload"),
    [
        ("async_get_usage", {"rate_limit": {"allowed": True}}),
        ("async_get_profile", {}),
        ("async_get_accounts", {"accounts": []}),
        ("async_get_reset_credits", {"available_count": 0, "credits": []}),
        ("async_get_subscription", {"active_until": None, "will_renew": None}),
    ],
)
def test_authenticated_get_requests_disable_redirects(
    method: str, payload: dict[str, object]
) -> None:
    session = _FakeSession(_FakeResponse(200, payload))
    credentials = CodexCredentials("access", "refresh", "id", 9_999_999_999, "workspace")

    asyncio.run(getattr(CodexApiClient(session), method)(credentials))

    assert session.last_kwargs is not None
    assert session.last_kwargs.get("allow_redirects") is False


@pytest.mark.parametrize("status", [429, 503])
def test_credentials_refresh_preserves_provider_retry_deadline(status: int) -> None:
    response = _FakeResponse(status, None)
    response.headers = {"Retry-After": "172800"}
    credentials = CodexCredentials(
        access_token="old-access",
        refresh_token="old-refresh",
        id_token="old-id",
        expires_at=0,
        account_id="workspace-1",
    )
    started_at = datetime.now(UTC)

    with pytest.raises(CodexHttpError) as caught:
        asyncio.run(
            CodexApiClient(_FakeSession(response)).async_refresh_credentials(credentials)  # type: ignore[arg-type]
        )

    assert caught.value.status == status
    assert caught.value.retry_at >= started_at + timedelta(hours=47, minutes=59)


@pytest.mark.parametrize(
    "code",
    [
        "insufficient_quota",
        "credit_balance_exhausted",
        "organization_spend_limit_exceeded",
        "project_spend_limit_exceeded",
        "organization_usage_limit_exceeded",
    ],
)
def test_usage_429_with_known_quota_code_is_marked_quota_exceeded(code: str) -> None:
    response = _FakeResponse(429, {"error": {"code": code}})
    credentials = CodexCredentials("access", "refresh", "id", 9_999_999_999, "workspace")
    client = CodexApiClient(_FakeSession(response))  # type: ignore[arg-type]

    with pytest.raises(CodexHttpError) as caught:
        asyncio.run(client.async_get_usage(credentials))

    assert caught.value.quota_exceeded is True


def test_usage_429_with_insufficient_quota_type_is_marked_quota_exceeded() -> None:
    response = _FakeResponse(429, {"error": {"type": "insufficient_quota"}})
    credentials = CodexCredentials("access", "refresh", "id", 9_999_999_999, "workspace")
    client = CodexApiClient(_FakeSession(response))  # type: ignore[arg-type]

    with pytest.raises(CodexHttpError) as caught:
        asyncio.run(client.async_get_usage(credentials))

    assert caught.value.quota_exceeded is True


@pytest.mark.parametrize(
    "payload",
    [
        None,
        {},
        {"error": {"code": "rate_limit_exceeded", "type": "rate_limit_error"}},
        {"error": {"code": "slow_down", "type": "rate_limit_error"}},
        {"error": {"code": []}},
        {"error": {"code": {}}},
        {"error": "not a dict"},
        {"not_error": {"code": "insufficient_quota"}},
    ],
)
def test_usage_429_without_a_recognized_quota_code_is_an_ordinary_rate_limit(
    payload: object,
) -> None:
    response = _FakeResponse(429, payload)
    credentials = CodexCredentials("access", "refresh", "id", 9_999_999_999, "workspace")
    client = CodexApiClient(_FakeSession(response))  # type: ignore[arg-type]

    with pytest.raises(CodexHttpError) as caught:
        asyncio.run(client.async_get_usage(credentials))

    assert caught.value.quota_exceeded is False


def test_usage_429_with_undecodable_body_is_an_ordinary_rate_limit() -> None:
    response = _FakeResponse(429, None)
    response.body = b"invalid JSON"
    credentials = CodexCredentials("access", "refresh", "id", 9_999_999_999, "workspace")
    client = CodexApiClient(_FakeSession(response))  # type: ignore[arg-type]

    with pytest.raises(CodexHttpError) as caught:
        asyncio.run(client.async_get_usage(credentials))

    assert caught.value.quota_exceeded is False


@pytest.mark.parametrize("error", [ClientPayloadError("truncated response"), TimeoutError()])
def test_usage_429_preserves_retry_deadline_when_error_body_cannot_be_read(error):
    response = _FakeResponse(429, None)
    response.body_error = error
    response.headers = {"Retry-After": "86400"}
    client = CodexApiClient(_FakeSession(response))
    credentials = CodexCredentials("access", "refresh", "id", 9e9, "workspace")
    before = datetime.now(UTC)
    with pytest.raises(CodexHttpError) as caught:
        asyncio.run(client.async_get_usage(credentials))
    assert caught.value.status == 429
    assert caught.value.retry_at >= before + timedelta(days=1)
    assert caught.value.quota_exceeded is False


def test_usage_with_invalid_body_encoding_is_a_safe_api_error() -> None:
    response = _FakeResponse(200, None)
    response.body = b"\xff"
    credentials = CodexCredentials("access", "refresh", "id", 9_999_999_999, "workspace")
    client = CodexApiClient(_FakeSession(response))
    with pytest.raises(CodexApiError, match="invalid JSON"):
        asyncio.run(client.async_get_usage(credentials))


def test_503_is_never_marked_quota_exceeded() -> None:
    response = _FakeResponse(503, {"error": {"code": "credit_balance_exhausted"}})
    credentials = CodexCredentials("access", "refresh", "id", 9_999_999_999, "workspace")
    client = CodexApiClient(_FakeSession(response))  # type: ignore[arg-type]

    with pytest.raises(CodexHttpError) as caught:
        asyncio.run(client.async_get_usage(credentials))

    assert caught.value.quota_exceeded is False


def test_missing_limit_state_stays_unavailable() -> None:
    data = parse_usage({"plan_type": "free", "rate_limit": None})
    assert _limit_reached(data) is None


def test_explicit_limit_state_is_reported() -> None:
    data = parse_usage(
        {
            "rate_limit": {"allowed": False, "limit_reached": True},
            "rate_limit_reached_type": {"type": "rate_limit_reached"},
        }
    )
    assert _limit_reached(data) is True


@pytest.mark.parametrize("reached_type", [{"type": "rate_limit_reached"}, "rate_limit_reached"])
def test_reported_reached_type_marks_main_limit_without_legacy_boolean(
    reached_type: object,
) -> None:
    data = parse_usage(
        {
            "rate_limit": {"allowed": True},
            "rate_limit_reached_type": reached_type,
        }
    )

    assert data.main_limit.limit_reached is True
    assert data.blocker_reason == "usage_limit"


def test_reported_reached_type_marks_additional_limit_without_legacy_boolean() -> None:
    data = parse_usage(
        {
            "rate_limit": {"limit_reached": False},
            "additional_rate_limits": [
                {
                    "metered_feature": "code_review",
                    "limit_name": "Code review",
                    "rate_limit": {
                        "rate_limit_reached_type": "rate_limit_reached",
                    },
                }
            ],
        }
    )

    assert data.additional_limits[0].limit_reached is True
    assert data.blocker_reason is None


def test_additional_limit_state_is_included_in_overall_status() -> None:
    data = parse_usage(
        {
            "rate_limit": {"limit_reached": False},
            "code_review_rate_limit": {"limit_reached": True},
        }
    )

    assert _limit_reached(data) is True


def test_usage_request_sends_workspace_and_fedramp_headers() -> None:
    session = _FakeSession(_FakeResponse(200, {"plan_type": "enterprise"}))
    credentials = CodexCredentials(
        access_token="access-token",
        refresh_token="refresh-token",
        id_token="id-token",
        expires_at=time.time() + 3600,
        account_id="workspace-1",
        fedramp=True,
    )

    data, returned_credentials = asyncio.run(
        CodexApiClient(session).async_get_usage(credentials)  # type: ignore[arg-type]
    )

    assert data.plan_type == "enterprise"
    assert returned_credentials is credentials
    assert session.last_headers == {
        "Accept-Encoding": "gzip, deflate",
        "Authorization": "Bearer access-token",
        "ChatGPT-Account-Id": "workspace-1",
        "User-Agent": "HomeAssistant-CodexUsage/0.8.1",
        "X-OpenAI-Fedramp": "true",
    }
    assert "x-openai-codex-luna-reserve" not in session.last_headers


def test_parse_profile_keeps_only_supported_aggregate_statistics() -> None:
    data = parse_profile(
        {
            "profile": {
                "display_name": "Private name",
                "username": "private-user",
                "profile_picture_url": "https://example.invalid/private.png",
            },
            "stats": {
                "lifetime_tokens": 2_863_467_305,
                "peak_daily_tokens": 138_574_029,
                "current_streak_days": 1,
                "longest_streak_days": 9,
                "total_threads": 340,
                "longest_running_turn_sec": 4_235,
                "fast_mode_usage_percentage": 12.5,
                "total_skills_used": 558,
                "unique_skills_used": 42,
                "most_used_reasoning_effort": "high",
                "most_used_reasoning_effort_percentage": 84.7,
                "daily_usage_buckets": [{"date": "private"}],
                "weekly_usage_buckets": [{"week": "private"}],
                "top_invocations": [{"name": "private invocation"}],
            },
        }
    )

    assert data.lifetime_tokens == 2_863_467_305
    assert data.peak_daily_tokens == 138_574_029
    assert data.current_streak_days == 1
    assert data.longest_streak_days == 9
    assert data.total_threads == 340
    assert data.longest_running_turn_sec == 4_235
    assert data.fast_mode_usage_percentage == 12.5
    assert data.total_skills_used == 558
    assert data.unique_skills_used == 42
    assert data.most_used_reasoning_effort == "high"
    assert data.most_used_reasoning_effort_percentage == 84.7
    assert set(data.__dataclass_fields__) == {
        "lifetime_tokens",
        "peak_daily_tokens",
        "current_streak_days",
        "longest_streak_days",
        "total_threads",
        "longest_running_turn_sec",
        "fast_mode_usage_percentage",
        "total_skills_used",
        "unique_skills_used",
        "most_used_reasoning_effort",
        "most_used_reasoning_effort_percentage",
    }


def test_parse_profile_rejects_malformed_optional_statistics() -> None:
    data = parse_profile(
        {
            "stats": {
                "lifetime_tokens": -1,
                "peak_daily_tokens": True,
                "current_streak_days": 1.5,
                "longest_streak_days": "9",
                "total_threads": None,
                "longest_running_turn_sec": -10,
                "fast_mode_usage_percentage": "NaN",
                "total_skills_used": -2,
                "unique_skills_used": False,
                "most_used_reasoning_effort": "",
                "most_used_reasoning_effort_percentage": 101,
            }
        }
    )

    assert all(getattr(data, field.name) is None for field in fields(data))


def test_profile_request_sends_workspace_and_fedramp_headers() -> None:
    session = _FakeSession(_FakeResponse(200, {"stats": {"total_threads": 10}}))
    credentials = CodexCredentials(
        access_token="access-token",
        refresh_token="refresh-token",
        id_token="id-token",
        expires_at=time.time() + 3600,
        account_id="workspace-1",
        fedramp=True,
    )

    data = asyncio.run(CodexApiClient(session).async_get_profile(credentials))  # type: ignore[arg-type]

    assert data.total_threads == 10
    assert session.last_url == "https://chatgpt.com/backend-api/wham/profiles/me"
    assert session.last_headers == {
        "Accept-Encoding": "gzip, deflate",
        "Authorization": "Bearer access-token",
        "ChatGPT-Account-Id": "workspace-1",
        "User-Agent": "HomeAssistant-CodexUsage/0.8.1",
        "X-OpenAI-Fedramp": "true",
        "Cache-Control": "no-store",
    }


def test_account_request_uses_read_only_endpoint() -> None:
    session = _FakeSession(
        _FakeResponse(200, {"accounts": [{"id": "workspace-1", "name": "Alpha"}]})
    )
    credentials = CodexCredentials(
        access_token="access-token",
        refresh_token="refresh-token",
        id_token="id-token",
        expires_at=time.time() + 3600,
        account_id="workspace-1",
    )

    accounts = asyncio.run(CodexApiClient(session).async_get_accounts(credentials))  # type: ignore[arg-type]

    assert accounts == (AvailableAccount("workspace-1", "Alpha", None),)
    assert session.last_url == "https://chatgpt.com/backend-api/wham/accounts/check"
    assert session.last_headers == {
        "Accept-Encoding": "gzip, deflate",
        "Authorization": "Bearer access-token",
        "ChatGPT-Account-Id": "workspace-1",
        "User-Agent": "HomeAssistant-CodexUsage/0.8.1",
        "Cache-Control": "no-store",
    }


def test_reset_credit_request_uses_read_only_endpoint() -> None:
    session = _FakeSession(_FakeResponse(200, {"available_count": 2, "credits": []}))
    credentials = CodexCredentials(
        access_token="access-token",
        refresh_token="refresh-token",
        id_token="id-token",
        expires_at=time.time() + 3600,
        account_id="workspace-1",
    )

    result = asyncio.run(CodexApiClient(session).async_get_reset_credits(credentials))  # type: ignore[arg-type]

    assert result.available_count == 2
    assert session.last_url.endswith("/wham/rate-limit-reset-credits")


@pytest.mark.parametrize("method", ["async_get_accounts", "async_get_reset_credits"])
def test_optional_read_endpoints_report_unavailable(method: str) -> None:
    session = _FakeSession(_FakeResponse(404, {"detail": "not available"}))
    credentials = CodexCredentials(
        access_token="access-token",
        refresh_token="refresh-token",
        id_token="id-token",
        expires_at=time.time() + 3600,
        account_id="workspace-1",
    )

    with pytest.raises(CodexOptionalEndpointUnavailable):
        asyncio.run(getattr(CodexApiClient(session), method)(credentials))  # type: ignore[arg-type]


@pytest.mark.parametrize("status", [403, 404])
def test_profile_request_reports_unavailable_endpoint(status: int) -> None:
    session = _FakeSession(_FakeResponse(status, {"detail": "disabled"}))
    credentials = CodexCredentials(
        access_token="access-token",
        refresh_token="refresh-token",
        id_token="id-token",
        expires_at=time.time() + 3600,
        account_id="workspace-1",
    )

    with pytest.raises(CodexProfileUnavailable):
        asyncio.run(CodexApiClient(session).async_get_profile(credentials))  # type: ignore[arg-type]


@pytest.mark.parametrize("value", [None, "false", 0, {}, []])
def test_credit_flags_are_unknown_unless_actual_booleans(value):
    credits = parse_usage({"credits": {"has_credits": value, "unlimited": value}}).credits
    assert credits.has_credits is None
    assert credits.unlimited is None


def test_missing_credit_flags_and_reset_count_are_unknown():
    credits = parse_usage({"credits": {}}).credits
    assert credits.has_credits is None and credits.unlimited is None
    assert parse_reset_credits({}).available_count is None
    assert parse_reset_credits({"available_count": 0}).available_count == 0
    assert (
        parse_usage({"credits": {"has_credits": False, "unlimited": False}}).credits.has_credits
        is False
    )


@pytest.mark.parametrize(
    ("payload", "present", "malformed"),
    [
        ({}, False, 0),
        ({"credits": None}, False, 0),
        ({"credits": {}}, False, 0),
        ({"credits": []}, True, 0),
        ({"credits": [None, {}]}, True, 2),
    ],
)
def test_reset_details_presence_is_independent_of_rows(payload, present, malformed):
    details = parse_reset_credits(payload)
    assert details.details_present is present
    assert details.malformed_rows == malformed
    assert details.credits == () and details.available_count is None


def test_conflicting_duplicate_windows_are_unknown_but_restriction_survives():
    def row(used, allowed):
        return {
            "metered_feature": "feature",
            "rate_limit": {
                "allowed": allowed,
                "primary_window": {"used_percent": used, "limit_window_seconds": 3600},
            },
        }

    usage = parse_usage({"additional_rate_limits": [row(1, True), row(20, False), row(1, True)]})
    assert len(usage.additional_limits) == 1
    assert usage.additional_limits[0].primary is None
    assert usage.additional_limits[0].limit_reached is True
    assert usage.duplicate_limit_ids == 2
    assert usage.conflicting_windows == 1


@pytest.mark.parametrize("second_offset", [3600, 7200])
def test_duplicate_relative_windows_share_one_response_observation(second_offset):
    def row(offset):
        return {
            "metered_feature": "feature",
            "rate_limit": {
                "primary_window": {
                    "used_percent": 10,
                    "limit_window_seconds": 604_800,
                    "reset_after_seconds": offset,
                }
            },
        }

    observed_at = datetime(2026, 10, 4, 12, tzinfo=UTC)
    with patch("custom_components.codex_usage.api.datetime") as datetime_mock:
        datetime_mock.now.side_effect = [observed_at, observed_at + timedelta(seconds=1)]
        usage = parse_usage({"additional_rate_limits": [row(3600), row(second_offset)]})
    assert usage.duplicate_limit_ids == 1
    if second_offset == 3600:
        assert usage.conflicting_windows == 0
        assert usage.additional_limits[0].primary.resets_at == observed_at + timedelta(hours=1)
    else:
        assert usage.conflicting_windows == 1
        assert usage.additional_limits[0].primary is None


def test_conflicting_duplicate_model_slugs_are_not_published():
    def row(slug):
        return {
            "metered_feature": "base_model_inference",
            "limit_name": "gpt-reserve",
            "normal_model_slug": slug,
            "rate_limit": {"allowed": True, "limit_reached": False},
        }

    usage = parse_usage(
        {
            "additional_rate_limits": [
                row("gpt-5.6-luna"),
                row("future-model"),
                row("gpt-5.6-luna"),
            ]
        }
    )

    assert len(usage.additional_limits) == 1
    assert usage.additional_limits[0].normal_model_slug is None


def test_conflicting_duplicate_alias_does_not_claim_luna_reserve():
    usage = parse_usage(
        {
            "additional_rate_limits": [
                {
                    "metered_feature": "base_model_inference",
                    "limit_name": "gpt-reserve",
                    "rate_limit": {"allowed": True, "limit_reached": False},
                },
                {
                    "metered_feature": "base_model_inference",
                    "limit_name": "future-quota",
                    "rate_limit": {"allowed": True, "limit_reached": False},
                },
            ]
        }
    )

    assert usage.additional_limits[0].name == "Base Model Inference"


@pytest.mark.parametrize("rows", [(None, 20), (20, None)])
def test_duplicate_missing_window_preserves_the_single_reported_value(rows):
    def row(used):
        window = None if used is None else {"used_percent": used, "limit_window_seconds": 3600}
        return {"metered_feature": "feature", "rate_limit": {"primary_window": window}}

    usage = parse_usage({"additional_rate_limits": [row(value) for value in rows]})
    assert usage.additional_limits[0].primary is not None
    assert usage.additional_limits[0].primary.used_percent == 20
    assert usage.conflicting_windows == 0
