# Changelog

All notable changes to this project are documented here.

## Unreleased

## 0.8.1

### Security

- Isolate authenticated HTTP sessions per account and discard cookies during setup and polling.
- Bound OpenAI response bodies before JSON parsing, including compressed responses, and keep transport errors free of response content.

### Maintenance

- Update the Windows development dependency cross-spawn from 7.0.6 to 7.1.2 and run both npm dependency audits early in CI.
- Ship the full MIT license with the installed integration and verify the license copies and third-party notices in CI.

### Documentation

- Clarify provider terms and local credential storage before authorization, backup protection and the effect of removing an account.
- Document private vulnerability reporting, safe public support requests, supported versions and the release process for immutable releases.

## 0.8.0 - 2026-11-25

- Require Home Assistant 2026.11.2 or newer. Older installations should remain on 0.7.7 until upgrading HA. Preserve existing account/entity identities and card schema 1.
- Add a public Codex service-status sensor and separate bilingual card row/notice for Codex Web, API, CLI, VS Code and Codex in ChatGPT Desktop. Share one unauthenticated poll across accounts and stop it after the last account unloads.
- Isolate status-source failures from usage, expose missing/unrecognized data as unknown, and neutralize stale or future status observations. Bound response size, disable redirects, omit credentials/cookies and honor provider retry deadlines.
- Preserve restricted users' existing account-data permissions when adding the independent public status sensor.
- Replace the old HA 2026.3.0 test snapshot under the explicitly selected minimum-version change. Update certifi to 2026.11.20 and pytest to 9.2.0, regenerate both locks and enforce strict audits for both environments without exclusions.
- Update setup-python to 7.1.0 and CodeQL to 4.39.4; incorporate the reviewed open dependency proposals and correct their lock serialization through the documented compiler.
- Add parser, transport, freshness, account lifecycle, permission and browser regression coverage; document provider-status scope, privacy and the minimum-version transition.

## 0.7.7 - 2026-11-24

- Support the built-in Home Assistant Marketplace publishing metadata with a cloud/developer-tools category. Update installation and release guidance while retaining compatibility with HACS on older Home Assistant versions.

- Exclude explicitly deactivated workspaces and workspaces inaccessible to the current session from account discovery. Read session access from the map wrapper and deactivation from the nested account; keep older responses with absent flags compatible.
- Recheck November OpenAI pricing, GPT-6.2, authentication, reset guidance and the current open-source WHAM contracts. Document automatic promotional resets and the distinction between model pricing and provider-reported usage.
- Refresh compatible frontend tooling and rebuild the bundled card. Retain TypeScript 6.0.3 because typescript-eslint 8.74.0 supports TypeScript below 6.1.
- Run the current Python test target against Home Assistant 2026.11.2 and Ruff 0.17.6. Remove the unused Home Assistant pytest harness that pinned an older runtime, and retire the test-only Pillow override now that Home Assistant pins Pillow 13.0.0. Retain the 2026.3.0 compatibility floor.

## 0.7.6 - 2026-10-25

- Rebuild the bundled card with Vite 8.3.5 and refreshed frontend tooling (vitest and coverage 5.0.5, ESLint 10.13.0, typescript-eslint 8.72.0, Playwright 1.64.1). happy-dom 21.0.4 resolves its high-severity advisory; the card's source and behavior are unchanged. TypeScript remains 6.0.3 until the parser supports 7.
- Move the current-runtime test lane to Home Assistant 2026.10.3 with harness 0.13.374 and uv 0.13.5, and refresh certifi, resolving the advisories reported by the strict Python audit.
- Override Home Assistant's exact Pillow 12.3.0 pin in the current test lock with Pillow 13.0.0, the first release without open advisories. The lock is installed with `--no-deps`, the override is documented in `requirements/README.md`, and the strict audit reports no known vulnerabilities. The minimum lane keeps its documented old dependency snapshot.
- Refresh the bug-report template placeholders and development setup instructions.

## 0.7.5 - 2026-10-12

- Ship the bundled Lit runtime's BSD license notices, explain local token storage and background polling before device authorization, and document the unresolved provider-support/terms status of the existing login and usage endpoints.
- Refresh open dashboard snapshots immediately when an account finishes setup or is removed, including removal of the last account.
- Honor device-login confirmation, the provider polling interval and the documented 15-minute code lifetime. Reject malformed device/authorization fields and token expiry values safely, with complete English/German abort messages.
- Reject overflowing reset-credit timestamp conversions safely and retain HTTP 429 retry deadlines when best-effort quota-body decoding is truncated or times out.
- Improve card text contrast, accessible quota/spending meter names, account selection and detail disclosure states, keyboard operation and touch targets. Adapt to the card's own width in desktop Sections layouts and use full-section defaults for newly added cards.
- Distinguish five-hour and weekly controls in the editor, show every account affected by a shared window switch, expose per-window budget switches and preserve customized thresholds at slider boundaries.
- Add the warning Blueprint's canonical source URL so Home Assistant can re-import updates.
- Validate the current-runtime lane against Home Assistant 2026.10.1 and refresh its reproducible Python lock. Add a strict current-environment Python vulnerability audit and patch multidict in both test environments.
- Update compatible frontend tooling and source-map-js to 1.2.2, resolving its high-severity advisory. Refresh CI action pins and retain TypeScript 6 until the parser supports its next major.
- Extend browser coverage for contrast, keyboard state and narrow desktop cards; refresh card screenshots and record current peer/OpenAI review evidence. Retain the explicitly documented, old Home Assistant compatibility lane without hiding its dependency advisories.

## 0.7.4 - 2026-10-05

- Fix multi-account cards retaining another account's limit-reached color, status or freshness warning after switching accounts. Luna Reserve availability now also follows the selected account.
- Preserve the provider's quota-exceeded reason throughout the usage cooldown instead of relabeling it as an ordinary rate limit.
- Restore card event subscriptions after dashboard detach/reattach, discard obsolete connection responses and coalesce updates received during a pending fetch.
- Handle malformed quota error codes and oversized numeric values safely, and discover newly reported main-window sensors without requiring a reload.
- Reject invalid response encoding safely and normalize relative reset times against one response observation so identical duplicate windows do not falsely conflict.
- Update the frontend development dependencies, Ruff and pinned GitHub Actions; group coupled Vitest and CodeQL updates to avoid incompatible partial upgrades.
- Include the final dependency refresh: ESLint 10.12.0, Vitest/coverage 5.0.3, Vite 8.3.2 and Ruff 0.16.10, with rebuilt card and reproducible locks.
- Regenerate both Python test locks with the CI resolver so dependency updates retain reproducible hashes and annotations.
- Recheck current OpenAI guidance, document plans without fixed usage windows and correct main-window availability documentation. Update setup/resource examples and release verification.
- Mark the hash-locked Home Assistant CI environments as development-only dependencies without changing their pinned package sets.
- Update the development-only `brace-expansion` dependency to 5.0.12 to resolve high-severity denial-of-service advisories (GHSA-qhr7-859c-m2p7, GHSA-6j4f-fj2g-mc7p) that fail the frontend `npm audit` gate.
- Validate the current-runtime lane against Home Assistant 2026.9.4 with pytest-homeassistant-custom-component 0.13.367.
- Make the README development setup match CI: a Linux/macOS virtual environment, the hash-locked test requirements and the real Home Assistant smoke tests.
- Clarify that Home Assistant 2026.3.0 is the functionally tested compatibility floor while the latest stable release is recommended for security updates.

## 0.7.3 - 2026-09-20

Maintenance and security-hardening release with no provider-schema changes.

- Validate against Home Assistant 2026.9.3 while retaining Home Assistant 2026.3.0 as the tested minimum.
- Disable redirects on every authenticated OpenAI GET request so credentials and workspace headers remain bound to the intended origin.
- Hash-lock the Python CI environments and add monthly Python dependency updates.
- Update hassfest, CodeQL, Playwright, Vitest, ESLint, happy-dom, Prettier, typescript-eslint and Vite.
- Require both CodeQL language checks on the protected branch and enable automated dependency-security updates, linear history and conversation resolution.

## 0.7.2 - 2026-09-16

Refines rate-limit and quota reporting based on a verified upstream change and OpenAI's documented account types that have no fixed 5-hour limit; no other user-facing behavior changes.

- Distinguish HTTP 429 responses caused by exhausted quota, credit balance, or an organization/project spend or usage limit from an ordinary, retryable rate limit ([openai/codex#44492](https://github.com/openai/codex/commit/102fc57e4ac485f7a669d3bc6a8994335c3fbe46)). These now surface as a new `quota_exceeded` source state instead of the generic `rate_limited` one; unrecognized or missing error bodies keep the previous behavior unchanged.
- Report the five-hour and weekly usage sensors as unavailable, instead of a misleading "Unknown", when an existing account no longer has that limit — for example ChatGPT Business Premium Seats or Enterprise/Edu workspaces on Flexible Pricing, both of which OpenAI documents as having no fixed 5-hour window. New config entries already omitted these sensors entirely; this only affects entries that already had the entity registered.
- Add regression tests covering both changes.

## 0.7.1 - 2026-09-09

Independent post-release audit of 0.7.0. Fixes two real defects and adds targeted regression coverage; no user-facing behavior changes beyond the fixes below.

- Recognize Luna Reserve by the provider's stable `base_model_inference` feature id alone, not also its display label, so a future rename of that label can no longer silently and permanently disable the fallback-available signal.
- Restore the `id`/`name` fields on each entry of the diagnostics `limits` list, which 0.7.0 had replaced with `source` instead of adding it alongside; a saved 0.6.5 diagnostics export or external tooling reading those fields would otherwise find them missing in 0.7.0.
- Add regression tests: a core usage 429 correctly gates later polling cycles, a `reset_details` 429 does not affect usage or profile polling, a core usage authentication failure raises `ConfigEntryAuthFailed`, a request timeout on any endpoint is reported as a connection error, and a token rotated during the usage fetch reaches the profile/reset_details fetches in the same cycle.

## 0.7.0 - 2026-09-09

Large consistency, resilience and dashboard update.

- Redesign the bundled English/German card with stable standard rows, neutral unknown states, configurable optional sections, source diagnostics and observed usage budgets.
- Normalize main and feature-specific blockers without marking unrelated limits exhausted; preserve ambiguous and newly discovered provider windows safely.
- Recognize OpenAI's separate Luna Reserve quota, retain its normal-model metadata on the dynamic usage sensor, and show an explicitly available fallback without treating the account as fully blocked.
- Reconcile saved-reset counts and expiry details across sources, adopt provider-reported reset dates after external resets, and keep pace/budget unknown while a new weekly date is absent.
- Isolate optional profile/reset reads, honor provider cooldowns across usage and token refresh, and expose safe source status and last-success timestamps.
- Accept reauthentication when an optional user claim appears or disappears while still rejecting a different verified user, and preserve the entry's established unique ID.
- Use Home Assistant's automatic options-flow reload without the update-listener pattern that becomes invalid in Home Assistant 2026.12.
- Add disabled-by-default usage-budget and diagnostic entities, correct Recorder metadata for aggregate statistics, and preserve existing entity identities.
- Add an optional persisted-hysteresis warning Blueprint, focused guides, upgrade notes and responsive card screenshots.
- Validate the full integration against Home Assistant 2026.3.0 and 2026.9.1 and expand frontend unit, coverage and Playwright checks.

## 0.6.5 - 2026-08-30

Hardening pass: API robustness, a frontend reconnect race, and CodeQL.

- **Guard against a malformed or malicious Codex API response crashing an
  update.** An extremely large `reset_after_seconds` value could raise an
  `OverflowError` when computing a reset timestamp; `additional_rate_limits`
  was unbounded and could grow arbitrarily large; an OAuth token response
  that wasn't a JSON object crashed with an unhandled `AttributeError`
  instead of failing cleanly. All three now fail safely instead of
  crashing.
- Disable HTTP redirects on the four OAuth POST requests (device code,
  poll, exchange, refresh), so a compromised or misbehaving endpoint can't
  silently redirect a token exchange elsewhere.
- Fix a race in the card's Home Assistant event subscription: if the
  connection changed twice in quick succession, a stale `subscribeEvents`
  resolution could overwrite the newer connection's unsubscribe handle,
  leaking the active subscription. It's now cleaned up instead.
- Add CodeQL static analysis (Python and JavaScript/TypeScript) via
  Advanced Setup, with the bundled `codex-usage-card.js` build artifact
  excluded from scanning (it vendors `lit-html`; real dependency
  vulnerabilities are already caught by Dependabot).

## 0.6.4 - 2026-08-30

Card polish, from a live-screenshot review pass over 0.6.3.

- Add an explicit "remaining" caption under the primary percentage on
  every limit row, so the big number's meaning is never ambiguous.
- Give every primary limit (5-hour and weekly) the ring treatment,
  instead of only the first one. Additional limits stay flat, so the
  ring keeps meaning "one of your primary limits," not "the single
  most prominent number on the card."
- Remove the separate blocker-note line. It duplicated the
  most-constrained-limit callout's message whenever an account was
  blocked (e.g. "Usage limit reached" immediately followed by "Codex
  usage is currently blocked by your 5 hours."); the callout alone
  already covers every blocker state with equal or better detail.
- Widen the gap and thin the border on the details-toggle chevron —
  it read as cramped/dense right next to the "Show details"/"Hide
  details" text.
- Add breathing room above each detail-group section label
  (Credits/Spending/Profile/Account/Additional limits) so they read
  as group headers instead of blending into the surrounding rows.

## 0.6.3 - 2026-08-30

Security-focused release.

- **Fix an access-control gap in the `codex_usage/card_data` websocket
  command.** It previously returned every configured account's usage,
  credit, and spend data to any authenticated Home Assistant user,
  regardless of that user's entity permissions. It now checks the
  requesting user against each account's entities and fails closed
  (excludes the account) unless the user is an admin or has explicit
  read access to all of that config entry's entities, including
  disabled ones. Only relevant to multi-user Home Assistant instances
  where a non-admin user shouldn't see another user's Codex usage.
- **Replace the diagnostics redaction blocklist with an allowlist.**
  `async_get_config_entry_diagnostics` previously redacted a fixed list
  of known-sensitive keys (tokens, account/user ID, email) and passed
  everything else through. It now includes only `expires_at` and
  `fedramp` from the config entry, and `update_interval` from options —
  any new sensitive field added to the entry in the future is excluded
  by default instead of needing to be remembered on a redaction list.
- **Pin third-party GitHub Actions in `validate.yml` to exact commit
  SHAs** (`actions/checkout`, `actions/setup-python`, `actions/setup-node`,
  `hacs/action`, `home-assistant/actions/hassfest`) instead of mutable
  tags/branches, and add an explicit `permissions: contents: read` at
  the workflow level. Standard supply-chain hardening for a public,
  HACS-distributed repository.
- Add a native color-picker swatch next to each semantic-color text
  field in the card editor, alongside the existing free-text input. The
  swatch reads/writes just the `#hex` fallback inside the existing
  `var(--codex-usage-X-color, #hex)` value, so CSS-variable/theme
  overrides keep working exactly as before; typing a value directly in
  the text field is unaffected.
- Fix a race condition in the card editor: switching Home Assistant
  connections while an account list fetch was still in flight could let
  a stale response overwrite the current account list.
- Add a singular "1 reset credit available" string, previously always
  pluralized regardless of count.

## 0.6.2 - 2026-08-30

- Replace the brand icon (`custom_components/codex_usage/brand/icon.png`,
  also shown in the README) with a new design. Still 256×256 RGBA with a
  transparent background, verified by the existing brand-icon contract
  test. No other file references the icon, so this is the only asset
  that changed.

## 0.6.1 - 2026-08-30

Small follow-up to 0.6.0, from a deeper review pass.

- Add display labels for five `openai/codex` plan values that shipped
  since the last check (`self_serve_business_prolite`, `ent26`,
  `enterprise_cbp_automation`, `edu_plus`, `edu_pro`). Unknown plans were
  never rejected — they fell back to a generic title-cased label — so
  this is cosmetic, not a fix for broken behavior.
- Add `npm audit --audit-level=high` to the `frontend` CI job and as
  `npm run audit`, so a high/critical dependency advisory now fails CI
  instead of only being checked manually before a release.
- Remove a leftover "Until a GitHub repository is configured" sentence
  from `SECURITY.md`.
- Update the bug report template's version placeholders
  (`0.1.0`/`2026.7.2` → `0.6.1`/`2026.8.3`).

## 0.6.0 - 2026-08-30

Card-focused release. The backend data model and HTTP contract are
unchanged; every change below is in the bundled dashboard card.

- Redesign the card's information hierarchy: a compact status chip
  (Healthy / Low usage remaining / Critically low usage remaining / Limit
  reached / Data unavailable), a one-line "most constrained limit" callout,
  and remaining percentage (not used) as the primary number on the 5-hour
  and weekly limits, with relative reset times ("Resets in 2h 14m") as the
  primary reset label and the absolute timestamp demoted to secondary text.
- Replace `display_mode` (`adaptive`/`compact`/`detailed`) with a single
  `compact: boolean` option plus a live "Show details"/"Hide details"
  toggle. The primary limits always render; only credits, spend,
  additional limits, account details, and profile stats live behind the
  toggle, which the viewer can expand or collapse at any time regardless
  of the configured default.
- Decouple data freshness from usage severity. An account can now show a
  healthy status chip and an independent "Data may be outdated" line at
  the same time, instead of a stale snapshot forcing the whole card into
  an ambiguous state.
- Extend `sections.<key>.visible` to accept `"auto"` (show only if the
  account actually has that data) alongside the existing boolean. Credits,
  spending, profile, and additional limits default to `"auto"`, so an
  account with no spend control or no reset credits no longer shows empty
  placeholders.
- Add two new sections: `additional_limits` (any `additional_rate_limits`
  entry, rendered with the same row treatment as the primary limits, just
  less prominent) and `account` (plan, workspace, and a truncated account
  ID — no email or full raw IDs).
- Rework the visual language to one continuous `ha-card` surface: no more
  per-item bordered/background panels for limits, credits, spend, reset
  credits, or account details. Everything is separated by spacing and
  typography instead, using a small set of CSS custom-property spacing
  tokens (`--codex-space-1` through `--codex-space-5`).
- Rename the severity thresholds from `elevated`/`critical` (60/85% used)
  to `warning`/`critical` (75/90% used), and the color palette from
  `normal`/`elevated`/`missing`/`stale` to `ok`/`warning`/`unknown`, with
  `stale` no longer a configurable color (freshness now uses one fixed,
  non-severity CSS variable).
- Remove `appearance.panel_radius`. It rounded per-item panels that no
  longer exist after the visual rework above, so it had become dead
  configuration.
- Default `compact` to `true`. A fresh install now opens on just the
  status chip, the most-constrained-limit callout, and the primary
  limits — matching the original "answer three questions immediately"
  goal of this redesign — with the details toggle one click away.
- Fix the most-constrained-limit callout naming the wrong thing when an
  account is blocked by credits or an unrecognized reason: it previously
  always said "blocked by your {limit}" even when the real blocker had
  nothing to do with a specific rate-limit window. It now has dedicated
  copy for each of the four blocker states (spend, credits, usage limit,
  unknown), matching the existing blocker-note text.
- Format spend amounts (remaining/used/limit) as USD, consistent with the
  credits copy — they previously rendered as bare numbers.
- Add subtle, uppercase section labels ("Credits", "Spending", "Profile",
  "Account") above each detail group, matching the treatment "Additional
  limits" already had. Still no borders, backgrounds, or boxes — just a
  small heading and spacing, per the single-surface design.

This is a breaking change for anyone with an existing card configuration
that sets `display_mode`, `thresholds.elevated`, `colors.normal` /
`colors.elevated` / `colors.stale` / `colors.missing`, or
`appearance.panel_radius` — those keys are no longer read. Anyone relying
on the previous expanded-by-default behavior should set `compact: false`
explicitly. Nothing else in the config schema changed.

## 0.5.4 - 2026-08-18

- Derive a limit's reset time from the backend's `reset_after_seconds` when
  the absolute `reset_at` timestamp is missing or unparsable. This applies to
  both rate-limit windows and spend controls, so a reset sensor stays
  available instead of dropping to unknown. An absolute timestamp still wins
  whenever the backend sends one.
- Update the `tests` and `integration-smoke` CI jobs to Home Assistant
  `2026.8.2`. `pytest-homeassistant-custom-component` now pins that exact
  release, which removes the split pin `0.5.3` had to carry. The
  `tests-min-version` job still proves the declared minimum `2026.3.0`.
- Let Dependabot track the `frontend` npm manifest monthly, next to the
  existing GitHub Actions updates. Major TypeScript updates are ignored while
  `typescript-eslint` only accepts TypeScript versions below `6.1.0`.
- Update compatible frontend maintenance releases: ESLint to `10.8.1`,
  `happy-dom` to `20.11.2`, `@playwright/test` to `1.62.1`,
  `typescript-eslint` to `8.67.0`, Vite to `8.2.1`, and Vitest with
  `@vitest/coverage-v8` to `4.1.11`. TypeScript stays at `6.0.2`.
- Refresh the transitive `brace-expansion` development dependency that
  arrived with ESLint `10.8.1`, clearing a high-severity denial-of-service
  advisory. The published card bundle never depended on it.
- Re-verify the HTTP contract against the official open-source Codex client
  (`openai/codex`, `rust-v0.148.0-alpha.22`). The OAuth client ID, the
  device-authorization routes, the token endpoint, and all four read-only
  ChatGPT backend endpoints are unchanged, as are the usage payload fields
  this integration reads. No contract change was required.
- Record in `api.py` that the dedicated `code_review_rate_limit` key is an
  older response shape. The current backend schema reports code review
  through `additional_rate_limits`, and the key is kept only so accounts
  still served it do not lose the limit.

Apart from the reset-time fallback, this release contains no behavior changes
to the integration or the bundled dashboard card.

## 0.5.3 - 2026-07-21

- Remove the redundant `custom_components/codex_usage/strings.json`. Home
  Assistant only loads custom-integration translations from `translations/`
  at runtime; `translations/en.json` is now the canonical key set that
  `translations/de.json` is checked against.
- Allow Prettier to accept either LF or CRLF line endings (`endOfLine:
"auto"`) so a Windows checkout with `core.autocrlf=true` no longer fails
  `format:check` locally, while all other style rules stay strict.
- Update CI to `actions/setup-python@v7` and `actions/setup-node@v7`,
  matching the already-current `actions/checkout@v7`.
- Update the `tests` CI job and the documented local dev setup to Home
  Assistant `2026.7.3`. The `integration-smoke` job stays on `2026.7.2`
  because `pytest-homeassistant-custom-component` currently pins that exact
  Home Assistant release.
- Update compatible frontend maintenance releases: `happy-dom` to `20.11.0`,
  Prettier to `3.9.6`, `typescript-eslint` to `8.65.0`, and Vite to `8.1.5`.
  TypeScript stays at `6.0.2`, since `typescript-eslint@8.65.0` only accepts
  TypeScript versions below `6.1.0`.

This release contains no behavior changes to the integration or the bundled
dashboard card.

## 0.5.2 - 2026-07-21

- Pin the multi-account aggregate-status frontend test to a fixed system
  clock instead of comparing fixture timestamps against the real wall clock,
  so the test stays deterministic regardless of when it runs. Only `Date` is
  faked; real timers are left untouched so the existing snapshot-load waits
  keep working.

This release contains no behavior changes to the integration or the bundled
dashboard card.

## 0.5.1 - 2026-07-15

- Accept the current nested workspace-discovery response and preserve the
  backend-provided account ordering during setup and reauthentication.
- Keep valid usage percentages when a window duration is missing or malformed,
  accept whole-second JSON numbers, and ignore out-of-range reset timestamps
  without interrupting the coordinator.
- Treat explicit spend-control and credit-overage signals as safe blockers and
  reject weekly pace values when the reported reset lies outside its window.
- Ensure every successful core refresh produces a fresh card snapshot event,
  even when all reported usage values are unchanged.
- Migrate exact legacy generated account titles that contained a workspace ID,
  preserve user-defined titles, and defensively remove legacy IDs from device
  and card display data.
- Fix the card documentation link, Home Assistant form labels, localized mode
  choices, single-account subtitle, hidden-limit empty state, unavailable-limit
  placeholders, locale-aware numbers, and immediate connection-error state.
- Distinguish compact, adaptive, and detailed layouts. Add safe blocker text,
  reset-credit details, richer spending values, compact profile numbers, and
  all supported profile aggregates in detailed mode.
- Clarify aggregate multi-account state and extend the visual editor with
  account inclusion, freshness, semantic colors, and per-value visibility.
- Expand contract and regression coverage for all currently known plan labels,
  nested accounts, malformed durations and timestamps, refresh freshness,
  legacy-title privacy, card modes, editor labels, and display filtering.

The release remains fully read-only. Reset-credit redemption, purchases,
workspace messages, raw backend content, and account-changing actions are not
implemented.

## 0.5.0 - 2026-07-15

- Add the bundled `custom:codex-usage-card` with adaptive, compact, and
  detailed layouts, responsive Home Assistant Sections support, semantic
  state colors, light/dark themes, keyboard focus, reduced motion, and a
  native visual editor.
- Add automatic multi-workspace aggregation and session-only account chips;
  the most urgent explicitly reported state determines the overview color.
- Replace entity-registry discovery in the card with a private, authenticated,
  token-free `codex_usage/card_data` WebSocket snapshot. Credentials, backend
  identities, email addresses, raw responses, roles, and internal messages are
  never exposed to the browser.
- Select the desired workspace during setup and preserve that selection during
  token refresh and reauthentication.
- Parse limits by reported capabilities rather than plan names. Preserve
  unknown and monthly windows, validate percentages, durations, and timestamps
  defensively, and support current and future plan labels on a best-effort
  basis.
- Treat only explicit backend denial or blocker signals as blocked; reaching
  100 percent alone no longer invents a blocked account state.
- Read optional account, profile, spending, credit, and reset-credit data on
  isolated schedules. Temporary optional endpoint failures retain the last
  successful safe values and do not interrupt usage updates.
- Keep existing entity unique IDs compatible. Missing optional values now
  remain `unknown` while the coordinator is reachable, and optional profile,
  credit, and spend detail entities start disabled for new installations.
- Restrict diagnostics to an explicit privacy-safe allowlist and remove legacy
  email and token-derived plan claims during config-entry migration.
- Remove the former Button Card and native dashboard examples; the bundled
  card requires no separate frontend repository or card dependency.
- Add frontend formatting, linting, type checking, unit tests, bundle freshness,
  and responsive browser checks to CI.

This release keeps the integration read-only. OAuth device authorization and
token refresh remain the only state-changing HTTP requests.

## 0.4.0 - 2026-07-13

- Add 11 optional, read-only aggregate profile-statistic sensors for lifetime
  and peak token activity, streaks, threads, longest turn duration, Fast mode,
  skill usage, and reasoning-effort distribution.
- Fetch aggregate profile statistics independently at most once per hour while
  preserving the configurable usage polling interval.
- Isolate optional profile-endpoint failures from rate-limit updates, retain
  the last successful profile values, and retry temporary failures after 15
  minutes.
- Extend redacted diagnostics with profile availability, last-success time,
  and an error class that contains no response or identity data.
- Update the detailed and native dashboard examples, English and German entity
  names, icons, README, troubleshooting guidance, and integration smoke test.
- Preserve compatibility with current weekly-only rate-limit responses while
  adding the newly available profile aggregates; no missing five-hour values
  are inferred or copied from the weekly window.

This is a backward-compatible feature release. Update through HACS or replace
the integration files manually, then restart Home Assistant.

## 0.3.2 - 2026-07-12

- Add compact and detailed `custom:button-card` 7.0+ examples with generic,
  single-edit entity variables, responsive layouts, and explicit handling for
  plan-specific unavailable usage, credit, and spending data.
- Display weekly pace as a signed difference from elapsed weekly time instead
  of presenting it as a second 0–100 percent usage bar.

## 0.3.1 - 2026-07-12

- Add a new neutral, brand-independent integration icon designed for clear
  display at Home Assistant icon sizes.
- Refine the README and acknowledgements for HACS publishing while preserving
  the API stability, authentication, trademark, and attribution disclosures.
- Streamline the public repository to integration, user, contributor, and
  maintenance documentation relevant to the project.
- Update GitHub Actions to current Node 24-based action releases and validate
  against Home Assistant 2026.7.2 while retaining the 2026.3.0 minimum test.
- No runtime behavior changes from 0.3.0.

## 0.3.0 - 2026-07-12

- Restore correct weekly usage reporting for the new response shape where a
  weekly-only limit is returned as `primary_window` and `secondary_window` is
  absent. Windows are now classified by their actual duration instead of their
  `primary`/`secondary` position, while existing entity IDs remain unchanged.
- Keep the five-hour entities unavailable when OpenAI does not return a
  five-hour window, rather than showing weekly data under the wrong name.
- Add a read-only sensor for available usage-limit reset credits and an
  optional binary sensor for the credit overage-limit state.
- Discover code-review limits and previously unknown main-limit durations as
  dynamic read-only sensors when OpenAI returns them, and include those limits
  in the overall "Rate limit reached" binary sensor.
- Name dynamic limit windows by duration and add regression coverage for old,
  reversed, rounded, weekly-only, malformed, and newly extended API responses.
- Update the README and example dashboard for the expanded read-only data.

## 0.2.0 - 2026-07-02

- **Privacy fix:** stop using the ChatGPT account email as the device, entity,
  and config entry name. It previously appeared in the Home Assistant UI and
  was baked into generated entity IDs (e.g.
  `sensor.codex_usage_<email>_five_hour_usage`), which persist in the recorder
  database, statistics, and automations. Names are now based on the opaque
  `account_id` only. **If you installed 0.1.0, updating alone does not remove
  the email from your existing config entry title, device name, or entity
  IDs** — Home Assistant does not recompute or rename those on a code update.
  Remove and re-add the integration (Settings → Devices & services → Codex
  Usage → ⋮ → Delete, then add it again) to get the new naming, or rename the
  affected entities/device manually.
- Lower the minimum Home Assistant requirement from 2026.6.0 to 2026.3.0, the
  first release that requires Python 3.14 (needed for this integration's
  `except X, Y:` syntax). Verified by running the full test suite against
  `homeassistant==2026.3.0`; a `tests-min-version` CI job now guards this.
- Note in README.md that this integration reuses the Codex CLI's public OAuth
  client ID and an undocumented usage endpoint, both of which OpenAI could
  change or restrict without notice.

## 0.1.0 - 2026-07-01

- Initial HACS-compatible Home Assistant integration.
- OpenAI device-code authentication and automatic token refresh.
- Five-hour, weekly, credit, spending, and dynamic additional-limit entities.
- English and German translations, diagnostics, tests, and example dashboard.
- Neutral brand artwork and explicit Home Assistant 2026.6 HACS requirement.
- Defensive handling for missing and non-finite usage values.
