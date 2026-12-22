"""Default-branch entry point for the dispatch-only Auto validation workflow."""

import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys

# Replace on the trusted branch with an approved image containing the project's
# dependencies. The checkout and container receive no GitHub credentials.
IMAGE = "python:3.12-bookworm@sha256:1881c05f01b230414fa4b1fc23f0ac4890a34d1ebdfddbf8e06324dc0bf02ff3"


def verify(env):
    """Bind the dispatch to an open same-repository PR at the exact base."""
    repo, number = env["GITHUB_REPOSITORY"], env["PR"]
    branch, head, base = env["DEFAULT_BRANCH"], env["HEAD_SHA"], env["BASE"]
    if (env["GITHUB_REF"] != f"refs/heads/{branch}" or env["GITHUB_SHA"] != base
            or not re.fullmatch(r"[1-9][0-9]*", number)
            or not all(re.fullmatch(r"[a-f0-9]{40}", sha) for sha in (head, base))
            or env["RISK"] not in ("docs", "routine", "high")
            or not re.fullmatch(r"[a-f0-9]{64}", env["POLICY"])):
        raise ValueError("Dispatch requires the default branch and complete PR, commit and policy IDs")
    checks = json.loads(env["CHECKS"])
    if (not isinstance(checks, list) or not checks
            or not all(isinstance(key, str) and key for key in checks)
            or len(checks) != len(set(checks))):
        raise ValueError("Select one or more distinct check IDs")
    request = {"repo": repo.lower(), "pr": int(number), "head": head, "base": base,
               "policy": env["POLICY"], "risk": env["RISK"], "workflow": "auto-validate.yml"}
    encoded = json.dumps(request, sort_keys=True, separators=(",", ":")).encode()
    if hashlib.sha256(encoded).hexdigest() != env["REQUEST_ID"]:
        raise ValueError("Request ID does not match this revision and policy")

    pr = json.loads(subprocess.check_output(["gh", "api", f"repos/{repo}/pulls/{number}"]))
    if (pr["number"] != int(number) or pr["state"] != "open"
            or pr["base"]["ref"] != branch or pr["base"]["sha"] != base
            or pr["head"]["sha"] != head
            or any((pr[side]["repo"] or {}).get("full_name", "").lower() != repo.lower()
                   for side in ("head", "base"))):
        raise ValueError("PR is closed, foreign, or has moved. Refresh it before validation.")


def run(env):
    """Run only the trusted verifier against the independently checked-out head."""
    root = Path.cwd()
    actual = subprocess.check_output(["git", "-C", "revision", "rev-parse", "HEAD"], text=True)
    if actual.strip() != env["HEAD_SHA"]:
        raise ValueError("The checkout does not match the PR head")
    # Keep trusted files immutable. The runner's temp directory, environment
    # files, credentials and Docker socket are never mounted in the container.
    command = [
        "docker", "run", "--rm", "--read-only", "--network=none", "--cap-drop=ALL",
        "--security-opt=no-new-privileges", "--user", f"{os.getuid()}:{os.getgid()}",
        "--mount", f"type=bind,source={root}/trusted,target=/trusted,readonly",
        "--mount", f"type=bind,source={root}/revision,target=/work,readonly",
        "--tmpfs", "/tmp:exec,nosuid,nodev,mode=1777", "--workdir", "/work",
        "--env", "HOME=/tmp", "--env", "GITHUB_ACTIONS=true",
        "--env", f"GITHUB_RUN_ID={env['GITHUB_RUN_ID']}",
        "--env", f"GITHUB_RUN_ATTEMPT={env['GITHUB_RUN_ATTEMPT']}",
        IMAGE, "/trusted/bin/auto-validate",
        "--base", env["BASE"], "--expected-base", env["BASE"],
        "--expected-head", env["HEAD_SHA"], "--expected-policy", env["POLICY"],
        "--repo", env["GITHUB_REPOSITORY"], "--pr", env["PR"],
        "--runner", "github-actions", "--only-actions", "--checks", env["CHECKS"],
        "--risk", env["RISK"], "--json",
    ]
    with (Path(env["RUNNER_TEMP"]) / "evidence.json").open("wb") as report:
        subprocess.run(command, stdout=report, check=True)


if __name__ == "__main__":
    {"verify": verify, "run": run}[sys.argv[1]](os.environ)
