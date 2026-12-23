import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "render_aws_policies.py"
OUT = ROOT / "aws" / "policies" / "out"


def run(*args):
    return subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True)


def test_render_ok():
    r = run("--account-id", "1234-5678-9012", "--region", "ap-southeast-1", "--sub-prefix", "repo:me/retail-devops")
    assert r.returncode == 0, r.stdout
    trust = json.loads((OUT / "trust-policy.json").read_text())
    subs = trust["Statement"][0]["Condition"]["StringEquals"]["token.actions.githubusercontent.com:sub"]
    assert subs == ["repo:me/retail-devops:environment:staging", "repo:me/retail-devops:environment:prod"]
    perms = (OUT / "permissions-policy.json").read_text()
    assert "123456789012" in perms and "<" not in perms
    variables = dict(line.split(" = ", 1) for line in (OUT / "github-variables.txt").read_text().splitlines())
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
