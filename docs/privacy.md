# Privacy and data handling

Codex Usage is an independent community integration using backend endpoints that are not a stable public third-party API. It is not affiliated with or supported by OpenAI.

## Provider support and terms

The current device-login implementation uses the public OAuth client identifier used by the official Codex client. That identifier is public application metadata, not an API key or client secret. The integration then polls undocumented ChatGPT usage endpoints. Neither the availability of those endpoints nor the open-source Codex client establishes permission for every third-party use.

OpenAI's [Europe Terms of Use](https://openai.com/policies/eu-terms-of-use/) restrict automated data extraction. For organization accounts, review the applicable agreement, including the [OpenAI Services Agreement](https://openai.com/policies/services-agreement/) where it applies. Permission for this integration's automated polling is unresolved. Successful past requests do not establish permission. OpenAI may change, restrict or discontinue the endpoints, which can interrupt authorization or monitoring. Review the terms for your account before authorizing.

## Local credentials and data

Authorization stores access, refresh and ID tokens and account identity in the Home Assistant config entry. Your Home Assistant instance sends the required credentials directly to OpenAI to poll and refresh authorization. The project maintainer operates no central service that collects these credentials. Device login does not require copying browser cookies or entering a password into this integration. Authenticated requests and the public status check use separate sessions that discard cookies.

The integration reads account-level usage, optional profile aggregates, optional saved-reset details and workspace discovery during setup/reauthentication. Reported allowance changes cannot be assigned to a particular eligible agent surface, model, task or conversation. It does not send prompts, conversations or code; purchase credits; redeem resets; change account limits; or select notification recipients.

Usage/profile/reset caches and polling source states are memory-only. Restart clears them until a real fetch succeeds. Only successful workspace-discovery time is persisted as additional entry metadata; it does not indicate continuous account availability. HA may independently record enabled sensor states under your Recorder configuration.

Subscription metadata is read from the undocumented `/backend-api/subscriptions`
endpoint using the same account-scoped OAuth credentials, with the selected account
ID also sent as a query parameter. Only the current period's active-until timestamp
and explicit auto-renew flag are retained in memory and exposed as entities. No
payment details, invoices, or raw billing responses are retained or added to
diagnostics or the bundled card. The integration cannot change auto-renewal.

The card uses an authenticated HA WebSocket and Home Assistant entry IDs. Private account data is withheld if the viewer lacks read access to any associated private-data entity. The independent public provider-status sensor is excluded from this account-data permission gate; it contains no private account information. Payload fields are explicitly allowlisted; credential and backend account/user IDs are excluded. Dynamic limit labels are provider-supplied and rendered as text.

Diagnostics contain safe source states, configured request options, normalized status and structural counters. They omit raw responses, arbitrary error strings, unknown provider fields, credentials and backend identities. Review any additional logs/screenshots yourself before sharing; account labels shown in the UI can still be personal information.

There is no external telemetry service, separate history database or per-credit transaction ledger.

### Protect your configuration and backups

- Treat the Home Assistant configuration directory and every backup containing it as sensitive. They may contain all three tokens. Keep raw configuration files, storage files and backups out of public repositories, issues and chats.
- Use [Home Assistant's backup encryption](https://www.home-assistant.io/common-tasks/general/backups/) and restrict access to backup locations. Downloaded copies can be decrypted by Home Assistant. Check the download option before sharing or moving a copy. Store the [backup emergency kit](https://www.home-assistant.io/more-info/backup-emergency-kit/) securely and separately from the backups.
- Removing an account stops its polling and removes the active integration entry from Home Assistant. It does not revoke the tokens at OpenAI or erase existing backups or Recorder history. A restored backup may bring back the old entry and tokens. Review stored copies separately. If credentials might have been exposed, use OpenAI's account security controls or contact OpenAI Support to confirm what can be invalidated for your account.

## Support and security reports

The integration runs on your Home Assistant instance. The project receives support details only when you choose to submit them. GitHub hosts public issues and the private security-reporting form. Public issues can be read and copied by anyone. The maintainer uses voluntarily submitted details to understand, reproduce and respond to the reported problem. GitHub handles the platform and account data under its [privacy statement](https://docs.github.com/en/site-policy/privacy-policies/github-general-privacy-statement).

For an ordinary issue, share the Codex Usage and Home Assistant versions, what you expected, what happened, and the shortest steps to reproduce it. A sanitized error excerpt or the relevant fields from HA diagnostics can help. Inspect logs, diagnostics and screenshots before sharing them. Remove API keys, tokens, cookies, device codes, account and workspace identifiers, email addresses and other personal data. Keep backup and configuration exports private. Use the [private security form](https://github.com/LucaFSmart/codex-usage/security/advisories/new) for suspected vulnerabilities and use synthetic credentials for examples.

## Public service status (0.8)

The integration polls `https://status.openai.com/api/v2/components.json` once
per Home Assistant instance while Codex Usage accounts are loaded, normally
every five minutes. Requests contain no OpenAI credentials, account IDs,
conversation data or code. The endpoint receives ordinary network metadata,
such as the source IP, as with any HTTPS request.

Only five known public Codex component IDs, fixed display names and normalized
states are retained. Requests have a size limit, timeout and no redirects.
Status data is memory-only, uses local fetch time for freshness, and stops
polling when the last account unloads. Public status cannot establish why a
particular authenticated usage request failed.

The card's read-only update subscription emits empty invalidation events to
authenticated Home Assistant viewers. Actual account snapshots are separately
filtered by the existing per-account entity permissions.
