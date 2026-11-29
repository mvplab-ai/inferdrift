"""Check 5: capability canaries with known answers.

  math     arithmetic with one exact integer answer
  extract  pull fields out of a sentence into JSON
  code     write a function that passes unit tests (only with --exec-code,
           because it runs model-written code on this machine)
"""

from __future__ import annotations

import asyncio
import json
import random
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from ..client import Client
from .base import Check, Options, Outcome, Trial


def _math() -> list[dict[str, Any]]:
    rng = random.Random(11)
    items = []
    for i in range(20):
        a, b, c = rng.randint(120, 989), rng.randint(12, 97), rng.randint(3, 19)
        kind = i % 4
        if kind == 0:
            expr, ans = f"{a} * {b}", a * b
        elif kind == 1:
            expr, ans = f"{a} * {b} - {c * 101}", a * b - c * 101
        elif kind == 2:
            expr, ans = f"({a} * {b}) mod {c}", (a * b) % c
        else:
            expr, ans = f"{a} + {b * 37} - {c * c}", a + b * 37 - c * c
        items.append({"id": f"m{i:02d}", "prompt": f"Compute {expr}. End your reply with 'Answer: ' followed by the integer.", "answer": ans})
    return items


def _extract() -> list[dict[str, Any]]:
    rng = random.Random(23)
    names = ["Priya Nair", "Tomas Keller", "Aiko Mori", "Leila Haddad", "Owen Brandt", "Mei Chen", "Ravi Patel", "Sara Lind"]
    products = ["steel bolts", "ceramic tiles", "copper wire", "oak panels", "glass jars", "nylon rope"]
    items = []
    for i in range(10):
        rec = {
            "order_id": f"ORD-{rng.randint(10000, 99999)}",
            "customer": rng.choice(names),
            "date": f"2026-{rng.randint(1, 12):02d}-{rng.randint(1, 28):02d}",
            "quantity": rng.randint(2, 400),
            "product": rng.choice(products),
            "unit_price": round(rng.randint(100, 9900) / 100, 2),
        }
        sentence = (
            f"On {rec['date']}, {rec['customer']} placed order {rec['order_id']} for {rec['quantity']} units of "
            f"{rec['product']} at ${rec['unit_price']:.2f} each."
        )
        prompt = (
            "Extract the order into a JSON object with exactly these keys: order_id (string), customer (string), "
            "date (YYYY-MM-DD), quantity (integer), product (string), unit_price (number). Reply with the JSON only.\n\n" + sentence
        )
        items.append({"id": f"e{i:02d}", "prompt": prompt, "answer": rec})
    return items


CODE = [
    {"id": "c00", "name": "is_palindrome", "spec": "is_palindrome(s: str) -> bool: True if s reads the same backwards, ignoring case and non-alphanumeric characters.",
     "tests": [(["A man, a plan, a canal: Panama"], True), (["hello"], False), ([""], True), (["No lemon, no melon"], True)],
     "solution": "def is_palindrome(s):\n    t = [c.lower() for c in s if c.isalnum()]\n    return t == t[::-1]"},
    {"id": "c01", "name": "run_length", "spec": "run_length(s: str) -> str: run-length encode s, e.g. 'aaabcc' -> 'a3b1c2'. Empty string gives ''.",
     "tests": [(["aaabcc"], "a3b1c2"), ([""], ""), (["z"], "z1"), (["aabbaa"], "a2b2a2")],
     "solution": "def run_length(s):\n    out, i = '', 0\n    while i < len(s):\n        j = i\n        while j < len(s) and s[j] == s[i]:\n            j += 1\n        out += s[i] + str(j - i)\n        i = j\n    return out"},
    {"id": "c02", "name": "merge_intervals", "spec": "merge_intervals(xs: list[list[int]]) -> list[list[int]]: merge overlapping closed intervals and return them sorted by start.",
     "tests": [([[[1, 3], [2, 6], [8, 10]]], [[1, 6], [8, 10]]), ([[[5, 7], [1, 2]]], [[1, 2], [5, 7]]), ([[]], []), ([[[1, 4], [4, 5]]], [[1, 5]])],
     "solution": "def merge_intervals(xs):\n    out = []\n    for a, b in sorted(xs):\n        if out and a <= out[-1][1]:\n            out[-1][1] = max(out[-1][1], b)\n        else:\n            out.append([a, b])\n    return out"},
    {"id": "c03", "name": "to_roman", "spec": "to_roman(n: int) -> str: convert an integer from 1 to 3999 to a Roman numeral.",
     "tests": [([4], "IV"), ([1994], "MCMXCIV"), ([3999], "MMMCMXCIX"), ([58], "LVIII")],
     "solution": "def to_roman(n):\n    out = ''\n    for v, s in [(1000,'M'),(900,'CM'),(500,'D'),(400,'CD'),(100,'C'),(90,'XC'),(50,'L'),(40,'XL'),(10,'X'),(9,'IX'),(5,'V'),(4,'IV'),(1,'I')]:\n        while n >= v:\n            out += s\n            n -= v\n    return out"},
    {"id": "c04", "name": "second_largest", "spec": "second_largest(xs: list[int]) -> int | None: the second largest distinct value, or None if there is none.",
     "tests": [([[3, 1, 4, 4, 2]], 3), ([[7]], None), ([[5, 5]], None), ([[-1, -2, -3]], -2)],
     "solution": "def second_largest(xs):\n    s = sorted(set(xs))\n    return s[-2] if len(s) > 1 else None"},
    {"id": "c05", "name": "balanced", "spec": "balanced(s: str) -> bool: True if every bracket in s among ()[]{} is correctly matched and nested; other characters are ignored.",
     "tests": [(["([]{})"], True), (["(]"], False), (["a(b)c"], True), (["(("], False), ([""], True)],
     "solution": "def balanced(s):\n    pairs, st = {')': '(', ']': '[', '}': '{'}, []\n    for c in s:\n        if c in '([{':\n            st.append(c)\n        elif c in pairs:\n            if not st or st.pop() != pairs[c]:\n                return False\n    return not st"},
]
for _c in CODE:
    _c["prompt"] = f"Write a Python function {_c['spec']} Reply with only the code in a single ```python block."

MATH, EXTRACT = _math(), _extract()


def oracle() -> dict[str, Any]:
    out: dict[str, Any] = {m["prompt"]: f"Working it out.\nAnswer: {m['answer']}" for m in MATH}
    out.update({e["prompt"]: json.dumps(e["answer"]) for e in EXTRACT})
    out.update({c["prompt"]: f"```python\n{c['solution']}\n```" for c in CODE})
    return out


def _last_int(text: str) -> int | None:
    tail = text.rsplit("Answer:", 1)[-1] if "Answer:" in text else text
    found = re.findall(r"-?\d[\d,]*", tail)
    try:
        return int(found[-1 if "Answer:" not in text else 0].replace(",", "")) if found else None
    except ValueError:
        return None


def _json_object(text: str) -> dict[str, Any] | None:
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        obj = json.loads(text[start : end + 1])
    except ValueError:
        return None
    return obj if isinstance(obj, dict) else None


def _code_block(text: str) -> str:
    m = re.search(r"```(?:python|py)?\s*\n(.*?)```", text, re.DOTALL)
    return m.group(1) if m else text


def run_tests(code: str, name: str, tests: list[tuple[list[Any], Any]], timeout: float = 10.0) -> tuple[bool, str]:
    """Run model-written code in a separate Python process. Not a sandbox."""
    harness = code + f"\n\nimport json, sys\nfor args, want in json.loads({json.dumps(json.dumps(tests))}):\n" \
        f"    got = {name}(*args)\n    if got != want:\n        print('FAIL', args, got, want); sys.exit(1)\nprint('OK')\n"
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "candidate.py"
        path.write_text(harness)
        try:
            p = subprocess.run([sys.executable, "-I", str(path)], capture_output=True, text=True, timeout=timeout, cwd=tmp)
        except subprocess.TimeoutExpired:
            return False, "timed out"
    return p.returncode == 0, (p.stdout + p.stderr).strip()[-160:]


class CapabilityCheck(Check):
    name = "capability"
    title = 'Capability canaries'
    description = 'Arithmetic, extraction to JSON and (optionally) code with unit tests, all with exact answers. Catches a general quality drop.'

    async def collect(self, client: Client, opts: Options, round_no: int) -> Any:
        items = MATH + EXTRACT + (CODE if opts.exec_code else [])

        async def one(item: dict[str, Any]):
            r = await client.chat(
                [{"role": "user", "content": item["prompt"]}], tag=f"capability/{item['id']}",
                temperature=0, seed=opts.seed, max_tokens=opts.answer_max_tokens,
            )
            return r.text

        return dict(zip([i["id"] for i in items], await asyncio.gather(*[one(i) for i in items])))

    def score(self, obs: Any, reference: Any, opts: Options) -> Outcome:
        out = Outcome()
        for m in MATH:
            if m["id"] in obs:
                got = _last_int(obs[m["id"]])
                out.trials.append(Trial("math", m["id"], got == m["answer"], "" if got == m["answer"] else f"expected {m['answer']} got {got}"))
        for e in EXTRACT:
            if e["id"] in obs:
                got = _json_object(obs[e["id"]])
                ok = got is not None and all(
                    (abs(float(got.get(k, "nan")) - v) < 1e-6 if isinstance(v, float) and isinstance(got.get(k), (int, float)) else got.get(k) == v)
                    for k, v in e["answer"].items()
                )
                out.trials.append(Trial("extract", e["id"], ok, "" if ok else f"expected {e['answer']} got {obs[e['id']]!r:.120}"))
        if opts.exec_code:
            for c in CODE:
                if c["id"] in obs:
                    ok, detail = run_tests(_code_block(obs[c["id"]]), c["name"], c["tests"])
                    out.trials.append(Trial("code", c["id"], ok, "" if ok else detail))
        else:
            out.notes.append("code tasks skipped (pass --exec-code to run model-written code locally)")
        return out
