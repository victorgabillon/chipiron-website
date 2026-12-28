# Minimum upstream search-evidence proposal

Status: design proposal only. W6 uses the released recommendation values; this
document does not authorize or implement W7. It requests one optional bridge from
a completed search to a small detached result. Ordinary gameplay must keep its
current recommendation, search budget, random sequence and resource ownership.

## Existing caller and the missing guarantee

`flaskapp/search_worker.py::recommend` calls
`Player.select_move(state_snapshot=..., seed=0)` once. W6's
`flaskapp/evidence.py::recommendation_evidence` retains only that recommendation's
reported root and child values. `tests/test_evidence.py` protects legal named
candidates, White perspective, estimate/exact metadata and bounded JSON. W6 does
not have observed search counts, a guaranteed principal variation or a graph.

Inspection of the installed Chipiron 0.3.0, algorhino-anemone 0.8.0 and Valanga
0.3.0 wheels confirms the boundary described in
[the released-interface findings](search-visualization.md#released-interface-findings):

- Chipiron's game adapter reconstructs the state and delegates the recommendation.
  Anemone's `SearchRecommender.recommend` obtains the exploration result and
  deliberately returns only `branch_recommendation`.
- The completed exploration already contains its tree. Its `nodes_count` and
  `branch_count` are distinct counters; a branch opening can reuse a node.
  These are not the configured 500-branch budget, evaluation-call counts or an
  exhaustive count of all possible game positions.
- The released `TreeSnapshotAdapter.snapshot` walks the reachable graph without
  node, edge, depth, time or byte limits. Its debug node values and PV are formatted
  strings. It is useful existing machinery, but exporting everything and then
  truncating JSON does not bound capture cost or establish a typed public contract.
- `Value.line` is not a promised named PV. The runtime's reported best-branch
  sequence is the relevant source, where supported. No line may be invented from
  candidate rankings or a sequence of unrelated values.

The changed constraint is a public website needing bounded evidence from that
same search before its graph is released. It does not need live debug events,
another engine, disk traces, a debug server or access to player internals.

A read-only follow-up against cached upstream main (Chipiron `a6bb138d`, Anemone
`f66b095`) confirms these interface gaps still exist. Anemone's newer
`latest_step_report` supplies per-iteration observations, not a completed-search
aggregate or trace. Source inspection is not qualification of a new package;
the website continues to use its official released dependencies.

Start with constant-time actual counters and a bounded named search PV. The small
interactive graph is a later optional capability of the same capture, only when
bounded traversal and typed value provenance are available. No graph should delay
the smallest useful released interface.

## Recommended API

Add one keyword-only option to the normal Chipiron player call, retaining its
existing return type. The following names and signature are proposed, not released:

```python
from chipiron.players.search_evidence import EvidenceCapture, EvidenceLimits

completed = []
recommendation = player.select_move(
    state_snapshot=snapshot,
    seed=0,
    evidence=EvidenceCapture(
        limits=EvidenceLimits(
            max_nodes=32,
            max_edges=48,
            max_depth=4,
            max_pv_plies=8,
            max_bytes=16_384,
            max_capture_ms=10,
        ),
        receive=completed.append,
    ),
)
```

Proposed signature:

```python
def select_move(
    self,
    state_snapshot,
    seed,
    notify_percent_function=None,
    *,
    evidence: EvidenceCapture | None = None,
) -> Recommendation: ...
```

`EvidenceCapture` is an immutable pair of validated `limits` and a receiver
`Callable[[CompletedSearchEvidence], None]`. It protects one invariant: the
receiver gets only a detached, bounded completed-search summary, never a live
tree. The website receiver merely stores that one summary in request-local
memory. It does not serialize, perform I/O or call the engine inside the hook.
The receiver runs synchronously before `select_move` returns, at most once; it is
not a background subscription. Invalid limits fail before searching. No request
means no evidence traversal, formatting, observer attachment or retained graph.

Chipiron forwards the option through its game adapters. Anemone captures after
its search recommendation is finalized and before the exploration is dropped, using a
bounded extension of its snapshot machinery. Chipiron converts branch keys through
the appropriate game adapter while the source states are still available, attaches
the final player-selected name after modifiers, then delivers the detached result. Keep
the evidence types in Chipiron initially; do not extend Valanga's broadly shared
`Recommendation` just to carry website-specific graph data.

This is preferable to a separate `select_move_with_evidence` entry point: both
callers use the same setup, oracle/fast-path handling, search, selection and
cleanup. The only caller knowledge added is an opt-in limit record and a cheap
receiver. A plausible later recorded-example consumer can use the same hook
without introducing streaming or another search path.

## Detached result and meaning

`CompletedSearchEvidence` is a versioned immutable record of allowlisted finite
scalars, bounded strings, tuples and typed values. No runtime objects, tensors,
mutable mappings, callable fields, paths, arbitrary debug labels or pickles escape.
The 16 KiB proposal is a ceiling for the canonical evidence encoding, including
metadata; the website's existing outer HTTP and IPC bounds still apply.

| Field | Required meaning |
| --- | --- |
| `schema_version` | `1`; unknown versions are unavailable evidence, never guessed. |
| `status` | `complete`, `truncated`, `unsupported` or `unavailable`; optional reason codes distinguish limits, no search and capture failure. |
| `game` / `rules_id` | Adapter-owned game and rules/variant identifiers. No chess notation assumptions in Anemone. |
| `root_id` | An opaque request-local runtime node ID. It is not a persistent game-position hash. |
| `observed_counts` | Optional `tree_nodes` and `opened_branches`, read directly from the completed runtime counters with release-documented semantics. Missing counters stay absent. |
| `search_recommended_name` / `selected_name` | Distinct game-aware names for the search recommendation and final player choice. A downstream selector modifier may change the played move. |
| `pv` | Optional bounded sequence of named actions from the runtime's reported PV, converted against each successive game state. `pv_truncated` is independent of graph truncation. |
| `nodes` | At most the accepted node budget; each record has an ID, optional structured `direct_value`, `backed_up_value`, `effective_value`, and explicit `effective_value_source` where available. Missing provenance is `unknown`, not inferred. |
| `edges` | Bounded source/target node IDs and canonical game-aware action names. Each retained edge connects retained nodes. A checkers multi-jump remains one complete legal action. |
| `capture` | Actual capture time, encoded bytes, retained node/edge counts and explicit truncation reasons. Full-runtime totals are included only when known without a second traversal. |

Preserve actual shared runtime node IDs and multiple incoming edges. Do not merge
nodes solely because the boards look identical: repetition, side to move and other
rule state matter. Conversely, do not double-count a shared node when rendering
multiple visual occurrences. A graph may contain transpositions or cycles; path
previews replay the chosen root-to-node actions with the existing rules API.

The website binds the summary to its own game plus complete pre-reply canonical
history and rules identity, computes a versioned position digest from that input,
and attaches the already established package/model, seed and search-budget
identity. A FEN or picture alone is insufficient. The upstream hook must belong to
that exact invocation; the website must reject stale or cross-game results. The
upstream root ID must never be presented as this application-level position digest.

Chipiron's `ComposedBranchSelector` can modify the move after Anemone completes its
search. The PV belongs to that search's reported best-branch sequence; it need not
start with the final played move. Capture both identities at their owning stages.
Never relabel the search PV as the played move's predicted continuation or invent
a replacement PV by sorting candidate scores. If a modifier supplies no evidence
of its own, explain that the final selection may include another decision rule.

Structured values reuse Valanga's `score`, `certainty` and exact outcome metadata,
with explicit evaluator perspective and scale supplied by the game integration.
White is the perspective for the website's two current evaluators. Chess's neural
score is not centipawns, a percentage or a calibrated win probability; checkers'
material score counts White minus Black, with kings weighted twice. Do not compare
the scales across games. `ESTIMATE` remains an estimate regardless of magnitude.
`TERMINAL` and `FORCED` require their actual reported outcome, winner and termination
semantics; do not manufacture a proof from a high score, a PV or a graph path.
Direct evaluator output, child-derived backup and the value actually used for
selection remain distinct. The graph illustrates considered continuations; it
does not claim the selected move follows from the largest rounded score alone.

## Capture bounds, failure and lifecycle

Validate limits against upstream hard ceilings before the search. Start the
capture deadline before touching the completed graph. Bound visited nodes,
inspected edges, depth, PV length, string sizes and encoded bytes while collecting
them; check the deadline during traversal and conversion. Do not call the existing
unbounded snapshot exporter first, sort the entire graph, copy whole parent lists,
or format an unlimited PV and then slice it. Priority can be root, reported chosen
branch/PV where available, then a deterministic bounded traversal of existing
children. It must not consume the search RNG or reorder the live graph.

Read counters in constant time. Never expand an unopened child, call a model or
oracle again, rerun backup, replay the search or create additional evaluations.
Game-aware name conversion may use existing states and rules but must stop within
the capture bounds. If a legal PV cannot be converted within bounds, return a
shorter explicitly truncated line or omit it; never parse debug text as an API.
The time ceiling is cooperative, not an operating-system interruption guarantee;
the existing worker CPU/wall limits remain authoritative.

An oracle or non-search player returns `unsupported` with `no_search`, without
invented zero counts. Missing capabilities can produce a useful partial summary.
Limit exhaustion returns `truncated` only for valid retained data. Conversion or
receiver failure drops evidence and leaves the finalized recommendation intact;
log only a bounded diagnostic code. Receiver code is trusted caller code and must
be cheap; its arbitrary execution time cannot be promised by this API. Search
failure, cancellation or worker death has no completed summary and no deferred
capture job. An outer timeout still kills and reaps the worker as today.

Release live search/player/model ownership in the current cleanup path even when
capture fails. Do not retain a tree or close over a state in a callback. The
persistent worker keeps imports only. Detached evidence survives only with that
request's saved game evidence; undo/reset/next reply discard it, and alternative
previews never alter either real game. No persistent traces or cross-request cache
are needed for this proposal.

## Ownership and acceptance before adoption

Ownership follows [the ecosystem contract](https://github.com/victorgabillon/chipiron/blob/main/docs/ecosystem.md):

- **Chipiron maintainers** own the player hook, game adapters, action conversion,
  fast paths and published package bridge. **R** is the current upstream
  integration coordination contact; P's prior integration is complete. This
  proposal does not assign either contact new scientific or implementation work.
- **Anemone maintainers** own bounded completed-search capture, runtime counter
  definitions, PV selection, graph identity and value provenance. Reuse its debug
  snapshot machinery without exposing an unbounded exporter as a website contract.
- **Valanga maintainers** own value/protocol semantics. Consult them if a shared
  value contract needs clarification; the initial hook needs no Recommendation
  schema change. **Atomheart maintainers** own legal action/replay semantics if an
  adapter exposes a genuine gap.
- **W / chipiron-website** owns serialization at its boundary, request identity,
  accessibility, beginner explanations and released-package consumer validation.

No dedicated upstream visualization owner is established by the current reviewed
handoff. W has addressed the precise requirements to R and the Chipiron/Anemone
maintainers in the existing shared coordination file. Acceptance is pending;
this document is not an approval or assigned implementation task.

Upstream regressions should prove the hook is unused by default; on/off preserve
the same recommendation, values, search budget and RNG continuation; unsupported
fast paths remain legal; and exceptions cannot retain a graph or change a move.
Use small deterministic transposition/cycle fixtures for every bound, malformed
values, forced/terminal outcomes, long names and deadline exhaustion. Test legal
chess PV conversion, checkers multi-jumps and equal boards with different histories.
Ensure retained totals differ honestly from full observed counters and that capture
never calls an evaluator or search again.

After upstream owners agree, qualify one official released package combination
through the existing website dependency-update PR. Compare identical positions,
model, seed, branch budget, one-CPU limits and worker lifecycle with capture off/on:
cold/warm p50/p95, alternating games, concurrency, peak memory, bytes, capture and
serialization time, cancellation, timeout, recycling and cleanup. The proposed
review gate remains no strength or budget change and at most 5% or 20 ms additional
warm p95, whichever is larger; the 10 ms capture ceiling is a proposal, not measured
evidence. If it does not fit, retain W6's candidate view and use recorded examples
outside gameplay. No unreleased dependency or local upstream source is adopted.

The only outstanding public/scientific contract decisions are upstream acceptance
of this hook and schema, exact counter/value/PV semantics for the supported runtime,
and agreed hard capture ceilings. UI wording and implementation details remain
website decisions. There is no request to begin W7 implementation in this mission.
