# Scientific games family review

The supplied local artwork and fonts now connect Play, Learn and Ecosystem.
Candidate and recorded-history previews use the main board; Return to game,
Escape and adjacent previous/next controls preserve the actual game. The played
move keeps its label. Genuine reported values, White perspective, stable ties
and separate certainty labels remain unchanged.

| Game | Desktop 1280×800 | Phone 360×800 |
| --- | --- | --- |
| Chess | [View](family-chess-desktop.png) | [View](family-chess-phone.png) |
| Checkers | [View](family-checkers-desktop.png) | [View](family-checkers-phone.png) |

These are viewport captures of the actual local application with **genuine
Chipiron 0.3.0 replies**, not the supplied prototype's fixtures. Phone captures
show the board after choosing an alternative; cycling and returning need no
scroll back to the list. Desktop shows the board and first five candidates
together. [Capture identity, exact presentation hashes and replies](family-capture.json).
The checkout includes these presentation changes over the recorded base commit;
the receipt explicitly identifies the uncommitted capture source. Hosted CI
qualifies the final committed package and container separately.

Local chess selection/response: 0.140/1.249 seconds; checkers: 0.189/0.316 seconds.
These single UI samples are not a performance distribution or Cloud Run claim.
No search budget, engine/model identity, worker architecture or dependency changed.

The companion Chipiron change applies the same family to native launcher,
game/replay and read-only research views. Genuine search counts/PV remain a
separate upstream interface proposal; no absent data is synthesized. The ordinary
website gameplay path still omits optional evidence unless explicitly enabled.
Production rollout remains an explicit, separately verified operation.

---

# Current production and next educational review

W6 is approved and promoted at the permanent
[production URL](https://chipiron-759534873716.europe-west1.run.app/).
The exact reviewed revision is `chipiron-w-52399705002-52401023251-1`, source
`ebd1dbc`; promotion52406912032 and production monitor52407546015 passed.
No newer branding or educational image was substituted during promotion.

The **next local iteration** below incorporates F’s integrated squid branding
(main `82c23f9f`) and improves education without another search. The link beside
the board brings the optional control or completed comparison into keyboard focus.
The played move stays first; other candidates sort by their original White-perspective
scores, lowest first, with stable ties. Relative bars compare estimates only;
engine-reported proven outcomes remain separately labelled. Selecting a row still
previews a legal position without changing either game.

| Game | Desktop | Phone |
| --- | --- | --- |
| Chess | [View](education-chess-desktop.png) | [View](education-chess-phone.png) |
| Checkers | [View](education-checkers-desktop.png) | [View](education-checkers-phone.png) |

These are genuine local Gunicorn/released-engine replies, captured at1280×1000
and390×844 with phone touch emulation, not physical-device measurements. All four
images were inspected. [Raw replies, identities and exact source/image hashes](education-capture.json)
retain the base commit and explicitly identify the local UI changes. They are
local design evidence, not the production image or a controlled latency benchmark.
The fixture browser suite separately verifies ordering, unchanged raw values,
zero/negative scores, stable ties, distinct certainty, keyboard interaction,
independent games, no extra searches and expanded comparison at320px.

W7 remains [an upstream interface proposal](../search-evidence-interface.md).
Requirements are addressed to R and the Chipiron/Anemone owners in the existing
shared coordination file; interface acceptance and implementation ownership are
pending. Ordinary gameplay has no graph capture or new dependency.

---

# W5 / W6 visual review

W5 captures below use the exact deployed source8c02008 and official engine through
the public Cloud Run preview, including real desktop and phone touch play.

| Game | W5 desktop | W5 phone |
| --- | --- | --- |
| Chess | [Desktop](w5-chess-desktop.png) | [Phone](w5-chess-phone.png) |
| Checkers | [Desktop](w5-checkers-desktop.png) | [Phone](w5-checkers-phone.png) |

[Cloud Run performance and immutable identity receipt](w5-performance.json).

Historical W6 preview-review receipt below; W6 has since been approved and promoted as recorded above. The approved visual
identity is preserved. Genuine released-engine replies and candidate values were
captured through local Gunicorn, including touch input on a390px phone. Each
alternative uses a separate read-only board; both live games remain intact.

| Game | Desktop | Phone |
| --- | --- | --- |
| Chess | [W6 desktop](w6-chess-desktop.png) | [W6 phone](w6-chess-phone.png) |
| Checkers | [W6 desktop](w6-checkers-desktop.png) | [W6 phone](w6-checkers-phone.png) |

[Open the interactive W6 prototype](w6-candidates.html). This is an explicitly
labelled replay of genuine Recommendation values, with legal resulting positions,
White perspective and evaluator-specific limitations. It works offline and does
not change a live game. For the actual local application, use the existing website
environment to run `python -m gunicorn --config gunicorn.conf.py flaskapp.flask_app:app`,
then enable **Show the engine’s estimates with its next replies** before a move.
No capture server is left running after review.

Updated capture source based on dba227d plus the integration changes; genuine
responses and exact source hashes are retained in [the capture receipt](w6-integration-capture.json). Source hashes and bounded off/on measurements:
[w6-measurements.json](w6-measurements.json). Browser fixtures independently passed
70 control/race/accessibility/layout checks; screenshots use genuine engine replies.

---

# W2–W4 visual review

The approved cream/green palette, typography and overall layout are preserved.
Both games keep independent in-page sessions, including history, orientation,
selection and search feedback. Switching back resumes the unfinished game. Mobile
spacing is reduced; turn/thinking/error feedback sits above the board. A stronger
destination outline, full last-move path and numbered multi-jumps clarify the reply.
Homepage/About now explain cross-game research and distinguish fixed released
evaluators from learning during play.

## Updated genuine game captures

| Game | Desktop | Phone |
| --- | --- | --- |
| Chess | [View desktop](w2-chess-desktop.png) | [View phone](w2-chess-phone.png) |
| Checkers | [View desktop](w2-checkers-desktop.png) | [View phone](w2-checkers-phone.png) |

Captured from local Gunicorn at `a1622b25c9748ff813e2c3de7a747ab963bf7e45` with
actual Chipiron0.3.0 replies, not fixtures. Desktop1280×1000 and phone390×844 with
touch emulation; full-page images, not physical-device claims. Chess desktop shows
a cold first response (2.86s), while phone and checkers show warm replies (0.29–0.34s).
These local UI samples are distinct from the controlled one-CPU timing comparison.
The later owner cancellation guard and documentation/assets do not change these
presentation bytes. [Identity, histories, image hashes and capture mode](w2-receipt.json).
Existing53browser checks separately cover switching/background replies, reset/undo
races, keyboard controls, promotions, complete multi-jumps and responsive layouts.

## W4 educational interface proposal

[Open the interactive offline prototype](../search-visualization-prototype.html).
[Desktop image](w4-prototype-desktop.png) · [phone image](w4-prototype-phone.png).
Its nodes are explicitly symbolic; no search statistics, evaluations or PV are
invented. Stage and node buttons work with normal keyboard controls. The prototype
is outside ordinary gameplay and performs no network request or instrumentation.

[The proposal](../search-visualization.md) identifies genuine released candidate
values available today and the supported upstream bridge needed for counts/PV/
bounded graph capture. The draft owner request remains unsent. Full-graph capture
must be bounded before traversal and measured before enabling it in gameplay.

## Performance and rollout limits

[Measurements and process contract](../response-time.md) ·
[raw performance/lifespan receipt](w2-performance.json).
No new preview was deployed. The old preview and its automatic cleanup remain
unchanged; production promotion still requires separate authorization and live
qualification of this new image.

---

## Earlier approved design captures (retained history)

# Website visual review

Both games are shown after a human move and a **real Chipiron reply**. Click any
image to view it at full size. Desktop is 1280 pixels wide; phone is 390 pixels
wide. These are full-page captures, so the phone views show the content below
the first screen as well.

The design uses a shared cream-and-green board, clear game switching and a move
history beside the board on desktop. On phones, turn/thinking/error feedback sits
immediately above the board; controls, measured times, history and rules follow.
Selecting the active game preserves play, and amber squares show the full last
move, including each checkers landing. Technical timing details expand on demand. Review the piece
contrast, text size, control placement and the amount of scrolling on a phone.

## Chess

The player chose **e4** and the engine answered **e5**. The inspector displays
measured selection and full engine response times. The configured branch limit
and measurement limitations are in the expandable timing explanation.

| Desktop | Phone |
| --- | --- |
| [![Chess desktop: board and search inspector](chess-desktop.png)](chess-desktop.png) | [![Chess phone: board, controls, inspector and history](chess-phone.png)](chess-phone.png) |

## Checkers

The player moved **c3–d4** and the engine answered **h6–g5**. The same controls
and history layout are used, with discs and the piece-count evaluator identified.

| Desktop | Phone |
| --- | --- |
| [![Checkers desktop: board and search inspector](checkers-desktop.png)](checkers-desktop.png) | [![Checkers phone: board, controls, inspector and history](checkers-phone.png)](checkers-phone.png) |

## What these images represent

Captured on 28 December 2026 from local Gunicorn at website commit
`4fa9dbf3561c57fad8c944c30301c609eb04eaa1`, using the approved environment and released **Chipiron 0.3.0**.
The later review/archive-check additions do not change these application bytes. No browser
fixture or fabricated search measurement was used. The captured timings are
local samples, not Cloud Run performance estimates.

The [capture receipt](receipt.json) records the source/model identities,
viewport sizes and displayed move histories. The separate browser regression
checks cover controls, races, promotions, captures and 320-pixel layout behavior.
Phone screenshots use Chrome viewport emulation, not a physical-device test.

The [deployment sequence](../deployment.md#owner-review-and-later-activation)
remains a proposal. These screenshots do not indicate that the website has
been deployed or that production traffic has changed.
