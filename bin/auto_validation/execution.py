"""Recognize runner summaries that cannot establish useful test execution."""

import re


# Version the check input digest so earlier successful reports cannot bypass
# the current proof rules. Keep the policy identity independent of the verifier.
PROOF_VERSION = "execution-proof/v2"


def no_execution(output):
    # Node and pytest can color their summaries even in captured output.
    output = re.sub(r"\x1b\[[0-?]*[ -/]*[@-~]", "", output)
    lines = [line.strip() for line in output.splitlines() if line.strip()]

    # Runner summaries can include timings, pending counts or diagnostic text.
    # Anchor at the beginning of a line and require complete count/word tokens.
    for line in lines:
        if re.match(r"(?:#|ℹ)\s+(?:tests|pass)\s+0\b", line):
            return True
        if re.match(r"0 passing\b", line, re.I):
            return True
        if re.match(r"(?:0 tests? (?:executed|ran)|no tests? (?:ran|found|collected))\b",
                    line, re.I):
            return True

    # unittest reports the total before its final OK summary.
    for index, line in enumerate(lines):
        total = re.fullmatch(r"Ran (\d+) tests? in .+", line)
        if total:
            if int(total[1]) == 0:
                return True
            # Normally only a blank line separates these summaries.
            if index + 1 < len(lines):
                skipped = re.fullmatch(r"OK \(skipped=(\d+)\)", lines[index + 1])
                if skipped and int(skipped[1]) == int(total[1]):
                    return True

    # pytest summarizes results together; a skip among passing tests is fine.
    for line in lines:
        summary = line.strip("= ")
        if re.match(r"no tests (?:ran|collected)\b", summary, re.I):
            return True
        if (re.search(r"\d+ (?:skipped|deselected)\b", summary)
                and re.fullmatch(r"\d+ (?:skipped|deselected|warnings?)"
                                 r"(?:, \d+ (?:skipped|deselected|warnings?))* in \S+s"
                                 r"(?: \(\d+:\d{2}:\d{2}\))?", summary)):
            return True

    # A custom runner reporting only a skip count is also unambiguous.
    if re.fullmatch(r"\d+ skipped", output.strip()):
        return True

    # Go lists packages individually. A package without tests is normal
    # when another package ran tests successfully.
    go_empty = any(re.fullmatch(r"\?\s+\S+\s+\[no test files\]", line) for line in lines)
    go_pass = any(re.fullmatch(r"ok\s+\S+\s+(?:\S+s|\(cached\))(?:\s+.*)?", line) for line in lines)
    return go_empty and not go_pass


def has_execution_proof(check, output):
    return not no_execution(output) and (
        "pass_pattern" not in check or re.search(check["pass_pattern"], output) is not None
    )
