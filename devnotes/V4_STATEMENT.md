# StatLine V4 — Development Update, Release Commitments, and Architectural Roadmap

StatLine V4 represents the most substantial architectural, computational, and organizational transition in the project's history.

Our objective is to establish a stable, performant, extensible, and commercially sustainable foundation for StatLine that accommodates the needs of individual users, developers, enterprise integrations, and our parent corporation, StatLine, Inc.

This document consolidates the changes introduced throughout rc8 and RC8 development, our current architectural direction, and our commitments for the general availability of StatLine V4.

## Release Commitments

By the general availability of StatLine V4, we are committed to delivering:

- Local computational performance equal to or greater than StatLine V1 under comparable workloads.
- A standardized API, authentication, and authorization architecture.
- A unified, strictly validated, optimizing mathematical execution engine.
- A standardized serialization and data-validation architecture centered on Pydantic V2 and Pydantic Core.
- Greater architectural independence between StatLine's constituent components.
- Independent component versioning, allowing the API and Python package to advance without requiring synchronized releases.
- Proper API rate limiting, operational monitoring, and request auditing.
- A more accessible, performant, and intuitive command-line interface.
- Responsible garbage collection and runtime memory management.
- Updated project documentation and usage instructions.
- Formal adoption of the StatLine, Inc. Universal License — Open (SIUL-O-1.0), subject to separate verification and applicable compliance requirements.

### StatLine Formula Engine (SFE)

With the release of `v4.0.0rc8`, we are expanding the Abstract Syntax Tree (AST) node limit from 128 to 256 nodes per expression. The AST depth limit will remain at 24.

We are also evaluating a reduction of the maximum expression length from 2,048 to 512 characters to better align the expression length budget with existing AST constraints, encourage modular adapter development, and support efficient adapter production.

| Expression Constraint | rc7 | V4 Release |
| --- | ---: | ---: |
| AST node limit | 128 | 256 |
| AST depth limit | 24 | 24 |
| Expression length limit | 2,048 | 512 (under consideration) |

Should an expression exhaust the AST depth limit, we recommend restructuring it through balanced expression trees, where mathematically appropriate, or decomposing it into intermediate expressions. Developers should ensure that restructuring preserves intended evaluation order, numerical precision, and rounding behavior.

These constraints apply **per expression, not per adapter**. The formal definition and scope of an expression within SFE will be more clearly documented by the release of V4.

There is no aggregate expression-count limit imposed by these constraints. Adapter developers may define as many expressions as necessary, provided each individual expression satisfies the applicable structural, length, and validation requirements.

Our objective is to accommodate increasingly sophisticated mathematical models while maintaining predictable computational complexity, execution performance, numerical reproducibility, and responsible resource utilization.

## Release Schedule

| Milestone | Target |
| --- | --- |
| Pydantic Core serialization standardization | `v4.0.0rc8`(done) |
| Unified StatLine Formula Engine | `v4.0.0rc8` (done) |
| AST node limit expansion from 128 to 256 | `v4.0.0rc8` (done) |
| Expression length limit evaluation and standardization | By V4 general availability |
| Formal documentation of SFE expression constraints | By V4 general availability |
| Relate computational optimization | `v4.0.0rc8` (done) |
| Garbage collection implementation | By `v4.0.0rc8` (done) |
| Portal separation | By `v4.0.0rc9` |
| Repository architecture standardization | By `v4.0.0rc9` |
| API rate limiting and operational monitoring | By V4 general availability |
| CLI restructuring | By V4 general availability |
| `README.md` and `HOWTO.md` refresh | By V4 general availability |
| Formal adoption of SIUL-O-1.0 | By V4 general availability |
| V4 general availability | Before `v4.0.0rc11` |

These milestones represent our current development targets. Release readiness will take precedence over artificial scheduling pressures.

## Pydantic V2, Pydantic Core, and Jiter

### Architectural Direction

StatLine is moving away from direct reliance on Python's standard-library `json` implementation, `orjson`, and alternative independent JSON processing libraries for project-owned Python serialization.

The standardized architecture will instead consist of:

| Technology | Responsibility |
| --- | --- |
| Pydantic V2 | Structured data models, schema definitions, and semantic validation |
| Pydantic Core | Native data validation, JSON parsing, and serialization |
| Jiter | Rust-based JSON parsing within Pydantic Core |
| StatLine JSON codec | Centralized serialization policies, compatibility guarantees, and application-specific safeguards |

Pydantic Core provides the native foundation upon which Pydantic V2 operates. Its Rust-based implementation supports both structured validation and efficient serialization, allowing StatLine to consolidate responsibilities that would otherwise be distributed across multiple libraries.

Jiter operates within this architecture as the underlying JSON parsing implementation. JSON serialization is performed through Pydantic Core's native serializer rather than Jiter itself.

StatLine will not require a separate installation of Jiter merely to access functionality already incorporated into Pydantic Core.

### Rationale for Consolidation

Our decision to standardize around Pydantic is not exclusively based on isolated JSON parsing or serialization benchmarks.

Although standalone JSON libraries may offer advantages in particular microbenchmarks, StatLine's requirements extend beyond converting Python objects into JSON documents and vice versa.

The complete data lifecycle includes:

- Input parsing.
- Type and schema validation.
- Numerical constraint enforcement.
- Data normalization.
- Mathematical processing.
- Response construction.
- Serialization.
- Authentication and authorization.
- Storage and transport.

Optimizing one operation independently does not necessarily optimize the complete lifecycle.

Maintaining separate JSON libraries alongside Pydantic may introduce redundant processing, inconsistent numerical behavior, unnecessary object construction, additional dependency requirements, and differences in error handling.

Consolidating these responsibilities around Pydantic V2 and Pydantic Core provides a more coherent foundation for the complete StatLine data lifecycle.

### Direct Native Processing

Where appropriate, StatLine will utilize Pydantic Core directly rather than introducing unnecessary Pydantic model construction for operations that require only JSON parsing or serialization.

The principal low-level interfaces are:

- `pydantic_core.from_json()` for JSON parsing.
- `pydantic_core.to_json()` for JSON serialization.

Where structured validation is required, Pydantic V2 provides higher-level interfaces, including:

- `BaseModel.model_validate_json()`.
- `BaseModel.model_dump_json()`.
- `TypeAdapter.validate_json()`.
- `TypeAdapter.dump_json()`.

This distinction allows StatLine to use the appropriate abstraction for each operation.

Simple serialization operations should not require constructing unnecessary validation models, while externally supplied data that must satisfy a defined schema should benefit from structured validation.

Where applicable, direct JSON validation can also reduce intermediate Python object construction by avoiding an explicitly separated JSON parsing and model-validation sequence.

### Canonical Serialization Policy

StatLine maintains a centralized JSON codec within its Core architecture.

This codec establishes project-owned serialization behavior independently of the defaults exposed by the underlying library.

The intended serialization contract includes:

| Property | StatLine policy |
| --- | --- |
| Default JSON output | Compact |
| Pretty-printed output | Two-space indentation |
| Character encoding | UTF-8 |
| Binary serialization | Native bytes output |
| Text boundaries | Explicit UTF-8 conversion |
| Malformed UTF-8 input | Rejected |
| Non-standard numerical constants on input | Rejected |
| Numeric overflow to infinity on input | Rejected |
| Non-finite floating-point output | Serialized as `null` |
| Native integer serialization | Existing 64-bit output limits retained |
| Unordered native collections | Explicit normalization required |
| Deterministic key ordering | Supported where required |
| Authentication canonicalization | Existing signature compatibility retained |

Existing UTF-8 text boundaries, including CLI output, text streams, JSONL exports, and SQLite storage, will remain supported.

The ASCII escaping and deterministic byte ordering required by v1 enrollment-token signatures will also remain intact.

Serialization standardization must not invalidate existing authentication contracts merely because an alternative library produces semantically equivalent JSON with a different binary representation.

### Dependency and Compatibility Policy

Pydantic Core will serve as the canonical backend for project-owned Python JSON processing.

StatLine does not intend to maintain optional `json`, `orjson`, or alternative JSON execution backends.

The objective is to maintain one implementation, one serialization policy, and one consistent set of behavioral expectations.

This does not mean that JSON as a data-interchange format is being deprecated. JSON remains fundamental to StatLine's API, data exports, configuration interfaces, and interoperability.

Nor does this policy require modifying third-party library internals, browser-native JavaScript JSON APIs, or framework compatibility interfaces.

Standard-library exception definitions may remain necessary where required by existing Python framework contracts without constituting an alternative serialization backend.

### Performance and Future Development

Pydantic Core's native implementation creates opportunities for reducing Python-level processing overhead across the broader StatLine architecture.

Future optimization efforts may include:

- Greater use of direct JSON validation at API boundaries.
- Reuse of compiled validation schemas.
- Caching of reusable type adapters and serializers.
- Reduction of intermediate Python object construction.
- Elimination of redundant data conversions.
- More efficient handling of repeated JSON object keys.
- Closer integration between validated data structures and computational execution plans.

These opportunities will be evaluated individually against their actual performance, memory, compatibility, and maintenance implications.

We do not consider the adoption of a native Rust-backed implementation sufficient, on its own, to establish improved end-to-end performance.

Our objective is architectural efficiency rather than dependence upon any particular library's marketing or isolated benchmark results.

## Computational Performance

StatLine V4 is intended to advance the platform's architectural capabilities without sacrificing the computational performance established by previous releases.

Our commitment to V1-level performance requires appropriate historical context. V1 was considerably narrower in scope and, consequently, performed fewer computational operations. Its apparent performance advantage was not necessarily attributable to a more efficient underlying architecture.

Under comparable workloads, V1 was generally comparable to, or marginally faster than, subsequent releases. By V3, however, StatLine's computational requirements had grown beyond the architectural optimizations available to support them.

V4 directly addresses this discrepancy.

The introduction and continuous restructuring of the StatLine Formula Engine (SFE), including improvements to Relate, dependency-aware execution, compiled mathematical expressions, and broader architectural optimizations, are intended to ensure that increased computational capability does not inherently produce disproportionate performance costs.

Our local computational performance objectives have largely been achieved in development. Nevertheless, further optimization and verification remain ongoing.

Performance will be evaluated alongside:

- Mathematical correctness and numerical precision.
- Deterministic execution.
- Security and input validation.
- Compilation and execution overhead.
- Resource utilization.
- Computational complexity.
- Long-term maintainability.

Architectural advancement must not come at the expense of these foundational requirements.

## StatLine Formula Engine

### Unified Mathematical Execution

The StatLine Formula Engine is transitioning toward a single canonical mathematical compiler.

Previous implementations maintained separate strict and compatibility-oriented execution strategies. Although these approaches served distinct purposes during development, maintaining multiple mathematical execution implementations introduced unnecessary architectural complexity and inconsistent behavioral expectations.

RC8 consolidates these implementations into one strictly validated compiler.

The unified SFE retains the computational advantages of compiled execution while removing the permissive semantics associated with the historical compatibility implementation.

Validated mathematical expressions are lowered into compiler-generated Python code, compiled into executable bytecode, and retained as reusable callables.

Recursive interpretation of abstract syntax tree nodes is no longer the intended primary execution strategy.

### Compiler Optimization

The unified engine incorporates conservative mathematical and computational optimization techniques, including:

- Constant folding and propagation.
- Common subexpression elimination.
- Dependency-aware evaluation.
- Loop-invariant expression reuse.
- Execution-plan fusion.
- Compile-time mathematical function resolution.
- Elimination of redundant type checks and numeric conversions where mathematically safe.
- Reuse of compiled expressions and execution plans.
- Reduction of unnecessary allocations, dictionary lookups, and function dispatch.

These optimizations are intended to reduce computational overhead without altering the mathematical meaning of adapter-defined expressions.

StatLine will not intentionally introduce algebraic transformations that alter floating-point results, accumulation order, short-circuit behavior, numerical safeguards, or exception semantics.

The engine will continue to enforce strict expression restrictions and computational resource limits. The maximum permitted AST size has been increased from 128 to 256 nodes to accommodate more complex declarative expressions while retaining bounded execution requirements.

The engine remains independent of NumPy, Numba, and other external mathematical computation libraries.

## Relate

Relate represents a specialized mathematical execution architecture for evaluating relationships between participants, observations, or other entities within adapter-defined computational contexts.

Historically, pairwise evaluation could result in repeated computation of expressions whose values did not change across individual comparisons.

RC8 introduces dependency-aware execution to reduce this redundancy.

Expressions and intermediate variables may be classified according to their computational dependencies:

| Dependency | Evaluation scope |
| --- | --- |
| Constant | Independent of runtime participant data |
| Group | Shared across an evaluation group |
| Self | Dependent on the current participant |
| Other | Dependent on the comparison participant |
| Pairwise | Dependent on the specific comparison |

Where mathematical and execution semantics permit, invariant expressions can be evaluated once and reused across subsequent comparisons.

This allows eligible computations that would otherwise scale quadratically with the number of participants to scale linearly instead.

However, arbitrary pairwise expressions may still require quadratic computation. StatLine does not intend to restrict the expressiveness of adapter-defined formulas merely to obtain lower theoretical complexity.

Relate may also exploit provable mathematical symmetry and reusable intermediate calculations where doing so preserves exact numerical behavior.

These optimizations are intended to improve computational performance without compromising the flexibility, determinism, or mathematical correctness of the underlying system.

## Garbage Collection and Runtime Performance

StatLine disables automatic cyclic collection process-wide at import. Reference counting continues normally. RC8 schedules explicit collection after the complete scoring run and before rendering. The timing report records this work as `gc_collect`. Mapping, filtering, per-row caps, and scoring share one boundary.

Most runs collect generation 0. Every 32nd sweep collects generation 1, and every 1,024th sweep runs a full collection. These intervals are initial tuning choices. The first sweep may also visit objects created during application startup.

Concurrent scoring workers share a sweep when the last worker finishes. Earlier workers may render their results while another scorer is still active. A continuously busy service may defer collection until scoring becomes idle. Applications that explicitly re-enable automatic collection after import get that setting back when the last scoring worker exits.

Where beneficial, we will continue evaluating opportunities to leverage CPython runtime capabilities and Pydantic Core's native implementation without introducing unnecessary mathematical dependencies or interpreter-specific architectural coupling.

## API Performance and Architecture

Although substantial progress has been made toward our local computational performance objectives, we are not yet satisfied with the performance of the StatLine API.

V1 did not expose an API and therefore does not provide a direct historical benchmark for this aspect of StatLine.

API performance will instead be evaluated independently, with particular emphasis on:

- End-to-end request latency.
- Request parsing and validation.
- Serialization and response construction.
- Authentication and authorization.
- Storage operations.
- Computational throughput.
- Network transport.
- Concurrent request handling.
- Resource consumption.
- Latency consistency.

Where appropriate, we may accept limited regressions in isolated computational benchmarks if the associated architectural changes produce meaningful improvements in overall API latency, reliability, or operational efficiency.

Such trade-offs will be evaluated deliberately rather than accepted as incidental consequences of development.

The fastest isolated implementation is not necessarily the fastest complete system.

StatLine's hosted infrastructure must be evaluated according to the actual experience of consumers and developers interacting with the API rather than exclusively through internal mathematical benchmarks.

## Authentication, Authorization, and Operational Monitoring

V4 will establish a more standardized authentication and authorization flow across the StatLine ecosystem.

This includes the implementation of appropriate API rate limiting, access controls, operational monitoring, and structured request auditing.

Our operational monitoring and reporting infrastructure will distinguish between service availability, request activity, and security-relevant events.

Where appropriate, internal request logs may include:

- Request timestamps.
- Source IP addresses.
- Approximate geographic information derived from IP addresses.
- Requested operations or API resources.
- Response status and execution information.
- Relevant authentication and authorization events.

Service availability and uptime reporting will be maintained separately from detailed request auditing.

The collection, retention, protection, and use of such information will be governed by applicable privacy requirements and established organizational policies. Public operational reports will not unnecessarily disclose personally identifiable request information or authentication credentials.

These systems are intended to improve service reliability, accountability, security, and operational transparency as StatLine transitions toward a commercially operated API.

## Repository Architecture

We acknowledge the existing inconsistencies concerning references to Git submodules and subtrees across the StatLine ecosystem.

The current repository architecture is already substantially aligned with our intended structure. However, Portal presently remains integrated as a Git subtree alongside Core, App, and Gateway.

By `v4.0.0rc9`, the repository architecture will be standardized as follows:

| Component | Current integration | Target integration |
| --- | --- | --- |
| StatLine Core | Git subtree | Git subtree |
| StatLine App | Git subtree | Git subtree |
| StatLine Gateway | Git subtree | Git subtree |
| StatLine Portal | Git subtree | Git submodule |

This transition will establish a repository architecture consisting of three Git subtrees and one Git submodule, replacing the current four-subtree structure.

Portal development will remain independently maintained, with its own development lifecycle, dependencies, versioning, and release schedule.

Certain existing source files, documentation, and configuration files may reference integration structures that are not currently in effect. These inconsistencies will be reconciled as part of the repository standardization process.

The Python source distribution does not include the separate Portal source tree. This distinction will be maintained as the Portal transitions toward greater development and operational independence.

## Independent Component Versioning

StatLine Core, App, and Gateway will continue to operate under a separated versioning policy.

The advancement of one component should not inherently require a corresponding release of every other component.

In particular, the StatLine API and Python package must be capable of advancing independently, provided that their respective compatibility requirements and public contracts remain satisfied.

Portal will similarly maintain an independent development and release lifecycle.

This separation is intended to reduce unnecessary release coupling, improve maintainability, and accommodate the differing operational requirements of local computation, application development, hosted services, and web infrastructure.

The version of the primary StatLine distribution should not necessarily be interpreted as the version of every constituent component or externally exposed API contract.

## Command-Line Interface

The StatLine CLI will undergo further restructuring before V4 general availability.

As part of our performance objectives, the CLI will move away from Rich as its default rendering dependency.

Rich-based output will remain available as an optional dependency for users who prefer enhanced terminal presentation. However, computational execution and presentation rendering will be more clearly separated.

Where applicable, StatLine will distinguish between:

- Computational execution time.
- Data preparation and serialization time.
- Terminal presentation and rendering time.
- Total end-to-end command execution time.

Rich rendering overhead applies to the CLI presentation path when that renderer is enabled. It does not constitute mathematical execution overhead when using the SDK, local Python library, or API.

The CLI's command structure and interaction flow will also be reconsidered to better accommodate the standardized authorization architecture, SFE functionality, and Relate operations.

Our objective is to provide a more intuitive, predictable, and accessible entry point for consumers and developers without introducing unnecessary commands, dependencies, or operational complexity.

Presentation should remain an optional enhancement rather than a mandatory computational expense.

## Repository Branch Guide

StatLine maintains three primary development branches, each serving a distinct purpose.

| Branch | Purpose | Intended audience |
| --- | --- | --- |
| `main` | Stable, release-oriented source with expedited delivery of verified stable changes | General users and production integrations |
| `next` | Verified release candidates and near-release-candidate functionality | Early adopters, developers, and pre-release testing |
| `dev` | Active development, experimental features, and source closely aligned with ongoing local changes | Contributors and development observers |

### Main

The `main` branch is intended to provide a stable and reliable representation of StatLine, with an emphasis on verified functionality and the timely delivery of stable improvements.

### Next

The `next` branch represents verified release candidates or development states approaching release-candidate readiness.

Although additional optimizations, refinements, and architectural changes may occur, this branch is generally intended to remain suitable for pre-release evaluation and development integrations.

### Dev

The `dev` branch closely reflects active local development. Changes may be published within the same day or, during periods of intensive development, within hours if not minutes.

We strongly advise against relying on this branch for production use.

Its primary public value is providing visibility into upcoming functionality, experimental implementations, architectural direction, and features that have not yet reached public release readiness.

Changes appearing on `dev` are not necessarily commitments to future public functionality.

## Testing and Release Promotion

V4 establishes a stronger separation between active development and verified release readiness.

No release will be promoted to `next` or `main` while failing its required automated validation checks.

Performance verification, mathematical regression testing, security validation, compatibility checks, and integration testing will form part of the release promotion process.

The presence of new functionality alone does not establish release readiness.

We intend to ensure that future releases are promoted on the basis of demonstrated correctness, reliability, and performance rather than development urgency or arbitrary deadlines.

## Documentation

The project's `README.md` and `HOWTO.md` will be refreshed for V4 general availability.

These revisions will reflect the finalized V4 architecture, installation procedures, component relationships, authorization requirements, CLI functionality, SFE and Relate capabilities, serialization architecture, and applicable licensing terms.

Our objective is to ensure that the documentation accurately represents the released software rather than historical implementations or transitional development configurations.

## Licensing and Commercial Direction

By V4 general availability, StatLine intends to formally adopt the StatLine, Inc. Universal License — Open (SIUL-O-1.0), with separate verification of its implementation and applicable licensing requirements.

Use of software presently distributed under SIUL-O-1.0 is permitted in accordance with the rights, conditions, and restrictions established by the applicable license.

Previously granted rights under applicable historical licenses will remain respected.

StatLine remains committed to maintaining public accessibility to its source code, permitting inspection, auditing, and authorized use under its applicable licensing terms.

Our commercial objectives are primarily centered on the provision of hosted API services, gated access, and specialized computational capabilities.

We believe StatLine operates within a substantially underserved market, and we intend to establish a sustainable commercial presence within that market without unnecessarily restricting the accessibility of our underlying technology.

The commercialization of hosted StatLine services should not inherently require the removal of publicly accessible source code or the restriction of rights already granted under applicable licenses.

These changes reflect the broader operational, intellectual property, and commercial requirements of StatLine, Inc., the corporation that now owns and oversees the StatLine project.

## Development Beyond V4

Following V4 general availability, we anticipate a gradual transition in development priorities.

While StatLine will remain maintained and supported, a greater proportion of development resources will likely be directed toward the independent StatLine Portal, hosted infrastructure, commercial integrations, and the broader operations of StatLine, Inc.

V4 is intended to establish a sufficiently mature foundation to support this transition without requiring continuous architectural restructuring or extensive corrective releases.

Our objective is not to discontinue development following V4, but to reach a level of maturity at which further development can be deliberate, incremental, and driven by demonstrated requirements.

The broader development needs of StatLine, Inc. necessitate an architecture that can remain operationally sustainable without requiring the corporation's development resources to remain indefinitely concentrated on a single project.

## Acknowledgment of Previous Releases

We recognize that StatLine V4 has taken considerably longer to develop than originally anticipated, and we apologize for the extended development period.

We also acknowledge that the V3 API was not sufficiently stable, tested, or operationally mature at the time of its release.

Although it was functional and could potentially have continued operating, its implementation and verification did not satisfy the standards we intended to establish for StatLine.

Development pressures contributed to the premature delivery of functionality that required further refinement.

We accept responsibility for that decision.

We do not intend to repeat those circumstances with V4. The pressure to deliver immediate results will not supersede the requirement to deliver reliable, thoroughly tested, and maintainable software.

For organizational and commercial reasons, V4 must represent more than another incremental release. It must establish a foundation capable of being confidently promoted, maintained, integrated, and commercialized with minimal dependence on immediate corrective patches or subsequent architectural optimizations.

The decisions to consolidate mathematical execution, standardize data processing around Pydantic, optimize Relate, restructure the CLI, and separate Portal development all reflect this broader objective.

V4 represents our largest departure from StatLine's historical architecture and our most significant investment in its future.

We appreciate the patience of those who have followed, contributed to, or expressed interest in StatLine throughout its development.

## Release Versioning and Classification

We also acknowledge and apologize for the premature use of release-candidate (RC) designations throughout the V4 development cycle, rather than more accurately distinguishing between development, alpha, beta, and release-candidate stages.

This versioning approach was deliberate rather than accidental. Each successive release candidate represented a genuine progression from its predecessor, and the chronological ordering of these releases remains accurate. However, we recognize that not every release designated as an RC necessarily demonstrated the level of maturity, stability, or completeness conventionally associated with a release candidate.

While this approach provided continuity throughout an extensive development cycle, it did not always communicate the actual state of release readiness as precisely as it should have.

Following V4 general availability, we intend to formally review and restructure our versioning philosophy, release classifications, and promotion criteria. Future version designations should more accurately reflect the maturity, stability, intended audience, and operational readiness of the software rather than primarily indicating its position within a development sequence.

A release candidate should represent software genuinely approaching general availability, rather than merely the next significant development milestone.

This distinction will form part of StatLine's broader commitment to standardized development practices, transparent release communication, and institutional accountability.

## Looking Beyond V4 — SADE and Organizational Engagement

To conclude, we would also like to reaffirm our plans for SADE — the StatLine API Discord Extension.

Simply put, SADE is coming.

Development will follow the public release of StatLine V4. SADE will operate as an independent integration built upon the same publicly available consumer and developer API infrastructure accessible to authorized third-party developers, utilizing its own API credentials rather than privileged internal access.

This approach will allow SADE to serve both as a practical extension of StatLine and as a demonstration of what external developers and organizations can accomplish using our publicly documented API capabilities.

### Organizational and Strategic Inquiries

We welcome inquiries from organizations interested in StatLine, Inc., the StatLine platform, its computational capabilities, and potential commercial or technical applications.

Organizations interested in discussing integrations, partnerships, specialized requirements, or prospective use cases are encouraged to contact **[support@statline.dev](mailto:support@statline.dev?subject=%5BORG-INQUIRY%5D)** with the following exact designation included in the email subject:

**[ORG-INQUIRY]**

Including this designation will allow your correspondence to be categorized separately from general support inquiries, enabling us to better understand and address organizational requirements.

We are particularly interested in establishing early communication with prospective customers and integration partners. Understanding genuine operational requirements before entering the broader commercial market allows us to prioritize development around demonstrated demand rather than speculative assumptions.

Our objective is not simply to bring StatLine to market, but to bring a platform to market that addresses the actual needs of the organizations and developers it is intended to serve.

V4 establishes the foundation. What follows will be shaped by its practical applications, the requirements of its users, and the broader strategic direction of StatLine, Inc.

[Submit an organizational inquiry](mailto:support@statline.dev?subject=%5BORG-INQUIRY%5D&body=Organization%3A%0AName%3A%0APosition%3A%0AWebsite%3A%0A%0AProposed%20use%20case%3A%0A%0AAdditional%20information%3A)

### StatLine

A project of StatLine, Inc.

By the release of rc8 we're also expansing the AST Node limit from 128 to 256. AST Depth stays at 24. If for any reason you run out of depth we suggest balancing. We are exploring a 512 character limit to enforce alignment and production speed for our adapters instead of the current 2048. This works per expression, not per adapter. As long as any expression (to be more clearly defined by release) resides within those limits, you don't have much to worry about. You can have as many expressions you want per adapter.
