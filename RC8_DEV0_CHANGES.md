# StatLine 4.0.0rc8.dev0

- Use orjson for project-owned Python JSON reads and writes, HTTP client payloads, gateway request/response bodies, and JSON/JSONL exports.
- Preserve UTF-8 text at CLI, text-stream and SQLite boundaries, and retain the ASCII escaping of v1 enrollment-token signatures.
- JSON is compact by default; pretty output remains two-space indented. orjson rejects malformed UTF-8 and non-standard JSON constants on input, emits null for non-finite floats, and has a 64-bit integer serialization limit.
- Keep the existing garbage-collection policy and scoring algorithms unchanged.
- Third-party internals and browser JavaScript JSON APIs are not modified.
- The Python source archive does not include the separate portal source tree.
