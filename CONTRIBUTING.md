# Contributing

1. Fork the repository and create a focused branch.
2. Use Python 3.14 for development to match CI. The tested minimum is Home Assistant 2026.11.2 (see `hacs.json`). Use the latest stable Home Assistant for security updates. The hosted smoke tests run on Ubuntu.
3. Follow the README's hash-locked development setup, then run `ruff format --check .`, `ruff check .`, the full Python suite and the real integration tests with the documented asyncio options.
4. In `frontend/`, run `npm ci`, `npm run format:check`, `npm run lint`, `npm run typecheck`, `npm run audit`, `npm test`, `npm run test:coverage`, `npm run build`, and `npm run test:visual`.
5. Never include access tokens, refresh tokens, ID tokens, device codes, cookies, or unredacted diagnostics in issues or test fixtures.
6. Explain user-visible changes in `CHANGELOG.md`.

Backend compatibility changes should remain inside `custom_components/codex_usage/api.py` whenever possible. Include sanitized response fixtures that cover old and new response shapes.

## Review security-sensitive changes

Use a separate local diff review for changes to authentication, tokens, networking, data access, stored data, dependencies, workflows or releases. This also applies to AI-assisted changes. Check for cross-account data exposure, sensitive error output, cleanup on failure and compatibility with existing entries. Add focused regression tests where behavior changes. The maintainer reviews significant changes before accepting them.

## Releasing

1. After approval to prepare a new version, update the manifest, Python `CARD_VERSION`, frontend package and lock, and visual-harness metadata together. Update version expectations, manual card resource examples, README, release notes and `CHANGELOG.md`. Set the actual supported minimum Home Assistant version in `hacs.json`.
2. Rebuild the bundled card and verify the installed folder contains the full MIT license and third-party notices. Run every Validate and CodeQL check on the final candidate. Confirm the supported Home Assistant environments and lockfile reproduction. Test installation, account setup, refresh, reauthentication, reload and removal. Record the results in the verification notes for that release.
3. After merge approval and successful candidate checks, verify the checks on the intended release commit. Prepare a GitHub **draft** for that exact commit with a new tag matching the manifest version. Review the commit, tag, release notes and pre-release status together. The Marketplace and HACS install the versioned integration folder from the repository. Review any separately attached files before publishing.
4. Publish only after explicit release approval. A published [immutable release](https://docs.github.com/en/code-security/concepts/supply-chain-security/immutable-releases) locks the tag and any attached assets. Confirm the published tag points to the verified commit and check the GitHub release attestation. The catalog picks up the published release on its normal refresh schedule.
5. For a beta, mark the draft as a pre-release and verify how the supported installer presents it. For a hotfix, publish a new version after approval. Keep previous versions available for users who must temporarily select an older compatible release. Release notes can still be corrected after publication. Keep the published version tags in place. [Marketplace release guide](https://contributors.home-assistant.io/marketplace/guides/releases/)
