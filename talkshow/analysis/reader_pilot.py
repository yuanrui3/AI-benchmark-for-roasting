"""Reader-agreement pilot on the talk-show punchlines: do two blind readers agree with each other?

    uv run python talkshow/analysis/reader_pilot.py build              # pools -> talkshow/readers/{ab,c}/
    uv run python talkshow/analysis/reader_pilot.py check              # votes in talkshow/readers/votes/ -> report.md
    uv run python talkshow/analysis/reader_pilot.py check --mock 0.7   # plumbing test: fake readers who side with the author 70%
    uv run python talkshow/analysis/reader_pilot.py check --mock left  # fake readers who always press left

Why: the 1106 rated pairs (pairs_rated.jsonl) reuse 364 punchlines, and every pair carries one person's
scores. Before the judge is ranked against those scores, the next human votes should say whether readers
agree with each other at all, because reader-reader agreement is the ceiling for judge-human agreement.
Design (100 votes): 40 pairs that share no punchline, read by two blind readers (pool `ab`, slots 1 and 2),
plus a third reader on 20 of them drawn at random before any vote (pool `c`, slot 3). One vote per reader per
pair: left, right, about the same (tie) or skip.

Selection: same-section pairs (topic held fixed) with a score gap of 2 or more, greedy over a seeded random
order until 40 share no punchline. Greedy is enough: on these 497 pairs it finds 71-78 disjoint pairs and the
exact maximum matching (Edmonds) finds 78. The leading 【section】 tag is stripped from both lines (some lines
carry it, some do not, which would be a tell) and the section name is shown above the pair instead.

Layout, counterbalanced: each reader slot has a fixed left/right layout per pair (pairs.js `layout`). The 40
pairs fall 10 into each of the four joint layouts of slots 1 and 2 (author's pick left for both, left for 1
only, left for 2 only, right for both), so each of the first two readers sees the author's pick on the left 20
times and shares a layout with the other on exactly 20 pairs; slot 3 sees it left on 10 of its 20. A reader who
always presses left therefore agrees with another such reader on 20 of 40, not 0 or 40. (Hashing the reader's
name did not randomise this: see rate.html.)

Readers: one reader per slot. Every export carries its slot; several exports from one slot (a partial and a
final one) count once, the one with the most votes. A rater name that appears in two slots is flagged.

Gate, fixed before any vote: if the first two readers agree on fewer than 24 of the 40 pairs (a shared tie
counts as agreement, a skip never does), the pilot is not used to rank judges. It is a stop rule, not a test
against chance: with ties counted, chance agreement depends on how often each reader ties. 28/40 is reported
as the line where agreement is shown for two-way choices (p < 0.01 against 0.5), beside the ties-excluded
project gate (CLAUDE.md, >= 0.6) and Cohen's kappa, which corrects for each reader's own tie and side rates.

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
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
TALK = HERE.parent
ROOT = TALK.parent
OUT = TALK / "readers"
N_PAIRS, N_THIRD, STOP_AT, SHOWN_AT = 40, 20, 24, 28
SLOTS = {"ab": ["1", "2"], "c": ["3"]}

UI = {
    "title": "《人比AI更像AI》· 包袱盲评",
    "intro": "每次给你看同一段里的两条包袱，选你觉得更好笑的那条；实在分不出高下就选“差不多”。"
             "作者打的分和哪条是谁写的，你都看不到。",
    "keys": "快捷键：← 左边 · → 右边 · T 差不多 · S 跳过 · U 撤销 · E 导出。进度自动存在这个浏览器里；评完点导出，把文件发回来。",
    "slot_label": "读者编号（链接里已经带好，别改）",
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

    # Counterbalanced layouts, from their own generator so the selection above is unchanged.
    # author_left[slot][pair] = True when the author's pick is shown on the left to that slot.
    lrng = random.Random(args.seed + 1)
    ids = [p["id"] for p in chosen]
    shuffled = lrng.sample(ids, len(ids))
    q = len(ids) // 4
    joint = [(True, True), (True, False), (False, True), (False, False)]
    author_left = {"1": {}, "2": {}, "3": {}}
    for k, pid in enumerate(shuffled):
        l1, l2 = joint[min(k // q, 3)]
        author_left["1"][pid], author_left["2"][pid] = l1, l2
    # Slot 3: author's pick left on half its pairs, and the same layout as slot 1 on half and as slot 2 on half,
    # so a reader who always presses one side agrees with neither of the others beyond chance.
    third_ids, half = sorted(third), len(third) // 2
    for _ in range(100000):
        bits = [k < half for k in range(len(third_ids))]
        lrng.shuffle(bits)
        if (sum(b == author_left["1"][pid] for b, pid in zip(bits, third_ids)) == half
                and sum(b == author_left["2"][pid] for b, pid in zip(bits, third_ids)) == half):
            break
    else:
        raise SystemExit("no balanced layout for slot 3")
    for b, pid in zip(bits, third_ids):
        author_left["3"][pid] = b

    def entry(p: dict, slots: list[str]) -> dict:
        a, b = ends(p)
        author_is_a = p["human"] == "a"
        # rate.html shows b on the left when layout[slot] == 1
        layout = {s: int(author_left[s][p["id"]] != author_is_a) for s in slots}
        return {"pair_id": p["id"], "lang": "zh", "gold": False, "target_id": "renbi",
                "target_name": punch[a]["section"], "facts": [], "layout": layout,
                "a": {"item_id": f"renbi-{a}", "text": strip_tag(p["a"])},
                "b": {"item_id": f"renbi-{b}", "text": strip_tag(p["b"])}}

    for name, sub in (("ab", chosen), ("c", [p for p in chosen if p["id"] in third])):
        d = OUT / name
        d.mkdir(parents=True, exist_ok=True)
        payload = {"run": f"talkshow-readers-{name}", "langs": ["zh"], "slots": SLOTS[name], "ui": UI,
                   "pairs": [entry(p, SLOTS[name]) for p in sub]}
        (d / "pairs.js").write_text("window.PAIRS = " + json.dumps(payload, ensure_ascii=False) + ";\n", encoding="utf-8")
        shutil.copy(ROOT / "rate.html", d / "index.html")
    key = []
    for p in chosen:
        a, b = ends(p)
        pick = f"renbi-{a if p['human'] == 'a' else b}"
        key.append({"pair_id": p["id"], "section": punch[a]["section"], "gap": p["confidence"], "author_pick": pick,
                    "third_reader": p["id"] in third,
                    "author_left": {s: author_left[s][p["id"]] for s in ("1", "2", "3") if p["id"] in author_left[s]}})
    (OUT / "selection.json").write_text(json.dumps({"seed": args.seed, "pairs": key}, ensure_ascii=False, indent=1) + "\n",
                                        encoding="utf-8")
    (OUT / "votes").mkdir(exist_ok=True)
    gaps = Counter(k["gap"] for k in key)
    lefts = {s: sum(k["author_left"].get(s, False) for k in key) for s in ("1", "2", "3")}
    same12 = sum(k["author_left"]["1"] == k["author_left"]["2"] for k in key)
    print(f"{len(pool)} same-section pairs with gap >= 2; chose {len(chosen)} sharing no punchline "
          f"({len({k['section'] for k in key})} sections, gaps {dict(sorted(gaps.items()))}); third reader on {N_THIRD}")
    t3 = [k for k in key if "3" in k["author_left"]]
    same13 = sum(k["author_left"]["3"] == k["author_left"]["1"] for k in t3)
    same23 = sum(k["author_left"]["3"] == k["author_left"]["2"] for k in t3)
    print(f"author's pick on the left: slot 1 {lefts['1']}/40, slot 2 {lefts['2']}/40, slot 3 {lefts['3']}/20; "
          f"shared layouts: slots 1-2 {same12}/40, 1-3 {same13}/20, 2-3 {same23}/20")
    print(f"links: ab/index.html?slot=1, ab/index.html?slot=2, c/index.html?slot=3 under {OUT}")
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


def mock_exports(mode: str, key: list[dict]) -> list[dict]:
    """Fake exports shaped like rate.html's, including a partial and a final export from slot 1."""
    rng = random.Random(7)
    out = []
    for pool, slot, name in (("ab", "1", "mock-1"), ("ab", "2", "mock-2"), ("c", "3", "mock-3")):
        vs = []
        for k in key:
            if slot not in k["author_left"]:
                continue
            a, b = (f"renbi-{x}" for x in k["pair_id"].split("-")[1:])
            pick, other = k["author_pick"], (b if k["author_pick"] == a else a)
            left, right = (pick, other) if k["author_left"][slot] else (other, pick)
            if mode == "left":
                choice = "left"
            else:
                r = rng.random()
                choice = "tie" if r < 0.1 else ("left" if (r < 0.1 + 0.9 * float(mode)) == (left == pick) else "right")
            vs.append({"pair_id": k["pair_id"], "left_item": left, "right_item": right, "choice": choice,
                       "ts": f"2026-12-18T00:{len(vs):02d}:00Z"})
        base = {"run": f"talkshow-readers-{pool}", "rater": {"name": name, "slot": slot}, "familiarity": {"renbi": "none"}}
        if slot == "1":
            out.append({**base, "exported": "2026-12-18T00:10:00Z", "votes": vs[:12]})
        out.append({**base, "exported": "2026-12-18T01:00:00Z", "votes": vs})
    return out


def load_exports(mock: str | None, key: list[dict]) -> tuple[dict, list[str], bool]:
    """One export per (pool, slot): the one with the most votes, then the latest. Returns it and notes on what was merged."""
    if mock is not None:
        files = mock_exports(mock, key)
    else:
        files = [json.loads(Path(f).read_text(encoding="utf-8")) for f in sorted(glob.glob(str(OUT / "votes" / "*.json")))]
    notes, by_slot, conflict = [], {}, False
    for d in files:
        pool = (d.get("run") or "").removeprefix("talkshow-readers-")
        if pool not in SLOTS:
            continue
        slot = (d.get("rater") or {}).get("slot")
        if slot not in SLOTS[pool]:
            notes.append(f"ignored an export from {d.get('rater', {}).get('name')!r} in pool {pool} with no valid reader slot "
                         f"(opened without ?slot=); its layouts are not the counterbalanced ones")
            continue
        prev = by_slot.get(slot)
        if prev is not None and prev["rater"].get("name") != d["rater"].get("name"):
            conflict = True
            notes.append(f"**slot {slot} has exports from two names, {prev['rater'].get('name')!r} and {d['rater'].get('name')!r}: "
                         f"if these are two people, one of them was given the wrong link; only one is counted**")
        if prev is None or (len(d["votes"]), d.get("exported", "")) > (len(prev["votes"]), prev.get("exported", "")):
            if prev is not None:
                notes.append(f"slot {slot}: kept the export with {len(d['votes'])} votes over one with {len(prev['votes'])}")
            by_slot[slot] = d
        else:
            notes.append(f"slot {slot}: kept the export with {len(prev['votes'])} votes over one with {len(d['votes'])}")
    names = Counter(d["rater"]["name"] for d in by_slot.values())
    for n, c in names.items():
        if c > 1:
            notes.append(f"the name {n!r} appears in {c} slots: check these are different people")
    return by_slot, notes, conflict


def check(args) -> int:
    key = json.loads((OUT / "selection.json").read_text(encoding="utf-8"))["pairs"]
    author = {k["pair_id"]: k["author_pick"] for k in key}
    by_slot, notes, conflict = load_exports(args.mock, key)
    off_layout = {}
    lines = ["# Talk-show reader pilot", "",
             f"{len(key)} same-section pairs that share no punchline; slots 1 and 2 read all of them, slot 3 reads "
             f"{sum(k['third_reader'] for k in key)} drawn before any vote. Outcomes: one line wins, tie, or skip. "
             "Layouts are counterbalanced per slot (see reader_pilot.py).", ""]
    lines += [f"- {n}" for n in notes] + ([""] if notes else [])
    votes = {}
    for slot in sorted(by_slot):
        d = by_slot[slot]
        vs = {v["pair_id"]: outcome(v) for v in d["votes"]}
        votes[slot] = vs
        dec = [(pid, o) for pid, o in vs.items() if o not in (None, "tie")]
        lefts = sum(v.get("choice") == "left" for v in d["votes"])
        sided = sum(v.get("choice") in ("left", "right") for v in d["votes"])
        wrong = 0
        for v in d["votes"]:
            k = next((k for k in key if k["pair_id"] == v["pair_id"]), None)
            if k and slot in k["author_left"] and (v["left_item"] == k["author_pick"]) != k["author_left"][slot]:
                wrong += 1
        off_layout[slot] = wrong
        fam = FAM_MEANING.get(d.get("familiarity", {}).get("renbi"), "no answer")
        lines.append(f"- slot {slot}, {d['rater']['name']} ({fam}): {len(vs)} votes, {sum(o == 'tie' for o in vs.values())} ties, "
                     f"{sum(o is None for o in vs.values())} skips; pressed left on {lefts} of {sided} sided votes; "
                     f"sides with the author's score on {sum(o == author[p] for p, o in dec)} of {len(dec)} decided pairs"
                     + (f"; {wrong} votes did not show the assigned layout" if wrong else "") + ".")
    lines.append("")
    if not ("1" in votes and "2" in votes):
        lines.append(f"Waiting for slots 1 and 2 (have: {', '.join('slot ' + s for s in sorted(votes)) or 'none'}). Gate: none yet.")
    else:
        v1, v2 = votes["1"], votes["2"]
        n1, n2 = by_slot["1"]["rater"]["name"], by_slot["2"]["rater"]["name"]
        ids = [k["pair_id"] for k in key]
        agree = sum(v1.get(i) is not None and v1.get(i) == v2.get(i) for i in ids)
        both_dec = [i for i in ids if v1.get(i) not in (None, "tie") and v2.get(i) not in (None, "tie")]
        agree_dec = sum(v1[i] == v2[i] for i in both_dec)
        lab = lambda o, i: "tie" if o == "tie" else ("author" if o == author[i] else "other")
        both = [i for i in ids if v1.get(i) is not None and v2.get(i) is not None]
        kap = kappa([lab(v1[i], i) for i in both], [lab(v2[i], i) for i in both])
        lo, hi = wilson(agree, len(ids))
        verdict = ("withheld: two names in one slot, or votes not shown in the assigned layout (see above); fix that first"
                   if conflict or off_layout.get("1") or off_layout.get("2") else
                   "stop: do not use the pilot to rank judges" if agree < STOP_AT else
                   "agreement shown" if agree >= SHOWN_AT else "above the stop line, agreement not shown")
        lines += [f"**Gate (slots 1 and 2, {n1} and {n2}): {agree} of {len(ids)} agree, a shared tie counting "
                  f"({agree / len(ids):.0%}, 95% CI {lo:.0%}-{hi:.0%}). Verdict: {verdict}.**", "",
                  f"- Stop line {STOP_AT}/{len(ids)}, a rule fixed in advance, not a chance test. Agreement shown at "
                  f"{SHOWN_AT}/{len(ids)}.",
                  (f"- Project gate (ties excluded, >= 0.6): {agree_dec} of {len(both_dec)} pairs both decided "
                   f"({agree_dec / len(both_dec):.0%}; P(at least this many | 0.5) = {binom_sf(agree_dec, len(both_dec)):.3f})."
                   if both_dec else "- Project gate: no pair both decided."),
                  (f"- Cohen's kappa over author-pick / other / tie: {kap:.2f} on {len(both)} pairs both answered."
                   if kap is not None else "- Kappa: n/a."), ""]
        if any(d.get("familiarity", {}).get("renbi") == "well" for d in by_slot.values()):
            lines.append("Note: a reader who saw the rating page was not blind to the author's scores; read their rows apart.")
        if "3" in votes:
            for sx, vx in (("1", v1), ("2", v2)):
                ids3 = [i for i in votes["3"] if votes["3"][i] is not None and vx.get(i) is not None]
                lines.append(f"- slot 3 with slot {sx}: agree on {sum(votes['3'][i] == vx[i] for i in ids3)} of {len(ids3)} "
                             "pairs both answered.")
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
    c.add_argument("--mock", default=None, help="fake readers: a share that sides with the author (e.g. 0.7), or 'left'")
    args = ap.parse_args()
    return build(args) if args.cmd == "build" else check(args)


if __name__ == "__main__":
    sys.exit(main())
