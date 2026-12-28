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
| Deployer service grant | `roles/run.developer`, only existing service `chipiron` |
| Deployer act-as grant | `roles/iam.serviceAccountUser`, only `website-runtime` |
| Federated impersonation | `roles/iam.workloadIdentityUser`, only `website-deployer` |

Inspect existing resources/policies before adding missing identities or grants.
Use the existing service and registry. Enable IAM Credentials/STS APIs only if
needed and approved. Do not grant Editor/Owner, create keys or reuse the deployer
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

None of these setup steps has been executed by preparing the files. The Python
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

At activation, configure a native five-minute public `/healthz` uptime check from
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

## Remaining owner choices

Recommend the existing service, public tagged preview, dedicated identities above,
one CPU/768 MiB, zero minimum and two maximum candidate instances, request billing,
and explicit production promotion. Before activation the owner must approve that
setup/public-preview scope and a spend/observation allowance, and name the failure
and billing notification recipient. A billing alert is advisory, not a hard cap.
Private preview needs a separate access design only if public preview is rejected.
Production promotion remains a later decision against actual preview evidence.
