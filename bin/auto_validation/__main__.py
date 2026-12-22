"""Portable command entry points. Invoke the copy loaded from a trusted source."""

import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from auto_validation.checkout import Checkout, git, staged
from auto_validation.policy import detect, PROVIDERS, require, RISKS, settings
from auto_validation.validation import SCHEMA, Validation


def parser(action):
    p = argparse.ArgumentParser(description="Validate a Git revision against approved base policy.")
    p.add_argument("--head", default="HEAD")
    p.add_argument("--base", help="Integration ref or commit (defaults to origin/main then main)")
    p.add_argument("--expected-head", required=True, help="Current PR head SHA")
    p.add_argument("--expected-base", help="Current integration base SHA")
    p.add_argument("--repo", help="owner/repository")
    p.add_argument("--issue", type=int)
    p.add_argument("--pr", type=int)
    p.add_argument("--runner", choices=PROVIDERS, default="local")
    p.add_argument("--adapter", help="Host-approved executable outside the checkout")
    p.add_argument("--risk", choices=RISKS, default="docs", help="Raise the risk floor")
    p.add_argument("--json", action="store_true")
    p.add_argument("--plan", action="store_true", help="List obligations only. No gate decision.")
    if action == "preflight":
        p.add_argument("--provider", default="independent", help="Display identifier only")
        p.add_argument("--findings-file", type=Path)
        p.add_argument("--native-status", default="completed")
    else:
        p.add_argument("--only-actions", action="store_true", help="Trusted workflow only")
        p.add_argument("--expected-policy")
        p.add_argument("--checks", help="Workflow dispatch check IDs as a JSON array")
    p.set_defaults(only_actions=False, expected_policy=None, provider="independent")
    return p


def check_options(args):
    if args.repo:
        require(re.fullmatch(r"[\w-]+/[\w.-]+", args.repo) and args.repo.split("/")[1] not in (".", ".."),
                "Invalid repository slug")
    require(args.pr is None or args.pr > 0, "Invalid PR")
    require(re.fullmatch(r"[\w.-]+", args.provider), "Invalid reviewer ID")
    require((args.runner == "github-actions") == args.only_actions, "Only the Actions workflow may use this runner")
    if args.only_actions:
        require(os.environ.get("GITHUB_ACTIONS") == "true" and os.environ.get("GITHUB_RUN_ID")
                and os.environ.get("GITHUB_RUN_ATTEMPT") and args.repo and args.pr and args.expected_base
                and args.checks and args.expected_policy and not args.adapter, "Incomplete Actions job identity")
    else:
        require(not getattr(args, "checks", None), "Only the Actions workflow can request a subset")


def main(action):
    os.chdir(git("rev-parse", "--show-toplevel"))
    if action in ("detect", "staged"):
        try:
            if action == "staged":
                staged()
            else:
                cfg = Path("workflow.conf")
                print(detect(settings(cfg.read_text()) if cfg.is_file() else {}, lambda p: Path(p).is_file()))
            return 0
        except ValueError as error:
            print(error, file=sys.stderr)
            return 1

    args = parser(action).parse_args()
    errors = []
    result = dict(schema=SCHEMA, errors=errors, overall=None, missing=[], preflight=None)
    try:
        check_options(args)
        with tempfile.TemporaryDirectory() as tmp:
            repo = Checkout(args, Path(tmp).resolve())
            validation = Validation(args, repo, result)
            if action == "preflight" and not args.plan:
                if args.native_status != "completed":
                    errors.append("Native review incomplete. Request an independent fallback.")
                if args.findings_file:
                    for line in args.findings_file.read_text().splitlines():
                        priority, status, link = line.split("|", 2)
                        if priority in ("P0", "P1") and status != "resolved":
                            errors.append(f"Unresolved {priority} finding: {link}")
                repo.preflight(errors)
            if not errors:
                validation.run()
    except (ValueError, KeyError, TypeError, OSError, AttributeError, subprocess.SubprocessError,
            re.error, zipfile.BadZipFile) as error:
        errors.append(str(error))
    passed = not errors and result["overall"] == "PASS"
    if action == "preflight" and not args.plan:
        result["preflight"] = "PASS" if passed else "FAIL"
    if args.json or args.plan or action != "preflight":
        print(json.dumps(result, indent=2, sort_keys=True))
    else:
        print("## Validation preflight")
        print(f"- Provider: \x60{args.provider}\x60")
        print(f"- Reviewed head SHA: \x60{result.get('head', args.expected_head)}\x60")
        print(f"- Preflight: \x60{result['preflight']}\x60")
        for error in errors:
            print("- " + error)
    return 0 if passed or (args.plan and not errors) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv.pop(1)))
