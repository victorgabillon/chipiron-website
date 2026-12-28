# Search time and engine response time

The website shows two measured durations. `elapsed_ms` surrounds
`player.select_move(...)` in [the worker](../flaskapp/search_worker.py).
`request_ms` surrounds the complete subprocess call in
[the search owner](../flaskapp/search.py). It includes process startup, imports,
position/model/player setup, selection, result transfer and worker teardown.
It excludes browser network latency. Neither measurement is fabricated work
count or an estimate of explored branches.

The successful [hosted consumer run 52293199315](https://github.com/victorgabillon/chipiron-website/actions/runs/52293199315)
recorded these averages from the network-disabled, one-CPU container at ports
8080 and 8091. These are small validation samples, not a capacity benchmark or
Cloud Run measurements:

| Game | Samples | HTTP response | Engine subprocess | Selection | Instrumented setup | Remaining subprocess time |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Chess | 4 | 2,146 ms | 2,144 ms | 237 ms | 100 ms | 1,806 ms |
| Checkers | 2 | 2,124 ms | 2,122 ms | 253 ms | 73 ms | 1,796 ms |

Most elapsed response time is outside selection. The setup timer begins after
several imports and position reconstruction; it does not measure all startup
costs. The roughly 1.8-second remainder is a subtraction, not a direct import
profile. Python/Torch/engine imports, process initialization and teardown are
plausible contributors. These samples do not justify attributing the entire
remainder to model loading, network delay or Cloud Run cold starts.

## Future optimization: retain a worker process

Keep the current disposable-worker implementation for this rollout. It gives
each request a fresh player/RNG/state and allows a timed-out child to be killed
and reaped without sharing a damaged engine. The observed cost is about two
seconds per response even when selection itself takes about 250 ms.

The first candidate optimization should retain **one engine subprocess per
instance**, keeping imports warm while rebuilding request-specific position,
player and RNG state. This is a smaller change than pooling reusable players.
It may remove much of the unmeasured startup overhead, but the improvement and
memory cost have not been established. Reusing the loaded evaluator/player
itself would require a separate state-isolation proof and is not the first step.

A future implementation must preserve one admitted search, bounded IPC and
request size, the 20-second deadline, exact model verification, full history,
legal-action checking and seed behavior. On timeout, crash or malformed output,
kill/reap the worker and create a fresh one before admitting another job. Tie
worker ownership to the Gunicorn worker lifecycle and handle shutdown/recycling.
The current CPU `RLIMIT_CPU` is cumulative per process: it cannot be reused
unchanged as a per-request budget in a persistent process.

Before adoption, compare cold and warm response distributions and memory with
the same official packages/model, CPU limit and game positions. Include repeated
and alternating games, terminal/rejected requests, timeout/crash recovery,
concurrent rejection and absence of state/RNG leakage. Measure imports and
setup separately before adding a player cache. Any such performance experiment
needs its own bounded execution allowance. No persistent-worker optimization or
new benchmark was implemented for this mission.
