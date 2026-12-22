"""Check evidence against policy, execute only missing obligations, never sign reports."""

import datetime
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import time
import uuid

from .actions import Actions, FailedRun, Unavailable, WORKFLOW_PATH
from .execution import PROOF_VERSION, has_execution_proof
from .policy import DOCS, digest, policy_for, require


SCHEMA = "auto.validation/v1"


def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def host(adapter, request):
    """Only the invoking host may identify the protected evidence reader."""
    path = Path(adapter)
    require(path.is_absolute() and Path.cwd() not in path.resolve().parents and path.is_file(),
            "Expected an absolute trusted adapter outside the reviewed checkout")
    result = subprocess.run([str(path)], input=json.dumps(request), capture_output=True,
                            text=True, timeout=1800, cwd=path.parent)
    require(result.returncode == 0, "Trusted adapter lookup or execution failed")
    response = json.loads(result.stdout)
    require(response.get("schema") == "auto.provider/v1" and isinstance(response.get("reports"), list),
            "Unsupported adapter protocol. Expected auto.provider/v1")
    return response


def completed(check, attempt):
    """Evidence must prove the command ran with its recorded inputs and exit status."""
    try:
        start = datetime.datetime.fromisoformat(attempt["started_at"])
        end = datetime.datetime.fromisoformat(attempt["finished_at"])
        return (start.tzinfo and end.tzinfo and start <= end and attempt["id"] and attempt["runner"]
                and attempt["environment"] and isinstance(attempt["number"], int) and attempt["number"] > 0
                and len(attempt["executed"]) == 1 and attempt["skipped"] == [] and check["log"]
                and check["duration_ms"] >= 0 and type(check["exit"]) is int
                and attempt["outcome"] == check["result"] == ("PASS" if check["exit"] == 0 else "FAIL"))
    except (KeyError, ValueError, TypeError):
        return False


class Validation:
    def __init__(self, args, repo, result):
        self.args, self.repo, self.result = args, repo, result
        policy, self.checks = policy_for(repo, args.risk)
        self.identity = dict(schema=SCHEMA, repo=args.repo, pr=args.pr, head=repo.head, base=repo.base,
                             tested_tree=repo.tree, **policy)
        require(not args.expected_policy or args.expected_policy == policy["policy"], "Stale validation policy")
        if args.only_actions:
            subset = json.loads(args.checks)
            require(isinstance(subset, list) and subset and all(
                k in self.checks and "github-actions" in self.checks[k]["providers"] for k in subset),
                "Invalid Actions check selection")
            self.checks = {k: self.checks[k] for k in subset}
        self.scoped = set()
        self.legacy_inputs = {}
        for name, spec in self.checks.items():
            # Only approved, explicit scopes may narrow the default whole-tree key.
            inputs = repo.inputs(spec.get("inputs"))
            if inputs != repo.tree:
                self.scoped.add(name)
            key = [name, spec.copy(), inputs, repo.base, policy["policy"]]
            self.legacy_inputs[name] = digest(key)
            spec["inputs"] = digest([PROOF_VERSION, *key])
        result.update(self.identity, issue=args.issue, required=sorted(self.checks), attempts=[], reused=[],
                      missing=sorted(self.checks), availability={}, coverage="incomplete")
        self.found = {}
        self.completed_numbers = {}
        self.waiting_for = {}
        self.pending = set()
        self.action = None
        self.has_run = False
        self.request = dict(identity=self.identity, checks=self.checks, schema="auto.provider/v1")

    def accept(self, reports):
        for report in reports:
            if not isinstance(report, dict):
                continue
            different = {k for k, v in self.identity.items() if report.get(k) != v}
            if str(report.get("repo")).lower() == str(self.identity["repo"]).lower():
                different.discard("repo")
            if different and (different != {"head", "tested_tree"} or not self.scoped
                              or not self.repo.confirms_previous_tree(report.get("head"), report.get("tested_tree"))):
                continue
            for attempt in report.get("attempts", []):
                if not isinstance(attempt, dict):
                    continue
                provider = attempt.get("provider")
                for check in attempt.get("executed", []):
                    if not isinstance(check, dict):
                        continue
                    key = check.get("check")
                    if different and key not in self.scoped:
                        continue
                    spec = self.checks.get(key)
                    if not (spec and provider in spec["providers"] and check.get("command") == spec["command"]):
                        continue
                    legacy = check.get("inputs") == self.legacy_inputs[key]
                    if check.get("inputs") != spec["inputs"] and not legacy:
                        continue
                    execution = (key, provider, attempt.get("id"))
                    number = attempt.get("number")
                    valid_id = type(execution[2]) in (str, int) and bool(execution[2])
                    if attempt.get("outcome") in ("running", "pending", "cancelled", "timeout"):
                        require(valid_id and type(number) is int and number > 0,
                                f"Missing execution identity for pending {key}")
                        # A final result can complete an in-flight attempt.
                        # Cancellation and timeout require a later retry.
                        minimum = number + int(attempt["outcome"] in ("cancelled", "timeout"))
                        self.waiting_for[execution] = max(minimum, self.waiting_for.get(execution, 0))
                        continue
                    if not valid_id or type(number) is not int or not completed(check, attempt):
                        if attempt.get("outcome") == "FAIL" or check.get("result") == "FAIL":
                            self.result["errors"].append(f"Unresolved {key} failure. Reconcile with {provider}.")
                            self.result["overall"] = "FAIL"
                        continue
                    if check["result"] == "PASS" and not re.search(spec.get("environment", ""), attempt["environment"]):
                        continue
                    # Reconcile terminal observations independently of coverage.
                    # Obsolete successes cannot supersede recorded failures or
                    # establish current execution proof.
                    self.completed_numbers[execution] = max(number, self.completed_numbers.get(execution, 0))
                    if legacy and check["result"] == "PASS":
                        continue
                    previous = self.found.get(execution)
                    # Keep other executions independent. If two observations of
                    # the same attempt disagree, a recorded failure wins.
                    if not previous or (number, attempt["outcome"] == "FAIL") > (
                            previous["number"], previous["outcome"] == "FAIL"):
                        self.found[execution] = attempt

    def collect(self):
        self.pending = {execution[0] for execution, minimum in self.waiting_for.items()
                        if self.completed_numbers.get(execution, 0) < minimum}
        successful, failed = set(), set()
        for execution, attempt in self.found.items():
            key = execution[0]
            if attempt["outcome"] == "PASS" and attempt["number"] < self.completed_numbers[execution]:
                continue
            if attempt not in self.result["attempts"]:
                self.result["attempts"].append(attempt)
            if attempt["outcome"] == "FAIL":
                failed.add(key)
                self.result["overall"] = "FAIL"
                self.result["errors"].append(f"{key} failed on {attempt['provider']}. Diagnose before retry.")
            else:
                successful.add(key)
        self.result["missing"] = sorted(set(self.checks) - successful | self.pending | failed)
        return set(self.result["missing"]) - self.pending

    def run_one(self, name, check):
        environment = f"{platform.system()}-{platform.machine()} Python {platform.python_version()}"
        if not re.search(check.get("environment", ""), environment):
            self.result["availability"][name] = f"Unsupported environment {environment}"
            return
        missing = [tool for tool in check.get("requires", []) if not shutil.which(tool)]
        if missing:
            self.result["availability"][name] = f"Missing runtime {', '.join(missing)} on {self.args.runner}"
            return
        started, start = now(), time.monotonic()
        self.repo.checkout(self.repo.integration)
        if name.partition("@")[0] == DOCS:
            code, output = self.repo.docs()
            if code:
                self.result["errors"].append(output)
        else:
            code, output = self.repo.execute(["bash", "-eo", "pipefail", "-c", check["command"]])
        if code == 0 and not has_execution_proof(check, output):
            self.result["errors"].append(f"{name}: no passing execution proof. Inspect skipped tests.")
            return
        outcome = "PASS" if code == 0 else "FAIL"
        provider = self.args.runner
        run_id, number = uuid.uuid4().hex, 1
        if self.args.only_actions:
            run_id, number = os.environ["GITHUB_RUN_ID"], int(os.environ["GITHUB_RUN_ATTEMPT"])
        execution = dict(check=name, command=check["command"], inputs=check["inputs"], result=outcome,
                         exit=code, duration_ms=int((time.monotonic()-start)*1000), log="sha256:" + digest(output))
        attempt = dict(id=run_id, number=number, runner=provider, provider=provider, started_at=started,
                       environment=environment,
                       finished_at=now(), executed=[execution], skipped=[], outcome=outcome)
        key = (name, provider, run_id)
        self.found[key] = attempt
        self.completed_numbers[key] = max(number, self.completed_numbers.get(key, 0))

    def run(self):
        args, result = self.args, self.result
        if args.plan:
            return
        remote = {}
        if args.adapter:
            remote = host(args.adapter, dict(self.request, operation="lookup"))
            self.accept(remote["reports"])
        enabled = (not args.only_actions and args.repo and args.pr
                   and self.repo.config.get("ACTIONS_DISPATCH") == "last-resort"
                   and any("github-actions" in c["providers"] for c in self.checks.values())
                   and self.repo.exists(WORKFLOW_PATH))
        if enabled:
            # Inspect previous runs even if the workflow was subsequently
            # disabled. Never turn an observed failure into runner unavailability.
            candidate = Actions(self.identity)
            try:
                candidate.authorize()
                hosted = candidate.lookup()
            except Unavailable as error:
                result["availability"]["github-actions"] = str(error)
            except FailedRun as error:
                if error.matches_request:
                    result["overall"] = "FAIL"
                result["errors"].append(str(error))
                return
            else:
                if candidate.state == "active":
                    self.action = candidate
                else:
                    result["availability"]["github-actions"] = candidate.state
                if hosted:
                    self.accept([hosted])
                    self.has_run = True
        missing = self.collect()
        if result["errors"]:
            return
        result["reused"] = sorted(set(self.checks) - set(result["missing"]))
        for name in sorted(missing):
            spec = self.checks[name]
            if args.runner in spec["providers"]:
                self.run_one(name, spec)
        missing = self.collect()
        if result["errors"]:
            return
        for provider in ("local", "workspace"):
            available = remote.get("available", {}).get(provider, [])
            eligible = sorted(k for k in missing if k in available and provider in self.checks[k]["providers"])
            if eligible:
                response = host(args.adapter, dict(self.request, operation="run", provider=provider, selected=eligible))
                self.accept(response["reports"])
                missing = self.collect()
                require(not missing.intersection(eligible), "Trusted runner returned no execution proof")
                if result["errors"]:
                    return
        if not result["missing"]:
            result.update(overall="PASS", coverage="complete")
            return
        if self.pending:
            result["errors"].append(f"Reconcile pending checks: {sorted(self.pending)}")
        elif self.action and not self.has_run and all("github-actions" in self.checks[k]["providers"] for k in missing):
            result["dispatch"] = self.action.dispatch(missing)
            result["errors"].append("Waiting for dispatched Actions validation")
        else:
            result["errors"].append("No eligible runner or missing proof for " + ", ".join(sorted(missing)))
