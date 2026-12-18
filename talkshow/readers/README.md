# Reader pilot · 读者盲评

Do readers agree with each other on which of two punchlines from 《人比AI更像AI》 is funnier? Forty pairs from the same section, no punchline used twice, read blind by two readers; a third reader takes twenty of them, drawn before any vote. Design, gate and code: `talkshow/analysis/reader_pilot.py`.

- [Reader 1: the 40-pair page](ab/index.html?slot=1)
- [Reader 2: the 40-pair page](ab/index.html?slot=2)
- [Reader 3: the 20-pair page](c/index.html?slot=3)

Send each reader their own link: the slot in it fixes which line sits on the left, counterbalanced so that each reader sees the author's pick on the left half the time and readers 1 and 2 share a layout on exactly half the pairs. A reader who exports twice (a partial file, then the final one) is counted once.

**给读者：** 每次给你看同一段里的两条包袱，选更好笑的那条，分不出高下就选“差不多”。四十对，大约十五分钟。评之前请别看作者的评分页，看过了也照实说，页面开头会问。评完点“导出”，把文件发回来。用发给你的那个链接打开，别换别人的。

Exports go into `votes/`; then `uv run python talkshow/analysis/reader_pilot.py check` writes `report.md` with the gate. `selection.json` holds the answer key (the author's pick per pair): it is public like the scores, so readers should not open it.
