# Search budget contract and qualification gate

`POST /api/move` accepts optional `search_budget`: an integer branch stopping
threshold. Omission retains 500. The source allowlist `QUALIFIED_SEARCH_BUDGETS`
in `flaskapp/games.py` enables **only 500 for chess and checkers**. Chess candidates
1000, 2000, 5000 and 10000 are not supported deployment choices yet. Checkers
requires its own qualification before any extension. No environment variable,
HTTP field or UI choice can override this gate.

HTTP, process owner, worker IPC and the recommendation boundary validate the
same allowlist. Null, booleans, floats, strings, unsupported values and unknown
fields are rejected; `/api/position` accepts no budget. HTTP returns 400 before
admission. Worker IPC rejects invalid frames before invoking the engine. A
result with a missing or mismatched `tree_branch_limit` kills/reaps the worker;
the next request starts a new worker. The limit reports the configured threshold,
not completed branches. Completed work and stopping reason are not inferred.

Each game keeps its own selected budget. The browser sends the selected integer
for each move, disables changes while that game is busy and shows the returned
threshold with that game's completed response. Undo/reset preserve the preference
and invalidate stale replies through the existing session epoch. The default
one-choice selector is disabled. Branch thresholds promise no strength, depth,
latency or monotonic improvement.

The pinned engine/model/evaluators, history, seed 0, one admitted search per web
worker, 20-second owner deadline, 12-second cumulative CPU allowance, process
recycling and kill/reap behavior are unchanged. The deadline includes worker
startup; reaping can add up to two seconds. CPU soft limits use
`ceil(consumed process CPU) + 12` and rearm after preload; they do not prove a
strict 12.000-second end-to-end ceiling. Peak RSS is process-lifetime high-water.

## Local evidence and the next real-image milestone

Fake-process and browser fixtures prove validation, forwarding, limits, session
isolation and recovery. Their second chess choice is deliberately confined to
tests; no engine performance or higher tier is qualified. Tests must use the
approved website environment; do not install dependencies or load an image to
run these fixtures. Retain the exact source/tool identities with the test receipt.

The owner-provided `chipiron-budgets.sh` is a reviewed research script, not
qualification. Preserve it byte-for-byte. Its BRANCH_LIMITS monkeypatch
does not implement the new request contract. Before any authorized real run,
adapt its intent through `scripts/check_container.py` and the existing disposable
container cleanup/supervision pattern, using explicit `search_budget` HTTP requests.
Do not silently enable tiers in a production build. An authorized qualification
candidate can extend the reviewed chess allowlist, but that exact image must pass
before it is eligible for deployment.

Smallest proposed first stage (not authorized or executed by this change):

- Start with chess 500 and 1000. Use three fixed legal full histories: opening
  (`e2e4`), a developed middlegame and a reduced-material endgame with Black to
  move. Select and retain the latter histories before launch; validate legality,
  nonterminal state and absence of an automatic draw claim. No arbitrary FEN
  override in the public API. Use identical histories, model and seed across tiers.
- For each of the six position/budget pairs, take one fresh-worker response and
  one identical warm repeat: at most 12 real searches. Record each sample and
  failure; never report percentiles from this matrix. Stop on the first failure,
  illegal move, identity mismatch, unexpected recycling or limit violation.
- Proposed total allowance: 360 seconds wall including setup/cleanup, one CPU,
  one numerical thread, 768 MiB RAM, 96 PIDs, 32 MiB bounded temporary filesystem
  and at most 8 MiB receipts. This excludes image acquisition/storage, which needs
  its own explicit allocation and venue independent of B4. No automatic retries.
  Higher tiers need a separate bounded extension after this first stage.
- Pin the candidate commit/tree, archive SHA256, exact Docker image ID, registry
  digest where available, engine wheel hash and model identity. A revision label
  alone is insufficient. Verify the archive using the existing verifier before
  any separately authorized load; the retained approximately 938 MB archive and
  older production image do not qualify this changed candidate.
- Use a unique named, network-disabled, non-root container with `--pull=never`,
  existing resource restrictions and interruption-safe cleanup, including failed
  readiness/log collection. An outer supervisor must bound the entire operation
  and receipt size, remove the named container on every exit and preserve failure
  receipts. Authenticate image identity before starting the timered workload.
- Retain requested and returned threshold, legality, termination classification,
  exit code/signal, import/validation/setup/selection/worker/owner/HTTP time,
  per-job CPU excluding preload and cumulative RSS with these scopes explicitly
  named. Missing engine work counters or stopping reasons stay unknown. Fresh
  worker timing is not Cloud Run cold-instance or browser-network timing.
- Before calling CPU enforcement qualified, use an outer-guarded isolated worker
  check for finite sleep, CPU burn beyond its soft ceiling and a stalled worker,
  followed by a legal request to prove kill/reap and recovery. Reuse existing
  cumulative rearming evidence. Confirm the target Cloud Run execution environment
  and its documented rlimit support separately; no production stress test.

Only successful exact-image evidence can justify adding an enabled choice. Legal
replies alone establish neither playing strength nor a latency guarantee. Publishing,
image loading, real runs and deployment remain separate authorized steps.

## Prepared local stage, 30 December 2026 — not executed

The three [full legal histories](review/search-budget-histories.json) are now fixed:
one ply after e4, the original script's 15-ply developed position, and a 57-ply
reduced-material position with eight pieces. All replay from the standard start,
leave Black to move and have no terminal or automatically claimed draw outcome.
The reduced position is a deterministic legality fixture, not a representative
strength benchmark. Its FEN is audit metadata; the public request still sends the
complete move history. The supplied shell script remains unchanged and unexecuted.

Preparation pins the existing Python 3.14.6 environment, installed Chipiron 0.3.0,
Atomheart 0.3.2, Torch 2.16.0+cpu, the locked wheel identities, all installed
distribution versions and verified `prelu_no_bug` model-file hashes. The private
preparation receipt also records exact website source hashes and import paths.
No evaluator was run, and no package was installed or substituted for this preparation.

The next admission request should use at most **240 cumulative command seconds**
including preparation, failures and cleanup, one CPU/numerical thread, a 2 GiB
process-tree RSS ceiling and 16 MiB additional retained output. This is a smaller
proposed **local source / installed-engine** stage than the older 360-second image
proposal above. It has not been admitted or launched. Earlier Morpion/UI check
history and earlier search-budget fixture attempts remain separate preserved
receipts; neither is real higher-budget qualification.

Before launch, prepare and hash the exact non-production candidate and harness.
The only candidate search change is a chess allowlist of `(500, 1000)` through the
existing HTTP → owner → worker contract. Keep that delta out of the website's
production source gate, and refuse cloud/production execution. Do not patch only
`BRANCH_LIMITS`, bypass HTTP validation, change seed/model or raise the unchanged
12-second CPU, 20-second owner deadline and one-search admission limits.

The matrix remains at most 12 genuine responses: fresh and warm for each fixed
history/budget pair. Reserve cleanup time before every launch and stop without a
qualification claim if the complete matrix cannot fit. Record requested/returned
threshold, legal move, identity, all failures, worker lifecycle, import/worker/
owner/HTTP timing, per-job CPU and lifetime RSS. Reuse matching refusal, session,
timeout and reaping evidence only after source/dependency/selection reconciliation;
retain any required additional fault/recovery checks inside the same allocation.
No automatic retry, percentile, playing-strength or completed-branch claim follows.

This local stage cannot enable a public 1000 control. A later exact-image gate,
including genuine HTTP responses and production refusal/recovery/session checks,
remains necessary. The current website and preview stay 500-only for both games;
2000/5000/10000 remain outside this proposed stage.
