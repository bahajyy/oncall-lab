# Decisions

Each entry records a decision, the alternatives weighed, and the reason. Newest last.

| # | Decision | Alternatives weighed | Reason |
| --- | --- | --- | --- |
| 1 | Build a custom online shop | OpenTelemetry Demo | Full control over code paths, telemetry and failure points |
| 2 | Python FastAPI services plus one Java Spring service (payments) | All Python | Adds JVM-specific failure modes (memory, garbage collection, HTTP client timeouts) |
| 3 | Redis as a cache, and the start of a cascade failure | Redis as a distraction only | One messy, multi-step failure makes the test less artificial |
| 4 | RabbitMQ as the queue | Redis Streams | Built-in Prometheus metrics and end-to-end traces. Cache and queue fail separately. |
| 5 | k3d (local Kubernetes) | Docker Compose | The agent needs Kubernetes events and rollout history |
| 6 | Build layer by layer, with a scripted check after each layer | Vertical slices, one failure at a time | Each layer is verified before the next one builds on it |
| 7 | Answer keys outside the cluster and the repo. Failures injected without labels. Alerts describe only what users feel. | Cause-named alerts, keys in the cluster | Stops the answer leaking to the agent |
| 8 | Fixed-format report, exact-match scoring, 5 runs per failure | Free-text report with an AI judge | A trustworthy baseline that costs little |
| 9 | The agent loop uses no agent framework | Agent framework | Full control over the loop, prompts and tool calls; later phases attach at two seams |
| 10 | Shop uses kustomize, and third-party software uses Helm with pinned versions | Helm for everything | kustomize is built into kubectl, and hash-named ConfigMaps make every config change a rollout with history |
| 11 | Colima as the container runtime | Docker Desktop, OrbStack | Open source and command-line only |
| 12 | k3d cluster with 1 server and 1 agent node, Traefik disabled | Single node, more agent nodes | Room to schedule across nodes within a single host's memory budget |
| 13 | Native Apple Silicon toolchain: Homebrew in `/opt/homebrew`, Colima VM with `--arch aarch64 --vm-type vz`, 6 CPUs, 8 GB memory, 60 GB disk | Intel Homebrew under Rosetta | Emulating an Intel VM would make the cluster slow and noisy. 8 GB leaves headroom for the host OS on a 16 GB machine. |
| 14 | Third-party images: `postgres:17-alpine`, `redis:7.4-alpine`, `rabbitmq:4.1-management-alpine`, `ghcr.io/shopify/toxiproxy:2.12.0`; Spring Boot 4.2.1 with Gradle 9.9.4 for payments | Spring Boot 3.5 | Pinned tags keep runs comparable. Boot 3.5 is past open-source support. |
