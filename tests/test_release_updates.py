"""Published release proposals accept exact official identities and generated locks."""

import copy

import pytest

from scripts import update_engine_release
from scripts.check_dependencies import engine_hashes
from scripts.update_engine_release import published_wheel

HASH = "a" * 64


def metadata():
    return {
        "info": {"name": "chipiron", "version": "0.4.0"},
        "urls": [
            {
                "packagetype": "bdist_wheel",
                "filename": "chipiron-0.4.0-py3-none-any.whl",
                "yanked": False,
                "url": "https://files.pythonhosted.org/packages/chipiron.whl",
                "digests": {"sha256": HASH},
            }
        ],
    }


def test_official_stable_release():
    assert published_wheel("0.4.0", metadata())["digests"]["sha256"] == HASH


@pytest.mark.parametrize("change", ["yanked", "source", "foreign", "hash", "ambiguous", "version"])
def test_changed_release_contract_refused(change):
    data = metadata()
    wheel = data["urls"][0]
    if change == "yanked":
        wheel["yanked"] = True
    elif change == "source":
        wheel["packagetype"] = "sdist"
    elif change == "foreign":
        wheel["url"] = "https://example.test/unreleased.whl"
    elif change == "hash":
        wheel["digests"]["sha256"] = "bad"
    elif change == "ambiguous":
        data["urls"].append(copy.deepcopy(wheel))
    else:
        data["info"]["version"] = "0.5.0"
    with pytest.raises(ValueError):
        published_wheel("0.4.0", data)


def test_single_and_multiline_locks_preserve_exact_wheel_hash():
    assert engine_hashes(f"chipiron==0.4.0 --hash=sha256:{HASH}\nnext==1\n", "0.4.0") == {HASH}
    assert engine_hashes(
        f"chipiron==0.4.0 \\\n    --hash=sha256:{HASH} \\\n    --hash=sha256:{'b' * 64}\nnext==1\n",
        "0.4.0",
    ) == {HASH, "b" * 64}
    assert not engine_hashes(f"chipiron==0.4.0 --hash=sha256:{HASH}\n", "0.3.0")


def test_update_prepares_official_pins_and_cpu_locks_without_installing(monkeypatch, tmp_path):
    (tmp_path / "flaskapp").mkdir()
    identity = tmp_path / "flaskapp/identity.py"
    identity.write_text(
        'ENGINE_VERSION = "0.3.0"\ndef identity():\n    return {"engine_wheel_sha256": "'
        + "b" * 64
        + '",}\n'
    )
    manifest = tmp_path / "pyproject.toml"
    manifest.write_text('[project]\ndependencies = ["chipiron==0.4.0", "torch==2.16.0+cpu"]\n')
    monkeypatch.setattr(
        update_engine_release.subprocess, "check_output", lambda *_args, **_kw: "uv 0.11.29\n"
    )
    commands = []

    def resolve(args, **kwargs):
        commands.append(args)
        (tmp_path / args[-1]).write_text(f"chipiron==0.4.0 --hash=sha256:{HASH}\n")

    monkeypatch.setattr(update_engine_release.subprocess, "run", resolve)
    update_engine_release.update("0.4.0", metadata(), tmp_path)
    assert 'ENGINE_VERSION = "0.4.0"' in identity.read_text() and HASH in identity.read_text()
    assert "torch==2.16.0+cpu" in manifest.read_text()
    assert len(commands) == 2 and all(
        command[:3] == ["uv", "pip", "compile"] for command in commands
    )
    for path in ("requirements.lock", "requirements-dev.lock"):
        text = (tmp_path / path).read_text()
        assert (
            "--only-binary :all:" in text
            and "--extra-index-url https://download.pytorch.org/whl/cpu" in text
        )
