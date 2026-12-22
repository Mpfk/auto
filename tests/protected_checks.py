"""Check the repository's block-style workflow declarations without a YAML dependency.

This deliberately checks the supported workflow layout, not arbitrary YAML.
GitHub's reported check runs and protection settings need separate live verification.
"""
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
REUSABLE = "reusable-pr-checks.yml"
REMOTE = "Mpfk/auto/.github/workflows/reusable-pr-checks.yml@v1"
REQUIRED = {"policy", "test", "check-commits"}
READ_PERMISSIONS = {key: ("read", []) for key in ("contents", "issues", "pull-requests")}


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def entries(source, indent=0):
    """Read mapping keys at a fixed indentation, ignoring nested step scripts."""
    result = {}
    current = None
    for line in source.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        match = re.fullmatch(r" " * indent + r"([\w-]+):[ \t]*(.*)", line)
        if match:
            current, value = match.groups()
            require(current not in result, f"duplicate workflow key: {current}")
            result[current] = (value, [])
        elif line.startswith(" " * (indent + 1)) and current is not None:
            result[current][1].append(line)
        else:
            raise AssertionError(f"unsupported workflow declaration: {line}")
    return result


def children(mapping, key, indent):
    value, lines = mapping[key]
    require(not value, f"{key} must use a block mapping")
    return entries("\n".join(lines), indent)


def scalar(mapping, key, default=""):
    value, lines = mapping.get(key, (default, []))
    require(not lines, f"{key} must be a scalar")
    return value.strip("'\"")


def job_contexts(workflow, callee):
    contexts = []
    jobs = children(workflow, "jobs", 2)
    for job_id in jobs:
        job = children(jobs, job_id, 4)
        name = scalar(job, "name", job_id)
        target = scalar(job, "uses")
        if target:
            require(target in {f"./.github/workflows/{REUSABLE}", REMOTE},
                    f"unexpected reusable workflow: {target}")
            contexts.extend(f"{name} / {context}" for context in job_contexts(callee, None))
        else:
            contexts.append(name)
    return contexts


def check_source(files):
    parsed = {name: entries(source) for name, source in files.items()}
    reusable = parsed[REUSABLE]
    contexts = []
    for workflow in parsed.values():
        if "pull_request" in children(workflow, "on", 2):
            contexts.extend(job_contexts(workflow, reusable))
    # Copilot setup has its own path-limited PR trigger, unrelated to these checks.
    contexts = [name for name in contexts if name != "copilot-setup-steps"]
    require(sorted(contexts) == sorted(REQUIRED),
            f"Auto PR check contexts must be {sorted(REQUIRED)}; got {sorted(contexts)}")
    require(set(files) == {REUSABLE, "copilot-setup-steps.yml", "labels-sync.yml"},
            "unexpected or duplicate source workflow")
    require(scalar(reusable, "name") == "PR Checks", "workflow name must be PR Checks")
    events = children(reusable, "on", 2)
    require(set(events) == {"pull_request", "workflow_call"},
            "PR Checks must support only pull_request and workflow_call")
    require(events["workflow_call"] == ("", []), "workflow_call interface changed")
    pr = children(events, "pull_request", 4)
    require(pr == {"branches": ("[main]", [])},
            "PR Checks must target main without additional filters or activity restrictions")
    require(children(reusable, "permissions", 2) == READ_PERMISSIONS,
            "PR Checks must keep read-only permissions")
    jobs = children(reusable, "jobs", 2)
    require(set(jobs) == REQUIRED, "PR Checks must keep all three real job IDs")
    for job_id in jobs:
        job = children(jobs, job_id, 4)
        require(set(job) <= {"name", "runs-on", "steps"} and {"runs-on", "steps"} <= set(job),
                f"{job_id} must be an unconditional direct job with steps")


def check_remote(source, reusable):
    caller = entries(source)
    events = children(caller, "on", 2)
    require(set(events) == {"pull_request"} and
            children(events, "pull_request", 4) == {"branches": ("[main]", [])},
            "remote caller must target main without extra events or filters")
    jobs = children(caller, "jobs", 2)
    require(set(jobs) == {"checks"}, "remote caller must have one checks job")
    job = children(jobs, "checks", 4)
    require(set(job) == {"uses", "permissions"} and
            children(job, "permissions", 6) == READ_PERMISSIONS,
            "remote caller must keep an unconditional read-only job")
    require(scalar(job, "uses") == REMOTE, "remote caller must reference upstream @v1")
    require(sorted(job_contexts(caller, reusable)) ==
            sorted(f"checks / {name}" for name in REQUIRED),
            "remote caller must preserve caller-prefixed check contexts")


def negative_controls(files):
    # Build the intended direct workflow from the existing job implementation.
    direct = re.sub(r"^name: .*", "name: PR Checks", files[REUSABLE], count=1, flags=re.M)
    if not re.search(r"^  pull_request:", direct, re.M):
        direct = direct.replace("  workflow_call:", "  pull_request:\n    branches: [main]\n  workflow_call:")
    fixture = dict(files)
    fixture.pop("pr-checks.yml", None)
    fixture[REUSABLE] = direct
    check_source(fixture)
    mutations = {
        "display-name override": direct.replace("  test:\n", "  test:\n    name: Tests\n"),
        "missing required job": direct.split("\n  policy:\n", 1)[0],
        "renamed job ID": direct.replace("  policy:\n", "  renamed-policy:\n"),
        "wrong target": direct.replace("branches: [main]", "branches: [develop]"),
        "path filter": direct.replace("branches: [main]", "branches: [main]\n    paths: ['src/**']"),
        "activity filter": direct.replace("branches: [main]", "branches: [main]\n    types: [opened]"),
        "extra event": direct.replace("  workflow_call:", "  workflow_dispatch:\n  workflow_call:"),
        "missing call event": direct.replace("  workflow_call:\n", ""),
        "skipped job": direct.replace("  test:\n", "  test:\n    if: false\n"),
    }
    for label, mutated in mutations.items():
        require(mutated != direct, f"negative fixture did not change: {label}")
        expect_rejection({**fixture, REUSABLE: mutated}, label)
    expect_rejection({**fixture, "duplicate.yml": direct}, "duplicate PR workflow")


def expect_rejection(files, label):
    try:
        check_source(files)
    except AssertionError:
        print(f"PASS: rejects {label}")
    else:
        raise AssertionError(f"accepted negative fixture: {label}")


def main():
    files = {path.name: path.read_text() for path in (ROOT / ".github/workflows").iterdir()
             if path.suffix in {".yml", ".yaml"}}
    negative_controls(files)
    check_remote((ROOT / ".github/auto-profiles/pr-checks.yml").read_text(), entries(files[REUSABLE]))
    print("PASS: remote @v1 caller preserves prefixed contexts")
    check_source(files)
    print("PASS: Auto PR Checks emits exactly the three direct required contexts")


if __name__ == "__main__":
    try:
        main()
    except AssertionError as error:
        raise SystemExit(f"FAIL: {error}")
