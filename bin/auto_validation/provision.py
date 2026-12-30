"""Optional, explicit host inputs for disposable validation commands."""
import json
from pathlib import Path
import shutil
import subprocess

from .policy import require


BROWSER_PATHS = {"PLAYWRIGHT_BROWSERS_PATH", "LD_LIBRARY_PATH"}
SKIP_PROBE = "PLAYWRIGHT_SKIP_VALIDATE_HOST_REQUIREMENTS"


def read_config(filename, worktrees):
    if filename is None:
        return {}

    def external(value):
        require(isinstance(value, str) and Path(value).is_absolute(),
                "Provisioning requires absolute host paths")
        path = Path(value).resolve(strict=True)
        require(not any(path.is_relative_to(root) for root in worktrees),
                "Provisioning inputs must be outside all project worktrees")
        return path

    path = external(filename)
    require(path.is_file(), "Expected a host provisioning file")
    config = json.loads(path.read_text())
    require(isinstance(config, dict) and config and
            set(config) <= BROWSER_PATHS | {SKIP_PROBE, "npm_cache", "timeout_seconds"},
            "Invalid host provisioning options")
    timeout = config.get("timeout_seconds", 1800)
    require(type(timeout) is int and 1 <= timeout <= 14400, "Invalid command timeout")
    if SKIP_PROBE in config:
        require(config[SKIP_PROBE] == "1" and "PLAYWRIGHT_BROWSERS_PATH" in config,
                "Skipping the host probe requires provisioned browsers")
    for name in (BROWSER_PATHS | {"npm_cache"}) & config.keys():
        directory = external(config[name])
        require(directory.is_dir() and ":" not in str(directory), "Expected a single host directory")
        config[name] = str(directory)
    return config


def prepare(config, work, env):
    if "npm_cache" in config:
        source = Path(config["npm_cache"]) / "_cacache"
        require(source.is_dir() and not source.is_symlink(), "Missing offline npm cache")
        require((work / "package-lock.json").is_file(), "Offline npm ci requires package-lock.json")
        # Never hand the command the host cache, its logs or npm credentials.
        cache = work.parent / "npm-cache"
        shutil.copytree(source, cache / "_cacache", symlinks=True)
        require(not any(p.is_symlink() for p in cache.rglob("*")), "Symlink in offline npm cache")
        env["npm_config_cache"] = str(cache)
        result = subprocess.run(["npm", "ci", "--offline", "--ignore-scripts", "--no-audit", "--no-fund"],
                                cwd=work, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                stderr=subprocess.STDOUT, timeout=600)
        # Setup output must never match a Red assertion or supply passing test counts.
        require(result.returncode == 0, "Offline npm ci failed. Verify the lockfile and provisioned cache.")
    for name in (BROWSER_PATHS | {SKIP_PROBE}) & config.keys():
        env[name] = config[name]
