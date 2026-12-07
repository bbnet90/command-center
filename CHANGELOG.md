# Changelog

## Unreleased

- Verify downloaded catalogs with an Ed25519 signature, a sequence number (no rollback) and an expiry date. Add `tools/catalog_sign.py` for the maintainer and a `cryptography` dependency. Downloads are rejected until a public key is added to `signing.py`.
- Update the bundled Todo panel to v1.1.0 and share its task list with standalone Todo.

## 0.2.0

- Display Python and command panels together. Explicit panel actions hand the terminal to a local program.
- Retain the last successful snapshot after a failed refresh. Show local update times, responsive help and optional automatic refresh.
- Exit the dashboard with blocked workers and confirm quitting during package operations.
- Add offline diagnostics, Turkish command help, version reporting and installed-wheel CI checks.
