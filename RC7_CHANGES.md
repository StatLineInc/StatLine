# StatLine 4.0.0rc7 — Cleanup Patch

- Remove historical partner-specific integrations, datasets, reports, packaged archives, and portal snapshots. Retain the general scoring models under synthetic sample identifiers using newly generated fictional input data. Former adapter identifiers and dataset paths are intentionally removed rather than aliased.
- Regenerate public portal downloads and the OpenAPI specification from the RC7 engine. Distinguish synthetic inputs from observed competition data. Update corporate repository URLs and component mirror remotes.
- Adopt SIUL-O-1.0 as the intended release license, preserve previously granted rights, and revise the Terms of Service, Privacy Policy, Acceptable Use Policy, Contributor License Agreement, and trademark notices, subject to corporate authorization and applicable relicensing authority.
- Repair the wheel force-inclusion manifest and source-distribution configuration, exclude development workspaces, include canonical StatPacks in source releases, and support genuine `.tar.gz` archives.
- Retain package version `4.0.0rc7` without modifying the existing scoring formulas or engine implementation.

## Garbage Collection and Runtime Performance

Automatic cyclic garbage collection remains disabled by default as a temporary mitigation for latency spikes observed during scoring operations in RC6.

Internal observations identified garbage collection interruptions of approximately 100 milliseconds during scoring workloads ordinarily completing within 20–30 milliseconds. These observations motivated the temporary RC7 policy and do not constitute a generalized performance guarantee.

Python's reference-counting mechanism remains operational. However, disabling automatic cyclic garbage collection affects the entire Python process and may result in cyclic objects accumulating during extended runtime sessions.

Developers requiring automatic cyclic garbage collection may set `_DISABLE_AUTOMATIC_GC` to `False` in `statline/__init__.py` before running StatLine, provided automatic collection has not been independently disabled elsewhere.

A custom garbage collection management strategy is under evaluation for RC8, with the objective of reducing collection-related interruptions during latency-sensitive scoring operations while maintaining responsible memory management.

## Validation and Release Readiness

See `portal/VALIDATION.md` for the validation scope. Before publication, verify distribution builds, supported runtime environments, applicable relicensing authority, and third-party dataset redistribution rights.
