# -*- coding: utf-8 -*-
"""Check the design-standard library hygiene (per-standard files, article bullets,
ledger paths, and 分类索引 bidirectional manifest consistency / empty files / fences).

Usage:  python standards_check.py
Exit code 0 = all ok; 1 = problems found.
"""
import glob
import os
import re
import sys

# 控制台可能是 GBK（cp936）：打印无法编码的字符时用 ? 代替，不崩溃
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(errors="replace")
    except Exception:
        pass

SKILL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STD = os.path.join(SKILL, "references", "standards")
IDX = os.path.join(STD, "分类索引")
AUX_PREFIX = ("00-", "_模板", "03-办公", "04-商业", "05-学校", "06-国标检查项速查表")
problems = []

all_md = sorted(glob.glob(os.path.join(STD, "**", "*.md"), recursive=True))

for f in all_md:
    rel = os.path.relpath(f, STD)
    base = os.path.basename(f)
    with open(f, encoding="utf-8-sig", errors="replace") as fp:
        txt = fp.read()

    # 0) no empty markdown files anywhere
    if not txt.strip():
        problems.append(f"EMPTY-FILE {rel}")

    # 1) per-standard files (outside 分类索引): metadata table + '| 编号 |'
    if not base.startswith(AUX_PREFIX) and "分类索引" not in rel:
        if "| 编号 |" not in txt:
            problems.append(f"NO-META {rel}")
        if not re.search(r"^- \*\*", txt, re.M) and "◐" not in txt and "○" not in txt:
            problems.append(f"NO-ARTICLE-BULLET {rel} (and status is neither ◐ nor ○)")

    # 2) duplicated code fences
    lines = txt.split("\n")
    for i in range(len(lines) - 1):
        if lines[i].strip() == "```" and lines[i + 1].strip() == "```":
            problems.append(f"DUP-FENCE {rel} line {i + 1}")

# 3) ledger references exist (skip placeholder patterns with <> or *)
for idx in ["00-规范库总览.md", os.path.join("local", "00-地方标准总览.md")]:
    f = os.path.join(STD, idx)
    if not os.path.exists(f):
        problems.append(f"MISSING-LEDGER {idx}")
        continue
    with open(f, encoding="utf-8-sig", errors="replace") as fp:
        txt = fp.read()
    for m in re.finditer(r"((?:national|local)[^|\s`]*?\.md)", txt):
        pth = m.group(1).replace("\\", "/")
        if any(c in pth for c in "<>*"):
            continue
        if not os.path.exists(os.path.join(STD, pth)):
            problems.append(f"MISSING-REF {idx} -> {pth}")

# 4) template must not carry numeric article numbers that pollute grep
tpl = os.path.join(STD, "_模板-规范文件.md")
if os.path.exists(tpl):
    with open(tpl, encoding="utf-8-sig", errors="replace") as fp:
        for l in fp:
            if re.match(r"^- \*\*\d", l):
                problems.append("TEMPLATE has numeric article bullet")

# 5) 分类索引 bidirectional consistency with 00-清单.md
if os.path.isdir(IDX):
    for d in sorted(os.listdir(IDX)):
        dp = os.path.join(IDX, d)
        if not os.path.isdir(dp):
            continue
        lst = os.path.join(dp, "00-清单.md")
        if not os.path.exists(lst):
            problems.append(f"NO-LIST 分类索引/{d}")
            continue
        with open(lst, encoding="utf-8-sig", errors="replace") as fp:
            lt = fp.read()
        mds = sorted(fn for fn in os.listdir(dp) if fn.endswith(".md") and fn != "00-清单.md")
        listed = sorted(set(re.findall(r"\| `分类索引/[^/]+/([^`]+\.md)` \|", lt)))
        for fn in mds:
            if fn not in listed:
                problems.append(f"UNLISTED 分类索引/{d}/{fn}")
        for fn in listed:
            if fn not in mds:
                problems.append(f"LISTED-MISSING 分类索引/{d}/{fn}")

print("standards dir:", STD)
print("md files:", len(all_md))
if problems:
    print("PROBLEMS:")
    for p in problems:
        print("  -", p)
    sys.exit(1)
print("OK: metadata, article bullets, empty checks, fences, ledger & category manifests all clean")
