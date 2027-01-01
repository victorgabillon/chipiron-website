"""Local fake of one versioned object: transactional generation-match, immutable history."""

import sqlite3
from contextlib import closing
from pathlib import Path

from flaskapp.content_store import Conflict
from flaskapp.editorial import MAX_BYTES, ObjectVersion


class LocalStore:
    def __init__(self, path):
        self.path = Path(path).resolve()

    def get(self, generation=None):
        with closing(sqlite3.connect(self.path.as_uri() + "?mode=ro", uri=True, timeout=0.2)) as db:
            row = db.execute(
                "SELECT generation, body FROM versions "
                + (
                    "ORDER BY generation DESC LIMIT 1"
                    if generation is None
                    else "WHERE generation=?"
                ),
                () if generation is None else (generation,),
            ).fetchone()
        if row is None:
            raise FileNotFoundError("Object generation not found")
        return ObjectVersion(*row)

    def put(self, raw, expected):
        if type(expected) is not int or expected < 0 or len(raw) > MAX_BYTES:
            raise ValueError("Invalid conditional write")
        with closing(sqlite3.connect(self.path, timeout=0.2)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute(
                "CREATE TABLE IF NOT EXISTS versions (generation INTEGER PRIMARY KEY, body BLOB NOT NULL)"
            )
            current = db.execute("SELECT COALESCE(MAX(generation), 0) FROM versions").fetchone()[0]
            if current != expected:
                raise Conflict("Live generation changed; make a new review")
            generation = current + 1
            db.execute("INSERT INTO versions VALUES (?, ?)", (generation, raw))
        return ObjectVersion(generation, raw)
