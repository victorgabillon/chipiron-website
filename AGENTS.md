# Working in Chipiron Website

Keep HTTP validation and rendering here; game rules and strategy stay in the
released dependencies. Start at [the Flask routes](flaskapp/flask_app.py), then
[the worker](flaskapp/search_worker.py) and [route tests](tests/test_api.py).
The supported boundary is Chipiron 0.3.0: `state_snapshot`, `seed` and
`recommended_name`, with `tree_branch_limit` on the released preset.

Maintain dependencies in `pyproject.toml`; regenerate and review the CPU locks
using [the testing guide](docs/testing.md). Keep wheel/model hashes and runtime
identity coherent. Never substitute a different evaluator or omit published
dependencies silently. Preserve full chess history and Atomheart capture paths.

Use [the focused checks](docs/testing.md), including real HTTP engine checks and
an invalid request. Browser fixtures prove controls/races, not engine performance.
The active recipe is `Dockerfile.web`; preserve unrelated edits to `Dockerfile`.
Follow workspace execution, installation and publication permissions.
