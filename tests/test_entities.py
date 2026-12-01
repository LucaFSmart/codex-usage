"""Tests for entity availability and defaults."""

import asyncio
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from homeassistant.components.sensor import SensorDeviceClass, SensorStateClass

from custom_components.codex_usage.api import CodexSubscription, parse_usage
from custom_components.codex_usage.binary_sensor import (
    BINARY_SENSORS,
    SUBSCRIPTION_BINARY_SENSOR,
    CodexSubscriptionBinarySensor,
    CodexUsageBinarySensor,
)
from custom_components.codex_usage.const import DOMAIN
from custom_components.codex_usage.entity import CodexUsageEntity
from custom_components.codex_usage.monitoring import SourceState
from custom_components.codex_usage.sensor import (
    PROFILE_SENSORS,
    SENSORS,
    SUBSCRIPTION_SENSOR,
    CodexAdditionalLimitSensor,
    CodexSubscriptionSensor,
    CodexUsageSensor,
    _existing_additional_keys,
    _static_sensor_descriptions,
    _weekly_pace,
    async_setup_entry,
)


@pytest.mark.parametrize("will_renew", [True, False, None])
def test_subscription_entities_use_native_read_only_types_and_stable_account_ids(will_renew):
    until = datetime(2026, 12, 31, 15, 57, 37, tzinfo=UTC)
    coordinator = SimpleNamespace(
        last_update_success=True,
        subscription_available=True,
        data=SimpleNamespace(subscription=CodexSubscription(until, will_renew)),
    )
    entry = SimpleNamespace(unique_id="account:user", data={}, title="Account")
    sensor = CodexSubscriptionSensor(coordinator, entry)
    binary_sensor = CodexSubscriptionBinarySensor(coordinator, entry)
    assert sensor.unique_id == "account:user_subscription_active_until"
    assert binary_sensor.unique_id == "account:user_subscription_auto_renew"
    assert sensor.native_value == until
    assert binary_sensor.is_on is will_renew
    assert sensor.available and binary_sensor.available
    assert sensor.device_info == binary_sensor.device_info
    assert sensor.has_entity_name and binary_sensor.has_entity_name
    assert SUBSCRIPTION_SENSOR.device_class is SensorDeviceClass.TIMESTAMP
    assert SUBSCRIPTION_SENSOR.state_class is None
    assert SUBSCRIPTION_SENSOR.native_unit_of_measurement is None
    assert SUBSCRIPTION_BINARY_SENSOR.device_class is None


@pytest.mark.parametrize(
    ("usage_available", "subscription_available", "expected_available"),
    [(True, True, True), (True, False, False), (False, True, False)],
)
def test_subscription_missing_values_are_unknown_and_failures_are_unavailable(
    usage_available, subscription_available, expected_available
):
    coordinator = SimpleNamespace(
        last_update_success=usage_available,
        subscription_available=subscription_available,
        data=SimpleNamespace(subscription=None),
    )
    entry = SimpleNamespace(unique_id="account:user", data={}, title="Account")
    sensor = CodexSubscriptionSensor(coordinator, entry)
    binary_sensor = CodexSubscriptionBinarySensor(coordinator, entry)
    assert sensor.native_value is None
    assert binary_sensor.is_on is None
    assert sensor.available is expected_available
    assert binary_sensor.available is expected_available


def test_missing_optional_value_is_unknown_without_making_entity_unavailable() -> None:
    """A genuinely optional field (not tied to a backend window) stays available."""
    descriptions = {description.key: description for description in SENSORS}
    entity = object.__new__(CodexUsageSensor)
    entity.coordinator = SimpleNamespace(
        last_update_success=True,
        data=SimpleNamespace(usage=parse_usage({"plan_type": "plus"})),
    )
    entity.entity_description = descriptions["credit_balance"]

    assert entity.native_value is None
    assert entity.available is True


def test_missing_five_hour_window_makes_the_legacy_entity_unavailable() -> None:
    """A Business Premium/Flexible-Pricing account with no 5-hour window must not
    show a misleading "Unknown" state on an entity kept for registry continuity."""
    descriptions = {description.key: description for description in SENSORS}
    entity = object.__new__(CodexUsageSensor)
    entity.coordinator = SimpleNamespace(
        last_update_success=True,
        data=SimpleNamespace(usage=parse_usage({"plan_type": "plus"})),
    )
    entity.entity_description = descriptions["five_hour_usage"]

    assert entity.native_value is None
    assert entity.available is False


def test_missing_weekly_window_makes_the_legacy_entity_unavailable() -> None:
    descriptions = {description.key: description for description in SENSORS}
    entity = object.__new__(CodexUsageSensor)
    entity.coordinator = SimpleNamespace(
        last_update_success=True,
        data=SimpleNamespace(usage=parse_usage({"plan_type": "plus"})),
    )
    entity.entity_description = descriptions["weekly_reset"]

    assert entity.available is False


def test_missing_window_makes_the_disabled_budget_entity_unavailable_too() -> None:
    descriptions = {description.key: description for description in SENSORS}
    entity = object.__new__(CodexUsageSensor)
    entity.coordinator = SimpleNamespace(
        last_update_success=True,
        data=SimpleNamespace(usage=parse_usage({"plan_type": "plus"})),
    )
    entity.entity_description = descriptions["five_hour_budget"]

    assert entity.available is False


def test_reported_window_keeps_the_entity_available() -> None:
    descriptions = {description.key: description for description in SENSORS}
    entity = object.__new__(CodexUsageSensor)
    entity.coordinator = SimpleNamespace(
        last_update_success=True,
        data=SimpleNamespace(
            usage=parse_usage(
                {
                    "rate_limit": {
                        "primary_window": {"used_percent": 10, "limit_window_seconds": 18_000}
                    }
                }
            )
        ),
    )
    entity.entity_description = descriptions["five_hour_remaining"]

    assert entity.available is True


def test_coordinator_failure_takes_priority_over_the_window_check() -> None:
    """A transient coordinator failure must still make the entity unavailable,
    the same as before, even while the window itself is reported."""
    descriptions = {description.key: description for description in SENSORS}
    entity = object.__new__(CodexUsageSensor)
    entity.coordinator = SimpleNamespace(
        last_update_success=False,
        data=SimpleNamespace(
            usage=parse_usage(
                {
                    "rate_limit": {
                        "primary_window": {"used_percent": 10, "limit_window_seconds": 18_000}
                    }
                }
            )
        ),
    )
    entity.entity_description = descriptions["five_hour_usage"]

    assert entity.available is False


def test_reset_sensor_reads_the_shared_coordinator_summary() -> None:
    descriptions = {description.key: description for description in SENSORS}
    entity = object.__new__(CodexUsageSensor)
    entity.coordinator = SimpleNamespace(
        data=SimpleNamespace(
            usage=parse_usage({"rate_limit_reset_credits": {"available_count": 4}}),
            reset_summary=SimpleNamespace(available_count=4),
        )
    )
    entity.entity_description = descriptions["available_reset_credits"]
    assert entity.native_value == 4


def test_optional_detail_entities_are_disabled_by_default() -> None:
    sensors = {description.key: description for description in SENSORS}
    binary_sensors = {description.key: description for description in BINARY_SENSORS}

    for key in ("credit_balance", "spend_used", "spend_limit", "spend_remaining", "spend_usage"):
        assert sensors[key].entity_registry_enabled_default is False
    assert all(
        description.entity_registry_enabled_default is False for description in PROFILE_SENSORS
    )
    for key in (
        "credits_available",
        "credits_unlimited",
        "credits_overage_limit_reached",
        "spend_limit_reached",
    ):
        assert binary_sensors[key].entity_registry_enabled_default is False

    assert sensors["weekly_usage"].entity_registry_enabled_default is True
    assert binary_sensors["limit_reached"].entity_registry_enabled_default is True


def test_new_entries_create_only_reported_static_limit_windows() -> None:
    usage = parse_usage(
        {
            "rate_limit": {
                "primary_window": {
                    "used_percent": 20,
                    "limit_window_seconds": 604_800,
                }
            }
        }
    )

    keys = {item.key for item in _static_sensor_descriptions(usage, set(), "identity")}

    assert "weekly_usage" in keys
    assert "five_hour_usage" not in keys


def test_existing_registry_window_entities_are_preserved() -> None:
    usage = parse_usage({"rate_limit": None})

    keys = {
        item.key
        for item in _static_sensor_descriptions(usage, {"identity_five_hour_usage"}, "identity")
    }

    assert "five_hour_usage" in keys


@pytest.mark.parametrize("existing_five_hour", [False, True])
def test_main_windows_discovered_after_setup_create_stable_entities_once(existing_five_hour):
    added = []
    listeners = []
    existing = (
        [SimpleNamespace(unique_id="identity_five_hour_usage", disabled_by="user")]
        if existing_five_hour
        else []
    )
    coordinator = SimpleNamespace(
        data=SimpleNamespace(usage=parse_usage({})),
        last_update_success=True,
        async_add_listener=lambda listener: listeners.append(listener) or (lambda: None),
    )
    entry = SimpleNamespace(
        runtime_data=coordinator,
        unique_id="identity",
        data={"account_id": "workspace"},
        entry_id="entry",
        title="Account",
        async_on_unload=lambda callback: None,
    )
    with (
        patch("custom_components.codex_usage.sensor.er.async_get"),
        patch(
            "custom_components.codex_usage.sensor.er.async_entries_for_config_entry",
            return_value=existing,
        ),
    ):
        asyncio.run(
            async_setup_entry(
                SimpleNamespace(data={DOMAIN: {"provider_status": SimpleNamespace()}}),
                entry,
                lambda entities: added.extend(entities),
            )
        )
    initial = {entity.unique_id for entity in added}
    assert ("identity_five_hour_usage" in initial) is existing_five_hour
    assert "identity_weekly_usage" not in initial
    coordinator.data.usage = parse_usage(
        {
            "rate_limit": {
                "primary_window": {"used_percent": 10, "limit_window_seconds": 18_000},
                "secondary_window": {"used_percent": 20, "limit_window_seconds": 604_800},
            }
        }
    )
    for listener in listeners:
        listener()
    weekly_usage = next(entity for entity in added if entity.unique_id == "identity_weekly_usage")
    assert weekly_usage.native_value == 20
    assert weekly_usage.available is True
    count = len(added)
    coordinator.data.usage = parse_usage({})
    for listener in listeners:
        listener()
    assert weekly_usage.available is False
    coordinator.data.usage = parse_usage(
        {
            "rate_limit": {
                "secondary_window": {
                    "used_percent": 25,
                    "limit_window_seconds": 604_800,
                }
            }
        }
    )
    for listener in listeners:
        listener()
    assert weekly_usage.native_value == 25
    assert weekly_usage.available is True
    assert len(added) == count
    assert len({entity.unique_id for entity in added}) == count
    assert (
        next(
            entity for entity in added if entity.unique_id == "identity_weekly_budget"
        ).entity_registry_enabled_default
        is False
    )


def test_existing_dynamic_limit_entities_are_recovered_from_unique_ids() -> None:
    keys = _existing_additional_keys(
        {
            "identity_code_review_primary_usage",
            "identity_image_generation_secondary_reset",
            "identity_weekly_usage",
            "other_code_review_primary_usage",
            "identity_feature_primary_name_secondary_budget",
        },
        "identity",
    )

    assert keys == {
        ("code_review", "primary", "usage"),
        ("image_generation", "secondary", "reset"),
        ("feature_primary_name", "secondary", "budget"),
    }


def test_profile_state_classes_match_recorder_targets() -> None:
    values = {item.key: item.state_class for item in PROFILE_SENSORS}
    assert values["current_streak_days"] is SensorStateClass.MEASUREMENT
    for key in ("lifetime_tokens", "total_threads", "total_skills_used", "unique_skills_used"):
        assert values[key] is SensorStateClass.TOTAL
    for key in (
        "peak_daily_tokens",
        "longest_streak_days",
        "longest_running_turn",
        "fast_mode_usage",
        "most_used_reasoning_effort_percentage",
    ):
        assert values[key] is None


def test_dynamic_limit_name_uses_translation_key_and_neutral_duration_placeholder() -> None:
    usage = parse_usage(
        {
            "additional_rate_limits": [
                {
                    "metered_feature": "image_generation",
                    "limit_name": "Images",
                    "rate_limit": {
                        "primary_window": {
                            "used_percent": 20,
                            "limit_window_seconds": 5400,
                        }
                    },
                }
            ]
        }
    )
    coordinator = SimpleNamespace(data=SimpleNamespace(usage=usage))
    entry = SimpleNamespace(unique_id="identity", data={"account_id": "account"})

    def initialize(entity, coordinator, entry):
        entity.coordinator = coordinator

    with patch.object(CodexUsageEntity, "__init__", new=initialize):
        entity = CodexAdditionalLimitSensor(
            coordinator, entry, "image_generation", "Images", "primary", "usage"
        )
    assert entity._attr_translation_key == "dynamic_limit_usage"
    assert entity._attr_translation_placeholders == {"limit_name": "Images", "duration": "90 min"}


def test_dynamic_limit_attributes_expose_safe_quota_metadata() -> None:
    usage = parse_usage(
        {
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
            ]
        }
    )
    coordinator = SimpleNamespace(data=SimpleNamespace(usage=usage))
    entity = object.__new__(CodexAdditionalLimitSensor)
    entity.coordinator = coordinator
    entity._limit_id = "base_model_inference"
    entity._window_name = "primary"
    entity._metric = "usage"

    assert entity.extra_state_attributes == {
        "allowed": True,
        "limit_reached": False,
        "normal_model_slug": "gpt-5.6-luna",
    }

    entity._metric = "remaining"
    assert entity.extra_state_attributes is None


def test_limit_reached_entity_keeps_regular_limit_on_and_explains_luna_fallback() -> None:
    usage = parse_usage(
        {
            "rate_limit": {"allowed": False, "limit_reached": True},
            "additional_rate_limits": [
                {
                    "metered_feature": "base_model_inference",
                    "limit_name": "gpt-reserve",
                    "rate_limit": {"allowed": True, "limit_reached": False},
                }
            ],
        }
    )
    entity = object.__new__(CodexUsageBinarySensor)
    entity.coordinator = SimpleNamespace(data=SimpleNamespace(usage=usage))
    entity.entity_description = next(item for item in BINARY_SENSORS if item.key == "limit_reached")

    assert entity.is_on is True
    assert entity.extra_state_attributes == {
        "reason": "usage_limit",
        "affected_limits": ["codex"],
        "affected_limits_truncated": False,
        "fallback_available": True,
        "fallback_limit_id": "base_model_inference",
    }


def test_weekly_pace_is_unknown_when_reset_is_outside_window() -> None:
    now = datetime(2026, 7, 15, 8, 0, tzinfo=UTC)
    data = parse_usage(
        {
            "rate_limit": {
                "primary_window": {
                    "used_percent": 20,
                    "limit_window_seconds": 604_800,
                    "reset_at": (now + timedelta(days=8)).timestamp(),
                }
            }
        }
    )

    with patch("custom_components.codex_usage.sensor.datetime") as datetime_mock:
        datetime_mock.now.return_value = now
        assert _weekly_pace(data) is None


def test_weekly_pace_waits_for_provider_date_after_an_external_reset() -> None:
    """Do not invent a weekly period before the provider reports its start."""
    now = datetime(2026, 9, 9, 8, 0, tzinfo=UTC)
    pending = parse_usage(
        {
            "rate_limit": {
                "primary_window": {
                    "used_percent": 0,
                    "limit_window_seconds": 604_800,
                }
            }
        }
    )
    activated = parse_usage(
        {
            "rate_limit": {
                "primary_window": {
                    "used_percent": 1,
                    "limit_window_seconds": 604_800,
                    "reset_at": (now + timedelta(days=7)).timestamp(),
                }
            }
        }
    )

    with patch("custom_components.codex_usage.sensor.datetime") as datetime_mock:
        datetime_mock.now.return_value = now
        assert pending.weekly_window is not None
        assert pending.weekly_window.resets_at is None
        assert _weekly_pace(pending) is None
        assert _weekly_pace(activated) == 1.0


def test_budget_entities_are_disabled_diagnostics_without_state_class() -> None:
    descriptions = {description.key: description for description in SENSORS}
    for key in ("five_hour_budget", "weekly_budget"):
        description = descriptions[key]
        assert description.entity_registry_enabled_default is False
        assert description.native_unit_of_measurement == "pp/h"
        assert description.state_class is None
        assert description.device_class is None


def test_budget_sensor_uses_cached_observation_until_it_becomes_invalid() -> None:
    from custom_components.codex_usage.budget import UsageBudget

    descriptions = {description.key: description for description in SENSORS}
    observed_at = datetime(2026, 9, 5, 12, tzinfo=UTC)
    usage = parse_usage(
        {
            "rate_limit": {
                "primary_window": {
                    "used_percent": 82,
                    "limit_window_seconds": 604_800,
                    "reset_at": (observed_at + timedelta(hours=72)).timestamp(),
                }
            }
        }
    )
    entity = object.__new__(CodexUsageSensor)
    entity.coordinator = SimpleNamespace(
        last_update_success=True,
        last_success=observed_at,
        update_interval=timedelta(minutes=5),
        data=SimpleNamespace(
            usage=usage,
            budgets={"weekly": UsageBudget(123.0, observed_at)},
        ),
    )
    entity.entity_description = descriptions["weekly_budget"]

    with patch("custom_components.codex_usage.sensor.datetime") as datetime_mock:
        datetime_mock.now.return_value = observed_at + timedelta(minutes=10)
        assert entity.native_value == 123.0
        datetime_mock.now.return_value = observed_at + timedelta(hours=73)
        assert entity.native_value is None
    entity.coordinator.last_update_success = False
    assert entity.native_value is None


def test_source_timestamps_remain_available_after_core_failure() -> None:
    from custom_components.codex_usage.diagnostic_sensor import (
        SOURCE_TIMESTAMP_SENSORS,
        CodexSourceTimestampSensor,
    )

    successful = datetime(2026, 9, 5, 12, tzinfo=UTC)
    descriptions = {item.key: item for item in SOURCE_TIMESTAMP_SENSORS}
    assert set(descriptions) == {
        "usage_last_success",
        "profile_last_success",
        "reset_details_last_success",
        "workspace_discovery_last_success",
    }
    assert all(item.entity_registry_enabled_default is False for item in descriptions.values())
    assert all(item.device_class is SensorDeviceClass.TIMESTAMP for item in descriptions.values())
    coordinator = SimpleNamespace(
        last_update_success=False,
        sources={"usage": SourceState("error", last_success=successful)},
    )
    entity = object.__new__(CodexSourceTimestampSensor)
    entity.coordinator = coordinator
    entity.entity_description = descriptions["usage_last_success"]

    assert entity.native_value == successful
    assert entity.available is True
