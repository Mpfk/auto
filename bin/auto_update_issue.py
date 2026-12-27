"""File an advisory in the authorized consumer. Never select or install code here."""
import fcntl
import hashlib
import json
from pathlib import Path
import subprocess

from auto_host import Block, GitHub, holds, require, verify_origin
from auto_release import number


def description(repo, current, version, marker):
    migration = ""
    if number(version)[0] > number(current)[0]:
        migration = """
## Major version migration

This release crosses a major version boundary. Review breaking changes,
required adapter updates and the project's version policy. Document the
migration steps and rollback plan. Obtain explicit approval before changing
the allowed major or installing this release.
"""
    return f"""{marker}
## Upgrade Auto to v{version}

Auto is running v{current} in `{repo}`. A [newer stable tag](https://github.com/Mpfk/auto/tree/v{version})
appeared during the startup check. This task keeps its original build.
Installation requires a separate decision.
{migration}
## Evidence and scope

- [Compare the framework changes](https://github.com/Mpfk/auto/compare/v{current}...v{version}).
  Discovery reports an advertised tag. Verify its signature, source commit
  and required capabilities before adopting it.
- Identify whether this project uses a native snapshot or Auto Developer.
  Apply the smallest compatible change to that installation. Preserve local
  instructions, required checks and branch protections.

## Verification

- [ ] Confirm the tag, signer, release commit and compatibility with the project's adapter.
- [ ] Run the project's checks. Confirm a new task reports v{version} and an active task keeps its original build.

## Recovery

Retain the previous verified runtime and task records. If validation fails,
restore the previous selection and record the failing check here."""


def lookup(gh, marker, title):
    for item in gh.all("issues", state="all"):
        if "pull_request" in item:
            continue
        if (marker in (item.get("body") or "").splitlines()
                or item["title"].strip().casefold() == title.casefold()):
            return item["number"]
    return None


def check_target(gh, req):
    verify_origin(req["repo"])
    project = gh.get("")
    require(project["full_name"].casefold() == req["repo"].casefold()
            and project["has_issues"] is True and not project.get("archived"), "project unavailable")
    require(gh.get("/user")["login"].casefold() == req["coordinator"].casefold(),
            "unexpected coordinator")
    if req.get("issue"):
        item = gh.get(f"issues/{req['issue']}")
        require(item["number"] == req["issue"] and "pull_request" not in item
                and item["state"] == "open" and item.get("state_reason") != "reopened"
                and isinstance(item.get("labels"), list)
                and not holds(item, req.get("hold_labels", [])), "issue unavailable")


def reconcile(gh, req, current, version, receipt):
    repo = req["repo"]
    marker = f"<!-- auto/update/v1 v{version} -->"
    title = f"chore(auto): upgrade Auto to v{version}"

    def confirmed(number, status):
        require(type(number) is int and number > 0, "invalid upgrade issue")
        return dict(status=status, number=number, url=f"https://github.com/{repo}/issues/{number}")

    if receipt.exists():
        saved = json.loads(receipt.read_text())
        if saved.get("number"):
            return confirmed(saved["number"], "existing")
    check_target(gh, req)
    number = lookup(gh, marker, title)
    status = "existing"
    if number is None:
        if receipt.exists():
            return dict(status="pending")
        check_target(gh, req)
        # Save intent before POST. A crash or lost response must never trigger a blind retry.
        with receipt.open("x") as pending:
            json.dump(dict(repo=repo, version=version), pending)
        try:
            response = gh.write("POST", "issues", dict(title=title, body=description(
                repo, current, version, marker)))
            number = response["number"]
            require(type(number) is int and number > 0, "invalid create response")
            item = gh.get(f"issues/{number}")
            require("pull_request" not in item and item["number"] == number
                    and marker in item["body"].splitlines(), "unconfirmed upgrade issue")
            status = "created"
        except API_ERRORS:
            number = lookup(gh, marker, title)
            if number is None:
                return dict(status="pending")
    result = confirmed(number, status)
    staged = receipt.with_suffix(".tmp")
    staged.write_text(json.dumps(dict(repo=repo, version=version, number=number)))
    staged.replace(receipt)
    return result


API_ERRORS = (Block, OSError, ValueError, KeyError, TypeError, AttributeError, subprocess.SubprocessError)


def track(req, selection, version, transport):
    """The coordinator has authorized the write, verified origin and persisted the task pin."""
    token = hashlib.sha256((req["repo"].casefold() + "/" + version).encode()).hexdigest()
    directory = Path(selection["runtime"]).parent / "update-issues"
    receipt = directory / (token + ".json")
    try:
        require(isinstance(req.get("coordinator"), str) and req["coordinator"], "missing coordinator")
        directory.mkdir(mode=0o700, exist_ok=True)
        with receipt.with_suffix(".lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            gh = GitHub(req["repo"], transport=transport)
            return reconcile(gh, req, selection["version"], version, receipt)
    except API_ERRORS:
        # Keep the primary task usable and never expose raw transport errors or private paths.
        return dict(status="pending" if receipt.exists() else "unavailable")
