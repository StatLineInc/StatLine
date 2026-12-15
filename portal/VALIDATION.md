# rc8 validation

The rc8 cleanup replaces prior organization-specific examples with synthetic inputs and regenerates the API contract and saved engine results. Version and automatic garbage-collection policy are unchanged.

Validation in the patch preparation environment (Python 3.13):

- Portal generation: 36 API operations, 2 synthetic demonstrations, 132 scored records; direct Python, Gateway compact expansion, and StatPack output checked by the generator.
- `python portal/scripts/check-generated.py`: passed source fingerprint, OpenAPI, downloadable JSON/CSV identity and contract checks.
- `python -m pytest -q --ignore=tests/test_session.py --ignore=tests/test_rc8_dependency_versions.py`: 257 passed, 3 skipped (joint-launch tests require the built static portal).
- Wheel force-inclusion input paths and destinations checked by regression tests. Actual wheel and sdist builds remain to be verified with Hatchling and the supported release toolchain.

`httpx2` is unavailable in the validation environment, so session and dependency-version test modules were excluded. The TypeScript build, native Windows installer, deployment and live authenticated browser testing were not verified. Release acceptance requires these checks and confirmation of licensing and dataset redistribution authority.
