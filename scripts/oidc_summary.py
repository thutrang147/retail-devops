"""Request a GitHub OIDC token and report selected claims, never the token."""

import base64
import json
import os
from pathlib import Path
import urllib.parse
import urllib.request


AUDIENCE = "sts.amazonaws.com"
EXPECTED = "repo:thutrang147/retail-devops"


def repo_prefix(subject):
    """Keep the complete repo segment, including any immutable @ID suffixes."""
    parts = subject.split(":", 2)
    return ":".join(parts[:2]) if len(parts) == 3 and parts[0] == "repo" else None


def main():
    request_url = os.environ["ACTIONS_ID_TOKEN_REQUEST_URL"]
    request_token = os.environ["ACTIONS_ID_TOKEN_REQUEST_TOKEN"]
    separator = "&" if urllib.parse.urlsplit(request_url).query else "?"
    url = request_url + separator + urllib.parse.urlencode({"audience": AUDIENCE})
    request = urllib.request.Request(url, headers={"Authorization": f"Bearer {request_token}"})
    # The JWT is used only in memory. This request goes to GitHub's token endpoint.
    with urllib.request.urlopen(request, timeout=20) as response:
        jwt = json.load(response)["value"]
    payload = jwt.split(".")[1]
    claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
    subject = claims["sub"]
    prefix = repo_prefix(subject)
    actual_aud = claims.get("aud", "(missing)")
    expected_context = os.environ.get("EXPECTED_CONTEXT", "")

    # Report the observed claims and distinguish environment and branch subjects.
    rows = [
        ("Repository", os.environ["GITHUB_REPOSITORY"]),
        ("Environment", os.environ.get("SELECTED_ENVIRONMENT", "none (diagnostic fallback)")),
        ("Issuer (iss)", claims.get("iss", "(missing)")),
        ("Audience (aud)", actual_aud),
        ("Subject (sub)", subject),
        ("GITHUB_SUB_PREFIX", prefix or "Unavailable: subject has no repo segment"),
    ]
    summary = ["# Debug OIDC", "", "These values were decoded from a real GitHub Actions OIDC token.", ""]
    for label, value in rows:
        summary.extend([f"**{label}**", "", "```text", str(value), "```", ""])

    if prefix != EXPECTED:
        summary.append(
            "**Trainer format differs:** the observed prefix above differs from "
            f"`{EXPECTED}`. Preserve any `@ID` values when sending it to your trainer."
        )
    if expected_context and f":{expected_context}:" not in subject:
        summary.append(
            f"**Context differs:** this token does not contain `{expected_context}`. "
            "Do not present it as an environment-based subject."
        )
    if actual_aud != AUDIENCE:
        summary.append(f"**Audience differs:** requested `{AUDIENCE}` but observed `{actual_aud}`.")
    Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a", encoding="utf-8").write("\n".join(summary) + "\n")


if __name__ == "__main__":
    main()
