"""Loopback-only browser fixture; no engine-performance claims."""

import time
from copy import deepcopy

from werkzeug.serving import make_server

from flaskapp.flask_app import create_app
from flaskapp.games import QUALIFIED_SEARCH_BUDGETS, CheckersPosition, ChessPosition, build_position
from tests.test_games import state_at


def delayed_reply(game, moves, *, include_evidence=False, search_budget=500):
    time.sleep(0.8)
    move = build_position(game, moves).legal()[0]["name"]
    return {"move": move, "elapsed_ms": 0, "request_ms": 800, "tree_branch_limit": search_budget}


if __name__ == "__main__":
    # Fixture-only second choice proves session/request wiring, not qualification.
    QUALIFIED_SEARCH_BUDGETS["chess"] = (500, 1000)
    app = create_app({"SEARCH": delayed_reply})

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
