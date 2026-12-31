# Build and explicit activation

The target is project **chipironchess / 759534873716**, service **chipiron**,
region **europe-west1**. The public URL is
https://chipiron-759534873716.europe-west1.run.app/ . Other similarly named
services and `europe-west2` are separate targets. Recheck identities, traffic,
triggers and current rollback revision immediately before an authorized change.

## Owner review and later activation

Review [the four desktop/phone views](review/README.md) before approving a rollout.
The release implementation is [one manual workflow](../.github/workflows/release.yml),
with [bounded release code](../scripts/release.py) and
[trusted evidence selection](../scripts/release_evidence.py). Integration of these
files does not activate cloud access. Complete the [one-time setup](deployment-setup.md)
and obtain rollout authorization first. The following sequence keeps explicit
authorization at its stated boundary:

| Step | Evidence and decision |
| --- | --- |
| 1. Publish the exact tested image | Select the explicitly approved successful **push-to-main** consumer run, whose commit remains an ancestor of main. Verify its retained archive, receipt and image ID; publish those bytes without rebuilding. Record the registry digest. Later deployment-only commits do not replace this candidate. |
| 2. Authenticate narrowly | Approve the dedicated deployer/runtime identities and restricted GitHub OIDC trust described below. Keep all credentialed steps behind a reviewed, manually dispatched workflow on protected main. |
| 3. Create a preview | Approve the bounded public preview explicitly. Deploy by digest with `--no-traffic`, verify the ready revision, then attach `w-preview` separately; verify ordinary traffic still targets the captured serving revision. |
| 4. Verify on Cloud Run | Check digest, source, release/model and revision identity; real legal chess and checkers replies; cold/warm latency, memory and bounded concurrent requests. Retain the probe result. |
| 5. Promote explicitly | Obtain production promotion authorization for the **same verified revision**. Move ordinary traffic to that named revision and verify the public URL. |
| 6. Observe and recover | Retain the previous revision/image, authorize the rollback rehearsal and observation window, and activate the lightweight checks below with agreed recipients. Restore the named prior revision on a failed rollout. |
| 7. Propose engine updates | Let Dependabot propose released Chipiron updates; review locks, identities, model/API compatibility and consumer evidence. No automatic merge or promotion. |

## The operator experience

Open **Actions → Website release → Run workflow**, on **main**. Only two fields:

| Operation | Run ID to enter | Result |
| --- | --- | --- |
| `preview` | Successful main **Website consumer checks** run | Publishes that run's tested image, creates a public tagged revision with zero ordinary traffic, checks real chess/checkers and prints the review URL. |
| `promote` | Successful **preview** run | Rechecks the same digest/revision, requires unchanged production, moves ordinary traffic to that named revision and verifies it. |
| `rollback` | The same **preview** run | Restores its captured prior revision and digest, removes only its own preview tag and checks the restored service. Also accepts a failed preview run with a retained partial receipt. |

Preview uses the `cloud-preview` approval environment. Promotion and rollback use
`cloud-production`. The owner approves the particular operation after reviewing
its run ID. There is no push-triggered deployment or automatic promotion. For CLI
operators, the same interface is:

```sh
gh workflow run release.yml --ref main -f operation=preview -f run_id=MAIN_CI_RUN_ID
gh workflow run release.yml --ref main -f operation=promote -f run_id=PREVIEW_RUN_ID
gh workflow run release.yml --ref main -f operation=rollback -f run_id=PREVIEW_RUN_ID
```

Use a new dispatch for each operation. Keep the preview run ID from the workflow
summary for rollback; no image names, digests or revision names need to be typed.
Only one preview may be staged at a time. Roll it back to retire it before staging
another. Promotion removes its preview tag. A later preview must be retired before
rolling back an earlier promotion, because the pipeline refuses foreign tag drift.

Every preview starts the reviewed [Cloud Workflows supervisor](../deploy/preview-supervisor.yaml)
before creating its public tag. It observes the revision independently of GitHub
and the operator's session, expires the tag after 24 hours, and can retire it early
on health/identity failure or a conservative €3 usage estimate within a €5 allowance.
The release receipt records its execution and expiry. See the
[observation contract](deployment-setup.md#durable-preview-observation) for permissions,
cost assumptions, drift protection and recovery. Promotion remains a separate approval.

Successful operations record image/source/model/lock identities, baseline, probes
and traffic in GitHub deployment metadata. Compact Actions receipts last 90 days;
the durable deployment record supports normal promotion/rollback after that window.
Failed attempts keep their partial receipt. Image archives last seven days: an
expired image requires a new complete main consumer run, never a publisher rebuild.
No step deletes old images or revisions.

Failed preview/promotion attempts try to restore the captured baseline, while
refusing unrelated traffic/tag changes. A timed-out gcloud client does not cancel
its server operation: recovery waits for observed service generation/settlement,
and records uncertainty if that cannot be established. Image import during deployment
has a bounded five-minute client wait; other cloud commands retain two minutes.
The executor has a 15-minute
limit plus five minutes for recovery. A forced runner loss can still interrupt
cleanup; the separately armed supervisor still expires an unpromoted preview. Use
the original preview run ID for Rollback after inspecting the retained
receipt and server operation. Do not retry publication blindly or select `LATEST`.

PR CI checks GitHub's synthetic merge commit, so its `/version` and container
receipt identify that merge SHA, while the run metadata identifies the PR head.
Record both. It qualifies integration with the current base, not an already
published production image. A later authorized merge has its own identity and
must pass main CI before its exact image can be published. An explicitly selected
older successful main candidate remains eligible while its commit is on main and
its artifacts remain valid. PR runs do not save
an image archive and cannot be inputs to the proposed credentialed publisher.
[GitHub pull-request event semantics](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#pull_request).

## Local production image

Use the approved Linux CPU wheelhouse, containing every hash in the runtime lock.
The named build context is mounted only during installation. `.dockerignore`
allows only application files; no credentials, Git history, tests or logs enter
the image. The base is a pinned Python 3.14.6 amd64 digest. No compiler is needed.

```sh
WEBSITE_SHA=$(git rev-parse HEAD)
docker build --build-context wheels=/absolute/path/to/approved/wheels \
  --build-arg WEBSITE_COMMIT="$WEBSITE_SHA" -f Dockerfile.web \
  -t "chipiron-website:$WEBSITE_SHA" .
timeout 150 python scripts/check_container.py "chipiron-website:$WEBSITE_SHA"
```

Build only committed website inputs. The separate historical `Dockerfile` is
excluded from this recipe. The check starts the actual default command at 8080
and 8091, with network disabled, UID 10001, one CPU, 768 MiB, a read-only root and
bounded temporary storage. It verifies assets, readiness, identity, an invalid
request, real legal chess/checkers replies, repeated requests and concurrent
200/429 responses. `work/container-receipt.json` records image ID, uncompressed
size, startup/HTTP/search timings and cgroup peak memory (including page cache).
The local image ID is not a registry manifest digest.

The engine process now retains imports between requests, while player/model,
position and seeded RNG are constructed afresh. It remains lazy with zero minimum
instances; no extra worker or permanent infrastructure is introduced. Gunicorn's
worker-exit hook kills/reaps the owned process; Linux parent-death signalling also
covers abrupt owner death. See [response profiling](response-time.md). The previous
public preview runs its original image until its existing supervisor removes its tag;
merging these changes does not deploy them.

Use `/version` for public liveness and exact source/package/model/revision identity.
Cloud Run reserves some paths ending in `z`: `/healthz` returns an edge 404 on this
service even when the application is healthy. Avoid both `/healthz` and `/readyz`
in public probes. They remain local container endpoints: `/readyz` rechecks package
and model hashes, which startup also verifies before `/version` can respond.
The legal-reply check supplies operational engine evidence.
[Cloud Run reserved paths](https://docs.cloud.google.com/run/docs/known-issues#reserved-url-paths).

## One publisher; no automatic production promotion

The deployment owner is GitHub Actions. Before activating it, verify no independent
Cloud Build or other publisher targets this service. The included CI only
builds/tests and saves an image on trusted `main`; it has no cloud credentials.
Do not use `pull_request_target`, PR artifacts or an arbitrary caller-supplied
image in a credentialed deployment job.

Use the manually dispatched publisher on protected `main`, with required
review in a `cloud-preview` GitHub environment. Use Google Workload Identity
Federation and short-lived credentials, with attribute conditions for repository
ID `1012656153`, owner ID `7643316`, `refs/heads/main`, the exact approved workflow
reference and environment subject. Reverify those IDs during setup. Grant the
federated principal `workloadIdentityUser` only on the dedicated deployer account.
Grant that account Artifact Registry writer only on the existing regional
`cloud-run-source-deploy` repository, the custom read/update release role on the named service,
and service-account-user only on the new runtime identity. The workflow exchanges
GitHub OIDC for a 30-minute service-account access token after artifact verification;
there are no JSON service-account keys. The token is passed to gcloud through its
supported environment variable and to Docker over stdin. The runtime account
needs no project data/API roles. Do not reuse the deployer at runtime. Pin every
added action to a reviewed commit. [OIDC guidance](https://docs.github.com/en/actions/how-tos/secure-your-work/security-harden-deployments/oidc-in-google-cloud-platform).

The publisher selects a **successful push-to-main run** of this repository's
consumer workflow, match its head SHA to the approved commit, download its image
archive and receipt, verify the archive SHA256 and loaded image ID, then publish
that image without rebuilding. Record the resulting Artifact Registry digest.
Do not accept an artifact merely because its filename looks correct.

Record together: workflow/run ID, website SHA, lock hash, Chipiron wheel hash,
model revision/file hashes, archive hash, tested image ID, published digest,
Cloud Run revision, traffic before/after, probe receipt and rollback revision.
The website's `/version` identifies source/package/model and `K_REVISION`; bind
the final image digest externally to the revision. No image contains its own
final digest.

## Authorized preview, promotion and rollback sequence

These commands explain the implementation and supervised recovery; use the manual
workflow for ordinary operations. None was executed by preparing it. Set `IMAGE_DIGEST` to
the published regional `.../chipiron@sha256:...`, `WEBSITE_SHA` to its tested
commit, `RUNTIME_SA` to the approved dedicated runtime account, and `ROLLBACK`
to the currently serving revision captured before deployment. Never use `LATEST`
as the rollback target. The CLI flags were checked against installed gcloud help;
cloud IAM, rollout and traffic rollback still require an authorized rehearsal.

```sh
# Publish/load verification precedes this step. No source rebuild here.
REVISION_SUFFIX="w-${SOURCE_RUN_ID}-${RELEASE_RUN_ID}-${RUN_ATTEMPT}"
gcloud run deploy chipiron --project=chipironchess --region=europe-west1 \
  --image="$IMAGE_DIGEST" --revision-suffix="$REVISION_SUFFIX" \
  --service-account="$RUNTIME_SA" --cpu=1 --memory=768Mi --concurrency=4 \
  --timeout=30 --min-instances=0 --max-instances=2 --no-cpu-boost \
  --cpu-throttling --no-traffic
# Verify the ready revision's digest and unchanged baseline before attaching the tag.
gcloud run services update-traffic chipiron --project=chipironchess --region=europe-west1 \
  --update-tags="w-preview=chipiron-${REVISION_SUFFIX}"
```

Revision creation and tag activation are separate operations. This allows the
pipeline to verify the ready immutable revision before activating its public route.
Tag activation preserves existing ordinary traffic and unrelated tags; bounded
HTTP readiness checks still verify the actual route before legal-game probes.

The current service allows `allUsers` invocation. A tag on that service is also
public: zero normal traffic is **not private access**. Authorize that bounded
public preview explicitly; do not change production IAM to make the tag private.
If private preview is required, stop and decide an access design. Do not silently
create a second hosted environment. Preview requests and the old serving
revision can consume instances simultaneously; the proposed two-instance limit
is per new revision, not a hard project spending cap.

Fetch the tag URL and exact revision from service metadata. Verify its image
digest equals `IMAGE_DIGEST`, traffic is unchanged and `/version` matches the
approved SHA/revision. Run `python scripts/check_service.py "$PREVIEW_URL"
"$WEBSITE_SHA"` against the tag; save its result. Check cold and warm timings,
actual Cloud Run memory, and bounded simultaneous requests. Cloud Run may route
parallel searches to two instances; the local one-instance 429 assertion does
not apply across the service. Stop on identity mismatch, illegal reply, timeout,
OOM or failed readiness. Remove the preview tag after a failed candidate, leaving
normal traffic untouched and preserving its evidence.

After explicit promotion authorization, use the exact verified revision:

```sh
gcloud run services update-traffic chipiron --project=chipironchess \
  --region=europe-west1 --to-revisions="$VERIFIED_REVISION=100"
python scripts/check_service.py https://chipiron-759534873716.europe-west1.run.app "$WEBSITE_SHA"
# On failed verification, restore the captured previous revision:
gcloud run services update-traffic chipiron --project=chipironchess \
  --region=europe-west1 --to-revisions="$ROLLBACK=100" --remove-tags=w-preview
```

Wait for the requested traffic identity and verify the public service after
either operation. Traffic changes are not instantaneous and rollback does not
revalidate revision health. Retain the old revision/image through an observation
window and an authorized rollback rehearsal. The legacy rollback image has a
different API: verify its known page and legal-move contract, not the new
`/version` endpoint. Do not claim its unknown wheel identity from a successful
rollback. [Cloud Run traffic guidance](https://docs.cloud.google.com/run/docs/rollouts-rollbacks-traffic-migration).

## Initial resources, monitoring and cost

Start with request-based billing, zero minimum instances, one CPU, 768 MiB,
four HTTP threads and one admitted search per instance; at most two candidate
revision instances. Local measurements must fit this limit before preview;
confirm actual Cloud Run cold startup and memory before promotion. One owned engine
subprocess retains imports across requests and recycles after 100 searches. Every
search still creates fresh game, player, evaluator and seeded random state; models
and players are not cached. Admission, wall and cumulative CPU limits, cancellation,
crash recovery and shutdown remain bounded by the parent process. The first search
after container startup or worker recycling pays the import cost. See
[measured response times and worker ownership](response-time.md) for controlled
cold/warm comparisons and their limits. Do not add a database, Kubernetes or a
second environment.

Propose an external `/version` uptime check every five minutes from three regions
(about 25,920 executions/30 days), with an alert after two consecutive failures.
Use native Cloud Run 5xx and latency metrics: alert on >5% 5xx with at least 20
requests over ten minutes, or p95 move latency >10 seconds over ten minutes.
Also watch 429 rate and memory utilization; avoid calling legitimate 400s outages.
The [hourly legal-reply workflow](../.github/workflows/monitor.yml) runs with no
overlap, a 90-second total timeout and no retry storm. It has no cloud credentials
and verifies the last recorded production identity. After the first successful
production promotion receipt, set repository variable `WEBSITE_MONITORING_ENABLED`
to `true` and dispatch the workflow once to verify its recorded-identity path.
GitHub workflow-failure notifications use the owner's GitHub notification settings.
The existing native preview supervisor independently checks identity/resources,
estimated spending and expiration, with its configured email alerts; it terminates
without modifying traffic when production takes ownership of its candidate.
Additional external uptime checks or native production alert policies are separate
operator choices; the release workflow does not create them.

Budget startup CPU and probes as well as gameplay. Illustratively, 10,000 replies
at 3 seconds, one CPU and 0.75 GiB cost about **$0.78** in active CPU/memory before
free-tier discounts, cold starts, requests, network, logs and registry/build
storage. This uses published Tier-1 request-based rates of $0.000024/vCPU-second
and $0.0000025/GiB-second; actual region/currency/usage can differ. The shared
free tier is not an allowance promised to this project. A continuously busy
two-instance service is much more expensive. Set a billing alert, recognizing
that alerts and maximum instances do not impose a hard currency cap.
[Cloud Run pricing](https://cloud.google.com/run/pricing).

Uptime execution is listed at $0.30/1,000 beyond one million free executions per
project; three probe regions count separately. Synthetic Monitor execution has
separate charges plus execution infrastructure. Prefer the existing external
runner for the hourly bounded script if available. Probes can wake the service.
Limit retained tested archives to seven days; retain candidate/current/rollback
images until explicitly retired, then propose registry retention separately.
Build minutes, image storage/transfer and logs are additional cost drivers.
[Observability pricing](https://cloud.google.com/products/observability/pricing).

## Released-engine update proposals

The included [Dependabot configuration](../.github/dependabot.yml) checks weekly
for Chipiron package updates and allows one open engine-update PR. It becomes
active after the configuration reaches the default branch. This is a scheduled
release-discovery proposal, not an immediate release webhook or a deployment.
Monthly GitHub Action updates are proposed separately.

For each engine proposal, verify the official published wheel and release notes,
regenerate the Linux CPU locks, update the recorded engine identity and review
the required model bundle. The [release proposal helper](../scripts/update_engine_release.py)
completes the existing bot proposal with official release metadata and both CPU
locks; it never installs, merges or deploys. Follow
[the dependency-update procedure](testing.md#updating-dependencies).
The drift check rejects a manifest-only version bump; both real-game checks,
installed-wheel execution, browser checks and the offline production image must
pass before review. A new accepted release then follows the same main-image,
preview and explicit-promotion sequence above. Never substitute Git main, a
local source path or an unreleased wheel for the official package.
[Dependabot scheduling and filtering](https://docs.github.com/en/code-security/reference/supply-chain-security/dependabot-options-reference).

## Optional Ecosystem film

The only film configuration is the **server environment variable**
`ENCORE_YOUTUBE_ID`. For the supplied unlisted V10:

```sh
export ENCORE_YOUTUBE_ID='_-OYOEZ-cIw'
```

Keep the initial underscore and hyphen. The application accepts exactly eleven
ASCII letters, digits, underscores or hyphens; it never accepts a URL. An absent
or invalid value leaves the expedition photo visible but disabled. The value is
read when the Flask application starts. Local preview can use the export above
before `./scripts/preview.sh`; restart that preview process after changing the value.
The stable public address is `/ecosystem#encore` regardless of film version.

For production, set the repository Actions variable `ENCORE_YOUTUBE_ID` to the
same value (it is an intentionally discoverable video ID, not a credential):

```sh
gh variable set ENCORE_YOUTUBE_ID --repo victorgabillon/chipiron-website --body '_-OYOEZ-cIw'
```

The existing manual release workflow passes this variable to the server on its
new, zero-traffic candidate revision. Invalid values stop before any cloud action;
empty values disable the film. Only this environment key is updated; other service
settings remain untouched. The release receipt captures the value, and readiness
and promotion checks verify it on the immutable candidate revision. Changing the
Actions variable later cannot silently change a staged candidate. Promotion uses
the value recorded during preview; rollback restores the original revision and
its original environment. Do not update the live service directly or rebuild an
image merely to switch films. Use the usual authorized preview → verify → promote
sequence with a retained qualified image. No cloud configuration is changed by
local tests.

Check the real video manually on the candidate: discovery shows only the poster,
then play the full film and both chapters, try native fullscreen, and close with
Escape, the cross and Back. Confirm audio stops and focus returns. JavaScript-off
visitors get the exact YouTube fallback. The unlisted link becomes discoverable
by website visitors; this is intentional. No new upload or channel-setting change
is required. YouTube seek positions can align to nearby keyframes; the requested
chapter starts are 0 and 180 seconds.

Only configured Ecosystem responses add
`frame-src https://www.youtube-nocookie.com` to the existing CSP. All scripts,
styles, artwork and fonts remain local; no iframe is created before a play gesture.
The embed retains native controls/fullscreen and sends only the origin as its
cross-origin referrer. No MP4 is stored in this repository.
