"""The souvenir is local and inert until a configured film is explicitly played."""

import pytest

from flaskapp.flask_app import create_app

VIDEO_ID = "_-OYOEZ-cIw"


def page(value):
    return create_app({"TESTING": True, "ENCORE_YOUTUBE_ID": value}).test_client()


@pytest.mark.parametrize(
    "value",
    ["", None, "https://youtu.be/" + VIDEO_ID, "a" * 12, "a" * 10, VIDEO_ID + "\n", 123, "é" * 11],
)
def test_missing_or_invalid_film_leaves_photo_disabled(value):
    response = page(value).get("/ecosystem")
    html = response.text
    assert 'class="encore-door" type="button" disabled' in html
    assert "encore-family.webp" in html
    assert "encore.js" not in html and "<dialog" not in html
    assert "youtube" not in html and "frame-src" not in response.headers["Content-Security-Policy"]


def test_environment_preserves_complete_id(monkeypatch):
    monkeypatch.setenv("ENCORE_YOUTUBE_ID", VIDEO_ID)
    assert f'data-video="{VIDEO_ID}"' in create_app().test_client().get("/ecosystem").text
    monkeypatch.delenv("ENCORE_YOUTUBE_ID")
    assert 'type="button" disabled' in create_app().test_client().get("/ecosystem").text


def test_configured_film_has_local_lazy_components_and_noscript_fallback():
    client = page(VIDEO_ID)
    html = client.get("/ecosystem").text
    assert 'href="/ecosystem#encore"' in html
    assert f'data-video="{VIDEO_ID}"' in html
    assert '<noscript><p><a href="https://www.youtube.com/watch?v=' + VIDEO_ID in html
    assert "<iframe" not in html
    assert html.count('data-start="0"') == 2 and html.count('data-start="180"') == 1
    for asset in (
        "encore.css",
        "encore.js",
        "family/illustrations/encore-family.webp",
        "family/illustrations/encore-poster.webp",
    ):
        response = client.get("/static/" + asset)
        assert response.status_code == 200 and response.data
    assert page("abcdefghijk").get("/ecosystem").text.count('data-video="abcdefghijk"') == 1


@pytest.mark.parametrize("value", ["", "invalid", VIDEO_ID])
def test_six_existing_project_cards_and_learn_unchanged(value):
    client = page(value)
    html = client.get("/ecosystem").text
    assert html.count('class="project-card ') == 6
    for name in ("Chipiron", "Anemone", "Coral", "Atomheart", "Valanga", "Parsley"):
        assert f"<h2>{name}</h2>" in html
    assert "encore" not in client.get("/about").text.lower()


def test_only_configured_ecosystem_extends_csp():
    client = page(VIDEO_ID)
    base = page("").get("/ecosystem").headers["Content-Security-Policy"]
    assert "frame-ancestors 'none'" in base
    assert (
        client.get("/ecosystem").headers["Content-Security-Policy"]
        == base + "; frame-src https://www.youtube-nocookie.com"
    )
    for path in ("/", "/about", "/morpion", "/version", "/static/encore.js", "/missing"):
        assert client.get(path).headers["Content-Security-Policy"] == base
