"""Loopback-only editing server; never included in the production image or wheel."""

import argparse
import hashlib
import signal
from pathlib import Path
from urllib.parse import urlsplit

from flask import abort, jsonify, request, send_from_directory
from werkzeug.serving import WSGIRequestHandler, make_server

from flaskapp.editorial import ContentCache
from flaskapp.flask_app import create_app
from flaskapp.games import DEFAULT_SEARCH_BUDGET, build_position, validate_search_budget
from flaskapp.search import shutdown
from scripts.editorial_store import LocalStore

ASSETS = Path(__file__).with_name("preview")


class PreviewRequests(WSGIRequestHandler):
    def log_request(self, code="-", size="-"):
        if self.path != "/__preview__/status" or str(code) != "200":
            super().log_request(code, size)


def simulated_reply(game, moves, *, include_evidence=False, search_budget=DEFAULT_SEARCH_BUDGET):
    """Legal first move in name order, with arbitrary fixed display values; no search."""
    validate_search_budget(game, search_budget)
    legal = sorted(build_position(game, moves).legal(), key=lambda move: move["name"])
    result = {
        "move": legal[0]["name"],
        "elapsed_ms": 0,
        "request_ms": 0,
        "tree_branch_limit": search_budget,
        "simulated": True,
    }
    if include_evidence:
        result["evidence"] = {
            "schema_version": 1,
            "source": "local_simulation",
            "game": game,
            "moves": moves.copy(),
            "perspective": "white",
            "scale": "simulation",
            "candidates": [
                {
                    "move": move["name"],
                    "label": move["label"],
                    "selected": index == 0,
                    "value": {"score": (index % 7 - 3) / 10, "certainty": "estimate"},
                }
                for index, move in enumerate(legal[:12])
            ],
            "truncated": len(legal) > 12,
            "serialization_ms": 0,
        }
    return result


def revision(roots, mode):
    """Small metadata scan: additions, removals and saved edits all trigger a reload."""
    entries = [mode]
    for root in roots:
        for path in sorted(root.rglob("*")):
            try:
                if path.is_file():
                    stat = path.stat()
                    entries.append(f"{path}:{stat.st_mtime_ns}:{stat.st_size}")
            except FileNotFoundError:
                continue  # An editor may atomically replace a file during this scan.
    return hashlib.sha256("\n".join(entries).encode()).hexdigest()


def create_preview(mode="simulated", content_store=None):
    if mode not in {"simulated", "engine"}:
        raise ValueError("Choose simulated or engine mode.")
    config = {
        "TEMPLATES_AUTO_RELOAD": True,
        "SEND_FILE_MAX_AGE_DEFAULT": 0,
        "TRUSTED_HOSTS": ["localhost", "127.0.0.1"],
        "CONTENT_GCS_BUCKET": "",  # This preview remains offline even in a cloud-configured shell.
    }
    if content_store:
        config["CONTENT_CACHE"] = ContentCache(LocalStore(content_store))
    if mode == "simulated":
        config["SEARCH"] = simulated_reply
    app = create_app(config)
    roots = (Path(app.root_path) / "templates", Path(app.static_folder), ASSETS)

    @app.before_request
    def local_origin():
        # Also refuse cross-origin requests from an unrelated page open on this machine.
        origin = request.headers.get("Origin")
        if origin and urlsplit(origin).netloc != request.host:
            abort(403)
        if request.headers.get("Sec-Fetch-Site") == "cross-site":
            abort(403)

    @app.get("/__preview__/status")
    def status():
        return jsonify(mode=mode, revision=revision(roots, mode), simulated=mode == "simulated")

    @app.get("/__preview__/assets/<name>")
    def assets(name):
        return send_from_directory(ASSETS, name)

    @app.after_request
    def development_only(response):
        response.headers["X-Local-Preview-Mode"] = mode
        if response.mimetype == "text/html":
            description = (
                "SIMULATED moves, scores and timings. No engine search."
                if mode == "simulated"
                else "REAL installed Chipiron engine. 500 branches by default; 20 s wall / 12 s CPU."
            )
            if request.path == "/morpion":
                description = "HUMAN Morpion. Released rules; no AI or simulated evaluations."
            banner = (
                '<aside id="local-preview" role="note">Local preview · '
                f"{description} <span>Saved edits reload this page and reset games.</span></aside>"
            )
            markup = response.get_data(as_text=True).replace("<body>", "<body>" + banner, 1)
            markup = markup.replace(
                "</head>",
                '<link rel="stylesheet" href="/__preview__/assets/preview.css">'
                '<script defer src="/__preview__/assets/reload.js" '
                f'data-revision="{revision(roots, mode)}" data-mode="{mode}"></script></head>',
                1,
            )
            response.set_data(markup)
        elif mode == "simulated" and request.path == "/static/scripts.js":
            # Adapt only this development response. Production still accepts released
            # evidence exclusively; the fixture never claims released provenance.
            response.direct_passthrough = False
            script = response.get_data(as_text=True)
            expected = 'evidence.source === "released_recommendation"'
            if script.count(expected) != 1:
                raise RuntimeError("Preview evidence adapter needs review after frontend changes.")
            response.set_data(script.replace(expected, 'evidence.source === "local_simulation"'))
        return response

    return app


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("simulated", "engine"), default="simulated")
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--content-store", type=Path, help="Local fake versioned object database")
    args = parser.parse_args()
    if not 1024 <= args.port <= 65535:
        parser.error("Choose an unprivileged port between 1024 and 65535.")
    app = create_preview(args.mode, args.content_store)
    server = make_server(
        "127.0.0.1", args.port, app, threaded=True, request_handler=PreviewRequests
    )

    def stop(_signum, _frame):
        raise SystemExit(0)

    signal.signal(signal.SIGTERM, stop)
    print(f"Local preview: http://localhost:{args.port}/ · mode={args.mode}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        shutdown()


if __name__ == "__main__":
    main()
