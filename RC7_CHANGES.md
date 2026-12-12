# StatLine 4.0.0rc7 — cleanup patch

- Remove historical partner-specific integration, datasets, reports, packaged archives and portal snapshots. Retain the general scoring models under synthetic sample identifiers with newly generated fictional input data. Former adapter identifiers and dataset paths are intentionally removed, not aliased.
- Regenerate public portal downloads and OpenAPI from the RC7 engine; distinguish synthetic inputs from observed competition data. Update corporate repository URLs and component mirror remotes.
- Replace the intended release license with the exact SIUL-O-1.0 text, preserve previous notices, and revise hosted-service terms, privacy policy, acceptable use policy, contribution assignment/license-back agreement and trademark notices. These are proposed for adoption, subject to rights and legal review. No prior grants are revoked.
- Repair the wheel force-inclusion manifest and source-distribution inputs, exclude workspaces, include canonical packs in the source release tool and support genuine `.tar.gz` archives.
- Keep package version `4.0.0rc7`, existing scoring formulas and engine implementation unchanged. Automatic cyclic garbage collection remains disabled by the existing import-time policy; custom collection strategy is deferred to RC8. This patch neither implements a collector nor claims a performance improvement. Automatic cyclic GC is process-wide; reference counting still operates, and cycles may accumulate during long-running use.

See `portal/VALIDATION.md` for the validation scope. Before publishing, verify distribution builds, supported environments, legal authority, and third-party dataset rights. Do not treat the draft notices as proof of corporate authorization.
