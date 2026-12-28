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
