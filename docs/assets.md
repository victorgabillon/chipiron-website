# Asset provenance

The interface uses local website CSS/JavaScript, system fonts, Unicode chess
characters and CSS checkers discs. It loads no CDN libraries, remote fonts or
external piece images. The unused chessboard.js distribution, duplicate CSS and
Wikipedia piece images were removed from the current source and container.
Their historical versions and license remain available through Git history.

The [Chipiron squid](../flaskapp/static/Chipiron.svg) and
[horizontal logo](../flaskapp/static/Chipiron-horizontal.svg) are the original
project artwork. The branching arms trace possible moves. The orange tip marks
the move the engine chooses. Both SVGs are served locally from the wheel and
the deployment image, with no external fonts or scripts.

Website source is GPL-3.0-only; see [LICENSE](../LICENSE). The new board code is
website source, with no copied third-party board engine. The Downloads HTML was
used as a visual reference for the cream/green palette and board/inspector layout.
The opening explanation is labelled editorial commentary, not current search output.

The three model assets retain their immutable source, hashes and upstream MIT
declaration in [the model manifest](../flaskapp/models/prelu_no_bug/manifest.json)
and [model license](../flaskapp/models/prelu_no_bug/MODEL_LICENSE.md). Python wheels
retain their own distribution metadata/licenses. The full published Chipiron
dependency set is locked rather than repackaged under the website license.
