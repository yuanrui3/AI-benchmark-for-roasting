# Reader pilot · 读者盲评

Do readers agree with each other on which of two punchlines from 《人比AI更像AI》 is funnier? Forty pairs from the same section, no punchline used twice, read blind by two readers; a third reader takes twenty of them, drawn before any vote. Design, gate and code: `talkshow/analysis/reader_pilot.py`.

- [Readers 1 and 2: open the 40-pair page](ab/index.html)
- [Reader 3: open the 20-pair page](c/index.html)

**给读者：** 每次给你看同一段里的两条包袱，选更好笑的那条，分不出高下就选“差不多”。四十对，大约十五分钟。评之前请别看作者的评分页，看过了也照实说，页面开头会问。评完点“导出”，把文件发回来。

Exports go into `votes/`; then `uv run python talkshow/analysis/reader_pilot.py check` writes `report.md` with the gate. `selection.json` holds the answer key (the author's pick per pair): it is public like the scores, so readers should not open it.
