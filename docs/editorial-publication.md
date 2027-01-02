# Editorial publication: local implementation and proposed activation

Status: local implementation only. No bucket, IAM, billing, production configuration,
source publication or cloud content write is authorized by the 31 December brief.
The permanent URL remains `/ecosystem#encore`. The ≤120-second public target has
not been measured. Normal software changes still run every existing CI gate,
plus the new editorial regressions; no path exemptions or dependency changes.

## Content and review boundary

Schema 1 is an entire UTF-8 snapshot, at most 8 KiB. It requires exactly
`schema_version`, a publisher-generated `publication_id`, and `fields`. All three
fields must be present: `learn.intro`, `ecosystem.intro`, `encore.youtube_id`.
The first two accept 1–1500 characters of escaped plain text, including accents,
quotes and newlines. Templates own all markup. The last accepts an exact
11-character YouTube ID or JSON `null` for an explicit disable. There is no
missing-key inheritance. Duplicate/unknown keys, unsupported schema, invalid
types, markup/template delimiters, URL schemes and oversized data are rejected.
Supported plain HTTPS `youtu.be/ID` and `youtube.com/watch?v=ID` links are normalized
locally by the publisher; timing/tracking parameters require a clean link.

**Copy policy `editorial-copy-v1`:** spelling, grammar, navigation and introductory
explanation may be edited only after reviewing the exact before/after and hash.
New or changed claims about model strength, training, evaluators, performance,
scientific results, game rules, parameters, prices or financial controls are outside
this lane. Route them through reviewed software/documentation changes with evidence.
Syntax validation cannot determine whether a sentence contains a scientific claim.
The mandatory policy attestation and production environment review enforce the human
decision; they are not a semantic classifier. Typed fields cannot change runtime
search settings or executable code.

Film review must establish the approved source, real availability/embeddability,
playback, duration, labels and both chapter starts. The labels, poster, six-minute
description and 0/180-second chapters remain software-owned. A replacement that
does not match them requires an ordinary software release or a separately reviewed
typed chapter extension. An ID passing validation proves syntax only. No replacement
film has been approved for a public timing trial. Browser fixtures use an inert
replacement ID and cannot establish actual playback or cross-origin keyboard behavior.

## Serving and precedence

Only `/about` and `/ecosystem` request content. Each request captures one immutable
snapshot for text, player ID, no-JavaScript link, disabled state, diagnostics and CSP.
Moves, static assets, `/version`, health/readiness and engine startup perform no
object-store access. `/version` adds `editorial_schema` and a source fingerprint;
existing engine/model/revision identity fields are unchanged.

Before migration, absent `CONTENT_GCS_BUCKET` retains the existing environment-film
behavior. With that variable set, the object is authoritative for **all** fields.
The old `ENCORE_YOUTUBE_ID` is ignored, including on cold start and read failure.
Neither ordinary source changes nor the bundled default overwrite approved content.
The release workflow preserves/sets the named bucket and validates schema/source
at the public probe. Removing the variable manually is a migration, not an edit.

One worker per instance reads at most once per 12 seconds while these pages receive
traffic. Concurrent requests coalesce; there are no idle refresh timers. The initiating
request waits at most one second for a daemon reader; other requests return immediately.
Socket operations use 0.4-second timeouts, response size is capped, and results later
than the request deadline are discarded. DNS/OS stalls can outlive that deadline;
only one reader can exist, and a stuck reader suppresses subsequent refreshes until
it exits. This bounds visitor wait and thread growth, not OS-level I/O completion.

Validated text may remain stale indefinitely during failure. A film is enabled only
within a successful snapshot's 12-second freshness window. After expiry, during a
refresh, invalid data or timeout, it is disabled. A cold fallback has bundled text
and **no film**. Thus a known disable is never replaced by the old environment or
bundled film. Another instance can still show its previously valid film until its
window expires; an already-open page can keep its old DOM/player until refreshed.
This is bounded healthy convergence, not simultaneous strict freshness and availability
across partitions. No remote observer can instantly revoke an already-open player.

`X-Content-Generation`, `X-Content-SHA256`, `X-Content-State` and `X-Content-Schema`
describe each served page. The hash is of the effective rendered snapshot; fallback
with a disabled film can therefore differ from the stored object's hash. Generation
0 denotes bundled/legacy content. Stale state must never count as publication verified.

## Local operator commands

Use the existing pinned Python environment, without installing anything. The fake
store is one SQLite database outside packaged application assets. Its transaction
performs a generation comparison and immutable version insertion atomically across
processes, matching the relevant Cloud Storage behavior (generation values are opaque
in cloud; local sequential values are just a fixture). It is not a cloud emulator.

```sh
python -m scripts.editorial seed --store work/editorial.db --video '_-OYOEZ-cIw'
python -m scripts.local_preview --port 8091 --content-store work/editorial.db
python -m scripts.editorial preview --store work/editorial.db --field learn.intro --text-file copy.txt --out review.json
python -m scripts.editorial publish --store work/editorial.db --review review.json --reviewed-hash REVIEW_HASH --approved --out receipt.json
```

Use the hash printed by `preview`; `--approved` attests the copy/source/chapter policy
after inspecting that exact file. For film replacement use `--video LINK` in preview;
for disable use `--disable`. Restore creates a fresh review against the current live
generation, then uses the same publish command:

```sh
python -m scripts.editorial preview --store work/editorial.db --restore OLD_GENERATION --out restore.json
```

No previous generation is overwritten. A stale base, altered review, incompatible
app or approval older than 15 minutes requires a new diff and review. A conflict or
ambiguous write is never automatically retried. On a lost response the publisher
reads live generation and exact bytes once, including the unique publication ID.
Only an exact matching landed write is accepted; unresolved/superseded writes leave
a recovery receipt. A failed public check leaves `written-unverified`, not success.

The existing 8080 process is preserved. Python changes need a fresh preview process;
the same preview implementation can run on explicit port 8091. The local browser
qualification uses that implementation on an ephemeral loopback port with outbound
networking blocked. `--content-store` never enables cloud access, even if the shell
contains `CONTENT_GCS_BUCKET`. Multiline layout is rendered with `white-space: pre-line`.

## One-time cloud proposal — requires separate authorization

1. Publish/review this source through the ordinary PR/main CI. Release its retained
   exact image through the existing preview/promotion procedure. Do not rebuild it
   during promotion. Keep the current service, URLs, runtime identity, 1 CPU/768 MiB,
   one worker/four threads, min 0/max 2, request and search limits unchanged.
2. Create one **private**, flat-namespace Standard bucket, proposed
   `chipironchess-editorial`, in `europe-west1`. Confirm name availability at approved
   setup. Use uniform bucket-level access, public access prevention and Object
   Versioning. The only application object is `current.json`; there is no public
   bucket, browser credential, frontend hosting or CMS.
3. Give `website-runtime@chipironchess.iam.gserviceaccount.com` a custom role containing
   only `storage.objects.get`, conditionally on
   `resource.name == 'projects/_/buckets/chipironchess-editorial/objects/current.json'`.
   No list/write/delete privilege. The runtime obtains its existing service identity
   token from the metadata server; no key or new package is needed.
4. Create `website-editorial@chipironchess.iam.gserviceaccount.com`, independently of
   the container deployer. Its object role has `storage.objects.get/create/delete`,
   with the same exact-object condition. Overwrite requires delete permission;
   that permission can also delete a retained generation. The code never deletes,
   but IAM cannot express “overwrite only” using this API. Versioning, seven-day soft
   delete and external workflow receipts mitigate accidental loss, not a fully
   privileged administrator. Grant only `run.services.get` and `run.revisions.get`
   on the existing `chipiron` service for revision/digest verification. No service
   update, registry, act-as, billing or project-wide deployment permissions.
5. Use a **separate** WIF pool `website-editorial` and provider `editorial-main`, not
   the deployer's pool-wide repository principal set. Map subject/repository ID and
   restrict issuer claims to numeric repository `1012656153`, owner `7643316`,
   protected `refs/heads/main`, exact
   `victorgabillon/chipiron-website/.github/workflows/editorial.yml@refs/heads/main`,
   `workflow_dispatch`, `github-hosted`, and the existing cloud-preview/cloud-production
   environment subjects. Recheck numeric identities during setup. Grant impersonation
   only to this pool's repository principal set on the editorial account. Request
   300-second tokens. Preserve current production approval/protected-branch settings;
   do not weaken them to meet the timing target.
6. Seed **exactly** the then-current reviewed Learn/Ecosystem text and film
   as schema 1 with `ifGenerationMatch=0`. The requested film is now V29
   (`AT5r0OdWvnc`); confirm the actual approved/deployed ID at activation rather than
   copying a historical demo ID. Record
   generation/hash. Configure `WEBSITE_EDITORIAL_BUCKET` and the new WIF provider,
   and deploy the content-aware image with `CONTENT_GCS_BUCKET` using the existing
   release. Verify cold/warm text and real film before promotion. While the migration
   preview/supervisor is active, permit no editorial writes. Set
   `WEBSITE_EDITORIAL_ENABLED=true` only after stable production and IAM smoke checks.
7. Retain the live object plus recent noncurrent versions. Proposed lifecycle rules
   delete only `isLive:false` versions after 30 days OR once 100 newer versions exist;
   retain seven-day soft deletion. Lifecycle is asynchronous, so this is not an exact
   instantaneous storage bound. Preserve exact reviewed changes and intent/result
   receipts as 90-day workflow artifacts. Record every attempt, including failures.

Cloud Storage provides strong read-after-write consistency; a successful conditional
write replaces the object atomically, and a mismatched `ifGenerationMatch` fails with
412. XML authenticated GET supplies generation plus content; JSON media upload
uses the precondition. These documented guarantees justify the local fake's behavior;
they do not qualify actual IAM, auth exchange or network operation.
[Consistency](https://docs.cloud.google.com/storage/docs/consistency),
[preconditions](https://docs.cloud.google.com/storage/docs/request-preconditions),
[GET](https://docs.cloud.google.com/storage/docs/xml-api/get-object-download),
[insert permissions](https://docs.cloud.google.com/storage/docs/json_api/v1/objects/insert).

Resource-name conditions, runtime identity and deployment federation must be tested
on the named resources at authorized activation. Test reader denial of writes and
other objects, publisher denial of deployment and unrelated objects, and refusal
of other branches/workflows. Do not broaden grants when a test fails.
[IAM attributes](https://docs.cloud.google.com/iam/docs/conditions-resource-attributes),
[service identity](https://docs.cloud.google.com/run/docs/securing/service-identity),
[federation](https://docs.cloud.google.com/iam/docs/workload-identity-federation-with-deployment-pipelines),
[versioning](https://docs.cloud.google.com/storage/docs/object-versioning),
[lifecycle](https://docs.cloud.google.com/storage/docs/lifecycle).

## Cloud operation and rollback contract

Once activated, `preview --bucket chipironchess-editorial` uses an existing short-lived
`CLOUDSDK_AUTH_ACCESS_TOKEN` for read-only review creation. It reads the live generation,
exact fields and serving schema/revision/image/source. Use the same typed arguments
as local preview. The reviewed publish/restore command is:

```sh
python -m scripts.editorial dispatch --review review.json --reviewed-hash REVIEW_HASH --approved
```

This passes JSON over stdin to the protected manual workflow; user copy never enters
shell code or workflow expressions. The workflow also has a `preview` operation for
rechecking the same review without writing. Both workflows share
`chipiron-europe-west1-release`, `cancel-in-progress:false`. The publisher refuses
an active app preview tag, rechecks resolved 100% revision and digest/schema/source,
rechecks the reviewed live content, then makes **one** conditional write. It records
actor/time/workflow, exact diff/candidate, old/new generations and hashes, target
revision/image, result and error. The initial intent is durable before upload.
It rechecks app/content afterwards and checks both public pages once after 14 seconds.
The operator preview and publisher give each object-read socket operation a five-second
timeout. The visitor-serving store keeps its 0.4-second default, and metadata-token
requests keep 0.4 seconds in either caller. Uploads still have their existing five-second
timeout and make one conditional attempt. These are socket timeouts, not a guarantee
that DNS/OS operations or a complete request finish within five seconds. The publisher
still runs under the existing 110-second executor deadline and three-minute job limit.
A failed read after a confirmed write leaves `written-unverified` with its generation;
a failed reconciliation after a lost write response leaves `ambiguous`. Neither case
repeats the write or counts as verified publication. Inspect the retained receipt and
exact live bytes before deciding on recovery.

The intent journal remains runner-local until artifact upload. A runner disappearing
before upload can lose that journal: reconcile the object's publication ID against
the retained workflow inputs/run and live generation, never blindly repeat a write.
This is not an atomic transaction between storage and the workflow artifact service.
No commit, Docker build/load/push, Cloud Run revision or public preview service is
needed for a content edit. GitHub queueing, environment approval and token setup can
still exceed 120 seconds. Uncoordinated privileged console changes are outside the
shared workflow lock; post-write detection leaves explicit recovery work.

The actual publication path is: prepare the exact diff and target, review its hash,
dispatch the protected workflow, wait for the queue/environment approval, initialize
the runner and short-lived identity, recheck, write once, then check the public pages
after the cache window. Do not equate upload time with the full publication time.
The first live copy trial on 2027-01-02 (run `53276797891`, application `7357f5b1`)
passed its hosted public checks within a conservative 46 seconds of dispatch. The
independent public check completed at 75.5 seconds; preparation/review through that
check took 121.1 seconds. These are one historical sample, excluding the earlier
one-time setup and blocked approval intervals, not a latency guarantee.

The subsequent restore (`53277037610`) wrote the correct new generation but its
0.4-second readback timed out. Its failed `written-unverified` receipt remains intact;
one read-only reconciliation confirmed the exact restored bytes and both public pages,
without a second write. This is the reason for the separate publisher read timeout.
The historical measurements do not qualify the corrected transport against live cloud
latency. That requires another explicitly authorized content write and public check;
source CI and merging this publisher correction do not deploy an application revision
or change production content. The publisher runs the protected main workflow code
while checking compatibility with the serving application's schema/source and digest.

Content rollback is a reviewed restore-as-new-version, with a current expected live
generation. Concurrent newer edits win; an old rollback request cannot overwrite
them. Compatible application rollback keeps the same object and schema and therefore
keeps editorial updates. Schema 1 is the compatibility floor; future changes must
remain compatible with retained rollback images or follow a deliberate schema migration.

An old immutable environment-only app **cannot** honor object content or a disable.
The release controller now refuses such rollback once `WEBSITE_EDITORIAL_BUCKET` is
set, based on the saved public baseline identity. It also checks the candidate's
schema/source at the actual public probe. Historical controller versions and manual
Cloud Run changes can bypass that new guard; IAM/protection and operator practice
remain part of the rollout. During the first activation the old baseline is necessarily
legacy. Before any non-seed content write, a separately authorized migration recovery
may restore that exact old baseline only after comparing the seed with its old text
and film configuration. After editorial writes begin, ordinary legacy rollback is
unavailable: first produce a compatible recovery image, or explicitly approve a
migration that reconciles content and accepts its limitations. The existing durable
preview supervisor may restore the legacy baseline during initial migration; this is
why editorial writes remain locked until that supervisor has finished.

## Incremental cost and the remaining funding decision

At two continuously active instances with one worker each, a 12-second cache implies
about 432,000 object reads per 30 days, **plus cold starts/worker recycling**. No requests
means no reads. At the published regional flat-namespace Standard Class B rate
($0.0004/1,000), the steady component is about **US$0.173/month**. Class A writes are
$0.005/1,000; 600 monthly edits cost about $0.003 in writes. Stored revisions are
8 KiB maximum each: even 1,000 versions are under 8 MiB, roughly $0.0002/month using
the displayed Standard storage rate. Same-region transfer to Cloud Run is free.
These are illustrative USD estimates, excluding worker churn, runtime request time,
logging and GitHub runner/artifact charges; billing currency SKUs and the account's
runner allowance must be checked before activation. They are not hard spending caps.
[Cloud Storage pricing](https://cloud.google.com/storage/pricing).

Recommend a separately approved **€5 one-time activation/drill/recovery allowance**
(€3 normal work + €2 recovery) and **€1/month incremental content-service allowance**,
with existing production costs/limits unchanged. Previous cumulative €30 remains
encumbered; none is silently reused or refunded. No new spend has occurred here.
Keep existing financial controls and the app preview supervisor. The content workflow
has a three-minute job limit, one write attempt and no automatic retry. If acceptance
fails, stop, retain the receipt and reconcile cost before another attempt. Existing
alerts-only budgets are notifications, not a guaranteed spend stop; do not assume a
different budget product is installed.
[Budget behavior](https://docs.cloud.google.com/billing/docs/how-to/budgets).

## Acceptance evidence and remaining public qualification

Local evidence is recorded once under `work/family-ui-review/rapid-editorial-result.json`.
The focused suite exercises accents/quotes/newlines, strict/duplicate/unknown fields,
malformed/oversized/version-incompatible content, approved-input hashing, expired
reviews, stale edits, cross-connection CAS races, ambiguous landed/unlanded writes,
conflicting restore, failed verification, incompatible app identity, compatible app
rollback, legacy refusal, cold/warm faults, coalescing/deadline/late-response behavior,
multi-instance convergence, page-only reads, escaping, scoped CSP and unchanged budgets.
The browser selection renders the actual local-preview app with a fake store and
real 12-second waits, plus existing keyboard/history/focus/stop-player/no-JavaScript
Encore checks. Its YouTube responses are intercepted and it cannot prove real film
availability. Existing approved-film public playback evidence remains historical,
not evidence for the new source or any replacement.

After explicit activation approval, perform one genuine authorized copy correction,
one specifically approved film switch and one restore drill on the approved target.
Do not use the test prose or inert ID publicly. Preserve all attempts. Record:

| Interval / check | Required evidence |
| --- | --- |
| W receives clear authorized edit → verified public URL | Full elapsed time, including agent work and review |
| Dispatch → public check | Queue, approval, runner/auth setup, write, cold start/cache propagation, verification separately |
| Source/content identities | Old/new generations and hashes; unchanged serving revision and image digest |
| Film | Both real chapter starts, approved source, playback, labels/duration and close/fullscreen behavior |
| Scale/faults | Two real instances/cold start, IAM denial cases, restore and app rollback compatibility |

Public sampling cannot prove every instance refreshed; verify the configured window
and multiple instance observations, and retain the partition limitation. A successful
run establishes one sample, not a percentile or guarantee. Report the measured cause
if 120 seconds is missed; preserve approval gates and the smallest corrective proposal.
