"""Repository metadata and translation consistency tests."""

import json
import re
from pathlib import Path
from typing import Any

from PIL import Image

from custom_components.codex_usage.api import USER_AGENT
from custom_components.codex_usage.binary_sensor import BINARY_SENSORS
from custom_components.codex_usage.const import CARD_VERSION
from custom_components.codex_usage.diagnostic_sensor import SOURCE_TIMESTAMP_SENSORS
from custom_components.codex_usage.sensor import PROFILE_SENSORS, PROVIDER_STATUS_SENSOR, SENSORS

ROOT = Path(__file__).parents[1]
COMPONENT = ROOT / "custom_components" / "codex_usage"


def _load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _leaf_paths(value: Any, prefix: tuple[str, ...] = ()) -> set[tuple[str, ...]]:
    if not isinstance(value, dict):
        return {prefix}
    return {path for key, child in value.items() for path in _leaf_paths(child, (*prefix, key))}


def test_translations_match_canonical_strings() -> None:
    canonical = _load_json(COMPONENT / "strings.json")
    english = _load_json(COMPONENT / "translations" / "en.json")
    assert canonical == english
    for path in (COMPONENT / "translations").glob("*.json"):
        translated = _load_json(path)
        assert _leaf_paths(translated) == _leaf_paths(canonical), path.name
        for keys in _leaf_paths(canonical):
            source, target = canonical, translated
            for key in keys:
                source, target = source[key], target[key]
            assert set(re.findall(r"\{[^{}]+\}", source)) == set(
                re.findall(r"\{[^{}]+\}", target)
            ), (path.name, keys)


def test_entity_icons_cover_static_entities() -> None:
    icons = _load_json(COMPONENT / "icons.json")["entity"]

    assert set(icons["sensor"]) == {
        item.translation_key
        for item in (*SENSORS, *PROFILE_SENSORS, *SOURCE_TIMESTAMP_SENSORS, PROVIDER_STATUS_SENSOR)
    }
    assert set(icons["binary_sensor"]) == {item.translation_key for item in BINARY_SENSORS}


def test_hacs_and_manifest_metadata() -> None:
    manifest = _load_json(COMPONENT / "manifest.json")
    hacs = _load_json(ROOT / "hacs.json")

    assert manifest["domain"] == "codex_usage"
    assert manifest["config_flow"] is True
    assert manifest["iot_class"] == "cloud_polling"
    assert manifest["requirements"] == []
    frontend_package = _load_json(ROOT / "frontend" / "package.json")
    frontend_lock = _load_json(ROOT / "frontend" / "package-lock.json")

    assert manifest["version"] == "0.8.1"
    assert CARD_VERSION == manifest["version"]
    assert frontend_package["version"] == manifest["version"]
    assert frontend_lock["version"] == manifest["version"]
    assert frontend_lock["packages"][""]["version"] == manifest["version"]
    assert USER_AGENT == f"HomeAssistant-CodexUsage/{manifest['version']}"
    assert hacs["homeassistant"] == "2026.11.2"
    assert set(hacs) == {"homeassistant", "name"}


def test_python_ci_locks_are_development_scoped() -> None:
    for environment in ("latest", "minimum"):
        requirement_dir = ROOT / "requirements" / environment
        input_files = list(requirement_dir.glob("*.in"))
        lock_files = list(requirement_dir.glob("*.txt"))

        assert len(input_files) == 1
        assert len(lock_files) == 1
        assert any(marker in input_files[0].name for marker in ("dev", "test"))
        assert any(marker in lock_files[0].name for marker in ("dev", "test"))


def test_lock_reproduction_seeds_the_pinned_outputs() -> None:
    workflow = (ROOT / ".github" / "workflows" / "validate.yml").read_text(encoding="utf-8")

    for environment in ("latest", "minimum"):
        lock_path = f"requirements/{environment}/test-requirements.txt"
        assert f'cp {lock_path} "${{RUNNER_TEMP}}/lock-check/{lock_path}"' in workflow


def test_brand_icon_contract() -> None:
    with Image.open(COMPONENT / "brand" / "icon.png") as icon:
        assert icon.size == (256, 256)
        assert icon.mode == "RGBA"
        assert icon.getchannel("A").getpixel((0, 0)) == 0
