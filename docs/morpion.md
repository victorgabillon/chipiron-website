# Human Morpion Solitaire

`/morpion` is a human-only 5T / 5D page. It uses the installed Atomheart rules through
`MorpionDynamics.next_state` and `all_legal_actions`; there is no second JavaScript
rules engine, AI search, evaluator or training. The browser only draws geometry
and sends a bounded move history to `/api/morpion/position`. Each response replays
and validates that history from the canonical 36-dot start. Responses are not
scientific publications or experiment artifacts.

The optional `variant` request field accepts exactly `5T` or `5D`; omission keeps
the original 5T contract. Atomheart 0.3.2 supplies both released variants. In 5T,
parallel lines may share an endpoint; in 5D they may not share any dot. Other line
lengths or starting shapes are not exposed by this released interface and are not
offered here. The browser does not reinterpret or convert a history between rules.
Switching variants restores that variant's saved game after server validation;
failed or superseded requests cannot replace the last accepted position.

Focus labels the latest added dot, Last 5 labels five recent additions, and All
numbers shows the chronology. Original dots, added rings and the latest line are
visually distinct. A green spot plays its sole legal line in one tap. A raised
number counts alternatives, leaving centered numerals for move history. Multiple
lines show lettered handles with brackets or distinct origins. With three or
more options, each handle shows a five-dot diagram of the direction and new
dot position. Colors group lines by direction. A click, tap, or
letter plays the exact raw action immediately. Hover, focus and arrow keys only
preview. Enter and Space activate the focused control. Escape cancels the choice.
Undo and redo sit above the board. Opening a practice position or changing its
variant never plays automatically, even when only one line fits.
Undo, redo, replay, zoom and SVG export do not invoke a search. Local storage saves
separate personal games and bests for each variant, plus the numbering preference
when available. Existing 5T saves remain readable. It is not a cloud
account, and neither the save nor local best is an authenticated scientific record.

The first nine practice histories cover same-row overlaps, diagonals, crossings and 2–8
actual alternatives from the supplied board-choice and quick-play prototypes.
All offered 3–8 alternatives also remain legal under 5D. Their moves
and every continuation pass through the same released rules endpoint as human
play. Practice neither replaces a saved game nor increases a personal best.
Changing variants for those nine examples revalidates the same history. The row example
has two choices in 5T and one in 5D. Prototype rules, embedded assets and invented
search measurements are not used by the website.

Crowded spot has 20 lines in 5T after 55 moves and 19 lines in 5D after 42 moves.
The two variants use different legal histories for this exercise.
A line through a fixed point has four directions and five possible offsets.
The grid appears from nine choices and maps each action to its own cell, one
row per direction. Missing options stay blank. The board centers on the dot
while choosing. Export keeps the full board and omits the controls.

The 84-move 5T example was reconstructed from a numbered screenshot. Opening it
selects 5T while preserving the saved 5D game. Its geometry is
validated against the released rules, including the terminal position and the
3/6/10 raw legal-line counts after moves 46/47/48. Its original experiment,
producer and chronology are not authenticated. It is labelled a reconstructed
demonstration, never a verified research record. A human continuation from the
example is kept separate from the fresh-game local best. No private experiment
file or research dashboard is exposed.

The web adapter accepts at most 256 actions, bounds action origins to ±64, and
admits one Morpion validation at a time per process. These are service limits, not
changes to either variant's rules or a claim that a bounded position is terminal. Malformed,
illegal or oversized input is refused. The existing 16 KiB HTTP request limit,
CSP and engine-search limits are preserved. No server-side game history is kept.
A connection is needed for move validation; local save does not imply offline play.

Qualification covers initial/raw action identity, the complete example and key
prefixes, invalid histories, admission refusal/release, real browser keyboard and
history controls, stale-response rejection, local-best separation and desktop/
mobile layouts, variant switching and independent saves. Installed-wheel and
offline final-container probes require both variants. Public release probes keep
these checks opt-in: `--morpion` accepts older 5T targets; `--morpion-5d` requires
both variants. Rollback targets retain their original capability requirements.
