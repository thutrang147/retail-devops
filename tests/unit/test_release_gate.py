import io
import json
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import release_gate as gate  # noqa: E402


@pytest.mark.parametrize("tag", ["main", "v1", "v1.0.0-rc", "v01.0.1", "../v1.0.0", "v1.0.0; echo"])
def test_invalid_release_never_calls_git_or_s3(monkeypatch, tag):
    client = Mock()
    runner = Mock()
    monkeypatch.setattr(gate, "git", runner)
    with pytest.raises(ValueError):
        gate.verify(client, tag, False)
    runner.assert_not_called()
    client.get_object.assert_not_called()


@pytest.mark.parametrize("rollback", [False, True])
def test_gate_matches_exact_commit(monkeypatch, rollback):
    sha = "a" * 40
    tag = "v1.2.3"
    runner = Mock(return_value=sha)
    monkeypatch.setattr(gate, "git", runner)
    client = Mock()
    client.get_object.return_value = {"Body": io.BytesIO(json.dumps({"tag": tag, "sha": sha}).encode())}
    assert gate.verify(client, tag, rollback) == sha
    runner.assert_any_call("merge-base", "--is-ancestor", sha, "refs/remotes/origin/main")
    key = f"releases/{tag}/release.json" if rollback else f"staging-passed/{sha}.json"
    client.get_object.assert_called_once_with(Bucket=gate.BUCKET, Key=key)
    client.get_object.return_value = {"Body": io.BytesIO(b'{"sha":"old"}')}
    with pytest.raises(ValueError):
        gate.verify(client, tag, rollback)
