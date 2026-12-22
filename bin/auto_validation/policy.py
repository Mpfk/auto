"""Derive obligations from the approved integration base, never from a PR."""

import fnmatch
import hashlib
import json
import re
import shlex
from pathlib import Path


PROVIDERS = ("local", "workspace")
MODES = (*PROVIDERS, "hybrid", "automatic")
RISKS = ("docs", "routine", "high")
DOCS = "auto/documentation"
DEFAULT_SOURCES = "src/ lib/ bin/ .githooks/ .github/workflows/"
DEFAULT_TESTS = "tests/ test/"


def require(condition, why):
    if not condition:
        raise ValueError(why)


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def settings(content):
    """Read literal key=value settings. Never source a reviewed shell script."""
    config = {}
    for number, line in enumerate(content.splitlines(), 1):
        tokens = shlex.split(line, comments=True)
        if not tokens:
            continue
        require(len(tokens) == 1 and re.match(r"^[A-Z_][A-Z_0-9]*=", tokens[0]),
                f"workflow.conf:{number} must be a literal KEY=value assignment")
        key, value = tokens[0].split("=", 1)
        require(key not in config, f"duplicate workflow.conf setting {key}")
        config[key] = value
    return config


def detect(config, exists):
    configured = config.get("TEST_CMD")
    if configured:
        return configured
    markers = {
        "npm test": ["package.json"],
        "pytest": ["pyproject.toml", "setup.py"],
        "go test ./...": ["go.mod"],
        "cargo test": ["Cargo.toml"],
        "mvn test": ["pom.xml"],
        "gradle test": ["build.gradle", "build.gradle.kts"],
    }
    matches = [cmd for cmd, paths in markers.items() if any(map(exists, paths))]
    require(len(matches) == 1, "Missing or ambiguous test suite. Set TEST_CMD in workflow.conf.")
    return matches[0]


def in_roots(path, roots):
    return any(path == root.rstrip("/") or path.startswith(root.rstrip("/") + "/")
               for root in roots.split())


def is_doc(path):
    return path.lower().endswith((".md", ".mdx", ".rst", ".txt")) and (
        path.startswith("docs/") or path in {"README.md", "CHANGELOG.md", "LICENSE.txt"})


def matches(path, patterns):
    return any(fnmatch.fnmatchcase(path, pattern) for pattern in patterns)


def risk_for(path, policy, policy_path):
    if (path == policy_path or path in ("workflow.conf", "AGENTS.md", "CLAUDE.md")
            or path.startswith((".github/", ".githooks/", ".agents/", ".claude/", "bin/"))
            or matches(path, policy.get("high", []))):
        return "high"
    if is_doc(path):
        return "docs"
    return "routine" if matches(path, policy.get("routine", [])) else "high"


def strings(value):
    return isinstance(value, list) and all(isinstance(x, str) and x for x in value)


def policy_for(repo, risk_floor):
    cfg = repo.config
    mode = cfg.get("VALIDATION_MODE", "automatic")
    require(mode in MODES, f"Unknown VALIDATION_MODE={mode}. Choose one of {MODES}. See docs/auto/UPGRADING.md.")
    # Older agent snapshots explicitly disabled dispatch. Never reinterpret
    # an enabled workflow as permission to drop or move its checks.
    require(cfg.get("ACTIONS_DISPATCH", "disabled") == "disabled",
            "ACTIONS_DISPATCH is retired. Migrate required checks before removing it. See docs/auto/UPGRADING.md.")
    path = cfg.get("VALIDATION_POLICY")
    rules = {}
    if path:
        require(not Path(path).is_absolute() and ".." not in Path(path).parts, "Invalid VALIDATION_POLICY path")
        rules = json.loads(repo.base_file(path))
        require(rules.get("schema") == "auto.policy/v1", f"Unsupported policy schema in {path}")
        require(set(rules) <= {"schema", "checks", "high", "routine", "hybrid"}, "Unknown validation policy field")
        require(all(strings(rules.get(name, [])) for name in ("high", "routine")), "Invalid risk paths")
    require(repo.paths, "No changed files to validate")
    risk = max([risk_floor, *(risk_for(p, rules, path) for p in repo.paths)], key=RISKS.index)
    checks = {}
    if path:
        checks = rules.get("checks")
        require(isinstance(checks, dict) and checks, "Policy must define at least one check")
    elif risk != "docs":
        checks = {"suite": {"command": detect(cfg, repo.exists)}}

    # A policy change cannot lower the effective coverage of its own PR.
    approved = digest({"schema": "auto.validation/v1", "config": cfg, "policy": rules, "checks": checks})
    required, excluded = {}, {}
    if any(is_doc(p) for p in repo.paths):
        required[DOCS] = {"command": "auto:documentation"}
    for name, check in checks.items():
        require(re.fullmatch(r"[\w./-]+", name) and name != DOCS, f"Invalid check ID {name}")
        require(isinstance(check, dict) and set(check) <= {"command", "risk", "requires", "providers", "pass_pattern", "inputs", "environment"},
                f"Invalid policy fields for {name}")
        cmd = check.get("command")
        require(isinstance(cmd, str) and cmd.strip() not in ("", ":", "true", "exit 0"), f"No test command for {name}")
        require(strings(check.get("requires", [])), f"Invalid requires for {name}")
        for field in ("pass_pattern", "environment"):
            if field in check:
                require(isinstance(check[field], str) and check[field], f"Missing {field} for {name}")
                re.compile(check[field])
        if "inputs" in check:
            require(strings(check["inputs"]) and check["inputs"], f"Invalid inputs for {name}")
        providers = check.get("providers", list(PROVIDERS))
        require(strings(providers) and providers and set(providers) <= set(PROVIDERS),
                f"Invalid providers for {name}. Choose local or workspace. See docs/auto/UPGRADING.md.")
        tier = check.get("risk", "routine")
        require(tier in RISKS, f"Invalid minimum risk for {name}")
        if RISKS.index(tier) <= RISKS.index(risk):
            required[name] = check
        else:
            excluded[name] = f"Policy requires {tier} risk. This change has {risk} risk."
    require(risk == "docs" or set(required) - {DOCS}, "No validation configured for this change")
    assignments = rules.get("hybrid", {})
    require(isinstance(assignments, dict), "Invalid hybrid assignments")
    require(mode == "hybrid" or not assignments, "hybrid assignments require VALIDATION_MODE=hybrid")
    if mode == "hybrid":
        require(set(assignments) - {DOCS} == set(checks), "Incomplete hybrid mapping")
        # Check every configured assignment, including checks excluded at this risk.
        for name, assigned in assignments.items():
            allowed = checks.get(name, {}).get("providers", PROVIDERS)
            require(strings(assigned) and assigned and set(assigned) <= set(allowed),
                    f"Invalid hybrid assignment for {name}. Choose local or workspace. See docs/auto/UPGRADING.md.")
    obligations = {}
    for name, check in required.items():
        allowed = set(check.get("providers", PROVIDERS))
        if mode == "hybrid":
            assigned = assignments.get(name, ["local"])
        elif mode in PROVIDERS:
            require(mode in allowed, f"{name} cannot run under pinned {mode} mode")
            assigned = [mode]
        else:
            assigned = [None]
        for provider in assigned:
            key = f"{name}@{provider}" if mode == "hybrid" else name
            obligations[key] = {**check, "providers": [provider] if provider else sorted(allowed)}
    return dict(policy=approved, risk=risk, mode=mode, excluded=excluded), obligations
