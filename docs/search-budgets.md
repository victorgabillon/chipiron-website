# Search budget contract and qualification gate

`POST /api/move` accepts optional integer `search_budget`, default 500. The candidate
allows chess 500/1000 for Black and 500 for White; checkers remains 500 for both
sides. Deployment requires the complete exact-image matrix described below. An
unqualified or failed candidate must not be published as a supported tier.
2000/5000/10000 remain refused. Branch thresholds are not strength, depth, latency
or completed-work promises.

The browser offers chess 1000 only in human-versus-Chipiron mode. Two-person and
one-step engine-versus-engine modes use 500. Switching modes retains the position
and resets the effort to 500; each game keeps independent preferences/history.
The server refuses White-side 1000 before search admission. Other malformed and
unsupported budgets are rejected at HTTP, owner, IPC and recommendation boundaries.
A mismatched returned threshold kills/reaps the worker before a later request.

The pinned engine/model/evaluators, history, seed 0, one admitted search per web
worker, 20-second owner deadline, 12-second cumulative CPU allowance, recycling and
kill/reap behavior are unchanged. The deadline includes startup; reaping can add
up to two seconds. CPU soft limits use `ceil(consumed process CPU) + 12` and rearm
after preload; this does not prove a strict 12.000-second end-to-end ceiling.
Peak RSS is process-lifetime high-water. Counters and stopping reason remain unknown.

## Exact-image qualification

Ordinary CI uses `scripts/check_container.py` and the existing disposable-container
cleanup. It first retains both-port real-engine, assets, both-side 500 replies,
concurrency refusal and identity/recovery gates. It then starts six fresh containers
from that same image: three fixed [full histories](review/search-budget-histories.json)
(opening, developed and reduced material) × 500/1000. Each gets one fresh response
and one identical warm repeat, for exactly 12 matrix searches. These histories
leave Black to move with no automatic draw; no arbitrary FEN reaches the API.

`scripts/check_search_budgets.py` runs inside the network-disabled image, refuses
non-loopback URLs, verifies installed origins and pinned versions, and records
requested/returned threshold, legal action, full history, import/setup/selection/
worker/owner/HTTP timings, job CPU and lifetime RSS. Positive then zero import time
checks the fresh/warm lifecycle. Each pair tests unsupported tiers, White-side and
checkers 1000 refusal, unchanged session and identity without additional searches.
The existing fault regressions retain timeout/cancellation/CPU/kill/reap assertions.

Every container uses `--pull=never`, the existing non-root production command,
one CPU, 768 MiB, 64 PIDs, 32 MiB tmpfs, no network and the existing removal-on-exit
handler. The whole container gate has a 330-second outer timeout and stops on its
first failure; no retry or truncated qualification is accepted. Partial completed
pairs remain in `work/search-budget-receipt.json`; every response, including failure,
is retained in CI logs. Full success requires all six pairs and the final exact-image
archive verifier. Matrix evidence is repeated for each changed final image and does
not promise playing strength, percentiles or Cloud Run cold-start time.

Historical preparation: the original owner `chipiron-budgets.sh` stays unchanged.
Its BRANCH_LIMITS monkeypatch was not executed as qualification. The earlier proposed
240-second source-only and 360-second image stages were not executed. M's subsequent
bounded admission prefers this hosted exact-image matrix, avoiding a redundant local
campaign or a roughly 938 MB local image download. Previous attempts/charges remain
in the existing private ledger; this document does not replenish them.
