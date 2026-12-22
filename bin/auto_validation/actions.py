"""Read trusted dispatch-only workflow attempts and start missing coverage once."""

import io
import json
import subprocess
import zipfile

from .policy import digest, require


WORKFLOW = "auto-validate.yml"
WORKFLOW_PATH = ".github/workflows/" + WORKFLOW


class Unavailable(ValueError):
    """Optional transport is missing. This is not a test result."""


class FailedRun(ValueError):
    """GitHub reports a failed validation attempt on this revision."""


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

    def api(self, path, payload=None, pages=False, raw=False):
        command = ["gh", "api", "repos/" + self.repo + path]
        if pages:
            command += ["--paginate", "--slurp"]
        if payload:
            command += ["--method", "POST", "--input", "-"]
        try:
            result = subprocess.run(command, input=json.dumps(payload).encode() if payload else None,
                                    capture_output=True, timeout=45)
        except (OSError, subprocess.TimeoutExpired) as error:
            raise Unavailable(f"Actions transport unavailable: {error}") from error
        if result.returncode:
            raise Unavailable(f"GitHub API lookup or write failed at {path}. Reconcile before retry.")
        if raw:
            return result.stdout
        return json.loads(result.stdout) if result.stdout.strip() else None

    def authorize(self):
        repo = self.api("")
        self.branch = repo["default_branch"]
        pr = self.api(f"/pulls/{self.identity['pr']}")
        require(repo["full_name"].lower() == self.repo.lower() and pr["state"] == "open"
                and pr["base"]["repo"]["full_name"].lower() == self.repo.lower()
                and all(pr[ref]["sha"] == self.identity[ref] for ref in ("head", "base")),
                "Stale or closed PR. Recheck the repository, head and base.")
        head_repo = (pr["head"]["repo"] or {}).get("full_name", "")
        if head_repo.lower() != self.repo.lower() or pr["base"]["ref"] != self.branch:
            raise Unavailable("Dispatch requires a same-repository PR targeting the default branch")
        workflow = self.api(self.workflow)
        self.workflow_id = workflow["id"]
        require(workflow["path"] == WORKFLOW_PATH, "Unexpected Actions workflow path")
        self.state = workflow["state"]
        self.writable = repo.get("permissions", {}).get("push") is True

    def lookup(self):
        """An in-flight, failed or ambiguous run must never trigger another dispatch."""
        pages = self.api(self.workflow + "/runs?event=workflow_dispatch&head_sha="
                         + self.identity["base"] + "&per_page=100", pages=True)
        matches = [run for page in pages for run in page["workflow_runs"]
                   if run.get("display_title") == "Auto validation " + self.key]
        if not matches:
            return None
        require(len(matches) == 1, "Ambiguous Actions run identity. Inspect matching runs.")
        run = matches[0]
        require(run["event"] == "workflow_dispatch" and run["workflow_id"] == self.workflow_id
                and run["head_sha"] == self.identity["base"] and run["head_branch"] == self.branch
                and run["repository"]["full_name"].lower() == self.repo.lower() and run["path"] == WORKFLOW_PATH,
                "Actions run has a different workflow, repository or trusted revision")
        run_id, attempt = run["id"], run["run_attempt"]
        require(run["status"] == "completed", f"Waiting for Actions run {run_id} attempt {attempt}")
        if run["conclusion"] == "failure":
            raise FailedRun(f"Actions run {run_id} attempt {attempt} reported failure. Diagnose before retry.")
        require(run["conclusion"] == "success", f"Actions run {run_id} concluded {run['conclusion']}. Inspect before retry.")
        root = f"/actions/runs/{run_id}"
        jobs = self.api(root + f"/attempts/{attempt}/jobs")["jobs"]
        require(len(jobs) == 1 and jobs[0]["name"] == "validate" and jobs[0]["conclusion"] == "success"
                and jobs[0]["run_attempt"] == attempt, "Actions validation job is missing or skipped")
        name = f"auto-validation-{self.key}-{attempt}"
        artifacts = [a for a in self.api(root + "/artifacts?name=" + name)["artifacts"]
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
        return report

    def intents(self):
        pages = self.api(self.comments + "?per_page=100", pages=True)
        return [c["id"] for page in pages for c in page if self.intent in (c["body"] or "")]

    def dispatch(self, missing):
        require(self.state == "active" and self.writable and self.api("/actions/permissions")["enabled"] is True,
                "Actions disabled or dispatch permission missing")
        require(not self.intents(), f"Waiting to reconcile Actions intent {self.key}. Do not redispatch.")
        comment = self.api(self.comments, {"body": self.intent + "\nAuto requested validation for "
                                           + self.identity["head"] + " against " + self.identity["base"] + "."})
        require(self.intents() == [comment["id"]], "Ambiguous dispatch ownership. Reconcile before retrying.")
        inputs = {key: str(self.identity[key]) for key in ("pr", "head", "base", "policy", "risk")}
        inputs.update(request_id=self.key, checks=json.dumps(sorted(missing), separators=(",", ":")))
        result = self.api(self.workflow + "/dispatches", {"ref": self.branch, "inputs": inputs})
        return {"request_id": self.key, "run_id": (result or {}).get("workflow_run_id")}
