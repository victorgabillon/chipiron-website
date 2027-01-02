"""Single private object, standard-library transport; no credentials in the browser."""

import json
import re
import time
import urllib.error
import urllib.request
from urllib.parse import urlencode

from flaskapp.editorial import MAX_BYTES, ObjectVersion


class Conflict(RuntimeError):
    pass


class AmbiguousWrite(RuntimeError):
    pass


class GCSStore:
    def __init__(self, bucket, *, token=None, read_timeout=0.4):
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,61}[a-z0-9]", bucket):
            raise ValueError("Invalid editorial bucket")
        if not 0 < read_timeout <= 5:
            raise ValueError("Object read timeout must be positive and at most five seconds")
        self.bucket = bucket
        self.token = token
        self.read_timeout = read_timeout
        self._token = ""
        self._expires = 0
        # No proxy or redirect can forward this service identity to another host.
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())

    def access_token(self):
        if self.token:
            return self.token
        if time.monotonic() >= self._expires:
            request = urllib.request.Request(
                "http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/token",
                headers={"Metadata-Flavor": "Google"},
            )
            with self.opener.open(request, timeout=0.4) as response:
                data = json.loads(response.read(MAX_BYTES + 1))
            self._token = data["access_token"]
            self._expires = time.monotonic() + min(int(data["expires_in"]), 3600) - 60
        return self._token

    def get(self, generation=None):
        query = "?" + urlencode({"generation": generation}) if generation is not None else ""
        request = urllib.request.Request(
            f"https://storage.googleapis.com/{self.bucket}/current.json{query}",
            headers={"Authorization": "Bearer " + self.access_token(), "Cache-Control": "no-cache"},
        )
        with self.opener.open(request, timeout=self.read_timeout) as response:
            raw = response.read(MAX_BYTES + 1)
            actual = int(response.headers["x-goog-generation"])
        if len(raw) > MAX_BYTES or actual <= 0 or generation is not None and actual != generation:
            raise ValueError("Invalid object response")
        return ObjectVersion(actual, raw)

    def put(self, raw, expected):
        if type(expected) is not int or expected < 0 or len(raw) > MAX_BYTES:
            raise ValueError("Invalid conditional write")
        query = urlencode(
            {"uploadType": "media", "name": "current.json", "ifGenerationMatch": expected}
        )
        request = urllib.request.Request(
            f"https://storage.googleapis.com/upload/storage/v1/b/{self.bucket}/o?{query}",
            data=raw,
            headers={
                "Authorization": "Bearer " + self.access_token(),
                "Content-Type": "application/json; charset=utf-8",
            },
            method="POST",
        )
        try:
            with self.opener.open(request, timeout=5) as response:
                generation = int(json.loads(response.read(MAX_BYTES))["generation"])
            return ObjectVersion(generation, raw)
        except urllib.error.HTTPError as error:
            if error.code == 412:
                raise Conflict("Live generation changed; make a new review") from error
            raise AmbiguousWrite("Inspect live generation and hash; do not retry") from error
        except (OSError, ValueError, KeyError) as error:
            raise AmbiguousWrite("Inspect live generation and hash; do not retry") from error


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None
