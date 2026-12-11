# Phase 19 evidence

- `arm64/` contains the runtime image config IDs, Trivy database metadata, full advisory reports and CycloneDX SBOMs.
- `build-before/` shows the initial builder scan, including findings in packages excluded from the runtime.
- `build-after/` contains the rescanned builders and their CycloneDX SBOMs.
- `load.json` records latency samples summarized by operation and concurrency.
- `queue.json` records one observed worker completion after delivery of two messages for the same durable slot.
- `recovery.txt` records the local encrypted restore and post-snapshot account erasure reconciliation. No credentials or participant data are in the transcript.

Image findings are advisory/package pairs. The exact target platform and scan database matter. Authorized development fixtures are synthetic. See the [engineering report](../../docs/phase19-production-engineering.md) for limitations and release gates.
