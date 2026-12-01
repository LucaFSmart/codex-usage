# Codex Usage for Home Assistant

<img src="custom_components/codex_usage/brand/icon.png" alt="Codex Usage icon" width="128">

[![Marketplace](https://img.shields.io/badge/Marketplace-Listed-41BDF5.svg)](https://contributors.home-assistant.io/marketplace/)
[![Validate](https://github.com/LucaFSmart/codex-usage/actions/workflows/validate.yml/badge.svg)](https://github.com/LucaFSmart/codex-usage/actions/workflows/validate.yml)
[![GitHub Release](https://img.shields.io/github/v/release/LucaFSmart/codex-usage)](https://github.com/LucaFSmart/codex-usage/releases)
[![License](https://img.shields.io/github/license/LucaFSmart/codex-usage)](LICENSE)

Codex Usage is a read-only Home Assistant integration for reported Codex and other eligible agentic allowances included with ChatGPT plans. It monitors reported usage windows, reset times, feature restrictions and optional account data, and includes an English/German dashboard card. [ChatGPT Work and Codex share usage](https://learn.chatgpt.com/docs/pricing); other eligible agentic features can share the allowance when their pricing takes effect. Eligibility depends on the plan and workspace. A change cannot be attributed to a particular app, model, task or conversation.

> [!IMPORTANT]
> Codex Usage is a free, noncommercial open-source hobby project and an unofficial Home Assistant integration independent of OpenAI. Use is optional. The integration uses undocumented ChatGPT usage endpoints that OpenAI can change, restrict or discontinue. Availability and correct operation depend on those endpoints. The software is provided as is under the [MIT license](LICENSE). See the [provider terms and data handling](docs/privacy.md#provider-support-and-terms).

![Codex Usage card overview](docs/images/card-overview-en.png)

## What it provides

- OpenAI device-code login without passwords, copied cookies or API keys
- Multiple accounts/workspaces with stable Home Assistant entity identities
- Reported five-hour, weekly and additional eligible-agent windows without a hard-coded plan matrix
- Public Codex service status in a separate sensor and dashboard notice
- Luna Reserve quota metadata when OpenAI reports the separate `base_model_inference` bucket
- Consistent unknown, zero, stale, blocked and optional-source behavior
- Saved-reset counts and reconciled expiry details, including banked-reset date changes
- Provider cooldown handling for HTTP 429 and 503, token refresh and reauthentication
- Optional credit, spend, profile and polling-source diagnostics
- Disabled-by-default usage budgets in percentage points per hour
- A configurable bilingual card with standard rows, neutral placeholders and optional source details
- An optional warning Blueprint with persisted hysteresis

The integration never purchases credits, redeems resets, changes limits, sends prompts or selects notification recipients.

## Requirements

- Home Assistant 2026.11.2 or newer; use the [latest stable Home Assistant release](https://www.home-assistant.io/security/) for security updates
- A ChatGPT account or workspace with Codex access
- Device-code login enabled by the account or workspace administrator
- Outbound HTTPS to `auth.openai.com` and `chatgpt.com`; `status.openai.com` supplies public Codex service status

OpenAI Platform API keys and API billing are a separate product.

Not every plan has a fixed five-hour window. OpenAI currently documents Pro plans without that limit and Enterprise/Edu flexible pricing without fixed rate limits. The integration follows reported windows rather than inferring them from the plan name. See [OpenAI pricing](https://learn.chatgpt.com/docs/pricing).

## Installation

[![Open your Home Assistant instance and open a repository inside HACS.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=LucaFSmart&repository=codex-usage&category=integration)

On Home Assistant 2026.11 or newer, open **Settings → Marketplace**, find **Codex Usage** under Integrations and install it. On older supported releases, use HACS. Codex Usage is already in the shared default catalog. The installation button above works with both. After an update, restart Home Assistant and refresh the dashboard browser. Then add the integration under **Settings → Devices & services** and follow the device-code flow. Add another config entry for another account or workspace.

See [installation and setup](docs/installation.md) for Marketplace, manual installation, authorization, polling and YAML-managed resources.

## Dashboard card

The integration registers the bundled card automatically for storage-managed dashboards. Select **Codex Usage Card** from the card picker, or add:

```yaml
type: custom:codex-usage-card
```

Standard five-hour and weekly positions stay visible during temporary data loss and show an em dash. Optional sections use Automatic, Always show or Hide; source details are hidden by default. Entity enablement and optional endpoint polling remain separate controls.

```yaml
type: custom:codex-usage-card
account_mode: auto
compact: true
sections:
  limits: { visible: true, values: {} }
  additional_limits: { visible: "auto", values: {} }
  resets: { visible: "auto", values: {} }
  credits: { visible: "auto", values: {} }
  spending: { visible: "auto", values: {} }
  profile: { visible: "auto", values: {} }
  budget: { visible: "auto", values: {} }
  sources: { visible: false, values: {} }
```

Read the [complete card guide](docs/card.md) for account selection, individual values, thresholds, appearance, stale data and budget interpretation.

<details>
<summary>Expanded card</summary>

![Expanded Codex Usage card](docs/images/card-details-en.png)

</details>

## Entities and behavior

Core plan, usage, remaining, reset, pace, available-reset and blocker entities are enabled when their corresponding main windows exist. Credits, spend control, profile aggregates, budgets and source timestamps are disabled by default. Additional feature-window entities are discovered from provider data and retain their identities if the feature later disappears.

Unknown is never converted to zero. A named feature restriction remains visible without making unrelated healthy windows look exhausted. Optional profile/reset errors retain healthy main usage. Budget is a planning rate in percentage points per hour or day, calculated from one successful observation and hidden when stale or invalid.

For selected eligible accounts, OpenAI may report Luna Reserve as a separate additional allowance after regular usage is exhausted. The integration labels the `gpt-reserve` quota as **Luna Reserve**, preserves its associated `normal_model_slug` on the dynamic usage sensor, and distinguishes an available fallback from a fully exhausted state in the card. Absence of this bucket does not prove that an account is ineligible. Codex Usage remains a passive monitor and does not advertise the client capability that authorizes an app to switch models automatically.

Purchased instant resets and saved banked resets are separate provider features. OpenAI documents that a purchased reset's new weekly period starts with the first subsequent Work or Codex request. Codex Usage never derives that start from purchase or redemption time: reset, pace and budget values remain unknown until the provider reports a valid reset date.

See the [entity reference](docs/entities.md) for every key, unit, state class, default and absence rule.

## Usage warnings

The optional [warning Blueprint](blueprints/automation/codex_usage/usage_warning.yaml) runs a user-selected action when consumed usage crosses a threshold and uses a dedicated Toggle helper to avoid repeat notifications until usage recovers. It is imported and configured separately. See [warning setup and failure behavior](docs/automations.md).

## Data sources and privacy

The integration reads the authenticated usage source plus optional profile and saved-reset details. A separate shared poll reads the public Codex components from [OpenAI Status](https://status.openai.com/) without credentials or account identifiers. These account-level observations do not identify which eligible agent surface, model or task consumed the allowance. Workspace discovery runs during setup and reauthentication. Usage defaults to a five-minute interval; optional sources default to hourly. Provider retry deadlines take priority over configured and manual refreshes.

Tokens are stored in Home Assistant config entries. Card and diagnostic payloads use explicit allowlists and exclude credentials, backend account/user IDs, raw responses and arbitrary error text. See [privacy and data handling](docs/privacy.md) and [security reporting](SECURITY.md).

## Upgrade and support

Version **0.8.0** adds an independent public Codex status sensor and card notice. It requires **Home Assistant 2026.11.2 or newer**; **0.7.7** is the compatibility release for Home Assistant **2026.3.0 through 2026.11.1**. See the [security policy](SECURITY.md#supported-versions) for maintenance status. The minimum was advanced explicitly to retire the old development dependency snapshot and its unresolved advisories. Both current and minimum test environments are audited in CI. Existing accounts, entity identities and card schema 1 are preserved. See the [0.8 release notes](docs/release-notes-0.8.md), [upgrade guide](docs/upgrading-to-0.8.md) and [verification record](docs/verification-0.8.md).

- [0.7 release notes](docs/release-notes-0.7.md)
- [Upgrading to 0.7](docs/upgrading-to-0.7.md)
- [Troubleshooting](docs/troubleshooting.md)
- [0.7 verification record](docs/verification-0.7.md)
- [OpenAI documentation review, October 2026](docs/research/2026-10-04-openai-documentation-recheck.md)
- [OpenAI documentation and compatibility review, November 2026](docs/research/2026-11-24-openai-documentation-recheck.md)
- [Complete maintenance and card review, October 12](docs/research/2026-10-12-maintenance-and-card-review.md)
- [Changelog](CHANGELOG.md)

Diagnostics are available from **Settings → Devices & services → Codex Usage** and omit credentials and backend identities. Report ordinary defects through the [issue tracker](https://github.com/LucaFSmart/codex-usage/issues) after [checking what to share](docs/privacy.md#support-and-security-reports). Use the [private reporting form](https://github.com/LucaFSmart/codex-usage/security/advisories/new) for suspected vulnerabilities.

## Development

```bash
python3.14 -m venv .venv
source .venv/bin/activate
pip install --require-hashes --no-deps -r requirements/latest/test-requirements.txt
ruff format --check .
ruff check .
pytest -o asyncio_mode=auto -o asyncio_default_fixture_loop_scope=function
pytest tests_integration -o asyncio_mode=auto -o asyncio_default_fixture_loop_scope=function

cd frontend
npm ci
npm run format:check
npm run lint
npm run typecheck
npm run audit
npm test
npm run test:coverage
npm run check:bundle
npm run test:visual
```

CI installs the development-only, hash-locked Linux environments in `requirements/latest/test-requirements.txt` and `requirements/minimum/test-requirements.txt`, verifies that both locks reproduce exactly, then repeats the Python runtime suite on the declared minimum Home Assistant version. Their `test` filenames let GitHub classify them as development dependencies rather than shipped runtime packages. Dependabot checks both environments monthly but deliberately leaves the supported Home Assistant floor unchanged until a compatibility review advances it. The built JavaScript is committed under `custom_components/codex_usage/frontend`, so Marketplace/HACS installs integration and card together. See [CONTRIBUTING.md](CONTRIBUTING.md).

MIT License. See [LICENSE](LICENSE), [ACKNOWLEDGEMENTS.md](ACKNOWLEDGEMENTS.md) and the bundled card's [third-party notices](custom_components/codex_usage/THIRD_PARTY_NOTICES.md).
