# Website iteration and publication time

The [editorial snapshot workflow](editorial-publication.md) now implements a local
copy/video/disable/restore lane and a disabled cloud publisher. Its activation,
costs and rollback limits are a proposal. No genuine public ≤120-second correction
has been measured; the deployed baseline and timings below remain historical.

Keep the current single-service architecture for now. Use the local preview for
the editing loop, then improve dependency and Docker-layer reuse in the existing
pipeline. Do not remove the exact-image or real API/browser gates to meet a time
target. A two-minute publication is a useful target, **not demonstrated by the
current pipeline**. The existing monolith now has exact-key dependency/layer reuse
and phase receipts. Authentication, runtime architecture and release gates are
unchanged. A hosted warm-cache run must establish the actual improvement.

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
| **1. Monolith with caching — implemented candidate** | Reuse hash-verified wheels and Docker inline-cache layers from the verified image archive. Wheel caching removes downloads, not host installation. Archive save/gzip/verification remains a measured bottleneck. Same runtime cost and existing CI cache quota; no paid quota increase. | Keep one service, same-origin API, permanent URL and single digest rollback. The full real API, browser, installed and final-image gates remain mandatory. A future presentation-only selection is a separate proposal, with an explicit compatibility/evidence contract before any checks are skipped. |
| **2. Pinned, authenticated engine base image plus a small presentation layer** | Qualify the expensive dependency/model base when its inputs change; copy templates/assets into a small child layer for ordinary edits. This can remove repeated dependency installation if checks also reuse an approved compatible environment. Base pull, final image export, archive and Cloud Run import still cost time; a small changed layer does not make the full exported archive small. More registry storage and another maintained artifact. | Still one deployed service and unchanged browser/API contract. Pin the base by digest, preserve model/wheel manifests and test the final child image. Registry authentication belongs only in trusted CI/release jobs, with short-lived existing credentials; never in a browser, Docker layer or local preview. Base invalidation requires full qualification. Roll back the complete child digest, not a floating base tag. No new runtime IAM boundary is needed for an image base. |
| **3. Static frontend plus Cloud Run API in this repository** | Content releases can avoid the engine-image pipeline entirely. This is the strongest structural route toward two-minute content publication, but it is unmeasured and requires a hosting/routing decision. Extra frontend delivery, cache and possibly proxy costs; two release paths to maintain. | Requires an explicit versioned API/capability manifest for supported games/budgets, errors and evidence schema. Static clients cannot hold a service-account credential. A public API needs deliberate origin/abuse controls; a private engine needs a server-side authenticated caller. Use immutable content hashes plus a revalidated entry document and record the frontend version/API digest pair for rollback. The current service's permanent `run.app` URL can remain the API; keeping that exact URL as the website entry requires serving/proxying the frontend through that service. Separate static hosting alone does not preserve that entry URL. New hosting/proxy/IAM work needs its own authorization. |

For option 2, “base” means a reusable **image**, not a second live engine service.
If the intended split is a thin presentation service calling a private engine,
it also adds an API hop, token audience/invoker configuration, two-service costs
and paired rollback. That is a larger change than the image-base proposal.
Cloud Run documents the service-account/ID-token boundary for such a split.
[Service-to-service authentication](https://docs.cloud.google.com/run/docs/authenticating/service-to-service)

The hosted runner's existing Docker driver has the classic image store: PR run
[52740451735](https://github.com/victorgabillon/chipiron-website/actions/runs/52740451735)
proved external local-cache export unavailable. The implementation therefore uses
`BUILDKIT_INLINE_CACHE=1`, saves the already verified image archive as an immutable
cache, then verifies and loads it before passing its local tag to `--cache-from`.
It retains the existing default builder; no new BuildKit image, registry access or
daemon configuration is introduced. Transfer, verification and load overhead must
be included in the measured benefit.
[BuildKit inline cache](https://github.com/moby/buildkit#inline-push-image-and-cache-together)

## Implemented invalidation and trust contract

`scripts/build_cache.py` owns the explicit contract:

| Cache | Key inputs | Restore checks |
| --- | --- | --- |
| Downloaded wheels | Python 3.14.6, Linux x86_64, `pyproject.toml`, both locks | Exact matched key; at most 1 GiB/10,000 regular files; each wheel hash appears in a committed lock before download/install and again afterward; pip still requires hashes and installs offline. |
| Inline image cache | Wheel key; complete digest-pinned Dockerfile and ignore file; CI workflow/cache/archive verifier; engine identity/model manifest; Docker version/driver and Buildx version | Exact matched key; at most 2 GiB of regular files; no links; matching producer/key contract; compressed hash, image config, source label, every uncompressed layer and inline metadata verified before load; loaded identity checked before reuse. |

Only a protected `main` push in this repository can save either immutable key,
after all checks, archive verification and image upload succeed. PR and manual
runs restore only. There are no prefix fallback keys, credentials in the cache,
registry cache, new builder or package upgrades. Cache trust relies on GitHub's
branch scoping and protected-main writer, not a self-asserted manifest signature.
Byte checks detect corruption; every final image still receives full qualification.
Cache seeding hard-links the already qualified archive on the same filesystem; it
never exports or compresses a second image. A main archive without inline metadata
is refused before cache publication; older release/rollback archives remain valid.
The existing repository cache limit was read as **10 GB**, with zero usage on
30 December before this candidate; no quota/billing settings are changed.
[GitHub cache scope and limits](https://docs.github.com/en/actions/reference/workflows-and-actions/dependency-caching)

Application/assets may reuse dependencies but are always copied from the current
checkout into an image labelled with its exact SHA. An exact-key miss builds normally. A matched cache with a wrong key, damaged bytes or an invalid
contract fails before use; diagnosis precedes any replacement. Dockerfile/lock,
model, policy or toolchain changes deliberately invalidate the layer cache.
The 5D adapter changed rules/API selection and **is not presentation-only**, even
though its released core engine and model are unchanged. The production search
budget remains 500; genuine higher-budget qualification and W7 diagnostics remain
separate pending milestones.

## Phase receipts and warm verification

CI emits `phase-timings.jsonl`, `cache-receipt.json` and raw BuildKit progress in
its small evidence artifact. Phase rows contain fixed names, durations, status,
commit and numeric/boolean measurements; never arguments, environment dumps,
URLs or credentials. Timers separate host download/install/verification, wheel
build/install, functional/browser/container checks, build, archive checksum and
archive verification. BuildKit supplies dependency-layer install and image/cache
export durations when available; missing fields remain absent. Cached-archive
verification and image load have separate phases. GitHub step
timestamps separately measure cache restore/save and artifact upload.

Docker save and gzip retain the streaming pipeline. Their recorded process
lifetimes **overlap** and are not additive or isolated compression CPU time;
`archive_pipeline` is the elapsed total. No extra uncompressed multi-GB tar is
created solely for measurement. Release receipts separately time artifact
transfer/checksum/extraction, archive verification, Docker load, registry push
and the bounded revision deployment call. `revision_import` includes deployment
configuration and readiness waiting, not pure platform import time. Optional
timing files preserve compatibility with older qualified artifacts and recovery.

After the first successful protected-main run seeds caches, dispatch `ci.yaml`
once on `main` for read-only warm verification. It runs the same consumer,
installed, browser, real-container and archive gates, but avoids saving caches
or uploading a duplicate large image. Its evidence records hits and timings.
Compare step/phase durations against the original main run, accounting for the
omitted image upload; do not compare totals as identical workloads. Release
continues to require the successful **push** run and its exact retained artifact;
the manual run is explicitly refused as release evidence. No repeated run replaces
the original receipt.

The latest pre-cache main job was **398 seconds**, run
[52735568309](https://github.com/victorgabillon/chipiron-website/actions/runs/52735568309).
No two-minute production result is established. A rollout remains separately
bounded by its authorized cost and existing durable preview/rollback controls.

## Remaining options

Any later replacement of the full tar artifact with registry-by-digest evidence
must retain trusted-source provenance, layer/config verification and exact-image
promotion. Optional presentation-only selection also needs its own tested
contract; this implementation skips no qualification.

Use the real measured total to decide whether option 2 is warranted. Only consider
option 3 if faster content publication justifies the additional service/API/cache
contract. Local feedback already meets the seconds target without that split.
