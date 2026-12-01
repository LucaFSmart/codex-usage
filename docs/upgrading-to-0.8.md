# Upgrading to Codex Usage 0.8

**Upgrade Home Assistant to 2026.11.2 or newer before installing Codex Usage 0.8.x.**
Older Home Assistant installations should remain on Codex Usage 0.7.7. The
Marketplace uses the minimum in `hacs.json` to select compatible versions.
An upgrade from 0.8.0 to 0.8.1 preserves accounts, entity IDs and card schema 1.
Your existing credentials continue to be used.

After installing, restart Home Assistant and refresh your dashboard browser.
The integration and card ship together. If dashboard resources are managed
manually, update the URL to `/codex_usage/frontend/codex-usage-card.js?v=0.8.1`.
Recorder history follows your HA settings.

Version 0.8.0 added a public provider-status sensor per account. The card displays
public Codex service status separately from your account's
usage and connection state. Allow HTTPS to `status.openai.com` to receive it.
If that public endpoint is unavailable, usage monitoring continues normally.
See the release notes for [0.8.1](release-notes-0.8.1.md) and [0.8.0](release-notes-0.8.md).
