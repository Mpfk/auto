#!/usr/bin/env bash
# Exercise a real candidate or installed private adapter. Never read the user's
# plugin directories during framework CI without an explicit fixture path.
set -eu
if [[ -z "${AUTO_PLUGIN_ROOT:-}" ]]; then
  echo 'SKIP: set AUTO_PLUGIN_ROOT to test a private Auto Developer build'
  exit 0
fi
cd "$(dirname "$0")/.."
python3 -IB - "$AUTO_PLUGIN_ROOT" <<'PY'
from pathlib import Path
import json
import sys
import subprocess
import tempfile

root = Path(sys.argv[1]).resolve()
skill = root / "skills/auto-developer"
manifest = json.loads((root / ".codex-plugin/plugin.json").read_text())
require = lambda value, why: value or sys.exit("FAIL: " + why)
require((root / "plugin.json").is_file(), "missing portable manifest")
portable = json.loads((root / "plugin.json").read_text())
for field in ("name", "version", "description"):
    require(manifest[field] == portable[field], f"manifest mismatch for {field}")
require("AUTO-CORE-v2" in (skill / "SKILL.md").read_text(), "skill contract mismatch")
runtime = skill / "scripts/auto"
with tempfile.TemporaryDirectory() as tmp:
    expected = Path(tmp) / "expected"
    subprocess.run(["bin/auto-bundle", "build", expected], check=True)
    require((expected / "auto-runtime.json").read_bytes() ==
            (runtime / "auto-runtime.json").read_bytes(), "portable runtime differs from native")
    subprocess.run(["bin/auto-bundle", "verify", runtime], check=True)
    subprocess.run([sys.executable, "-IB", skill / "scripts/check.py"], cwd=tmp, check=True)
    for cmd in ("auto-validate", "auto-review-preflight", "auto-work", "auto-coordinate"):
        require((runtime / "bin" / cmd).stat().st_mode & 0o111, cmd + " lost execute permissions")
print("PASS: matching plugin manifests, bundled rules and runtime")
PY
