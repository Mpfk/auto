"""Select one trusted Auto bundle per task. State belongs to the host, never the project."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import shutil
import subprocess
import tempfile

from auto_host import git
from auto_release import KEY, UPSTREAM, Offline, Source, number

BUNDLE = runpy.run_path(str(Path(__file__).with_name("auto-bundle")))
ADAPTER = 1
REQUIRED = {"structured-issues", "task-pins"}


def discover(source):
    return source.discover()


def compatible(root):
    config = root / "docs/auto/runtime.json"
    if not config.is_file():
        return False
    meta = json.loads(config.read_text())
    return (meta["contract"] == BUNDLE["CONTRACT"] and type(meta["minimum_adapter"]) is int
            and 1 <= meta["minimum_adapter"] <= ADAPTER
            and REQUIRED.issubset(meta["capabilities"]))


def digest(root):
    if root.is_symlink() or not root.is_dir():
        raise ValueError("runtime integrity failure")
    try:
        meta = BUNDLE["check"](root)
        if not compatible(root):
            raise ValueError("missing capabilities")
        for name in ("auto-work", "auto-coordinate", "auto-validate", "auto-review-preflight",
                     "auto-bundle", "auto-codex-review"):
            if not os.access(root / "bin" / name, os.X_OK):
                raise ValueError("missing executable")
        modes = {p.relative_to(root).as_posix(): p.stat().st_mode & 0o111
                 for p in root.rglob("*") if p.is_file()}
        return hashlib.sha256(json.dumps([meta, modes], sort_keys=True).encode()).hexdigest()
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise ValueError("runtime integrity failure") from error


def publish(stage, cache, source):
    identity = digest(stage)
    target = cache / identity
    if target.exists():
        if digest(target) != identity:
            raise ValueError("runtime integrity failure")
    else:
        stage.rename(target)
    meta = json.loads((target / "auto-runtime.json").read_text())
    return dict(version=(target / ".auto-version").read_text().strip(),
                commit=meta.get("commit"), digest=identity, source=source)


def baseline(root, cache, tmp):
    stage = tmp / "baseline"
    if (root / "auto-runtime.json").exists():
        BUNDLE["check"](root)
        shutil.copytree(root, stage)
    else:
        BUNDLE["build"](stage, root)
    return publish(stage, cache, "installed")


def download(source, version, oid, cache, tmp):
    tree = tmp / ("source-" + version)
    commit = source.extract(version, oid, tree)
    if not compatible(tree):
        return None
    stage = tmp / ("build-" + version)
    BUNDLE["build"](stage, tree, commit)
    return publish(stage, cache, "signed tag")


def choose(task, root, cache, state, tmp):
    mode_file = cache / "mode"
    mode = task.get("mode") or (mode_file.read_text().strip() if mode_file.exists() else "check")
    if mode not in ("auto", "off", "check"):
        raise ValueError("invalid update mode")
    local = baseline(root, cache, tmp)
    floor = number(local["version"])
    low = number(task.get("minimum", "2.0.0"))
    high = number(task.get("before", "3.0.0"))
    if floor[0] != 2 or not low < high:
        raise ValueError("incompatible Auto version policy")
    releases = state["releases"]

    def installable(v):
        candidate = number(v)
        return candidate[0] == floor[0] and low <= candidate < high and candidate > floor

    eligible = [v for v in releases if installable(v)]
    if mode == "auto" and eligible:
        local = releases[max(eligible, key=number)]
    best = number(local["version"])
    notices = []
    reason = "updates off"
    if mode != "off":
        repo = tmp / "git"
        repo.mkdir()
        source = Source(repo, UPSTREAM, KEY)
        try:
            tags = discover(source)
            reason = ""
            if any(releases[v]["tag"] != tags[v] for v in tags.keys() & releases.keys()):
                raise ValueError("previously verified tag moved")
            # Report the newest stable tag in each newer major independently.
            # A pending migration must not hide patches for the installed major.
            seen = set()
            for v in sorted(tags, key=number, reverse=True):
                major = number(v)[0]
                if major > floor[0] and major not in seen:
                    notices.append(v)
                    seen.add(major)
                if not installable(v) or number(v) <= best:
                    continue
                if mode == "check":
                    notices.append(v)
                    break
                candidate = download(source, v, tags[v], cache, tmp)
                if candidate:
                    candidate["tag"] = tags[v]
                    releases[v] = candidate
                    local = candidate
                    best = number(v)
                    reason = "verified newer release"
                    break
        except (Offline, subprocess.TimeoutExpired):
            reason = "offline or discovery timed out, using verified local build"
    if not low <= best < high:
        raise ValueError("no compatible verified runtime available")
    if notices:
        advertised = ", ".join("v" + v for v in notices) + " advertised (unverified)"
        reason = reason + ". " + advertised if reason else advertised
    return local, reason or "no newer compatible release", notices


def location(task, root):
    path = Path(task.get("cache", Path.home() / ".local/state/mpfk-auto"))
    if not path.is_absolute() or path.is_symlink():
        raise ValueError("expected absolute private host cache")
    path = path.resolve()
    protected = [root.resolve(), Path.cwd().resolve()]
    for field in git("worktree", "list", "--porcelain", "-z").split("\0"):
        if field.startswith("worktree "):
            protected.append(Path(field[9:]).resolve())
    if any(p == path or p in path.parents for p in protected):
        raise ValueError("keep runtime state outside worktrees and installation")
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    if path.stat().st_uid != os.getuid() or path.stat().st_mode & 0o077:
        raise ValueError("expected owner-only host cache")
    return path


def select(req, root):
    """Called after route and host reconciliation. A retry may supply the issue later."""
    task = req["task"]
    phase = task["state"]
    issue, parent = req.get("issue"), req.get("parent")
    if (phase not in ("new", "resume") or not isinstance(task["id"], str) or not task["id"].strip()
            or any(n is not None and (type(n) is not int or n <= 0) for n in (issue, parent))
            or (phase == "new" and (parent or req.get("pr")))):
        raise ValueError("reconcile task identity and holds before runtime selection")
    cache = location(task, root)
    with (cache / "lock").open("a") as lock, tempfile.TemporaryDirectory(dir=cache) as work:
        fcntl.flock(lock, fcntl.LOCK_EX)
        path = cache / "state.json"
        state = json.loads(path.read_text()) if path.exists() else dict(releases={}, repos={})
        project = state["repos"].setdefault(req["repo"].casefold(), dict(pins={}, issues={}))
        pins, issues = project["pins"], project["issues"]
        keys = ["operation/" + task["id"]]
        if issue:
            if issues.setdefault(task["id"], issue) != issue:
                raise ValueError("conflicting issue for existing operation")
            keys.append(f"issue/{issue}")
        if parent:
            keys.append(f"issue/{parent}")
            if keys[-1] not in pins:
                raise ValueError("missing parent pin")
        found = [pins[k] for k in keys if k in pins]
        notices = []
        if found:
            selected, reason = found[0], "existing task pin"
            if any(item != selected for item in found):
                raise ValueError("conflicting task pins")
        elif phase == "resume":
            raise ValueError("missing task pin, restore trusted host state")
        else:
            selected, reason, notices = choose(task, root, cache, state, Path(work))
        identity = selected["digest"]
        if not re.fullmatch("[a-f0-9]{64}", identity) or digest(cache / identity) != identity:
            raise ValueError("runtime integrity failure")
        if not (number(task.get("minimum", "2.0.0")) <= number(selected["version"])
                < number(task.get("before", "3.0.0"))):
            raise ValueError("incompatible task pin")
        for key in keys:
            pins[key] = selected
        staged = Path(work) / "state"
        staged.write_text(json.dumps(state, sort_keys=True))
        staged.replace(path)
        result = dict(selected, runtime=str(cache / identity), reason=reason)
        # A release notice belongs to this fresh lookup only, never the durable pin.
        if notices:
            result["available_versions"] = notices
            result["available_version"] = notices[0]
        return result
