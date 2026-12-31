"""Small, versioned editorial boundary. No I/O until an editable page asks for it."""

import hashlib
import json
import re
import threading
import time
from dataclasses import dataclass, replace
from urllib.parse import parse_qs, urlsplit

SCHEMA = 1
MAX_BYTES = 8192
FRESH_SECONDS = 12
FETCH_SECONDS = 1
VIDEO_ID = re.compile(r"[A-Za-z0-9_-]{11}\Z")
FIELDS = {"learn.intro", "ecosystem.intro", "encore.youtube_id"}
LEARN = (
    "Play chess or 8×8 checkers against Chipiron, share a local game with another person, "
    "or ask Chipiron to play each side one move at a time. This page explains its search, "
    "the scores it reports and the alternatives you can inspect after a reply."
)
ECOSYSTEM = (
    "Chipiron connects Python libraries for game rules, tree search, neural evaluation "
    "and configuration. Some search and game operations also have optional Rust backends."
)


class InvalidContent(ValueError):
    pass


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise InvalidContent("Duplicate key")
        result[key] = value
    return result


def decode(raw, max_bytes=MAX_BYTES):
    if not isinstance(raw, bytes) or len(raw) > max_bytes:
        raise InvalidContent("Content exceeds 8 KiB")
    try:
        return json.loads(raw.decode("utf-8"), object_pairs_hook=unique_object)
    except (UnicodeError, ValueError, RecursionError) as error:
        raise InvalidContent("Invalid UTF-8 JSON") from error


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()


def sha256(raw):
    return hashlib.sha256(raw).hexdigest()


def plain_text(value):
    if not isinstance(value, str) or not value.strip() or len(value) > 1500:
        raise InvalidContent("Expected 1–1500 characters of plain text")
    if any(ord(c) < 32 and c != "\n" or ord(c) == 127 for c in value):
        raise InvalidContent("Control characters are not supported")
    if re.search(
        r"[<>{}`]|(?:[a-z][a-z0-9+.-]*://|www\.|javascript:|data:|mailto:|tel:|@import)",
        value,
        re.I,
    ):
        raise InvalidContent("Markup, templates, CSS and URLs are not editorial text")
    try:
        value.encode("utf-8")
    except UnicodeError as error:
        raise InvalidContent("Invalid Unicode") from error
    return value


def normalize_video(value):
    """Normalize only supported links; never fetch the link or infer availability."""
    if isinstance(value, str) and VIDEO_ID.fullmatch(value):
        return value
    if not isinstance(value, str):
        raise InvalidContent("Expected a YouTube ID or supported HTTPS link")
    url = urlsplit(value)
    if url.scheme != "https" or url.fragment or url.username or url.password or url.port:
        raise InvalidContent("Unsupported YouTube link")
    query = parse_qs(url.query, strict_parsing=True)
    if url.netloc == "youtu.be" and not query:
        result = url.path.removeprefix("/")
    elif url.netloc in {"youtube.com", "www.youtube.com"} and url.path == "/watch":
        if set(query) != {"v"} or len(query["v"]) != 1:
            raise InvalidContent("Use a plain watch link without timing/tracking parameters")
        result = query["v"][0]
    else:
        raise InvalidContent("Unsupported YouTube link")
    if not VIDEO_ID.fullmatch(result):
        raise InvalidContent("Invalid YouTube ID")
    return result


@dataclass(frozen=True)
class Content:
    learn: str = LEARN
    ecosystem: str = ECOSYSTEM
    video: str | None = None
    publication_id: str = "0" * 32

    def document(self):
        return {
            "schema_version": SCHEMA,
            "publication_id": self.publication_id,
            "fields": {
                "learn.intro": self.learn,
                "ecosystem.intro": self.ecosystem,
                "encore.youtube_id": self.video,
            },
        }

    @property
    def raw(self):
        return canonical(self.document())

    @property
    def digest(self):
        return sha256(self.raw)


def validate(raw):
    value = decode(raw)
    if not isinstance(value, dict) or set(value) != {"schema_version", "publication_id", "fields"}:
        raise InvalidContent("Unknown or missing document keys")
    if type(value["schema_version"]) is not int or value["schema_version"] != SCHEMA:
        raise InvalidContent("Unsupported content schema")
    if not isinstance(value["publication_id"], str) or not re.fullmatch(
        r"[0-9a-f]{32}", value["publication_id"]
    ):
        raise InvalidContent("Invalid publication identity")
    fields = value["fields"]
    if not isinstance(fields, dict) or set(fields) != FIELDS:
        raise InvalidContent("Unknown or missing editable fields")
    video = fields["encore.youtube_id"]
    if video is not None and (not isinstance(video, str) or not VIDEO_ID.fullmatch(video)):
        raise InvalidContent("Use an eleven-character video ID, or explicit null to disable")
    return Content(
        plain_text(fields["learn.intro"]),
        plain_text(fields["ecosystem.intro"]),
        video,
        value["publication_id"],
    )


@dataclass(frozen=True)
class ObjectVersion:
    generation: int
    raw: bytes


@dataclass(frozen=True)
class Snapshot:
    content: Content
    generation: int
    state: str


class ContentCache:
    """One coalesced read per process per 12 s; request wait bounded to one second.

    A stuck DNS/socket worker cannot grow a queue: no new worker until it exits.
    Late results are discarded. Text may remain stale; expired films are disabled.
    """

    def __init__(self, store, *, clock=time.monotonic, wait_seconds=FETCH_SECONDS):
        self.store = store
        self.clock = clock
        self.wait_seconds = wait_seconds
        self._lock = threading.Lock()
        self._reading = False
        self._next = 0
        self._valid_until = 0
        self._content = Content()
        self._generation = 0
        self._failure = "cold"

    def _refresh(self, event, started):
        try:
            version = self.store.get()
            content = validate(version.raw)
            with self._lock:
                if self.clock() - started <= self.wait_seconds:
                    self._content = content
                    self._generation = version.generation
                    self._valid_until = self.clock() + FRESH_SECONDS
                    self._failure = ""
                else:
                    self._failure = "timeout"
        except Exception as error:
            with self._lock:
                self._failure = "invalid" if isinstance(error, InvalidContent) else "unavailable"
        finally:
            with self._lock:
                self._reading = False
                self._next = self.clock() + FRESH_SECONDS
            event.set()

    def get(self):
        event = None
        with self._lock:
            now = self.clock()
            if not self._reading and now >= self._next:
                self._reading = True
                event = threading.Event()
                threading.Thread(target=self._refresh, args=(event, now), daemon=True).start()
        if event:
            event.wait(self.wait_seconds)
        with self._lock:
            fresh = self._generation and self.clock() < self._valid_until
            if fresh:
                return Snapshot(self._content, self._generation, "fresh")
            reason = "refreshing" if self._reading else self._failure
            return Snapshot(
                replace(self._content, video=None),
                self._generation,
                f"{'stale' if self._generation else 'cold'}-{reason}-film-disabled",
            )
