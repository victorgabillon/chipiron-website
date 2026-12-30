# Human Morpion Solitaire

`/morpion` is a human-only 5T page. It uses the installed Atomheart rules through
`MorpionDynamics.next_state` and `all_legal_actions`; there is no second JavaScript
rules engine, AI search, evaluator or training. The browser only draws geometry
and sends a bounded move history to `/api/morpion/position`. Each response replays
and validates that history from the canonical 36-dot start. Responses are not
scientific publications or experiment artifacts.

Focus labels the latest added dot, Last 5 labels five recent additions, and All
numbers shows the chronology. Original dots, added rings and the latest line are
visually distinct. Keyboard users can choose a possible dot or use the complete
legal-line selector; multiple lines through the same new dot remain distinct.
Undo, redo, replay, zoom and SVG export do not invoke a search. Local storage saves
the personal game and numbering preference when available. It is not a cloud
account, and neither the save nor local best is an authenticated scientific record.

The 84-move example was reconstructed from a numbered screenshot. Its geometry is
validated against the released rules, including the terminal position and the
3/6/10 raw legal-line counts after moves 46/47/48. Its original experiment,
producer and chronology are not authenticated. It is labelled a reconstructed
demonstration, never a verified research record. A human continuation from the
example is kept separate from the fresh-game local best. No private experiment
file or research dashboard is exposed.

The web adapter accepts at most 256 actions, bounds action origins to ±64, and
admits one Morpion validation at a time per process. These are service limits, not
changes to 5T rules or a claim that a bounded position is terminal. Malformed,
illegal or oversized input is refused. The existing 16 KiB HTTP request limit,
CSP and engine-search limits are preserved. No server-side game history is kept.
A connection is needed for move validation; local save does not imply offline play.

Qualification covers initial/raw action identity, the complete example and key
prefixes, invalid histories, admission refusal/release, real browser keyboard and
history controls, stale-response rejection, local-best separation and desktop/
mobile layouts. Installed-wheel and offline final-container probes require the
page, assets and canonical rules endpoint. Public release probes keep the new
Morpion check opt-in (`--morpion`) so older rollback targets remain valid.
