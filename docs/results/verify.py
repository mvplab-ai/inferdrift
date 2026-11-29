"""Compare the numbers in docs/10-validation.md and README.md with the recorded output in this directory.

    python docs/results/verify.py

Exit code 0: all numbers agree. Exit code 1: one or more numbers are different.
"""

from __future__ import annotations

import pathlib
import re
import sys

HERE = pathlib.Path(__file__).parent
ROOT = HERE.parent.parent
RUNS = {
    "baseline": "qwen3-0.6b_01_baseline_fp16.txt",
    "fp16": "qwen3-0.6b_03_check_fp16.txt",
    "q8_0": "qwen3-0.6b_04_check_q8_0.txt",
    "q4_K_M": "qwen3-0.6b_05_check_q4_K_M.txt",
}
ROW = re.compile(r"\s+(\w+\.\w+)\s+([\d.]+)%\s+(?:[\d.]+%\s+)?\d+\s*(\w+)?")


def load(name: str) -> tuple[dict[str, tuple[float, str | None]], int, str | None]:
    text = (HERE / name).read_text()
    rows = {m.group(1): (float(m.group(2)), m.group(3)) for m in map(ROW.match, text.splitlines()) if m}
    result = re.search(r"Result: (\w+)", text)
    return rows, int(re.search(r"(\d+) requests", text).group(1)), result.group(1) if result else None


def main() -> int:
    runs = {key: load(name) for key, name in RUNS.items()}
    order = ["baseline", "fp16", "q8_0", "q4_K_M"]
    problems: list[str] = []
    doc = (ROOT / "docs" / "10-validation.md").read_text()

    checked = 0
    for line in doc.splitlines():
        m = re.match(r"\| `(\w+\.\w+)` \| (.+) \|$", line)
        if not m:
            continue
        cells = [c.strip() for c in m.group(2).split("|")]
        metric = m.group(1)
        for key, cell in zip(order, cells):
            rate, verdict = runs[key][0][metric]
            if float(cell.strip("*%")) != rate:
                problems.append(f"10-validation.md {metric} {key}: document {cell}, recorded {rate}%")
            if key != "baseline" and cell.startswith("**") != (verdict == "DEGRADED"):
                problems.append(f"10-validation.md {metric} {key}: bold type does not agree with verdict {verdict}")
            checked += 1

    m = re.search(r"\| Requests \| (\d+) \| (\d+) \| (\d+) \| (\d+) \|", doc)
    for key, cell in zip(order, m.groups()):
        if int(cell) != runs[key][1]:
            problems.append(f"10-validation.md requests {key}: document {cell}, recorded {runs[key][1]}")
        checked += 1
    m = re.search(r"\| \*\*Result\*\* \| \| \*\*(\w+)\*\* \| \*\*(\w+)\*\* \| \*\*(\w+)\*\* \|", doc)
    for key, cell in zip(order[1:], m.groups()):
        if cell != runs[key][2]:
            problems.append(f"10-validation.md result {key}: document {cell}, recorded {runs[key][2]}")
        checked += 1

    readme = (ROOT / "README.md").read_text()
    for label, metric in (
        ("Token probabilities within tolerance", "logprob.shift"),
        ("Same answer to the same prompt", "fingerprint.text"),
        ("Tool arguments match the schema", "tools.schema"),
        ("Arithmetic", "capability.math"),
    ):
        m = re.search(re.escape(label) + r" \| \**([\d.]+)%\** \| \**([\d.]+)%\** \| \**([\d.]+)%\**", readme)
        for key, cell in zip(order[1:], m.groups()):
            if float(cell) != runs[key][0][metric][0]:
                problems.append(f"README.md {label} {key}: document {cell}%, recorded {runs[key][0][metric][0]}%")
            checked += 1

    for p in problems:
        print("DIFFERENT:", p)
    print(f"{checked} numbers examined, {len(problems)} different")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
