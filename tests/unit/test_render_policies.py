import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "render_aws_policies.py"


def run(*args):
    return subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True)


def test_render_ok(tmp_path):
    r = run("--output-dir", str(tmp_path), "--account-id", "1234-5678-9012", "--region", "ap-southeast-1", "--sub-prefix", "repo:me/retail-devops")
    assert r.returncode == 0, r.stdout
    trust = json.loads((tmp_path / "trust-policy.json").read_text())
    subs = trust["Statement"][0]["Condition"]["StringEquals"]["token.actions.githubusercontent.com:sub"]
    assert subs == ["repo:me/retail-devops:environment:staging", "repo:me/retail-devops:environment:prod"]
    perms = (tmp_path / "permissions-policy.json").read_text()
    assert "123456789012" in perms and "<" not in perms
    variables = dict(line.split(" = ", 1) for line in (tmp_path / "github-variables.txt").read_text().splitlines())
    for purpose in ("landing", "artifacts", "serving"):
        bucket = variables[f"{purpose.upper()}_BUCKET"]
        assert bucket == f"123456789012-retail-devops-{purpose}"
        assert f'"arn:aws:s3:::{bucket}"' in perms


def test_reject_full_sub():
    r = run("--account-id", "123456789012", "--region", "ap-southeast-1",
            "--sub-prefix", "repo:me/retail-devops:environment:staging")
    assert r.returncode == 1


def test_reject_bad_account():
    r = run("--account-id", "12345", "--region", "ap-southeast-1", "--sub-prefix", "repo:me/x")
    assert r.returncode == 1


def test_shared_lab_prefix(tmp_path):
    result = run("--output-dir", str(tmp_path), "--account-id", "123456789012",
                 "--region", "us-east-1", "--bucket-prefix", "student01", "--sub-prefix", "repo:me/a")
    assert result.returncode == 0
    policy = (tmp_path / "permissions-policy.json").read_text()
    assert "arn:aws:s3:::student01-retail-devops-landing/orders/*" in policy
    assert "123456789012:secret:retail-devops/student01/databricks-*" in policy
