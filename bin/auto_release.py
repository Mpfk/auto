"""Trusted bootstrap for signed Auto tags. Never check out or run candidate code."""
import os
from pathlib import Path
import re
import subprocess
import time

UPSTREAM = "https://github.com/Mpfk/auto.git"
# Auto release signer verified against v2.0.1. Rotation requires a bootstrap update.
KEY = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIMhsZHUQ6l5Tytcp/O3GhuJS41bPr7gfmKOATnFW188B"
STABLE = re.compile(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)")
OID = re.compile(r"[a-f0-9]{40}")


def number(version):
    match = STABLE.fullmatch(version)
    if not match:
        raise ValueError("expected a stable Auto version")
    return tuple(map(int, match.groups()))


class Offline(Exception):
    """Only a transport failure is eligible for an offline fallback."""


class Source:
    def __init__(self, directory, upstream, key):
        self.directory = directory
        self.url = upstream
        self.key = key
        self.deadline = time.monotonic() + 15

    def git(self, *args, network=False, data=None):
        # Ignore repository, user and system overrides, credential helpers and filters.
        env = dict(PATH=os.environ["PATH"], HOME=str(self.directory), GIT_CONFIG_NOSYSTEM="1",
                   GIT_CONFIG_GLOBAL=os.devnull, GIT_TERMINAL_PROMPT="0", GIT_NO_REPLACE_OBJECTS="1")
        proc = subprocess.run(["git", "-c", "http.followRedirects=false", *args],
                              env=env, cwd=self.directory, capture_output=True, input=data,
                              timeout=max(0.01, self.deadline - time.monotonic()))
        if proc.returncode:
            if network:
                raise Offline()
            raise ValueError("release signature or object verification failed")
        return proc.stdout

    def discover(self):
        listing = self.git("ls-remote", "--refs", "--tags", self.url, "refs/tags/v2.*",
                           network=True)
        tags = {}
        for line in listing.decode().splitlines():
            oid, ref = line.split("\t")
            name = ref.removeprefix("refs/tags/v")
            if STABLE.fullmatch(name) and name.startswith("2.") and OID.fullmatch(oid):
                tags[name] = oid
        return tags

    def extract(self, version, oid, source):
        ref = "refs/tags/v" + version
        self.git("init", "--bare", "-q")
        self.git("fetch", "--depth=1", "--no-tags", self.url, ref, network=True)
        if self.git("rev-parse", "FETCH_HEAD").decode().strip() != oid:
            raise ValueError("release tag moved during download")
        raw = self.git("cat-file", "tag", oid)
        header = raw.split(b"\n", 3)
        commit = header[0].removeprefix(b"object ").decode()
        if (not OID.fullmatch(commit) or header[1:3] != [b"type commit", ("tag v" + version).encode()]
                or b"\n-----BEGIN SSH SIGNATURE-----" not in raw):
            raise ValueError("release identity or signature mismatch")
        allowed = self.directory / "allowed_signers"
        allowed.write_text('auto namespaces="git" ' + self.key + "\n")
        self.git("-c", "gpg.ssh.allowedSignersFile=" + str(allowed), "verify-tag", oid)
        # The tag binds the complete tree, including each path, mode and blob ID.
        # Read blobs directly so no checkout filters or archive attributes can run.
        entries = []
        for record in self.git("ls-tree", "-rz", commit).split(b"\0")[:-1]:
            info, name = record.split(b"\t", 1)
            mode, kind, blob = info.split()
            rel = Path(name.decode())
            if rel.parts[0] not in ("bin", "docs", ".github", ".githooks", ".auto-version", "README.md"):
                continue
            if (rel.is_absolute() or ".." in rel.parts or kind != b"blob"
                    or mode not in (b"100644", b"100755")):
                raise ValueError("unsafe release file")
            entries.append((source / rel, blob, mode))
        data = self.git("cat-file", "--batch", data=b"".join(b + b"\n" for _, b, _ in entries))
        offset = 0
        for path, blob, mode in entries:
            end = data.index(b"\n", offset)
            actual, kind, length = data[offset:end].split()
            if actual != blob or kind != b"blob":
                raise ValueError("release blob mismatch")
            offset = end + 1 + int(length)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data[end + 1:offset])
            path.chmod(0o755 if mode == b"100755" else 0o644)
            offset += 1
        if (source / ".auto-version").read_text() != version:
            raise ValueError("signed version mismatch")
        return commit
