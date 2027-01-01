"""Loopback-only browser fixture; no engine-performance claims."""

import os
import time
from copy import deepcopy
from dataclasses import replace
from pathlib import Path

from flask import request
from werkzeug.serving import make_server

from flaskapp.editorial import Content, canonical, sha256
from flaskapp.flask_app import create_app
from flaskapp.games import QUALIFIED_SEARCH_BUDGETS, CheckersPosition, ChessPosition, build_position
from scripts.editorial import LOCAL_TARGET, preview, publish
from scripts.editorial_store import LocalStore
from scripts.local_preview import create_preview
from tests.test_games import state_at


def delayed_reply(game, moves, *, include_evidence=False, search_budget=500):
    time.sleep(0.8)
    move = build_position(game, moves).legal()[0]["name"]
    return {"move": move, "elapsed_ms": 0, "request_ms": 800, "tree_branch_limit": search_budget}


if __name__ == "__main__":
    # Fixture-only second choice proves session/request wiring, not qualification.
    QUALIFIED_SEARCH_BUDGETS["chess"] = (500, 1000)
    app = create_app({"SEARCH": delayed_reply})
    if os.environ.get("BROWSER_SCOPE") == "editorial":
        store = LocalStore(Path(os.environ["TMPDIR"]) / "editorial-browser.db")
        store.put(replace(Content(), video="_-OYOEZ-cIw").raw, 0)
        app = create_preview(content_store=store.path)

        @app.before_request
        def delayed_editorial_style():
            if request.path == "/static/main.css" and app.config.pop("DELAY_EDITORIAL_CSS", False):
                time.sleep(0.25)  # DOM presence alone must not qualify multiline rendering.

        @app.post("/_fixtures/editorial")
        def edit_content():
            operation = request.get_json()["operation"]
            edits = {
                "copy": {
                    "field": "learn.intro",
                    "text": 'Un café, « Bonjour » et "hello".\nChoose a local game.',
                },
                "video": {"video": "abcdefghijk"},
                "disable": {"disable": True},
                "restore": {"restore": 1},
            }
            raw = canonical(preview(store, LOCAL_TARGET, **edits[operation]))
            result = publish(
                store,
                raw,
                sha256(raw),
                lambda: LOCAL_TARGET,
                lambda v: {"fixture": v.generation},
                approved=True,
            )
            if operation == "copy":
                app.config["DELAY_EDITORIAL_CSS"] = True
            return result

    @app.get("/_fixtures/<name>")
    def fixture(name):
        if name == "promotion":
            position = ChessPosition([], start="7k/P7/8/8/8/8/8/7K w - - 0 1")
            move = "a7a8n"
        else:
            position = CheckersPosition([], start=state_at(["c3"], ["d4", "f6"]))
            move = position.legal()[0]["name"]
        before = deepcopy(position.response())
        position.push(move)
        return {"before": before, "after": position.response(), "move": move}

    server = make_server("127.0.0.1", 0, app, threaded=True)
    print(server.server_port, flush=True)
    server.serve_forever()
