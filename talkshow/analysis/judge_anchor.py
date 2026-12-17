"""Does a judge prefer the punchlines the co-author scored higher?

    uv run python talkshow/analysis/judge_anchor.py [--judge judge-opus]

Reads the judgements external_anchor.py wrote for pairs_rated.jsonl and pairs_revision.jsonl and writes
judge_anchor.txt. No model calls. A punchline sits in several pairs, so pairs are not independent: the intervals
resample punchlines (a pair counts as often as the product of its two lines' draws), not pairs.
"""
from __future__ import annotations

import argparse
import json
import random
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent


def rows(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.open(encoding="utf-8") if line.strip()]


def load(stem: str, judge: str) -> list[dict]:
    """One dict per pair judged in both orders: the pair, both picks, the mean accuracy over the two orders."""
    pairs = {p["id"]: p for p in rows(HERE / f"{stem}.jsonl")}
    picks: dict[str, dict[str, str]] = defaultdict(dict)
    for r in rows(ROOT / "runs" / "ext-anchor" / f"{stem}.jsonl"):
        if r["judge"] == judge and r["pick"] and r["id"] in pairs:
            picks[r["id"]][r["order"]] = r["pick"]
    out = []
    for pid, p in pairs.items():
        if len(picks[pid]) == 2:
            ab, ba = picks[pid]["ab"], picks[pid]["ba"]
            na, nb = (int(x) for x in pid.split("-")[-2:])
            out.append({**p, "ab": ab, "ba": ba, "na": na, "nb": nb, "steady": ab == ba,
                        "first": ((ab == "a") + (ba == "b")) / 2,
                        "acc": ((ab == p["human"]) + (ba == p["human"])) / 2})
    return out


def interval(sel: list[dict], value, boot: int = 2000) -> tuple[float, float, float]:
    rng = random.Random(13)
    items = sorted({n for p in sel for n in (p["na"], p["nb"])})
    vals = []
    for _ in range(boot):
        w = Counter(rng.choices(items, k=len(items)))
        tot = sum(w[p["na"]] * w[p["nb"]] for p in sel)
        if tot:
            vals.append(sum(w[p["na"]] * w[p["nb"]] * value(p) for p in sel) / tot)
    vals.sort()
    return sum(map(value, sel)) / len(sel), vals[int(.025 * len(vals))], vals[int(.975 * len(vals)) - 1]


def disjoint(sel: list[dict], reps: int = 1000) -> tuple[float, float, float]:
    """Accuracy over pairs that share no punchline: mean over random draws, pairs per draw, its standard error."""
    rng = random.Random(13)
    means, sizes, ses = [], [], []
    for _ in range(reps):
        used: set[int] = set()
        got = []
        for p in rng.sample(sel, len(sel)):
            if p["na"] not in used and p["nb"] not in used:
                used |= {p["na"], p["nb"]}
                got.append(p["acc"])
        means.append(statistics.mean(got))
        sizes.append(len(got))
        ses.append(statistics.stdev(got) / len(got) ** .5)
    return statistics.mean(means), statistics.mean(sizes), statistics.mean(ses)


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--judge", default="judge-opus")
    judge = ap.parse_args().judge
    lines: list[str] = []

    def say(s: str = "") -> None:
        lines.append(s)
        print(s)

    def table(name: str, sel: list[dict], value=lambda p: p["acc"]) -> None:
        if len(sel) < 10:
            say(f"  {name:44s} {len(sel):5d}   too few")
            return
        m, lo, hi = interval(sel, value)
        say(f"  {name:44s} {len(sel):5d}   {m:4.0%}  [{lo:.0%}, {hi:.0%}]")

    P = load("pairs_rated", judge)
    line = {r["n"]: r for r in rows(HERE.parent / "ratings" / "punchlines.jsonl")}
    say(f"{judge} against the co-author's scores: {len(P)} pairs at least two points apart, each judged in both orders.")
    say(f"Order: takes the first-shown line {sum(p['first'] for p in P) / len(P):.0%} of the time, "
        f"changes its pick with the order on {sum(not p['steady'] for p in P) / len(P):.0%} of pairs.")
    say("\nShare of judgements that pick the higher-scored line [95% interval, resampling punchlines]; chance is 50%")
    table("all pairs", P)
    for src, label in (("renbi-same", "same section"), ("renbi-cross", "different sections")):
        table(label, [p for p in P if p["source"] == src])
    for lo, hi in ((2, 3), (3, 4), (4, 99)):
        table(f"score gap {lo}" + (" or more" if hi == 99 else ""), [p for p in P if lo <= p["confidence"] < hi])
    table("pairs where the judge keeps its pick", [p for p in P if p["steady"]])

    cut = [p for p in P if line[p["na"]]["deleted"] or line[p["nb"]]["deleted"]]
    table("one of the two lines was later cut", cut)
    table("neither line was cut", [p for p in P if p not in cut])

    tagged = [p["a"].lstrip().startswith("【") == p["b"].lstrip().startswith("【") for p in P]
    table("both or neither line carries a 【section】 tag", [p for p, t in zip(P, tagged) if t])

    uses = Counter(n for p in P for n in (p["na"], p["nb"]))
    say(f"\nThe same over pairs that share no punchline (some lines sit in up to {max(uses.values())} pairs above and "
        "weigh that much more;\nadded after seeing the result, so read it as a check on the table, not as a better number)")
    for name, sel in (("all pairs", P), ("same section", [p for p in P if p["source"] == "renbi-same"])):
        m, n, se = disjoint(sel)
        say(f"  {name:44s} {n:5.0f}   {m:4.0%}  [{m - 1.96 * se:.0%}, {m + 1.96 * se:.0%}]")

    say("\nHow often the judge prefers a line, by the co-author's score for it (50% everywhere = no shared taste)")
    wins: dict[int, list[float]] = defaultdict(list)
    for p in P:
        a = ((p["ab"] == "a") + (p["ba"] == "a")) / 2
        wins[p["na"]].append(a)
        wins[p["nb"]].append(1 - a)
    for name, keep in (("5 or less", range(0, 6)), ("6", (6,)), ("7", (7,)), ("8", (8,)), ("9", (9,)), ("10", (10,))):
        v = [statistics.mean(w) for n, w in wins.items() if line[n]["score"] in keep]
        say(f"  scored {name:37s} {len(v):5d} lines   {statistics.mean(v):.0%}")

    say("\nWhat the judge goes for, over pairs where it keeps its pick, beside what the co-author went for")
    steady = [p for p in P if p["steady"]]

    def lean(name: str, feature) -> None:
        sel = []
        for p in steady:
            fa, fb = feature(p, "a"), feature(p, "b")
            if fa is not None and fb is not None and fa != fb:
                sel.append({**p, "hi": "a" if fa > fb else "b"})
        table(f"judge picks the {name}", sel, lambda p: p["ab"] == p["hi"])
        table("  co-author", sel, lambda p: p["human"] == p["hi"])

    lean("longer line", lambda p, s: len(p[s]))
    lean("line with the higher AI share", lambda p, s: line[p["n" + s]]["block_ai_share"])

    R = load("pairs_revision", judge)
    if R:
        say(f"\nA cut line against its rewrite ({len(R)} pairs; the rewrite scored higher every time): "
            f"the judge picks the rewrite in both orders on {sum(p['acc'] == 1 for p in R)}, "
            f"in neither on {sum(p['acc'] == 0 for p in R)}, depends on the order on {sum(p['acc'] == .5 for p in R)}.")

    (HERE / "judge_anchor.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
