# Website visual review

Both games are shown after a human move and a **real Chipiron reply**. Click any
image to view it at full size. Desktop is 1280 pixels wide; phone is 390 pixels
wide. These are full-page captures, so the phone views show the content below
the first screen as well.

The design uses a shared cream-and-green board, clear game switching and a move
history beside the board on desktop. On phones, the board and controls come
first, followed by search measurements, history and rules. Review the piece
contrast, text size, control placement and the amount of scrolling on a phone.

## Chess

The player chose **e4** and the engine answered **e5**. The inspector displays
the measured search time and the configured branch limit separately.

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

Captured on 28 December 2026 from the actual non-root production image at
website commit `193bbcebcde10f853aae0da3f363111815553c66`, using released
**Chipiron 0.3.0**. The visual-review and installed-wheel-check additions do not
change the application, model, runtime lock or container recipe. No browser
fixture or fabricated search measurement was used. The captured timings are
local samples, not Cloud Run performance estimates.

The [capture receipt](receipt.json) records the source/model/image identities,
viewport sizes and displayed move histories. The separate browser regression
checks cover controls, races, promotions, captures and 320-pixel layout behavior.
Phone screenshots use Chrome viewport emulation, not a physical-device test.

The [deployment sequence](../deployment.md#owner-review-and-later-activation)
remains a proposal. These screenshots do not indicate that the website has
been deployed or that production traffic has changed.
