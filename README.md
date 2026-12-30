# Chipiron Website

**[Play chess and checkers online](https://chipiron-759534873716.europe-west1.run.app/)**

Play chess and 8×8 checkers against the official **Chipiron 0.3.0** CPU wheel.
Flask owns HTTP and presentation; Atomheart owns the rules and Chipiron/Anemone
own search. Choose human-versus-Chipiron (you play White), two people sharing the
board, or Chipiron-versus-Chipiron one move at a time. In the latter mode, each
engine turn requires a click; Stop discards an unfinished reply. The browser presents server-generated
legal paths, and mode changes keep the current position.

Use Python **3.14.6** on Linux x86_64. `pyproject.toml` is the maintained dependency
declaration; `requirements.lock` and `requirements-dev.lock` are generated,
hash-verified CPU wheel selections. They retain the release's complete dependency
contract, including its substantial GUI/analytics dependencies. They contain no
CUDA/NVIDIA wheels. No scientific environment is required.

```sh
# In an approved website-only environment:
python -m pip install --require-hashes -r requirements-dev.lock
./scripts/preview.sh
```

Open http://localhost:8080. Saved templates, CSS, JavaScript and artwork reload
automatically. The default **simulated** mode uses legal moves and arbitrary,
clearly labelled scores for visual editing; it runs no engine search. Use
`./scripts/preview.sh --mode engine` for genuine installed-engine replies with
the existing limits. Stop with Ctrl-C before switching modes; the URL stays the
same. Use `--port 8091` if needed. No credentials or downloads are required after
the environment is prepared. See [the local editing workflow](docs/local-preview.md).

`./scripts/run-local.sh` remains the Gunicorn entry point for production-like
checks, without live reload. Both scripts require an activated environment and
report the Git identity with a dirty suffix when website source differs.
`/version`, `/healthz`, `/readyz` and About identify the website, installed engine,
revision and pinned model; the preview banner and `/__preview__/status` separately
identify whether replies are simulated.

Chess uses the released neural preset with the bundled immutable model, with
Syzygy explicitly disabled. No first-move download is needed. A missing or corrupt
model fails startup. Checkers uses the released `CheckersTreePieceCount` preset.
See [model provenance and license](flaskapp/models/prelu_no_bug/MODEL_LICENSE.md).

One owned engine subprocess per Gunicorn worker keeps imports warm. Every search
reconstructs the position, model/player and seeded RNG; no player or search tree
is shared across games. The default 500-branch stopping threshold and one CPU
thread are unchanged. One search is admitted; concurrent requests receive 429. Each job has
a 20-second wall deadline and a 12-second CPU allowance relative to already-used
process CPU (whole-second rlimit granularity). Timeout, cancellation, crash or
invalid IPC kills/reaps the process; the next job starts fresh. The worker recycles
after 100 searches and exits with its web owner. See [measurements and lifecycle](docs/response-time.md).
The UI shows measured selection/response times, not an unavailable branch count
or principal variation.

Chess history is replayed from the initial position and retained for draw rules;
available threefold and 50-move claims are automatic, including a claim available
with an intended move. Checkers uses mandatory forward captures for men, short
kings, complete multi-jumps and crowning that ends the turn. No-move and exhausted
piece positions lose. Checkers repetition/move-count draws are not adjudicated.
Both demos stop after 512 half-moves without assigning a draw. Bodies are limited
to 16 KiB; clients cannot choose arbitrary starting states. The optional
`search_budget` move-request field accepts integer 500 for either game; omission
keeps 500. Chess Black additionally supports 1000 only after the required exact-image
qualification; White-side engine turns and checkers remain 500.
The interface names branch thresholds without promising strength, depth or latency.
See [the budget contract and qualification plan](docs/search-budgets.md).

The responsive board supports click/tap, drag, arrow-key navigation, Enter/Space
selection, promotion choice, full capture paths, undo, reset and engine retry.
Chess and checkers keep independent sessions while the page stays open, including
unfinished positions, orientation and search feedback. Late responses stay with
their originating game and cannot overwrite a newer board intent.

The optional educational panel compares genuine candidate values from the same
completed search. Enable “Include estimates” before a move, then select a row in
Move explorer.
The played move stays first; other candidates sort by their White-perspective
scores: highest first for White and lowest first for Black. Values stay in White’s
perspective. Selecting a candidate previews
its resulting position without changing either game or starting another search.
Estimate bars are relative comparisons, not win probabilities; reported proven
outcomes retain separate labels. [Review the interface](docs/review/README.md).

- [Focused validation and lock updates](docs/testing.md)
- [Container build, explicit deployment and rollback](docs/deployment.md)
- [Educational search evidence proposal and prototype](docs/search-visualization.md)
- [Asset licenses](docs/assets.md)

`Dockerfile.web` is the explicit production recipe. The historical `Dockerfile`
is not used by CI or these commands. The old App Engine configuration and debug
entry points were removed. Deployment and production promotion remain explicit;
the credential-free workflow builds/tests but never publishes or deploys.

Human-only [Morpion Solitaire](docs/morpion.md) is available at `/morpion`, using
the released Atomheart 5T and 5D rules. Its reconstructed example is labelled separately
from authenticated research results; no AI plays on this page.
