# Security policy

Use GitHub's [private vulnerability report form](https://github.com/LucaFSmart/codex-usage/security/advisories/new) for suspected security issues. Sign in to GitHub or open the repository's **Security → Advisories → Report a vulnerability** page. Include affected Codex Usage and Home Assistant versions, the impact and steps with synthetic data. Keep API keys, tokens, cookies, device codes, account or workspace IDs, personal information and unredacted diagnostics out of reports, including private ones.

For other problems, use the [public issue tracker](https://github.com/LucaFSmart/codex-usage/issues) and follow the [guidance on what to share](docs/privacy.md#support-and-security-reports).

## Supported versions

| Codex Usage | Home Assistant | Maintenance |
| --- | --- | --- |
| 0.8.x | 2026.11.2 or newer | Current stable line, maintained as time permits. |
| 0.7.7 | 2026.3.0–2026.11.1 | Compatibility release for installations that cannot yet run 0.8.x. Selected fixes may be backported case by case. |
| Earlier versions | See each release | No regular maintenance. |

Use the latest compatible project release and keep Home Assistant itself current where possible.

## Automated checks

This repository runs CodeQL on every push and pull request and on a weekly schedule. Dependabot checks GitHub Actions, Python, and frontend npm dependencies monthly, while GitHub dependency alerts and automated security-update pull requests cover known vulnerable dependencies when the pinned Home Assistant environment can resolve a patched version.

Codex Usage declares no additional Python packages in its Home Assistant manifest. The hash-locked files under `requirements/` are development-only CI environments, not packages shipped by this integration. The minimum-version lock is a compatibility snapshot and may inherit advisories from an older Home Assistant release; it is not a deployment recommendation. Home Assistant only accepts security reports for its [latest stable release](https://www.home-assistant.io/security/), so users should keep Home Assistant current.

OpenAI account or billing incidents must be reported to OpenAI. This community integration cannot revoke or recover OpenAI accounts.

