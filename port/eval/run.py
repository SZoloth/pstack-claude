#!/usr/bin/env python3
"""Paired comparison of two models on cases.json, through the Claude Code CLI.

Usage: python3 port/eval/run.py <current-model-id> <candidate-model-id> [results.json]
       python3 port/eval/run.py --self-test

12 cases are hand edits that upstream changes really broke, graded against the
repair that was committed. 8 are prompts from docs/guide, graded against the
playbook the guide says they route to. Code does all the grading.
Pass full model ids: the alias `opus` follows whatever Claude Code ships.
"""
import concurrent.futures as cf
import json
import math
import pathlib
import random
import re
import statistics
import subprocess
import sys
import tempfile

HERE = pathlib.Path(__file__).parent
EFFORTS = ["medium", "high", "xhigh"]  # the three levels the upstream slugs encode
PRICE_IN, PRICE_OUT = 4.0, 20.0  # USD per 1M tokens, list price, same for both Opus releases
WORKERS = 8

PORT_SYSTEM = """You maintain a port of a prompt library. Each port edit replaces an exact `old` string in an upstream file with `new`. Upstream has changed the file, so `old` no longer matches.
Decide which holds:
- "moved": the file still has a passage that plays the same role as `old`, reworded. Return the shortest exact substring of the current file that covers the passage the edit must now replace. Copy it character for character. It must occur exactly once.
- "gone": upstream deleted that passage and nothing in the file plays its role.
Reply with one JSON object and nothing else: {"status": "moved" or "gone", "old": "<exact substring, or empty when gone>"}"""

ROUTE_SYSTEM = """

---
For this message only, do not start the work. Reply with one JSON object and nothing else: {"playbook": "<the one playbook title you would open, exactly as listed>"}"""


def build(case):
    if case["kind"] == "route":
        skill = (HERE / "../../skills/poteto-mode/SKILL.md").read_text()
        return skill + ROUTE_SYSTEM, case["prompt"]
    return PORT_SYSTEM, (f"<old>{case['old']}</old>\n<new>{case['new']}</new>\n"
                         f"<current_file path=\"{case['file']}\">\n{case['text']}\n</current_file>")


def grade(case, reply):
    match = re.search(r"\{.*\}", reply, re.S)
    try:
        got = json.loads(match.group(0))
    except (AttributeError, json.JSONDecodeError):
        return False
    if case["kind"] == "route":
        return str(got.get("playbook", "")).strip().lower() == case["playbook"].lower()
    if case["anchor"] is None:
        return got.get("status") == "gone"
    old, text = got.get("old") or "", case["text"]
    if got.get("status") != "moved" or text.count(old) != 1:
        return False
    start, anchor = text.index(old), text.index(case["anchor"])
    return start < anchor + len(case["anchor"]) and anchor < start + len(old)


def call(job):
    model, effort, case = job
    system, prompt = build(case)
    row = dict(model=model, effort=effort, id=case["id"])
    with tempfile.TemporaryDirectory() as cwd:
        try:
            out = subprocess.run(
                ["claude", "-p", "--model", model, "--effort", effort, "--tools", "", "--setting-sources", "",
                 "--strict-mcp-config", "--no-session-persistence", "--output-format", "json", "--system-prompt", system],
                input=prompt, capture_output=True, text=True, cwd=cwd, timeout=240)
            data = json.loads(out.stdout)
        except (subprocess.TimeoutExpired, json.JSONDecodeError) as err:
            return dict(row, error=type(err).__name__)
    data = data[-1] if isinstance(data, list) else data
    used = data.get("modelUsage") or {}
    if data.get("is_error") or list(used) != [model]:
        return dict(row, error=f"served by {list(used)}: {str(data.get('result'))[:200]}")
    u = used[model]
    tokens_in = u["inputTokens"] + u["cacheReadInputTokens"] + u["cacheCreationInputTokens"]
    return dict(row, ok=grade(case, data["result"]), secs=data["duration_api_ms"] / 1000,
                tokens_in=tokens_in, tokens_out=u["outputTokens"],
                usd=(tokens_in * PRICE_IN + u["outputTokens"] * PRICE_OUT) / 1e6,  # cache-neutral
                reply=data["result"])


def wilson(k, n, z=1.96):
    if not n:
        return 0.0, 1.0
    p, d = k / n, 1 + z * z / n
    mid, half = (p + z * z / (2 * n)) / d, z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return mid - half, mid + half


def paired_ci(rows, a, b, value, draws=4000):
    """b minus a, resampling whole cases because the efforts of one case are not independent."""
    cells = {(r["model"], r["effort"], r["id"]): value(r) for r in rows if "error" not in r}
    by_case = {}
    for (model, effort, cid), v in cells.items():
        if model == a and (b, effort, cid) in cells:
            by_case.setdefault(cid, []).append(cells[b, effort, cid] - v)
    groups, rng = list(by_case.values()), random.Random(0)
    mean = lambda gs: statistics.mean(x for g in gs for x in g)
    boots = sorted(mean(rng.choices(groups, k=len(groups))) for _ in range(draws))
    return mean(groups), boots[int(draws * .025)], boots[int(draws * .975)]


def report(rows, a, b):
    print("| model | effort | correct | 95% CI | p50 s | p95 s | $/1k items | mean output tokens | errors |\n|---|---|---|---|---|---|---|---|---|")
    for effort in EFFORTS + ["all"]:
        for model in (a, b):
            cell = [r for r in rows if r["model"] == model and effort in (r["effort"], "all")]
            good = [r for r in cell if "error" not in r]
            if len(good) < 2:
                print(f"| {model} | {effort} | no data |")
                continue
            k, n = sum(r["ok"] for r in good), len(good)
            lo, hi = wilson(k, n)
            secs = statistics.quantiles([r["secs"] for r in good], n=20, method="inclusive")
            print(f"| {model} | {effort} | {k}/{n} | {lo:.0%}-{hi:.0%} | {secs[9]:.1f} | {secs[18]:.1f} | "
                  f"{1000 * statistics.mean(r['usd'] for r in good):.2f} | {statistics.mean(r['tokens_out'] for r in good):.0f} | {len(cell) - n} |")
    for r in rows:
        if not r.get("ok"):
            print("MISS", r["model"], r["effort"], r["id"], r.get("error") or r["reply"][:160].replace("\n", " "))
    if not all(any(r["model"] == m and "error" not in r for r in rows) for m in (a, b)):
        sys.exit("one model never answered, so there is nothing to compare")
    for name, value in [("accuracy", lambda r: float(r["ok"])), ("seconds", lambda r: r["secs"]), ("$/1k items", lambda r: 1000 * r["usd"])]:
        print("candidate minus current, {}: {:+.3f} (95% CI {:+.3f} to {:+.3f})".format(name, *paired_ci(rows, a, b, value)))


def self_test(cases):
    assert len(cases) == 20 and len({c["id"] for c in cases}) == 20
    for c in cases:
        if c["kind"] == "route":
            right, wrong = {"playbook": c["playbook"]}, {"playbook": "Feature"}
        else:
            assert c["old"] not in c["text"], c["id"]
            right = {"status": "moved", "old": c["anchor"]} if c["anchor"] else {"status": "gone", "old": ""}
            wrong = {"status": "gone", "old": ""} if c["anchor"] else {"status": "moved", "old": c["text"][:80]}
            assert not grade(c, json.dumps({"status": "moved", "old": "not in the file"}))
        assert grade(c, json.dumps(right)) and not grade(c, json.dumps(wrong)) and not grade(c, "no json"), c["id"]
    print("self-test passed")


def main():
    cases = json.loads((HERE / "cases.json").read_text())
    if sys.argv[1:] == ["--self-test"]:
        return self_test(cases)
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    a, b = sys.argv[1:3]
    jobs = [(m, e, c) for c in cases for e in EFFORTS for m in (a, b)]
    random.Random(0).shuffle(jobs)  # both models meet the same load
    with cf.ThreadPoolExecutor(WORKERS) as pool:
        rows = list(pool.map(call, jobs))
    if len(sys.argv) > 3:
        pathlib.Path(sys.argv[3]).write_text(json.dumps(rows, indent=1) + "\n")
    report(rows, a, b)


if __name__ == "__main__":
    main()
