"""Reader-agreement pilot on the talk-show punchlines: do two blind readers agree with each other?

    uv run python talkshow/analysis/reader_pilot.py build          # pools -> talkshow/readers/{ab,c}/
    uv run python talkshow/analysis/reader_pilot.py check          # votes in talkshow/readers/votes/ -> report.md
    uv run python talkshow/analysis/reader_pilot.py check --mock 0.7   # plumbing test with fake readers

Why: the 1106 rated pairs (pairs_rated.jsonl) reuse 364 punchlines, and every pair carries one person's
scores. Before the judge is ranked against those scores, the next human votes should say whether readers
agree with each other at all, because reader-reader agreement is the ceiling for judge-human agreement.
Design (100 votes): 40 pairs that share no punchline, read by two blind readers (pool `ab`), plus a third
reader on 20 of them drawn at random before any vote (pool `c`). One vote per reader per pair: left, right,
about the same (tie) or skip. Left/right is randomised per reader by rate.html.

Selection: same-section pairs (topic held fixed) with a score gap of 2 or more, greedy over a seeded random
order until 40 share no punchline. Greedy is enough: on these 497 pairs it finds 71-78 disjoint pairs and the
exact maximum matching (Edmonds) finds 78. The leading 【section】 tag is stripped from both lines (some lines
carry it, some do not, which would be a tell) and the section name is shown above the pair instead.

Gate, fixed before any vote: if the first two readers agree on fewer than 24 of the 40 pairs (a shared tie
counts as agreement, a skip never does), the pilot is not used to rank judges. Passing is weak evidence:
24/40 happens 13% of the time when two readers agree only at chance, so 28/40 (p < 0.01 against chance) is
reported as the line where agreement is shown. The project gate (CLAUDE.md, agreement >= 0.6 with ties
excluded) is reported beside it.

Blindness: the author's scores are public (talkshow/ratings/, GitHub Pages). The page asks each reader once
whether they have seen the rating page or the script; readers who saw the rating page are reported apart.
"""
from __future__ import annotations

import argparse
import glob
import json
import math
import random
import re
import shutil
import sys
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
TALK = HERE.parent
ROOT = TALK.parent
OUT = TALK / "readers"
N_PAIRS, N_THIRD, STOP_AT, SHOWN_AT = 40, 20, 24, 28

UI = {
    "title": "《人比AI更像AI》· 包袱盲评",
    "intro": "每次给你看同一段里的两条包袱，选你觉得更好笑的那条；实在分不出高下就选“差不多”。"
             "作者打的分和哪条是谁写的，你都看不到。",
    "keys": "快捷键：← 左边 · → 右边 · T 差不多 · S 跳过 · U 撤销 · E 导出。进度自动存在这个浏览器里；评完点导出，把文件发回来。",
    "target_label": "段落",
    "fam_prompt": "开始前问一句：这场脱口秀，你看过什么？",
    "fam": ["看过作者的评分页 (7)", "只看过稿子 (8)", "都没看过 (9)"],
    "left": "← 左边更好笑",
    "right": "右边更好笑 →",
    "tie": "差不多 (T)",
    "both_bad": False,
    "facts": False,
}
FAM_MEANING = {"well": "saw the rating page", "heard": "read the script only", "none": "saw neither"}


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]


def ends(pair: dict) -> tuple[int, int]:
    _, a, b = pair["id"].split("-")
    return int(a), int(b)


def strip_tag(text: str) -> str:
    return re.sub(r"^\s*【[^】]*】\s*", "", text).strip()


def build(args) -> int:
    pairs = read_jsonl(HERE / "pairs_rated.jsonl")
    punch = {r["n"]: r for r in read_jsonl(TALK / "ratings" / "punchlines.jsonl")}
    pool = [p for p in pairs if p["source"].endswith("-same") and p["confidence"] >= 2]
    rng = random.Random(args.seed)
    order = rng.sample(pool, len(pool))
    used, chosen = set(), []
    for p in order:
        a, b = ends(p)
        if a in used or b in used:
            continue
        used |= {a, b}
        chosen.append(p)
        if len(chosen) == N_PAIRS:
            break
    if len(chosen) < N_PAIRS:
        print(f"only {len(chosen)} disjoint pairs found")
        return 1
    third = set(rng.sample([p["id"] for p in chosen], N_THIRD))

    def entry(p: dict) -> dict:
        a, b = ends(p)
        return {"pair_id": p["id"], "lang": "zh", "gold": False, "target_id": "renbi",
                "target_name": punch[a]["section"], "facts": [],
                "a": {"item_id": f"renbi-{a}", "text": strip_tag(p["a"])},
                "b": {"item_id": f"renbi-{b}", "text": strip_tag(p["b"])}}

    for name, sub in (("ab", chosen), ("c", [p for p in chosen if p["id"] in third])):
        d = OUT / name
        d.mkdir(parents=True, exist_ok=True)
        payload = {"run": f"talkshow-readers-{name}", "langs": ["zh"], "ui": UI, "pairs": [entry(p) for p in sub]}
        (d / "pairs.js").write_text("window.PAIRS = " + json.dumps(payload, ensure_ascii=False) + ";\n", encoding="utf-8")
        shutil.copy(ROOT / "rate.html", d / "index.html")
    key = [{"pair_id": p["id"], "section": punch[ends(p)[0]]["section"], "gap": p["confidence"],
            "author_pick": f"renbi-{ends(p)[0] if p['human'] == 'a' else ends(p)[1]}", "third_reader": p["id"] in third}
           for p in chosen]
    (OUT / "selection.json").write_text(json.dumps({"seed": args.seed, "pairs": key}, ensure_ascii=False, indent=1) + "\n",
                                        encoding="utf-8")
    (OUT / "votes").mkdir(exist_ok=True)
    gaps = Counter(k["gap"] for k in key)
    print(f"{len(pool)} same-section pairs with gap >= 2; chose {len(chosen)} sharing no punchline "
          f"({len({k['section'] for k in key})} sections, gaps {dict(sorted(gaps.items()))}); third reader on {N_THIRD}")
    print(f"pools: {OUT / 'ab' / 'index.html'} (readers 1 and 2), {OUT / 'c' / 'index.html'} (reader 3); key: selection.json")
    return 0


def outcome(v: dict) -> str | None:
    c = v.get("choice")
    if c == "left":
        return v["left_item"]
    if c == "right":
        return v["right_item"]
    if c in ("tie", "both_bad"):
        return "tie"
    return None


def kappa(x: list[str], y: list[str]) -> float | None:
    """Cohen's kappa over three outcomes per pair: the author's pick wins, the other line wins, tie."""
    n = len(x)
    if not n:
        return None
    po = sum(a == b for a, b in zip(x, y)) / n
    cx, cy = Counter(x), Counter(y)
    pe = sum(cx[k] * cy[k] for k in set(cx) | set(cy)) / (n * n)
    return (po - pe) / (1 - pe) if pe < 1 else None


def binom_sf(k: int, n: int, p: float = 0.5) -> float:
    return sum(math.comb(n, i) * p ** i * (1 - p) ** (n - i) for i in range(k, n + 1))


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if not n:
        return 0.0, 1.0
    ph = k / n
    d = 1 + z * z / n
    c = (ph + z * z / (2 * n)) / d
    h = z * math.sqrt(ph * (1 - ph) / n + z * z / (4 * n * n)) / d
    return c - h, c + h


def load_votes(pool: str, mock: float | None, key: list[dict]) -> list[dict]:
    if mock is not None:
        rng = random.Random(7)
        readers = ["mock-1", "mock-2"] if pool == "ab" else ["mock-3"]
        ids = [k["pair_id"] for k in key] if pool == "ab" else [k["pair_id"] for k in key if k["third_reader"]]
        out = []
        for name in readers:
            vs = []
            for k in key:
                if k["pair_id"] not in ids:
                    continue
                a, b = (f"renbi-{x}" for x in k["pair_id"].split("-")[1:])
                other = b if k["author_pick"] == a else a
                r = rng.random()
                pick = "tie" if r < 0.1 else (k["author_pick"] if r < 0.1 + 0.9 * mock else other)
                vs.append({"pair_id": k["pair_id"], "left_item": a, "right_item": b,
                           "choice": "tie" if pick == "tie" else ("left" if pick == a else "right")})
            out.append({"run": f"talkshow-readers-{pool}", "rater": {"name": name}, "familiarity": {"renbi": "none"},
                        "exported": "mock", "votes": vs})
        return out
    files = []
    for f in sorted(glob.glob(str(OUT / "votes" / "*.json"))):
        d = json.loads(Path(f).read_text(encoding="utf-8"))
        if d.get("run") == f"talkshow-readers-{pool}":
            files.append(d)
    files.sort(key=lambda d: min((v.get("ts", "") for v in d.get("votes", [])), default=""))
    return files


def check(args) -> int:
    key = json.loads((OUT / "selection.json").read_text(encoding="utf-8"))["pairs"]
    author = {k["pair_id"]: k["author_pick"] for k in key}
    ab, c = load_votes("ab", args.mock, key), load_votes("c", args.mock, key)
    lines = ["# Talk-show reader pilot", "",
             f"{len(key)} same-section pairs that share no punchline; readers 1 and 2 read all of them, reader 3 reads "
             f"{sum(k['third_reader'] for k in key)} drawn before any vote. Outcomes: one line wins, tie, or skip.", ""]
    readers = []
    for d in ab + c:
        name = d["rater"]["name"]
        vs = {v["pair_id"]: outcome(v) for v in d["votes"]}
        readers.append((name, d.get("familiarity", {}).get("renbi"), vs, d in ab))
        dec = [(pid, o) for pid, o in vs.items() if o not in (None, "tie")]
        agree_author = sum(o == author[pid] for pid, o in dec)
        lines.append(f"- {name} ({'pool ab' if d in ab else 'pool c'}; {FAM_MEANING.get(readers[-1][1], 'no answer')}): "
                     f"{len(vs)} votes, {sum(o == 'tie' for o in vs.values())} ties, {sum(o is None for o in vs.values())} skips; "
                     f"sides with the author's score on {agree_author} of {len(dec)} decided pairs.")
    lines.append("")
    if sum(r[3] for r in readers) < 2:
        lines.append(f"Waiting for two readers on pool ab ({sum(r[3] for r in readers)} so far). Gate: none yet.")
        verdict = "waiting"
    else:
        (n1, f1, v1, _), (n2, f2, v2, _) = [r for r in readers if r[3]][:2]
        ids = [k["pair_id"] for k in key]
        agree = sum(v1.get(i) is not None and v1.get(i) == v2.get(i) for i in ids)
        both_dec = [i for i in ids if v1.get(i) not in (None, "tie") and v2.get(i) not in (None, "tie")]
        agree_dec = sum(v1[i] == v2[i] for i in both_dec)
        lab = lambda o, i: "tie" if o == "tie" else ("author" if o == author[i] else "other")
        both = [i for i in ids if v1.get(i) is not None and v2.get(i) is not None]
        kap = kappa([lab(v1[i], i) for i in both], [lab(v2[i], i) for i in both])
        lo, hi = wilson(agree, len(ids))
        verdict = ("stop: do not use the pilot to rank judges" if agree < STOP_AT else
                   "agreement shown" if agree >= SHOWN_AT else "inconclusive: above the stop line, not distinguishable from chance")
        lines += [f"**Gate (first two readers, {n1} and {n2}): {agree} of {len(ids)} agree, a shared tie counting "
                  f"({agree / len(ids):.0%}, 95% CI {lo:.0%}-{hi:.0%}; P(at least this many | chance 0.5) = {binom_sf(agree, len(ids)):.3f}). "
                  f"Verdict: {verdict}.**", "",
                  f"- Stop line {STOP_AT}/{len(ids)}; agreement shown at {SHOWN_AT}/{len(ids)} (p < 0.01 against chance).",
                  f"- Project gate (ties excluded, >= 0.6): {agree_dec} of {len(both_dec)} pairs both decided "
                  f"({agree_dec / len(both_dec):.0%})." if both_dec else "- Project gate: no pair both decided.",
                  f"- Cohen's kappa over author-pick / other / tie: {kap:.2f} on {len(both)} pairs both answered." if kap is not None else "- Kappa: n/a.",
                  ""]
        if any(r[1] == "well" for r in readers):
            lines.append("Note: a reader who saw the rating page was not blind to the author's scores; read their rows apart.")
        for n3, _, v3, _ in [r for r in readers if not r[3]]:
            for nx, vx in ((n1, v1), (n2, v2)):
                ids3 = [i for i in v3 if v3[i] is not None and vx.get(i) is not None]
                lines.append(f"- {n3} with {nx}: agree on {sum(v3[i] == vx[i] for i in ids3)} of {len(ids3)} pairs both answered.")
        lines.append("")
    out = OUT / ("report_mock.md" if args.mock is not None else "report.md")
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    print(f"wrote {out}")
    return 0


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except AttributeError:
        pass
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    b.add_argument("--seed", type=int, default=40)
    c = sub.add_parser("check")
    c.add_argument("--mock", type=float, default=None, help="fake readers who side with the author this often")
    args = ap.parse_args()
    return build(args) if args.cmd == "build" else check(args)


if __name__ == "__main__":
    sys.exit(main())
