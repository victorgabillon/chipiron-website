# Educational search visualization proposal

Keep ordinary gameplay fast and make the evidence inspectable after the engine
replies. Start with the evaluations already returned by the released player;
introduce a bounded search graph only through an agreed released interface.
The website owns wording, layout, interaction and JSON presentation. Anemone owns
search semantics; Chipiron owns the game/player integration. No upstream change or search trace collection is implemented. W6 adds only the
opt-in website presentation described below.

## W6 candidate panel

The optional candidate panel is included in the approved W6 production revision.
It defaults off independently for each game.
Enabling it before a move retains only the released Recommendation's existing
root and child values; it never starts a second search. Five candidates appear
initially, with a button for the bounded remaining list. Selection shows a read-only position on the main board through `/api/position`,
using the full pre-reply history plus the candidate. Live input stays blocked until
Return to game or Escape. Adjacent previous/next controls follow the displayed
order; recorded-history preview uses the same controls. The actual game history
and engine request remain unchanged.
Undo, reset and the next move clear obsolete evidence; switching preserves each
game's completed evidence and cancels outstanding preview requests.

A board-adjacent link leads to this optional control or
completed comparison. The played move stays first; alternatives sort by their
reported White-perspective score, lowest first, with stable ties. This is display
ordering, not an explanation of the engine's selection rule. A zero-centred bar
compares estimates against the largest absolute estimate in the bounded reported
set, including hidden rows; the relative scale may change between positions.
Raw numbers and certainty labels remain primary. Terminal/forced outcomes are
labelled separately and are never plotted as estimates. No scores, search calls,
budgets or dependencies change. [Current local screenshots and genuine replies](review/README.md).

The local contract is `include_evidence: true` on `/api/move`, with optional
`search.evidence` schema1, source `released_recommendation`, full source `moves`,
game, White perspective, evaluator scale, optional root value, reported legal
candidates and explicit truncation/serialization time. Bounds are 32 candidates
and 16 KiB including history. Unsupported or malformed values are omitted rather
than inventing data or failing a legal reply. The broader graph contract below
remains a future proposal; no PV, graph, explored-count or streaming support was added.

[Genuine interactive recorded-evidence prototype](review/w6-candidates.html) and
[desktop/phone screenshots](review/README.md) support owner review offline.
The prototype labels itself a replay, contains actual released-engine values and
rules-generated positions, and does not run searches or contact a server.
Local paired measurements preserved identical moves for all nine off/on pairs:
warm off median296.74ms/p95368.76ms (8 samples), on median289.67ms/p95381.88ms
(9 samples). Serialization median0.085ms/p950.120ms; largest block3716bytes.
The 13.12ms p95 difference is within the proposed20ms review threshold, but this
small, unconstrained-host sample is not a Cloud Run or strength benchmark.
[Measurement identities and source hashes](review/w6-measurements.json).

## Released interface findings

This review inspected the installed wheels, not a sibling development checkout:
**Chipiron 0.3.0**, **algorhino-anemone 0.8.0**, **Valanga 0.3.0**, in
`/home/pompote/oldata/victor/chipiron-website-runtime-20261228/venv/lib/python3.14/site-packages`.
Their `*.dist-info/METADATA` lines 2–3 establish these names/versions. The website
pins the official Chipiron wheel SHA-256
`ece7c27059481ccc686c0ed1d28436a36c3108b379b59f66519cf677ed9d2301`
and Anemone wheel SHA-256
`ba354e343b23651b9b4888ff320bc92f503d13a2e1e8f37fdda9efc05806e29f`
in `requirements.lock`. The source references below are relative to that installed
`site-packages` directory; line numbers describe these exact releases.

| Evidence | Released capability | Website boundary / limitation |
| --- | --- | --- |
| Chosen move, selection duration, complete response duration, setup duration, configured branch limit | Website measures these around the released call | These are measurements or configuration, not positions explored or search depth. The 500-branch budget is not an observed node count. |
| Root evaluation and candidate move evaluations | `valanga/policy.py:20–27` defines `Recommendation.evaluation` and `branch_evals`; `anemone/tree_exploration.py:813–825` populates them | Already returned by `Player.select_move`; the deployed W6 image retains these values only when the user opts in. |
| Which candidate moves were evaluated | `anemone/tree_exploration.py:147–160` maps existing root child links to named values, skipping absent children | Say “evaluated candidates”, not “all legal moves”. An absent move has no reported evaluation; it is not worse or impossible. |
| Actual positions and branches represented in a search | `anemone/trees/tree.py:35–42` maintains `nodes_count` and `branch_count`; `anemone/tree_exploration.py:99–104` returns the tree with the recommendation | Available when driving the public Anemone runtime; not included in Chipiron’s normal `Recommendation`. Branch openings and nodes are different quantities, including when a node already exists. |
| Principal variation (PV) | `anemone/node_evaluation/tree/node_tree_evaluation.py:363–366` exposes `best_branch_sequence`; debug snapshots carry `principal_variation` | The runtime contains this evidence, but Chipiron’s selected recommendation does not promise a named PV. `Value.line` is only an optional list of branch keys (`valanga/evaluations.py:41–52`); it must not be relabeled as a guaranteed PV. |
| Search graph and value provenance | Public `TreeSnapshotAdapter`, `DebugTreeSnapshot`, `snapshot_to_json`, live/replay tooling are exported by `anemone/debug/__init__.py:67–104` | Already implemented in the released search library. A stable Chipiron bridge, bounded capture and cost qualification remain necessary for this website. Do not copy search/debug implementation into the website. |
| Search progress | `Player.select_move(..., notify_percent_function=...)` forwards the callback (`chipiron/players/player.py:73–98`); Anemone calls it every ten iterations (`anemone/tree_exploration.py:789–798`) | Progress is branch-budget consumption (`anemone/progress_monitor/progress_monitor.py:249–255`), not confidence or remaining seconds. Current website IPC is final-result only. Streaming is a separate measured feature, not required for better thinking feedback. |
| Expansion and backup events | Released debug events include node selection, planned openings, child links, direct values and backup changes (`anemone/debug/events.py:6–78`) | An opt-in observable facade exists. Event count, payload and instrumentation cost are not measured here; no live animation should be enabled by default on this evidence alone. |

`chipiron/players/player.py:80–98` rebuilds runtime state from the snapshot and
returns the adapter’s recommendation. Both game adapters delegate to their
selector (`chipiron/environments/chess/players/adapters/chess_adapter.py:82–92`,
`chipiron/environments/checkers/players/adapters/checkers_adapter.py:57–68`).
`anemone/tree_and_value_branch_selector.py:46–62` creates a fresh exploration,
seeds its random generator, explores, and deliberately returns only the
recommendation. Accessing implementation attributes on a player to capture that
otherwise discarded tree would bind the website to wiring details. Prefer a
small supported upstream evidence option rather than such attribute traversal.

[Open the offline interactive visual prototype](search-visualization-prototype.html).
It illustrates the proposed interaction without runtime statistics or network calls.

## Reader experience

Preserve the approved cream/green palette, typography and overall layout. The
existing “Last engine move” card stays concise: move, measured search time and
response time. Add a collapsed **Why this move?** region when genuine candidate
evidence is available. It contains at most five candidate rows, with the selected
move marked in text and colour, the evaluation perspective and certainty, and
an explanation that this is a finite search estimate. Opening the region never
launches another search.

Clicking a candidate previews its immediate legal resulting board in a separate
analysis view. It must not alter either live game’s move history, reset state,
submit an engine request or change the search budget. Provide the same actions
with keyboard buttons; retain focus and announce the selected candidate briefly.
The table is the accessible primary representation.

Once bounded genuine graph capture exists, add **Explore the search** inside that
region. Show the root and a small set of actual expanded branches, with the
reported PV emphasized. Node selection shows a miniature board and direct versus
backed-up evaluation, when those fields exist. A path is a possibility considered,
not a prediction or a proof. Missing, truncated and unopened branches are explicit.
Transpositions are shared positions with multiple incoming edges; a tree-shaped
render may repeat a visual occurrence, but must preserve a shared identity and
must not double-count it in the displayed position total.

On phones, stack board preview, candidate list and graph; use focusable node
buttons plus a text path list. Avoid tiny drag-only controls, page-level horizontal
scroll and animation that conveys information exclusively through motion. Respect
reduced-motion preferences. Close returns focus to the disclosure control.

The visual prototype is a presentation proposal. Its generic graph must be
persistently labelled **Architecture illustration — not this move’s search**.
Use named conceptual stages or symbolic positions rather than invented counts,
evaluations, depths or purported engine explanations. A future captured example
must show its source position, package/model identities, budget and capture mode.

## Meaning of the numbers

A value is `score`, `certainty` and optional exact outcome metadata, not a win
probability (`valanga/evaluations.py:33–52`). Both selected game evaluators report
from White’s perspective. The checkers material evaluator counts men plus twice
kings, White minus Black
(`chipiron/environments/checkers/players/evaluators/checkers_piece_count.py:23–42`,
`:96–111`); chess’s Anemone adapter labels its evaluation “Value white”
(`chipiron/environments/chess/players/evaluators/boardevaluators/anemone_adapter.py:47–49`).
Do not convert the neural chess score to centipawns or label either score as a
percentage. Keep exact terminal/forced outcomes separate from heuristic estimates.
Do not compare scores across the two games.

Candidate values are the search’s current effective child values. On partially
opened nodes Anemone may select direct evaluator coverage over child-derived
coverage under its objective; on fully opened nodes it uses child-derived values
(`anemone/node_evaluation/common/canonical_value.py:106–132`). Explain this as
“the engine’s current estimate after considering these continuations”, not
“exhaustive minimax proof”. The reported root evaluation and selected branch value
need not be identical; keep both labels distinct. Choice rules and modifiers can
select among equivalent candidates or prefer progress; the highest rounded
number alone is not a faithful explanation of the chosen move.

## Proposed website data contract

Add an optional versioned `evidence` member alongside existing result fields;
absence preserves current gameplay. This is a proposed contract, not an assertion
that the current endpoint exports it.

| Field | Meaning and bounds |
| --- | --- |
| `schema_version` | `1`, validated before rendering. |
| `source` | `released_recommendation`, `released_runtime_snapshot` or `illustration`; never silently mix them. |
| `position_id` | Digest of game plus complete canonical input history and relevant rules; ties evidence to the exact pre-reply position. |
| `identity` | Website commit, released package versions/wheel identity, evaluator/model identity, seed and configured branch budget; reuse the existing identity contract. |
| `root_value` | Optional finite scalar, explicit perspective/scale, certainty enum and structured exact outcome; unsupported fields stay absent. |
| `candidates` | Bounded named legal moves and their reported values; include the selected move when reported, mark any omission/truncation. Do not invent entries for unreported legal moves. |
| `positions`, `branches` | Optional observed runtime counts, each named for the release’s actual semantics. Never fill them with configured limits or graph display size. |
| `pv` | Optional bounded sequence of named legal actions, obtained from the reported PV with game-aware conversion; explicit `truncated` flag. No inferred continuation. |
| `graph` | Optional detached nodes/edges, request-local IDs, structured values, provenance and named actions; shared node IDs preserve transpositions. |
| `capture` | Mode, measured capture/serialization milliseconds, bytes, original/displayed counts and truncation reason. |

Serialize only plain allowlisted primitives. Validate move names against the
reconstructed legal position, finite numbers and certainty values. Escape all
labels as text. Never send live Python objects, pickles, absolute filesystem
paths, model contents, internal exception dumps or arbitrary debug HTML to the
browser. Values from a malformed optional evidence block must not invalidate an
otherwise valid legal engine move; omit the block and log a bounded diagnostic.

## Performance and isolation gates

Stage 1 should serialize only already returned candidate values after selection;
no second search, evaluation, legal successor expansion or debug recorder in the
ordinary request. Propose a 16 KiB evidence ceiling and at most 32 candidate
entries, with explicit truncation; the reader initially displays at most five.
These are proposed presentation bounds, not measured safe thresholds. Validate
the chosen policy against positions with more legal actions before release.

Stage 2 should start with opt-in completed-search capture, not per-iteration graph
snapshots. The released `TreeSnapshotAdapter.snapshot` walks the whole reachable
graph (`anemone/debug/snapshot_adapter.py:34–116`), builds labels/metadata, and has
no max-node/depth/time argument. Limiting the browser to 40 nodes afterwards does
not bound capture overhead or memory. A bounded capture interface or an upstream
budgeted view must be agreed first. Keep the existing gameplay request deadline,
CPU budget, one-search admission and process memory ceiling inclusive of capture.
Never retain live search trees across games or requests just to support inspection.
Discard detached evidence with the browser’s saved game/reset lifecycle.

Before enabling either stage, compare instrumentation off/on on identical chess
and checkers positions, released packages/model, seed, branch budget, one-CPU
limit and process lifecycle. Check chosen move/result equivalence, cold/warm p50
and p95, alternating games, concurrency refusals, evidence bytes and peak process
memory. Separately time capture and JSON serialization. Proposed acceptance:
no search-strength/budget change, no extra searches, no timeout/recovery regression,
and at most 5% or 20 ms additional warm p95 (whichever is larger). These are review
gates, not measured achievements. If the overhead does not fit, ship the candidate
view alone or make recorded educational examples available outside ordinary play.
No expensive instrumentation benchmark was launched for this proposal.

## Upstream coordination request draft

Route through the existing repository owners documented in
[Chipiron’s ecosystem guide](https://github.com/victorgabillon/chipiron/blob/main/docs/ecosystem.md):
Chipiron owns game/player/operator integration; Anemone owns game-independent
search, backup and checkpoint execution; Valanga owns shared protocol types.
The requirements have been addressed to R and the Chipiron/Anemone maintainers in
the existing shared coordination file. R is the current upstream integration
contact; acceptance and a dedicated visualization implementation owner remain
pending. This separate W7 workstream does not gate the current website iteration.

> Chipiron website consumes released Chipiron 0.3.0 / Anemone 0.8.0. We can use
> the existing Recommendation evaluation and branch_evals immediately after
> consumer validation. We request an owner-routed, optional detached evidence
> result from the normal game-player selection interface, retaining its current
> default behavior. Please agree where that bridge belongs and reuse Anemone’s
> public runtime/snapshot capabilities rather than adding a second search engine.
> The first needed fields are observed node/branch counts, a named PV and a
> bounded completed-search graph with value provenance. Capture must have explicit
> node/edge/depth/byte or time bounds before traversal, work for chess and
> checkers, preserve shared nodes, and never require debug servers, disk traces
> or additional evaluation. Please clarify score perspective/scale, optional
> Value.line semantics, exact-value labeling, versioning and snapshot support
> guarantees. The website will own JSON presentation, educational text and
> accessibility. We will compare move identity, p50/p95, CPU and peak memory with
> capture disabled/enabled before requesting a new official release pin.

Do not change a sibling checkout, couple production to local source or adopt an
unreleased dependency as part of this proposal. A subsequent
released package proposal must follow the website’s existing dependency-update
and consumer-validation workflow.

[Minimum upstream interface proposal](search-evidence-interface.md) specifies the
optional bounded completed-search hook, semantics, ownership and adoption gates;
it is a design document only, with no W7 implementation.
