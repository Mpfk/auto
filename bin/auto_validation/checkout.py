"""Revision checks, isolated Git checkouts and repository policy checks."""

import os
from pathlib import Path
import re
import subprocess
import tempfile
from urllib.parse import unquote, urlsplit

from .provision import prepare, read_config
from .policy import DEFAULT_SOURCES, DEFAULT_TESTS, digest, in_roots, matches, require, settings


def git(*args, cwd=None, env=None, input=None, check=True):
    result = subprocess.run(["git", "--no-replace-objects", *args], cwd=cwd, env=env, input=input,
                            text=True, capture_output=True)
    if check and result.returncode:
        raise ValueError(f"git {args[0]} failed: {result.stderr.strip() or result.stdout.strip()}")
    if not check:
        return result
    return result.stdout.rstrip("\n")


def files(*args):
    output = git(*args, "--no-renames", "--name-only", "-z")
    return output.rstrip("\0").split("\0") if output else []


def resolve(ref):
    return git("rev-parse", "--verify", "--end-of-options", ref + "^{commit}")


def default_base(name="main"):
    remote = f"refs/remotes/origin/{name}"
    return remote if git("rev-parse", "--verify", remote, check=False).returncode == 0 else f"refs/heads/{name}"


def change_type(paths, cfg):
    tests = cfg.get("TEST_DIRS", DEFAULT_TESTS)
    sources = cfg.get("SRC_DIRS", DEFAULT_SOURCES) + " " + DEFAULT_SOURCES
    changed_tests = {p for p in paths if in_roots(p, tests) and not p.endswith((".md", ".gitkeep"))}
    code = [p for p in paths if p not in changed_tests and (
        in_roots(p, sources) or p.endswith((".py", ".sh", ".js", ".ts", ".go", ".java", ".rb", ".swift",
                                           ".tsx", ".jsx", ".rs", ".cpp", ".c", ".cs", ".kt", ".php")))]
    return changed_tests, code


def prior_tests(base, head, config, errors):
    """A subject or a simultaneous first test and implementation is insufficient."""
    commits = git("rev-list", "--reverse", "--topo-order", f"{base}..{head}").splitlines()
    if not commits:
        errors.append("No commits in review range")
    tests = {}
    pairs = {}
    for commit in commits:
        subject = git("show", "-s", "--format=%s", commit)
        if not re.fullmatch(r"(feat|fix|test|refactor|docs|chore)(\([\w./-]+\))?!?: .+", subject):
            errors.append(f"Conventional Commits violation: {subject}")
        paths = files("diff", f"{commit}^1", commit)
        changed, code = change_type(paths, config)
        if code:
            eligible = [red for red in tests if git("merge-base", "--is-ancestor", red, commit,
                                                   check=False).returncode == 0]
            if not eligible:
                errors.append(f"TDD violation: {subject} needs an earlier test-only commit")
            else:
                red = eligible[-1]
                if red not in pairs:
                    pairs[red] = (set(code), [commit])
                else:
                    covered, greens = pairs[red]
                    if (re.match(r"refactor(?:\(|:|!)", subject) and set(code) <= covered
                            and git("merge-base", "--is-ancestor", greens[-1], commit,
                                    check=False).returncode == 0):
                        greens.append(commit)
                    else:
                        errors.append(f"TDD violation: {subject} needs a fresh failing test")
        elif (changed and re.match(r"test(?:\(|:|!)", subject)
              and all(in_roots(path, config.get("TEST_DIRS", DEFAULT_TESTS)) for path in paths)):
            tests[commit] = changed
    return tests, pairs


def staged():
    if git("rev-parse", "--verify", "HEAD", check=False).returncode:
        return
    config = settings(Path("workflow.conf").read_text()) if Path("workflow.conf").exists() else {}
    paths = files("diff", "--cached")
    if change_type(paths, config)[1]:
        base = default_base(config.get("MAIN_BRANCH", "main"))
        changes, _ = prior_tests(base, "HEAD", config, [])
        require(changes, "TDD violation: commit a failing test before implementation (including managed branches)")


class Checkout:
    def __init__(self, args, tmp):
        self.head = resolve(args.head)
        self.base = resolve(args.base or default_base())
        require(self.head == args.expected_head.lower(), f"Stale review head: expected {args.expected_head}")
        require(not args.expected_base or args.expected_base.lower() == self.base, "Stale integration base")
        require(resolve("HEAD") == self.head, "Reviewed head is not the checked-out worktree HEAD")
        require(git("rev-parse", "--is-shallow-repository") == "false", "Fetch full history before validation")
        self.paths = files("diff", f"{self.base}...{self.head}")
        self.base_files = set(git("ls-tree", "-r", "--name-only", "-z", self.base).split("\0"))
        self.config = settings(self.base_file("workflow.conf")) if self.exists("workflow.conf") else {}
        roots = self.config.get("TEST_DIRS", DEFAULT_TESTS).split()
        self.test_paths = [":(literal)" + root.rstrip("/") for root in roots]
        self.tmp = tmp
        worktrees = [Path(field[9:]).resolve() for field in git("worktree", "list", "--porcelain", "-z").split("\0")
                     if field.startswith("worktree ")]
        self.provision = read_config(args.provision, worktrees)
        self.env = {
            "PATH": os.environ.get("PATH", os.defpath), "HOME": str(tmp), "TMPDIR": str(tmp),
            "LANG": "C.UTF-8", "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_TERMINAL_PROMPT": "0", "GIT_AUTHOR_NAME": "Auto", "GIT_COMMITTER_NAME": "Auto",
            "GIT_AUTHOR_EMAIL": "auto@example.invalid", "GIT_COMMITTER_EMAIL": "auto@example.invalid",
        }
        # No shared writable object store, origin credentials or untracked build inputs.
        self.repo = tmp / "repo"
        git("clone", "--quiet", "--no-hardlinks", "--no-checkout", "--local", ".", str(self.repo), env=self.env)
        self.git("remote", "remove", "origin")
        self.tree = self.git("merge-tree", "--write-tree", self.base, self.head)
        self.integration = self.head
        if self.tree != self.git("rev-parse", self.head + "^{tree}"):
            self.integration = self.git("commit-tree", self.tree, "-p", self.base, "-p", self.head,
                                        "-m", "chore: temporary integration tree")
        self.checkout(self.integration)

    def git(self, *args):
        return git(*args, cwd=self.repo, env=self.env)

    def checkout(self, rev):
        # Only reset the private clone. No cleanup commands touch the user's checkout.
        self.git("checkout", "--quiet", "--detach", "--force", rev)
        self.git("clean", "-ffdqx")

    def exists(self, path):
        return path in self.base_files

    def base_file(self, path):
        return git("cat-file", "blob", self.base + ":" + path)

    def execute(self, command, test_source=None):
        # A reset alone cannot undo repository settings, hook changes or
        # tool caches. Keep commands and each red/green replay disposable.
        with tempfile.TemporaryDirectory(dir=self.tmp) as scratch:
            env = dict(self.env, HOME=scratch, TMPDIR=scratch, TEST_BASE=self.base)
            work = Path(scratch) / "work"
            git("clone", "--quiet", "--no-hardlinks", "--no-checkout", "--local",
                str(self.repo), str(work), env=env)
            git("remote", "remove", "origin", cwd=work, env=env)
            git("checkout", "--quiet", "--detach", self.git("rev-parse", "HEAD"), cwd=work, env=env)
            if test_source:
                # Restore even delegated helpers from Red, never from the candidate.
                # Only touch this disposable clone. New tests still run in the full suite.
                # Include roots present only in the candidate so restore removes
                # tracked additions as well as recovering original files.
                roots = [path for path in self.test_paths if any(
                    git("ls-tree", "-rz", rev, "--", path, cwd=work, env=env)
                    for rev in (test_source, "HEAD"))]
                if roots:
                    git("restore", "--source", test_source, "--worktree", "--", *roots, cwd=work, env=env)
            prepare(self.provision, work, env)
            result = subprocess.run(command, cwd=work, env=env, text=True,
                                    errors="replace", stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                    stdin=subprocess.DEVNULL, timeout=self.provision.get("timeout_seconds", 1800))
            return result.returncode, result.stdout

    def test_tree(self, revision):
        return self.git("ls-tree", "-rz", revision, "--", *self.test_paths)

    def reproduces_red(self, command, assertion):
        code, output = self.execute(command)
        return (code > 0 and code not in (126, 127) and assertion in output
                and not re.search("command not found|bad interpreter|ModuleNotFoundError", output))

    def integration_proof(self, red, script, entry, command, assertion):
        # Only approved base changes may adapt the frozen proof. Compare
        # against the divergence point, since Red itself changes the tests.
        bases = self.git("merge-base", "--all", red, self.base).splitlines()
        if all(self.test_tree(base) == self.test_tree(self.base) for base in bases):
            return red
        tree = self.git("merge-tree", "--write-tree", self.base, red)
        if self.test_tree(tree) == self.test_tree(red):
            return red
        merged = self.git("commit-tree", tree, "-p", self.base, "-p", red,
                          "-m", "test: temporary integration red")
        require(self.git("ls-tree", "-z", merged, "--", ":(literal)" + script) == entry,
                "named test replaced by integration base")
        self.checkout(merged)
        require(self.reproduces_red(command, assertion),
                "merged pre-fix tree did not reproduce the expected red assertion")
        return merged

    def replay_green(self, revision, source, script, entry, command, errors):
        if self.git("ls-tree", "-z", revision, "--", ":(literal)" + script) != entry:
            errors.append(f"TDD: test suite removed or replaced {script} at {revision}")
            return
        self.checkout(revision)
        changed_roots = self.test_tree(revision) != self.test_tree(source)
        if self.execute(command, test_source=source if changed_roots else None)[0]:
            errors.append(f"TDD: {script} did not turn green at {revision}")
        elif changed_roots and self.execute(command)[0]:
            errors.append(f"TDD: {script} failed in the unmodified candidate at {revision}")

    def preflight(self, errors):
        for path in self.paths:
            if path.endswith(".md") and not (path.startswith(("docs/", ".agents/", ".github/", ".claude/"))
                    or path in ("README.md", "AGENTS.md", "CLAUDE.md", "CHANGELOG.md")):
                errors.append(f"Documentation placement violation: {path}")
        tests, pairs = prior_tests(self.base, self.head, self.config, errors)
        # Older bases may say optional, but an unattended gate always needs proof.
        require(self.config.get("TDD_REPLAY", "required") in ("optional", "required"),
                "Invalid TDD_REPLAY mode")
        for red, (_, greens) in pairs.items():
            body = git("show", "-s", "--format=%B", red)
            trailers = re.findall(r"^Auto-Red: (.+?) \| (.+)$", body, re.M)
            if not trailers:
                errors.append(f"TDD: missing Auto-Red command and assertion on {red}")
            for script, assertion in trailers:
                # Never evaluate arbitrary commit text as shell code.
                require(script in tests[red] and script.endswith((".sh", ".py")) and assertion.strip(),
                        "TDD trailer must name a changed test script and assertion")
                entry = self.git("ls-tree", "-z", red, "--", ":(literal)" + script)
                require(entry.startswith(("100644 blob ", "100755 blob ")), "TDD: expected a regular test script")
                command = ["bash" if script.endswith(".sh") else "python3", "./" + script]
                self.checkout(red)
                if not self.reproduces_red(command, assertion):
                    errors.append(f"TDD: {script} did not reproduce the expected red assertion at {red}")
                    continue
                for revision in greens:
                    self.replay_green(revision, red, script, entry, command, errors)
                try:
                    source = self.integration_proof(red, script, entry, command, assertion)
                except ValueError as error:
                    errors.append(f"TDD: {script} could not establish integration proof: {error}")
                    continue
                # A tree identical to the head can still need a distinct
                # current-base Red proof.
                if self.integration not in greens or source != red:
                    self.replay_green(self.integration, source, script, entry, command, errors)
        if pairs:
            self.checkout(self.integration)

    def inputs(self, patterns):
        if not patterns:
            return self.tree
        shared = ["*.lock", "*.lockb", "*-lock.json", "*lock.yaml", "*go.sum", "*package.json",
                  "*pyproject.toml", "*requirements*.txt", "workflow.conf", ".githooks/*", ".github/workflows/*"]
        listing = self.git("ls-tree", "-rz", self.tree)
        selected = []
        found = False
        for row in listing.rstrip("\0").split("\0"):
            if not row:
                continue
            path = row.partition("\t")[2]
            direct = matches(path, patterns)
            if direct or matches(path, shared):
                selected.append(row)
            found |= direct
        # A missing scope means the dependencies are unknown.
        return digest(selected) if found else self.tree

    def confirms_previous_tree(self, head, tree):
        if not (isinstance(head, str) and re.fullmatch("[a-f0-9]{40}", head)):
            return False
        result = git("merge-tree", "--write-tree", self.base, head, cwd=self.repo, env=self.env, check=False)
        return result.returncode == 0 and result.stdout.strip() == tree

    def docs(self):
        problems = []
        for path in self.paths:
            file = self.repo / path
            if not path.endswith((".md", ".mdx", ".rst", ".txt")) or not file.is_file():
                continue
            if self.repo not in file.resolve().parents:
                problems.append(f"{path}: cannot validate external symlink")
                continue
            # Preserve CRLF and bare CR for the line-ending policy.
            contents = file.read_bytes().decode("utf-8")
            if not contents.endswith("\n") or "\r" in contents:
                problems.append(f"{path}: expected LF and final newline")
            if not path.endswith((".md", ".mdx")):
                continue
            text = re.sub(r"(?ms)^(\x60{3,}|~{3,}).*?^\1\s*$|\x60[^\x60]*\x60", "", contents)
            for href in re.findall(r"\]\(([^()\s]+)(?:\s+[^)]*)?\)", text):
                parsed = urlsplit(href.strip("<>"))
                if parsed.scheme or parsed.netloc or not parsed.path:
                    continue
                relative = unquote(parsed.path)
                target = ((self.repo if relative.startswith("/") else file.parent) / relative.lstrip("/")).resolve()
                if not target.exists() or (target != self.repo and self.repo not in target.parents):
                    problems.append(f"{path}: invalid local link {href}")
        return int(bool(problems)), "\n".join(problems)
