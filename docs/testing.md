# Consumer validation

Run from the website checkout in its approved Python 3.14.6 environment.
For development-only preview changes, start with the seven no-engine cases in
`tests/test_local_preview.py`; see [the local editing workflow](local-preview.md).
The full consumer selection remains:

```sh
python -m scripts.check_dependencies
ruff check --no-fix .
ruff format --check .
git diff --check
timeout 90 python -m pytest -q -x tests/test_games.py tests/test_encore.py tests/test_editorial.py tests/test_api.py tests/test_evidence.py tests/test_search.py tests/test_container_runner.py tests/test_image_archive.py tests/test_release.py tests/test_release_updates.py tests/test_release_probes.py tests/test_preview_supervisor.py tests/test_local_preview.py tests/test_morpion.py tests/test_build_cache.py tests/test_phase_timings.py tests/test_search_budget_probe.py
timeout 65 node tests/browser-smoke.mjs
# Use a task-owned empty TMPDIR for the conditional editorial fixture store.
BROWSER_SCOPE=editorial BROWSER_OUTPUT=work/editorial-browser timeout 65 node tests/browser-smoke.mjs
```

The Python checks exercise installed Chipiron 0.3.0 through both real Flask move
routes, not an engine mock. They validate legality rather than an expected move.
They cover draw history restoration, promotions, terminal/invalid positions,
checkers coordinates, mandatory complete captures, crowning, exhaustion/no moves,
request limits, model damage, concurrency refusal, persistent process reuse/recycling,
killed/reaped timeout/cancelled/crashed children, web-owner death and cumulative CPU
allowances. The ordinary CI recipe qualifies the changed production command and
installed wheel without source imports. The installed and container checks opt in
to actual released candidate values on their existing searches. Public production
monitoring keeps the default request compatible with the accepted W5 API.
No scientific training or broad upstream suite runs.

The default HTTP worker regression in `tests/test_search.py` calls `create_app()`
without injecting `SEARCH`. It reuses the deterministic subprocess fixture to
require one child across two requests, then checks recycling, cancellation and
invalid-input refusal. A test-only per-request owner must fail the same child-count
guard while preserving the complete response except elapsed wall time. This proves
the default route's ownership wiring, not real engine speed or container behavior;
keep the existing genuine engine, installed-package and container gates.

The container-runner regression uses a fake Docker executable to interrupt the
supervisor during creation/readiness and make log retrieval fail. It proves
cleanup of the named disposable container and refusal to write a success receipt;
it is not evidence that the actual production image works.

The browser check uses existing Chrome and Node 22's native WebSocket (Node 18
can use an already installed `ws`). Override `CHROME_BIN` and `PYTHON` if needed.
It starts its own loopback server and labels delayed legal replies and special
positions as fixtures. It checks click, drag handlers, keyboard, promotion,
full multi-jumps, last-move paths, terminal display, retry, undo/reset races,
local two-person play and one-at-a-time engine turns with stop/visibility cancellation,
player names/colour pips following board orientation in all three modes without
changing ownership, focus or starting a search, preserving independent games
across switching and background replies, an already
selected game, board-adjacent mobile feedback, expandable
timing explanations and 320/1100-pixel
layouts. Screenshots and receipts go in ignored `work/`. These are UI evidence,
not engine timing evidence. The test-only fixture routes are never packaged.

Educational regressions additionally cover direct opt-in without a new search,
comparison reopening, selected-move preservation, raw-score ordering with stable ties,
negative/zero estimate bars, separate terminal/forced outcomes and expanded
comparison at320px. Position previews remain search-free and game-local. Candidate and recorded-history
previews share the main board, block live input, and support previous/next, Return
and Escape. The 1280×800 check requires the board and first five candidates to fit;
360×800 keeps comparison navigation beside the board. Chess drag feedback captures
the rendered piece container with loaded SVG artwork, centered without the square
or coordinates; passing the SVG image directly gives a file icon in Firefox.
Checkers keeps its disc-only feedback. Handler checks cover both legal drops;
also check a real pointer drag in Firefox when changing this rendering, since
synthetic drag events cannot verify the operating system's drag feedback.
All six local mascots and fonts are checked as assets. The supplied search
illustration is checked in the installed wheel and, when referenced by Learn, by
the existing image asset probe; legacy rollback pages keep their original assets.
Browser checks require its original dimensions and responsive 320/360/1280px
rendering with the illustrative-score caption.
The genuine local design captures are linked from [visual review](review/README.md);
fixture values are presentation evidence, not real engine statistics.

Verify packaging in the approved website environment, independently of the
checkout. Install the built website wheel without resolving or replacing its
already hash-verified dependencies:

```sh
python -c "from setuptools.build_meta import build_wheel; build_wheel('work/dist')"
sha256sum work/dist/*.whl > work/package-wheel.sha256
python -m pip install --no-deps --force-reinstall work/dist/*.whl
WEBSITE_CHECKOUT="$PWD"
export WEBSITE_COMMIT="$(git rev-parse HEAD)"
cd /tmp
timeout 60 python -I "$WEBSITE_CHECKOUT/scripts/check_installed.py" > "$WEBSITE_CHECKOUT/work/package-receipt.json"
```

The isolated interpreter must load both website and engine from `site-packages`.
This checks assets, model verification and genuine legal replies for both games,
including the subprocess import path. No `PYTHONPATH`, editable install or sibling
source checkout is needed. [Container checks](deployment.md) additionally prove
first moves with the network disabled and the actual non-root production command.
They also require the family artwork, every chess piece and each font family over
HTTP from the built image. The public rollback probe keeps this asset check opt-in
so that a retained pre-redesign revision can still be restored and verified.

## Updating dependencies

`pyproject.toml` is authoritative. The current locks were resolved with **uv
0.11.29**, Python 3.14.6, and reduced to the exact selected Linux x86_64 binary
wheel hashes. A full-hash regeneration is also valid; inspect all changed pins.
After an explicitly approved installation/download allowance, use:

```sh
uv pip compile pyproject.toml --python-version 3.14.6 --python-platform x86_64-manylinux_2_28 --extra-index-url https://download.pytorch.org/whl/cpu --index-strategy unsafe-best-match --only-binary :all: --generate-hashes -o requirements.lock
uv pip compile pyproject.toml --extra test --extra lint --python-version 3.14.6 --python-platform x86_64-manylinux_2_28 --extra-index-url https://download.pytorch.org/whl/cpu --index-strategy unsafe-best-match --only-binary :all: --generate-hashes -o requirements-dev.lock
```

This compares the public PyPI and official PyTorch indexes because Torch's exact
`+cpu` build is not on PyPI. Audit selected origins and hashes; do not add private
indexes or credentials. Retain `--only-binary=:all:` and the official CPU index
in the lock header for pip consumers if the resolver omits them. The small
`requirements*.txt` files only forward to these locks. A regenerated development
lock may be self-contained instead of including the runtime lock.

Download with `pip download --require-hashes --only-binary=:all:` before building
and review sizes/backend. Reject CUDA packages or source builds. Verify the
official Chipiron wheel against PyPI/release metadata, update the engine version
and wheel hash in `identity.py`, review API/model compatibility and model license,
then run the checks above plus the offline image check. `check_dependencies.py`
rejects manifest/installed/hash drift. A main checkout is never a production pin.

Dependabot proposes weekly stable Chipiron updates to the manifest and monthly
action updates. The generated CPU locks and recorded identities still require
review; a manifest-only update fails the drift check. No auto-merge or automatic
deployment is configured. Python pre-releases are not requested.

Complete the bot's existing proposal branch with the local helper; it does not
open a competing PR or install packages:

```sh
python -m scripts.update_engine_release 0.X.Y        # inspect official PyPI wheel metadata
python -m scripts.update_engine_release 0.X.Y --apply # approved resolver/download allowance required
```

Use the real published stable version in place of `0.X.Y`. The helper requires
uv 0.11.29, an unyanked official universal wheel, and an exact version/hash. It
updates the manifest, recorded identity and both binary CPU locks. It refuses
changed packaging contracts rather than guessing. A resolver failure can leave
partial proposal edits; keep them for diagnosis and do not merge until the whole
consumer contract passes. Review release notes and model/API compatibility; the
helper deliberately does not choose a different evaluator/model. The drift check
accepts both selected-wheel locks and uv's multiline full-hash form.

The focused release tests fake all cloud/GitHub/Docker boundaries. They cover
untrusted-run/archive refusal, resolved traffic, foreign-change refusal, preview,
promotion recovery, rollback identity, probe legality/concurrency, and update
proposal pins. They qualify the local control logic, not IAM, token exchange,
registry publication, Cloud Run health/metrics or a real rollback. Those need the
separately authorized preview/rehearsal in [the activation guide](deployment-setup.md).

PR and main CI use the same focused consumer checks, without deployment secrets
or `id-token` permission. A successful main build preserves its tested image and
receipt for seven days. An expired artifact requires another complete build/test;
never rebuild during promotion and assume equivalence.

Main CI also checks the compressed archive hash, image-config identity, source
revision and every uncompressed layer digest against the tested container
receipt. The small archive-verification receipt is retained separately from the
large image archive so an operator can review it without downloading the image.
The publisher must repeat archive verification before loading/pushing those bytes.

Cache/timing changes start with `tests/test_build_cache.py`,
`tests/test_phase_timings.py` and `tests/test_release.py`: tiny deterministic
fixtures cover input invalidation, protected-main writes, partial/corrupt/link
refusal, unchanged final-image gates, timer failure/redaction, streaming-process
failure cleanup and manual-run release refusal. They execute no real Docker,
engine, installation or cloud operation. Hosted CI must then establish actual
cold/warm behavior through the full checks. See the
[cache and measurement contract](publication-speed.md#implemented-invalidation-and-trust-contract).

See [response-time analysis](response-time.md) for the distinction between
selection and full engine response, and the persistent import-worker lifecycle.

The preview-supervisor regressions cover the durable workflow contract. Actual
Workflows compilation, service-scoped IAM, observation and guarded tag retirement
are verified during authorized setup; offline checks do not prove cloud execution.

Human Morpion checks use released Atomheart rules without a search. Browser checks
cover on-board keyboard and touch choices, nonoverlapping 44px handles for row,
diagonal, crossing and five-line practice positions, immediate line play, five-dot miniatures for 3–8 on-board alternatives, and a direction/offset grid for
20 real 5T or 19 real 5D choices, including 320px targets, hover/focus/touch,
keyboard activation, cancellation, full-board SVG export and replay reset,
5T/5D save isolation, replay numbering, demonstrated provenance and stale-request
cancellation. For a Morpion-only source edit, `BROWSER_SCOPE=morpion` runs just
that section of the existing browser check and labels the receipt as partial;
ordinary CI still runs the full selection. Final installed/container qualification
also requires its page, packaged assets and both variants; old public rollback
probes opt in with `--morpion` (5T) or `--morpion-5d` (both) only when supported.

## Ecosystem cinema

Editorial schema/store/publisher regressions are in `tests/test_editorial.py`.
They use no cloud services or engine searches. The separate `BROWSER_SCOPE=editorial`
selection runs the existing Encore checks and real 12-second refreshes on the
local-preview app, including copy/video/disable/restore. Supply an empty task-owned
`TMPDIR`; do not overwrite a retained fixture database. This is separate from the
unchanged full browser selection, and both are required by CI. Local browsers still
need OS outbound isolation. See [the editorial contract](editorial-publication.md)
for semantic review, fallback, migration, costs and the remaining public evidence.

`tests/test_encore.py` covers missing/invalid/valid `ENCORE_YOUTUBE_ID`, the exact
leading underscore/hyphen, the six unchanged project cards, the no-JavaScript
YouTube link and the Ecosystem-only CSP extension. The ordinary consumer selection
includes these cases. No video or external network access is needed.

The existing browser harness also runs `tests/encore-browser.mjs`. It intercepts
YouTube requests with an inert player fixture; it does **not** certify real video
availability, playback, audio, fullscreen behavior inside YouTube or exact seek
accuracy. It checks deferred loading, both chapter offsets, keyboard/touch,
Escape/close/Back/Forward, document navigation, focus, reduced motion, contrast,
no-JavaScript fallback and 320/390/768/1440 layouts (plus short landscape).
For a cinema-only change, use `BROWSER_SCOPE=encore` with the same harness; the
receipt explicitly labels this partial selection. Ordinary CI runs every section.
Use the network-isolated browser procedure in `local-preview.md` locally.

The installed-wheel and container HTTP gates require the local cinema assets.
The container probe detects the photo in Ecosystem before requiring them, keeping
legacy rollback targets compatible. A real browser check on the release candidate
must confirm the unlisted video and both chapters before production promotion;
never call intercepted playback a real-video pass.

The room keeps focus on its close control after starting playback, so Escape
remains a site action. After the visitor explicitly focuses the cross-origin
YouTube player (or enters fullscreen), YouTube/browser keyboard handling takes
precedence; the host cannot observe or override its key events. The visible close
control and browser Back still destroy the iframe. Real-video review must cover
this boundary rather than treating an inert iframe as YouTube keyboard evidence.
