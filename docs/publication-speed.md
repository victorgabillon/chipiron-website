# Website iteration and publication time

Keep the current single-service architecture for now. Use the local preview for
the editing loop, then improve dependency and Docker-layer reuse in the existing
pipeline. Do not remove the exact-image or real API/browser gates to meet a time
target. A two-minute publication is a useful target, **not demonstrated by the
current pipeline**. No architecture, authentication or deployment changes are
implemented by this assessment.

## Observed baseline, 29 December 2026

GitHub job/step timestamps, existing build logs and Cloud Run revision conditions
give these measurements. They exclude queue time and human review:

| Stage | Measured duration | Evidence and limits |
| --- | ---: | --- |
| PR consumer job | 263 s; correction 300 s | Runs [52620327842](https://github.com/victorgabillon/chipiron-website/actions/runs/52620327842), [52625865102](https://github.com/victorgabillon/chipiron-website/actions/runs/52625865102) |
| Main consumer job | 435 s; correction 479 s | Runs [52621165982](https://github.com/victorgabillon/chipiron-website/actions/runs/52621165982), [52626810660](https://github.com/victorgabillon/chipiron-website/actions/runs/52626810660) |
| Host dependency download/install/verification | 105–122 s | Combined step; original main download completed about 29 s after step start, installation about 85 s later. These include pip overhead. |
| Rules, HTTP and engine regressions | 9–11 s | Existing focused selection, not the upstream scientific suite |
| Installed wheel, assets and real engine | 3–4 s | Existing isolated installed check |
| Browser checks | 13–24 s | Deterministic fixtures; not real engine timing |
| Docker build plus real container check | 105–125 s | Original main: dependency install layer 78.4 s, image export 17.1 s, subsequent container check about 13 s |
| Save, gzip and archive verification | 147–168 s | Combined step, not a pure compression measurement; original archive 938,294,601 bytes |
| Main image artifact upload | 9–10 s | Separate small evidence upload 1–2 s |
| Preview download/archive verification | 50 s | Existing image retrieval plus verification; transfer and decompression were not separately instrumented |
| Preview publication/control/probes | 184 s | Combined load, registry publication, revision/tag control and real qualification; no separate registry-transfer timing was recorded |
| Successful preview job | 258 s | [52628931909](https://github.com/victorgabillon/chipiron-website/actions/runs/52628931909), reused the original main image |
| Cloud Run import | 150.36 s first attempt; about 8.40 s for the same digest on the deliberate second attempt | First attempt exceeded the old 120 s client wait; its recovery is preserved. The successful revision's creation-to-ContainerReady interval is 8.40 s, not a clean new-image benchmark. |
| Production promotion | 53 s total; operation/probes 28 s | [52630020346](https://github.com/victorgabillon/chipiron-website/actions/runs/52630020346), promotes the already qualified digest |

The original main build, successful preview and promotion total **12 min 26 s**;
including its PR job gives **16 min 49 s**, before queues and manual review.
The failed preview and timeout correction add time beyond that successful path.
The local workflow observed template/CSS/JavaScript/artwork reloads in
**639–700 ms** on this machine, with an installed browser isolated from outbound
networking. Desktop 1280 px and mobile 360 px Play/Learn checks used labelled
simulation. These are editing measurements, not public response-time promises.

Cloud Run imports a container at deployment and keeps its copy while a serving
revision uses it. The repeated-digest observation therefore cannot establish a
bound for future distinct images. [Cloud Run deployment documentation](https://docs.cloud.google.com/run/docs/deploying)

## Options

| Option | Speed opportunity and cost | Contract, security, cache and rollback |
| --- | --- | --- |
| **1. Monolith with caching and selective qualification — recommended first** | Cache hash-verified wheels and the dependency Docker layer. Target the repeated 105–122 s host setup and 78.4 s container installation before the 9–24 s functional checks. Wheel caching alone does not remove installation. Archive save/gzip/verification remains a measured bottleneck. Same runtime cost; CI cache storage/transfer is an added cost to measure. | Keep one service, same-origin API, permanent URL and single digest rollback. Key caches by Python/platform/base digest, locks and build recipe; verify restored wheel hashes. Cache is an optimization, never qualification. A copy-only lane must prove unchanged engine/model/rules/API inputs and still render both pages, check packaged assets, browser behavior and both real API replies against the final image. Current evidence rules must be deliberately extended and tested before any checks are skipped. |
| **2. Pinned, authenticated engine base image plus a small presentation layer** | Qualify the expensive dependency/model base when its inputs change; copy templates/assets into a small child layer for ordinary edits. This can remove repeated dependency installation if checks also reuse an approved compatible environment. Base pull, final image export, archive and Cloud Run import still cost time; a small changed layer does not make the full exported archive small. More registry storage and another maintained artifact. | Still one deployed service and unchanged browser/API contract. Pin the base by digest, preserve model/wheel manifests and test the final child image. Registry authentication belongs only in trusted CI/release jobs, with short-lived existing credentials; never in a browser, Docker layer or local preview. Base invalidation requires full qualification. Roll back the complete child digest, not a floating base tag. No new runtime IAM boundary is needed for an image base. |
| **3. Static frontend plus Cloud Run API in this repository** | Content releases can avoid the engine-image pipeline entirely. This is the strongest structural route toward two-minute content publication, but it is unmeasured and requires a hosting/routing decision. Extra frontend delivery, cache and possibly proxy costs; two release paths to maintain. | Requires an explicit versioned API/capability manifest for supported games/budgets, errors and evidence schema. Static clients cannot hold a service-account credential. A public API needs deliberate origin/abuse controls; a private engine needs a server-side authenticated caller. Use immutable content hashes plus a revalidated entry document and record the frontend version/API digest pair for rollback. The current service's permanent `run.app` URL can remain the API; keeping that exact URL as the website entry requires serving/proxying the frontend through that service. Separate static hosting alone does not preserve that entry URL. New hosting/proxy/IAM work needs its own authorization. |

For option 2, “base” means a reusable **image**, not a second live engine service.
If the intended split is a thin presentation service calling a private engine,
it also adds an API hop, token audience/invoker configuration, two-service costs
and paired rollback. That is a larger change than the image-base proposal.
Cloud Run documents the service-account/ID-token boundary for such a split.
[Service-to-service authentication](https://docs.cloud.google.com/run/docs/authenticating/service-to-service)

Docker supports external build caches, including a GitHub Actions backend; its
driver and cache-size constraints need checking against the actual runner before
adoption. This assessment does not install or switch builders.
[Docker cache documentation](https://docs.docker.com/build/cache/backends/gha/)

## Next small deployment improvement

First instrument the existing authenticated release job around artifact transfer,
archive verification, Docker load, registry push and revision import. Keep secrets
out of logs. Add lock/base-keyed dependency reuse and compare one authorized
copy-only change with this baseline. Keep the 500-only gate, refusal/concurrency
checks, Firefox drag regression and immutable final-artifact identity. Any later
replacement of the full tar artifact with registry-by-digest evidence must retain
trusted-source provenance, layer/config verification and exact-image promotion;
it is not a cache shortcut.

Use the real measured total to decide whether option 2 is warranted. Only consider
option 3 if faster content publication justifies the additional service/API/cache
contract. Local feedback already meets the seconds target without that split.
