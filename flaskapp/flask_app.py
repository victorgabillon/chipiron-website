"""Validated, stateless HTTP game boundary for the pinned Chipiron engine."""

import os
import re

from flask import Flask, g, jsonify, render_template, request
from werkzeug.exceptions import BadRequest, RequestEntityTooLarge, UnsupportedMediaType

from flaskapp.content_store import GCSStore
from flaskapp.editorial import SCHEMA, Content, ContentCache, Snapshot, sha256
from flaskapp.games import (
    QUALIFIED_SEARCH_BUDGETS,
    InvalidGame,
    build_position,
    validate_request,
    validate_search_budget,
)
from flaskapp.identity import build_identity
from flaskapp.morpion import position as morpion_position
from flaskapp.search import SearchBusy, SearchFailed, search


def create_app(config: dict | None = None) -> Flask:
    app = Flask(__name__)
    app.config.update(MAX_CONTENT_LENGTH=16384, SEARCH=search)
    app.config["ENCORE_YOUTUBE_ID"] = os.environ.get("ENCORE_YOUTUBE_ID", "")
    app.config["CONTENT_GCS_BUCKET"] = os.environ.get("CONTENT_GCS_BUCKET", "")
    if config:
        app.config.update(config)
    identity = build_identity()
    candidate = app.config.get("ENCORE_YOUTUBE_ID")
    encore_id = (
        candidate
        if isinstance(candidate, str) and re.fullmatch(r"[a-zA-Z0-9_-]{11}", candidate)
        else None
    )
    content_cache = app.config.get("CONTENT_CACHE")
    bucket = app.config["CONTENT_GCS_BUCKET"]
    if content_cache is None and bucket:
        content_cache = ContentCache(GCSStore(bucket))
    content_source = sha256(bucket.encode()) if bucket else "local" if content_cache else "legacy"

    def page_content():
        g.editorial = (
            content_cache.get()
            if content_cache is not None
            else Snapshot(Content(video=encore_id), 0, "legacy-environment")
        )
        return g.editorial.content

    @app.get("/")
    def index():
        return render_template(
            "index.html", identity=identity, search_budgets=QUALIFIED_SEARCH_BUDGETS
        )

    @app.get("/morpion")
    def morpion():
        return render_template("morpion.html", identity=identity)

    @app.post("/api/morpion/position")
    def morpion_state():
        return jsonify(morpion_position(request.get_json()))

    @app.get("/about")
    def about():
        return render_template("about.html", identity=identity, learn_intro=page_content().learn)

    @app.get("/ecosystem")
    def ecosystem():
        content = page_content()
        return render_template(
            "ecosystem.html",
            identity=identity,
            encore_id=content.video,
            ecosystem_intro=content.ecosystem,
        )

    @app.get("/healthz")
    def health():
        return jsonify(status="ok")

    @app.get("/readyz")
    def ready():
        build_identity()
        return jsonify(status="ready")

    @app.get("/version")
    def version():
        return jsonify(identity | {"editorial_schema": SCHEMA, "editorial_source": content_source})

    @app.post("/api/position")
    def position():
        game, moves = validate_request(request.get_json())
        return jsonify(build_position(game, moves).response())

    @app.post("/api/move")
    def move():
        data = request.get_json()
        include_evidence = False
        options = {}
        if isinstance(data, dict):
            data = data.copy()
            if "search_budget" in data:
                options["search_budget"] = data.pop("search_budget")
            include_evidence = data.pop("include_evidence", False)
            if not isinstance(include_evidence, bool):
                raise InvalidGame("include_evidence must be true or false.")
        game, moves = validate_request(data)
        if "search_budget" in options:
            validate_search_budget(game, options["search_budget"])
        if include_evidence:
            options["include_evidence"] = True
        position = build_position(game, moves)
        if position.response()["outcome"]:
            raise InvalidGame("The game has finished.")
        if position.turn == "white" and options.get("search_budget", 500) != 500:
            raise InvalidGame("White engine moves currently support search_budget 500 only.")
        result = app.config["SEARCH"](game, moves, **options)
        position.push(result["move"])
        payload = position.response()
        payload["search"] = result
        return jsonify(payload)

    @app.errorhandler(InvalidGame)
    def invalid(error):
        return jsonify(error=str(error)), 400

    @app.errorhandler(BadRequest)
    @app.errorhandler(UnsupportedMediaType)
    def malformed(_error):
        return jsonify(error="Send valid JSON with Content-Type application/json."), 400

    @app.errorhandler(RequestEntityTooLarge)
    def too_large(_error):
        return jsonify(error="Request exceeds the 16 KiB limit."), 413

    @app.errorhandler(SearchBusy)
    def busy(error):
        return jsonify(error=str(error)), 429, {"Retry-After": "2"}

    @app.errorhandler(SearchFailed)
    def failed(error):
        return jsonify(error=str(error)), 503

    @app.after_request
    def headers(response):
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; style-src 'self'; script-src 'self'; img-src 'self' data:; object-src 'none'; base-uri 'none'; frame-ancestors 'none'"
        )
        snapshot = getattr(g, "editorial", None)
        if snapshot:
            response.headers["X-Content-Generation"] = str(snapshot.generation)
            response.headers["X-Content-SHA256"] = snapshot.content.digest
            response.headers["X-Content-State"] = snapshot.state
            response.headers["X-Content-Schema"] = str(SCHEMA)
        if request.endpoint == "ecosystem" and snapshot and snapshot.content.video:
            response.headers["Content-Security-Policy"] += (
                "; frame-src https://www.youtube-nocookie.com"
            )
        return response

    return app


app = create_app()
