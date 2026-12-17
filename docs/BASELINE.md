# Initial Git baseline

Imported September 16, 2026 from the reviewed pre-Signal source snapshot captured by the production readiness audit. This import preserves the existing prototype's behavior; it does not fix the audit findings or claim the code matches a reproducibly built installer.

Selected source fingerprints before Git line-ending normalization (SHA-256):

| File | Fingerprint |
|---|---|
| app.py | 1836a302b0ba46f15bb4088929935c7d5874b09a20046cfe298d552617bebc89 |
| core.py | 1490a282d9b31009d59d31cf96da0281dee885d6f7bd7bc1d33f2b5a44407382 |
| capture.py | 6f5a003c18e5a7db7e0054184d375a04c954db4637015c8c5de1572633fcb486 |

The audits under research use the historical workspace paths and line references. Those files map to the same relative source paths at this repository root. Local evidence reports, recordings, model weights, environments and the installer were deliberately not imported. Historical verification is summarized in PROTOTYPE-VALIDATION.md and qualified by the readiness reviews.

The Signal implementation is a separate feature-branch import. Its user review is pending. Keep UI and capture-recovery changes separate until each has appropriate tests and review.
