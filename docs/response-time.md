# Search and response time

The W2 implementation retains **imports and process ownership**, while rebuilding
the game position, model/player and seeded RNG on every request. It meets the
warm-response goal in the controlled local comparison below. A new Cloud Run
qualification is still needed before claiming the public preview’s 6–8 second
responses have been fixed in deployment. The existing preview is unchanged.

## Controlled W2 comparison

[Raw samples, source hashes and lifecycle evidence](review/w2-performance.json).
The baseline is the worker from website `de527ee`, compared with the persistent
worker in the same existing installed CPU image. Both use official Chipiron 0.3.0,
the same immutable model, seed 0, 500-branch budget, one CPU thread, container CPU
quota `100000/100000`, 768 MiB memory, no network and read-only source mounts.
Inputs alternate chess after `e2e4`, checkers after `10-14`, and chess after
`e2e4 e7e5 g1f3`, repeated three times. All nine chosen moves match exactly between
implementations, including repeats after switching games. This is a deterministic
consumer comparison, not a general playing-strength benchmark.

| Mode | Samples | Median response | Sample p95 | Range |
| --- | ---: | ---: | ---: | ---: |
| Previous disposable worker | 9 | 2,089 ms | 2,521 ms | 1,955–2,521 ms |
| Persistent worker, warm | 8 | **337 ms** | **422 ms** | 302–422 ms |
| Persistent worker, process cold | 3 | 2,217 ms | 2,746 ms | 1,918–2,746 ms |

Response here is wall time around the engine-owner call, not browser/network HTTP
latency. “Cold” means a newly started process; filesystem/page caches were not
flushed. Nearest-rank p95 is the maximum of these small samples, not a population
latency guarantee. The one-CPU local host differs from Cloud Run’s CPU; do not
extrapolate a public sub-second claim from these results.

Warm means: validation/model integrity and position reconstruction **1.64 ms**,
fresh player/model setup **26.86 ms**, selection **223.13 ms**, complete child work
**354.47 ms**, complete owner request **354.81 ms**. The first import preload took
about 1.2–2.1 seconds. Remaining child time includes legal-result checking, object
cleanup and forced cycle collection. It is not attributed entirely to model loading
or network. A separate diagnostic profile placed most warm work in search and about 61 ms
in cleanup by subtraction; its overhead is excluded from the comparison. The
initial profiling driver shadowed Python’s `profile` module; that driver was
renamed and only the diagnostic was rerun, with the original failure retained.
No cached model or player was introduced: the measured setup is small
enough that this added state-sharing complexity is unnecessary for the local goal.

Container charged-memory peaks were 327 MiB for the baseline, 249 MiB for the short
persistent comparison and 267 MiB for the full lifespan check. Process high-water
RSS grew from about 260 MiB to 328 MiB over 100 alternating searches. Cgroup charge
and RSS count shared/file-backed pages differently and depend on page-cache state;
these figures show headroom under 768 MiB, not a proven deployment memory reduction.
Recycling after 100 jobs bounds long-term allocator/library retention.

The 102-request lifespan witness spent **40.7 CPU seconds** in its first 100 jobs,
then replaced the process and returned legal results for jobs 101–102. This proves
that cumulative process CPU is not incorrectly capped at the original 12 seconds.
A real forced process death was followed by a fresh legal reply. Focused process
tests additionally exercise concurrent refusal, deadlines, cancellation, shutdown,
malformed/oversized IPC, inherited CPU ceilings and abrupt owner death.

## Lifecycle and isolation

One `EngineWorker` per Gunicorn worker owns the subprocess, one-search admission,
bounded newline JSON transport and reaping. It lazily imports both games and
Torch in a child, then builds fresh request-specific position, player, evaluator
and seeded RNG for every move. Neither a player nor a live search graph is shared.
The parent also validates the selected move by pushing it through the rules owner.
The engine’s search preset, evaluator/model, thread count and stopping budget
remain unchanged. Ordinary CI verifies installation without source dependencies.

The 20-second wall deadline includes startup, IPC, search and cleanup. RLIMIT_CPU
is cumulative, so each job advances the soft limit from actual process CPU used,
with the unchanged inherited hard ceiling. Its whole-second granularity allows
less than one second of rounding slack. Startup has its own CPU allowance inside
the same wall deadline. If an inherited ceiling cannot admit a complete job, the
process refuses it. SIGXCPU retains its terminating default; core dumps are disabled.
The parent’s wall watchdog remains authoritative even if the child stops responding.

Timeout, cancellation, crash or malformed response kills the isolated process group,
waits for the child and closes its pipes before admission is released. The next
request lazily starts a clean process. The process also recycles after 100 jobs.
Gunicorn’s exit hook closes it; Linux parent-death signalling covers abrupt owner
death; an idle child exits at input EOF. No persistent infrastructure/minimum
instance or extra engine worker is added. A warm process occupies memory only
while its existing container lives; Cloud Run still scales to zero.

Browser Undo/New game aborts the obsolete fetch and prevents its result from
changing the session. WSGI does not expose a reliable immediate disconnect signal,
so an already admitted abandoned HTTP search may finish until its existing
20-second bound. Owner cancellation/shutdown kills the child immediately. There is
no new cross-request cancellation API or shared server-side game session.

## What the public measurements establish

The owner’s independent review of the original preview reported:

| Position | Selection | Response |
| --- | ---: | ---: |
| Chess after e4 | 0.654 s | 7.71 s |
| Chess after Nf3 | 0.955 s | 7.90 s |
| Checkers after c3–d4 | 0.706 s | 6.81 s |

Earlier one-CPU hosted checks averaged roughly 2 seconds response versus 250 ms
selection. Public Cloud Run samples were slower still. These observations motivated
persistent imports; they are not interchangeable with local timings. `elapsed_ms`
surrounds `player.select_move`, while `request_ms` surrounds the complete owner
request (and includes startup on the first job). Browser network time is excluded.
Neither is an explored-work counter or a confidence estimate.

## Production recommendation

Keep the current cream/green presentation and this import-only architecture.
Required CI must qualify the integrated image, installed package, both games,
non-root command, ports, concurrency and lifecycle boundaries. Under a separately
authorized new preview, measure the same positions on Cloud Run, cold/warm latency,
RSS/managed memory, simultaneous requests and recovery at the existing resource
limits. Recommend promotion only after those live checks and owner review; no new
preview or production promotion is part of W2–W4 authorization.
