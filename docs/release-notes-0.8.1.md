# Codex Usage 0.8.1

**Requires Home Assistant 2026.11.2 or newer.** Codex Usage 0.7.7 remains the
compatibility release for Home Assistant 2026.3.0 through 2026.11.1.
Restart Home Assistant after updating and refresh your dashboard browser.
For manually managed dashboard resources, use
`/codex_usage/frontend/codex-usage-card.js?v=0.8.1`.
Upgrading from 0.8.0 preserves existing accounts, entity IDs and card schema 1.
See the [upgrade guide](upgrading-to-0.8.md).

## Security

- Give each account its own authenticated HTTP session and discard cookies
  during setup and polling. Close account sessions when setup fails or the
  account unloads.
- Limit OpenAI response sizes before JSON decoding, including compressed
  responses, and omit response contents from transport errors. Keep the existing
  rate-limit retry handling.

## Maintenance

- Update the Windows development dependency cross-spawn from 7.0.6 to 7.1.2
  and run both npm dependency audits early in CI.
- Include the full MIT license in the installed integration. CI checks the
  license copy and the presence of the bundled third-party notices.

## Documentation

- Explain local credential storage and the provider terms during authorization.
  Expand the guidance on protecting Home Assistant backups and explain what
  happens when an account is removed.
- Document private vulnerability reporting and supported versions. Update
  public issue forms to request only relevant information and make the ChatGPT
  plan optional.
- Document the review and publication steps for immutable GitHub releases.

Codex Usage is an independent community project. The existing Codex device
login and undocumented ChatGPT usage endpoints are still used. OpenAI may
change or restrict access, and permission for automated polling remains
unresolved. Review the [provider terms](privacy.md#provider-support-and-terms)
before authorizing.
