"""Verify a version's source and S3 evidence before production deployment."""
import argparse
import json
import os
import re
import subprocess
from pathlib import Path

import boto3

BUCKET = "trangntt343-retail-devops-artifacts"


def git(*args):
    return subprocess.check_output(["git", *args], text=True).strip()


def verify(s3, tag, rollback):
    if not re.fullmatch(r"v(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2}", tag):
        raise ValueError("Expected a release tag like v1.0.0")
    sha = git("rev-parse", "--verify", f"refs/tags/{tag}^{{commit}}")
    git("merge-base", "--is-ancestor", sha, "refs/remotes/origin/main")
    if not rollback and sha != git("rev-parse", "HEAD"):
        raise ValueError("Tag does not match checked-out commit")
    key = f"releases/{tag}/release.json" if rollback else f"staging-passed/{sha}.json"
    record = json.loads(s3.get_object(Bucket=BUCKET, Key=key)["Body"].read())
    if record.get("sha") != sha or (rollback and record.get("tag") != tag):
        raise ValueError(f"Commit or version mismatch in {key}")
    return sha


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--tag", required=True)
    parser.add_argument("--rollback", action="store_true")
    args = parser.parse_args()
    sha = verify(boto3.client("s3"), args.tag, args.rollback)
    print(f"Verified {args.tag} at {sha}")
    with Path(os.environ["GITHUB_OUTPUT"]).open("a") as out:
        print(f"sha={sha}", file=out)


if __name__ == "__main__":
    main()
