# One-time release setup

This is the reviewable setup for [the release workflow](../.github/workflows/release.yml),
not an activation record. Identity/trust changes, GitHub protection, publication
and public preview require owner authorization. Ordinary CI has no cloud identity.

## Proposed identities and trust

| Resource | Proposed value / access |
| --- | --- |
| Project / service / region | `chipironchess` (`759534873716`) / `chipiron` / `europe-west1` |
| Publisher | `website-deployer@chipironchess.iam.gserviceaccount.com` |
| Runtime | `website-runtime@chipironchess.iam.gserviceaccount.com`; **no project roles** |
| WIF pool / provider | `website-github` / `website-main` |
| Deployer registry grant | `roles/artifactregistry.writer`, only regional `cloud-run-source-deploy` |
| Deployer service grant | Custom `websiteReleaseService` from `deploy/permissions.json`, only existing service `chipiron`; no deletion, creation or IAM changes |
| Deployer act-as grant | `roles/iam.serviceAccountUser`, only `website-runtime` |
| Federated impersonation | `roles/iam.workloadIdentityUser`, only `website-deployer` |
| Supervisor | `website-supervisor@chipironchess.iam.gserviceaccount.com`; custom `websitePreviewService` on `chipiron`, `websitePreviewObservation` on the project |
| Supervisor starter | Deployer gets custom `websitePreviewStart` at project scope; requires explicit review of the scope limitation below |
| Supervisor act-as | `roles/iam.serviceAccountUser`, only `website-runtime`; never the legacy Compute identity |

Google Workflows grants IAM roles at project scope and does not support resource-name
IAM conditions. `websitePreviewStart` contains only `workflows.workflows.get`,
`workflows.executions.create` and `workflows.executions.get`, but those apply to
**all present and future workflows in this project**. It cannot edit or cancel them.
Review this scope before granting it; do not silently substitute Workflows Admin
or the broader predefined Invoker role. The release script still checks the exact
supervisor source, identity and revision before starting it.
[Workflows access scope](https://docs.cloud.google.com/workflows/docs/access-control),
[supported conditional resources](https://docs.cloud.google.com/iam/docs/conditions-resource-attributes).

Inspect existing resources/policies before adding missing identities or grants.
Use the existing service and registry. Enable IAM, IAM Credentials, STS, Workflows
and Workflow Executions APIs as part of explicitly authorized setup. Do not grant
Editor/Owner, create keys or reuse the deployer
at runtime. Do not change the old Compute default identity's roles: it can serve
other workloads and needs a separately scoped cleanup.

Provider issuer: `https://token.actions.githubusercontent.com`. Attribute mapping:
`google.subject=assertion.sub,attribute.repository_id=assertion.repository_id`.
Use this entire attribute condition:

```text
assertion.repository_id == '1012656153' &&
assertion.repository_owner_id == '7643316' &&
assertion.ref == 'refs/heads/main' &&
assertion.workflow_ref == 'victorgabillon/chipiron-website/.github/workflows/release.yml@refs/heads/main' &&
assertion.event_name == 'workflow_dispatch' &&
assertion.runner_environment == 'github-hosted' &&
assertion.sub in [
  'repo:victorgabillon/chipiron-website:environment:cloud-preview',
  'repo:victorgabillon/chipiron-website:environment:cloud-production'
]
```

Bind `workloadIdentityUser` on the deployer to:

```text
principalSet://iam.googleapis.com/projects/759534873716/locations/global/workloadIdentityPools/website-github/attribute.repository_id/1012656153
```

Recheck numeric repository/owner IDs during setup. The provider condition,
service-account binding, main protection and environment review work together.
No trust covers PRs, forks, another workflow, scheduled events or another repository.
The job additionally requires `github.ref_protected`; environments accept only
protected branches and the repository protects main before activation.
[Google's deployment federation guide](https://docs.cloud.google.com/iam/docs/workload-identity-federation-with-deployment-pipelines).

The pinned auth action impersonates the deployer using OIDC and requests a
1,800-second access token **after** setup and large artifact verification.
No credential JSON file is created. gcloud receives the masked token through
`CLOUDSDK_AUTH_ACCESS_TOKEN`; Docker receives it over stdin and uses a job-specific
temporary configuration removed in an always step. This covers the 15-minute
executor plus five-minute recovery window without depending on the original
five-minute GitHub ID token.
[Auth action inputs](https://github.com/google-github-actions/auth),
[gcloud authentication](https://docs.cloud.google.com/sdk/docs/authenticate).

## Activation order

1. Review and integrate the local automation branch through an ordinary PR. Its
   resulting main CI builds/tests a new archive; release never rebuilds.
2. Protect main: require the `consumer` check against the current base and PRs,
   prohibit force pushes/deletion, and include administrators. The owner reviews
   workflow/script changes. A solo owner can require zero additional approving
   PR reviewers; use an independent required reviewer when a second maintainer exists.
3. Create `cloud-preview` and `cloud-production`, permit only protected main, and
   require owner `victorgabillon` (ID `7643316`) to approve. A solo initiating owner
   must be allowed to approve their own **environment** request. This is a separate
   explicit operation approval; it does not waive PR protection.
4. Configure the narrow cloud grants above. Keep existing `allUsers` invocation:
   the preview tag is public, with zero **ordinary** traffic.
5. Set repository variable `WEBSITE_WIF_PROVIDER` to
   `projects/759534873716/locations/global/workloadIdentityPools/website-github/providers/website-main`.
   Leave `WEBSITE_DEPLOYMENT_ENABLED` and `WEBSITE_MONITORING_ENABLED` unset until approved.
6. After approval, set `WEBSITE_DEPLOYMENT_ENABLED=true` and dispatch **Preview**.
   Review its generated URL, both games, identity, timings, concurrency and actual
   Cloud Run memory/startup/error metrics. A failure retains evidence and attempts cleanup.
7. Approve **Promote** after that review. It uses the same revision/digest, verifies
   the public URL and restores the baseline on failure. Rehearse Rollback under
   explicit authorization; retain the old image/revision.
8. Enable the hourly workflow with `WEBSITE_MONITORING_ENABLED=true` after the first
   successful promotion. Select failure notifications and configure native checks
   with the agreed recipient.

Integration alone does not execute setup. The Python
guard also checks repository, main ref, manual event and activation variable.
Do not bypass it with local personal credentials to test a rollout.

## Observation and recovery

The [hourly workflow](../.github/workflows/monitor.yml) has no cloud credentials.
It uses read-only GitHub permissions, verifies the last recorded production
identity, and exercises legal chess/checkers plus two bounded simultaneous moves.
The whole command is limited to 90 seconds, with no overlapping probes or retries.
Failures are failed Actions runs; enable notifications for the agreed operator.
GitHub scheduling may be delayed or disabled after repository inactivity, so this
synthetic is not the uptime alerting system.

At activation, configure a native five-minute public `/version` uptime check from
three regions, alerting on two consecutive failures. Add the native 5xx/p95
thresholds in [the resource guide](deployment.md#initial-resources-monitoring-and-cost).
These resources and notification channels are proposed, not created by the release
workflow. Actual Cloud Run memory/startup observation and the rollback rehearsal
remain live qualification boundaries; hosted-container samples cannot replace them.

Rollback takes the original preview run ID. It verifies the named previous
revision/digest and refuses unrelated traffic or another preview tag. It also
retires an unpromoted preview. A failed preview can use its retained partial
receipt after the server operation settles. If a runner disappears before receipt
upload, inspect the server operation and captured revision from the job log;
do not infer `LATEST`. Use the explicit named-revision recovery commands in
[the rollout guide](deployment.md#authorized-preview-promotion-and-rollback-sequence)
under owner supervision. No code guarantees cleanup after loss of the runner.

The first baseline is legacy. Rollback verifies its digest, traffic and page, and
labels its engine identity/legal-move contract as unqualified. Later baselines
from this pipeline get recorded-identity and real-game checks. A legacy rollback
makes the hourly engine check fail explicitly until a legacy contract is qualified
or the monitor is deliberately paused. Do not report it as a qualified engine.

## Durable preview observation

The reviewed `deploy/preview-supervisor.yaml` runs once per preview in Cloud Workflows
(`europe-west1`). The publisher compares the deployed source with the tracked source,
starts an execution and waits for its first successful service/traffic read **before**
creating the public tag. The receipt retains its identity and exact workflow revision.
It refuses to deploy without an active execution. No local process, GitHub cron,
service-account key or human session owns the deadline.

Public health and identity use the existing `/version` endpoint. Cloud Run reserves
some z-ending paths, so the supervisor must not probe `/healthz` or `/readyz`.
Package/model verification runs before the app serves this identity; initial genuine
game probes establish operational readiness without rebuilding the selected image.

The execution accepts only a named candidate/baseline and exact package/model/source
identity, waits up to 15 minutes for deployment, then checks every five minutes.
The supervisor and release probe allow up to 120 seconds for a newly routed tag's
initial edge 404/502/503/504 or network error. This grace ends on the first successful
health/identity observation; identity mismatches and later health failures still
fail immediately. No game reply is retried or accepted without validation.
An absolute expiry is at most 24 hours after arming. Removal uses a fresh service
read and `etag`, updates only `traffic`, and removes only the owned zero-percent
`w-preview` entry. Ordinary allocations and other tags are preserved. A foreign
tag or candidate receiving production traffic is refused; promotion removes the
tag itself and ends this observation. Recovery never guesses `LATEST`.

Custom permissions are declared in [permissions.json](../deploy/permissions.json).
The supervisor can read/update only this Cloud Run service, read managed metrics
(Google scopes that permission to the project), and write its observations. It
cannot publish images, mint runtime/deployer access tokens, change IAM, or
modify its own workflow. Cloud Run requires `iam.serviceAccounts.actAs` even for a
traffic-only update, so the supervisor may attach only the role-free website runtime.
Before deployment, its `validateOnly` request includes that future template identity;
this never mutates the service or grants access to the legacy Editor identity. Cloud Run offers no tag-only IAM permission: the reviewed
workflow enforces that narrower operation using a traffic-only patch and etag.
The deployer's three Workflows permissions require project scope as explained above.

Create an enabled Cloud Monitoring email channel for the approved recipient and
the log-based alert in `deploy/monitoring.json` matching terminal NOTICE/ERROR logs,
plus a failed-execution
metric alert to catch failures before logging. Verify the channel and a controlled
notification before unattended handoff. Normal expiry is logged separately from
failure. Retain the execution result and logs for completion analysis. A supervisor
failure is an incident: inspect the service and run the original preview's Rollback
if its tag remains. Operators can inspect it without starting another execution:

```sh
gcloud workflows executions describe EXECUTION_ID --workflow=website-preview-supervisor --location=europe-west1 --project=chipironchess
gcloud logging read 'resource.type="workflows.googleapis.com/Workflow" AND resource.labels.workflow_id="website-preview-supervisor"' --project=chipironchess --limit=20
```

### Cost envelope

For a 24-hour review with a few hundred requests, budget **about €0.50** for the
incremental image storage, deployment startup, requests, managed metrics, bounded
workflow steps and small logs. This assumes ordinary human review, not sustained
public load. At published list rates, one continuously active 1-CPU/768-MiB instance
costs about US$2.24 per day before requests/network; two cost about US$4.47. The
supervisor therefore estimates usage conservatively from this revision's billed
instance seconds, requests and outgoing bytes, and retires it at **€3 estimated**,
leaving €2 of the €5 allowance for metric delay and ancillary charges. It also
retires on an observation error rather than proceeding without cost visibility.

These are estimates, not an invoice-bound cap. Metrics arrive late; Cloud Run's
instance limit and monitoring alerts do not guarantee a monetary ceiling, and
unexpected public egress can exceed the reserve. Do not enable a project-wide
spending shutdown that would also stop existing production. Inspect actual billing
after the observation. Removing the preview tag ends access, not image retention:
roughly 1 GiB of compressed image storage continues at about US$0.10/month, subject
to actual stored bytes, shared layers, free allowance and account currency. Old
recovery images remain intentionally retained. The supervisor completes rather
than running forever; its dormant definition/identities create no instance charge.
Alert-policy pricing is currently scheduled to begin no sooner than September 2027;
review the retained policies then. Managed metric ingestion is free; small metric
reads/logs remain subject to the account's free allotments.

[Cloud Run pricing](https://cloud.google.com/run/pricing),
[Artifact Registry pricing](https://cloud.google.com/artifact-registry/pricing),
[Workflows pricing](https://cloud.google.com/workflows/pricing),
[managed metrics](https://docs.cloud.google.com/run/docs/monitoring),
[Observability pricing](https://cloud.google.com/products/observability/pricing).

## Owner choices for each activation

Recommend the existing service, public tagged preview, dedicated identities above,
one CPU/768 MiB, zero minimum and two maximum candidate instances, request billing,
and explicit production promotion. Before activation the owner must approve that
setup/public-preview scope and a spend/observation allowance, and name the failure
and billing notification recipient. A billing alert is advisory, not a hard cap.
Private preview needs a separate access design only if public preview is rejected.
Production promotion remains a later decision against actual preview evidence.
