"""Read trusted dispatch-only workflow attempts and start missing coverage once."""

import io
import json
import re
import subprocess
import zipfile
from urllib.parse import quote

from .policy import digest, require


WORKFLOW = "auto-validate.yml"
WORKFLOW_PATH = ".github/workflows/" + WORKFLOW


class Unavailable(ValueError):
    """Optional transport is missing. This is not a test result."""


class FailedRun(ValueError):
    """A failed workflow run, possibly unrelated to this request."""

    def __init__(self, message, *, matches_request):
        super().__init__(message)
        self.matches_request = matches_request


class Actions:
    def __init__(self, identity):
        self.identity = identity
        self.repo = identity["repo"]
        require(self.repo and identity["pr"], "GitHub Actions needs --repo and --pr")
        self.workflow = "/actions/workflows/" + WORKFLOW
        self.comments = f"/issues/{identity['pr']}/comments"
        self.key = digest(dict(repo=self.repo.lower(), pr=identity["pr"], head=identity["head"],
                               base=identity["base"], policy=identity["policy"], risk=identity["risk"], workflow=WORKFLOW))
        self.intent = "<!-- auto:validation-dispatch:" + self.key + " -->"

    def api(self, path, payload=None, raw=False):
        command = ["gh", "api", "repos/" + self.repo + path]
        if payload:
            command += ["--method", "POST", "--input", "-"]
        try:
            result = subprocess.run(command, input=json.dumps(payload).encode() if payload else None,
                                    capture_output=True, timeout=45)
        except (OSError, subprocess.TimeoutExpired) as error:
            raise Unavailable(f"Actions transport unavailable: {error}") from error
        if result.returncode:
            # gh diagnostics can contain response bodies. Expose only the HTTP status.
            error = result.stderr.decode(errors="replace")
            status = re.search(r"\bHTTP (\d{3})\b", error)
            code = status.group(1) if status else ""
            reason = {"401": "authentication required", "403": "access denied or restricted",
                      "404": "missing or inaccessible", "422": "request rejected",
                      "429": "rate limited"}.get(code, "transport unavailable")
            if code in ("403", "422") and "actions" in error.lower() and "disabled" in error.lower():
                reason = "Actions disabled"
            detail = f" (HTTP {code})" if code else ""
            raise Unavailable(f"GitHub {reason}{detail} at {path}. Reconcile before retry.")
        if raw:
            return result.stdout
        return json.loads(result.stdout) if result.stdout.strip() else None

    def rows(self, path, collection=None):
        """Page explicitly on older gh. Reject partial or shifting result sets."""
        separator = "&" if "?" in path else "?"
        rows, seen = [], set()
        expected = None
        page = 1
        while True:
            response = self.api(f"{path}{separator}per_page=100&page={page}")
            batch = response[collection] if collection else response
            require(isinstance(batch, list) and len(batch) <= 100, "Invalid GitHub page")
            if collection and "total_count" in response:
                count = response["total_count"]
                require(type(count) is int and count >= 0 and expected in (None, count),
                        "Inconsistent GitHub result count")
                expected = count
            for row in batch:
                identity = row.get("id")
                require(type(identity) is int and identity > 0 and identity not in seen,
                        "Inconsistent GitHub page. Recheck before retry.")
                seen.add(identity)
            rows.extend(batch)
            if len(batch) < 100 or len(rows) == expected:
                require(expected is None or len(rows) == expected, "GitHub response incomplete")
                return rows
            page += 1

    def authorize(self):
        repo = self.api("")
        self.branch = repo["default_branch"]
        require(repo["full_name"].lower() == self.repo.lower(), "Unexpected repository")
        self.verify_refs()
        workflow = self.api(self.workflow)
        self.workflow_id = workflow["id"]
        require(workflow["path"] == WORKFLOW_PATH, "Unexpected Actions workflow path")
        self.state = workflow["state"]

    def verify_refs(self):
        pr = self.api(f"/pulls/{self.identity['pr']}")
        require(pr["state"] == "open"
                and pr["base"]["repo"]["full_name"].lower() == self.repo.lower()
                and all(pr[ref]["sha"] == self.identity[ref] for ref in ("head", "base")),
                "Stale or closed PR. Recheck the repository, head and base.")
        head_repo = (pr["head"]["repo"] or {}).get("full_name", "")
        if head_repo.lower() != self.repo.lower() or pr["base"]["ref"] != self.branch:
            raise Unavailable("Dispatch requires a same-repository PR targeting the default branch")
        branch = self.api("/branches/" + quote(self.branch, safe=""))
        require(branch["commit"]["sha"] == self.identity["base"],
                "Live target branch changed. Refresh the PR and validation.")

    def same_workflow(self, run):
        return (run["event"] == "workflow_dispatch" and run["workflow_id"] == self.workflow_id
                and run["head_sha"] == self.identity["base"] and run["head_branch"] == self.branch
                and run["repository"]["full_name"].lower() == self.repo.lower()
                and run["path"] == WORKFLOW_PATH)

    def reconcile_startup(self, runs):
        # An early failure may have no expanded run name. Correlation can
        # explain a block, never establish success or authorize another POST.
        generic = [r for r in runs if r.get("display_title") in ("Auto validation", "", None)
                   and self.same_workflow(r)]
        if not generic:
            return
        intents = self.intents()
        if not intents:
            return
        require(len(intents) == 1, "Ambiguous dispatch intents. Do not redispatch.")
        intent = intents[0]
        actor = (intent.get("user") or {}).get("id")
        created = intent.get("created_at")
        # Both creation times are server-generated UTC timestamps from GitHub.
        candidates = [r for r in generic if actor and created and (r.get("actor") or {}).get("id") == actor
                      and r.get("created_at") and r["created_at"] >= created]
        require(len(candidates) == 1, "Ambiguous Actions intent. Inspect unexpanded runs before retrying.")
        run = candidates[0]
        if run["status"] == "completed" and run["conclusion"] == "startup_failure":
            # A shared actor can dispatch other PRs against this base too.
            raise FailedRun(f"Possible Actions run {run['id']} attempt {run['run_attempt']} reported "
                            "startup_failure without a request ID. Inspect the intent. Do not redispatch.",
                            matches_request=False)
        raise ValueError("Ambiguous Actions intent. A run without the request ID cannot prove coverage.")

    def lookup(self):
        """An in-flight, failed or ambiguous run must never trigger another dispatch."""
        runs = self.rows(self.workflow + "/runs?event=workflow_dispatch&head_sha="
                         + self.identity["base"], "workflow_runs")
        matches = [r for r in runs if r.get("display_title") == "Auto validation " + self.key]
        if not matches:
            self.reconcile_startup(runs)
            return None
        require(len(matches) == 1, "Ambiguous Actions run identity. Inspect matching runs.")
        run = matches[0]
        require(self.same_workflow(run), "Actions run has a different workflow, repository or trusted revision")
        run_id, attempt = run["id"], run["run_attempt"]
        require(run["status"] == "completed", f"Waiting for Actions run {run_id} attempt {attempt}")
        if run["conclusion"] in ("failure", "startup_failure", "timed_out"):
            raise FailedRun(f"Actions run {run_id} attempt {attempt} reported {run['conclusion']}. "
                            "Diagnose before retry.", matches_request=True)
        require(run["conclusion"] == "success", f"Actions run {run_id} concluded {run['conclusion']}. Inspect before retry.")
        root = f"/actions/runs/{run_id}"
        jobs = self.rows(root + f"/attempts/{attempt}/jobs", "jobs")
        require(len(jobs) == 1 and jobs[0]["name"] == "validate" and jobs[0]["conclusion"] == "success"
                and jobs[0]["run_attempt"] == attempt, "Actions validation job is missing or skipped")
        name = f"auto-validation-{self.key}-{attempt}"
        artifacts = [a for a in self.rows(root + "/artifacts?name=" + name, "artifacts")
                     if a["name"] == name and a["expired"] is False]
        require(len(artifacts) == 1, f"Missing artifact for Actions run {run_id} attempt {attempt}")
        raw = self.api(f"/actions/artifacts/{artifacts[0]['id']}/zip", raw=True)
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            require(archive.namelist() == ["evidence.json"] and archive.getinfo("evidence.json").file_size <= 5_000_000,
                    "Invalid validation archive")
            report = json.loads(archive.read("evidence.json"))
        require(report["overall"] == "PASS" and report["attempts"] and all(
            a["provider"] == "github-actions" and a["id"] == str(run_id) and a["number"] == attempt
            for a in report["attempts"]), "Evidence does not match Actions run and attempt")
        fresh = self.api(root)
        require(self.same_workflow(fresh) and fresh["id"] == run_id and fresh["run_attempt"] == attempt
                and fresh["display_title"] == run["display_title"] and fresh["status"] == "completed"
                and fresh["conclusion"] == "success", "Actions attempt changed during artifact retrieval")
        self.verify_refs()
        return report

    def intents(self):
        return [c for c in self.rows(self.comments) if self.intent in (c["body"] or "")]

    def dispatch(self, missing):
        # The settings API requires Administration read. Only the dispatch
        # endpoint can enforce the caller's actual Actions write capability.
        require(self.state == "active", f"Actions workflow disabled or inactive ({self.state})")
        self.verify_refs()
        require(not self.intents(), f"Waiting to reconcile Actions intent {self.key}. Do not redispatch.")
        comment = self.api(self.comments, {"body": self.intent + "\nAuto requested validation for "
                                           + self.identity["head"] + " against " + self.identity["base"] + "."})
        require([c["id"] for c in self.intents()] == [comment["id"]],
                "Ambiguous dispatch ownership. Reconcile before retrying.")
        workflow_id = self.workflow_id
        self.authorize()
        require(self.workflow_id == workflow_id and self.state == "active",
                "Actions workflow changed or disabled. Reconcile the intent.")
        inputs = {key: str(self.identity[key]) for key in ("pr", "head", "base", "policy", "risk")}
        inputs.update(request_id=self.key, checks=json.dumps(sorted(missing), separators=(",", ":")))
        result = self.api(self.workflow + "/dispatches", {"ref": self.branch, "inputs": inputs})
        return {"request_id": self.key, "run_id": (result or {}).get("workflow_run_id")}
