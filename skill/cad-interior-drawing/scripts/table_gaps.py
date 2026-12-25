#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""扫描规范库 md 里「没转下来的图表」占位，生成待补清单（省 token：只看清单，不通读规范）。

用法：
  python scripts/table_gaps.py                 # 输出到 stdout
  python scripts/table_gaps.py -o 待补.md      # 写到文件（已有文件的「## 三、」手写段会保留）
  python scripts/table_gaps.py --cat 11_环境类 # 只看某分类
占位类型：
  web     = `![表图](http...)` 消防规范网表格/公式图片（可下载）
  local   = `![...](相对路径)`   md 包导出的图片占位（原图未随包，需回源地找）
  table   = `【表】…未转写`      PDF 文字层表格 OCR 错乱被剔除（需回原 PDF 截图/识读）
  atlas   = 15_图集类 的图片占位（整页图集图，按需截取，不批量转）
"""
import argparse
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _paths import skill_root

STD = skill_root() / "references" / "standards"
RE_WEB = re.compile(r"!\[[^\]]*\]\(https?://")
RE_LOC = re.compile(r"!\[[^\]]*\]\((?!https?://)")
RE_TABLE = re.compile(r"【表】")


def scan(cat=None):
    rows = []
    for dp, dn, fn in os.walk(STD):
        for f in fn:
            if not f.endswith(".md"):
                continue
            p = os.path.join(dp, f)
            rel = os.path.relpath(p, STD).replace("\\", "/")
            if rel.rsplit("/", 1)[-1].startswith("00-") or f == "_模板-规范文件.md":
                continue
            if cat and not rel.startswith("分类索引/" + cat + "/"):
                continue
            t = open(p, encoding="utf-8-sig", errors="replace").read()
            web = len(RE_WEB.findall(t))
            loc = len(RE_LOC.findall(t))
            tab = len(RE_TABLE.findall(t))
            if not (web or loc or tab):
                continue
            kind = "atlas" if "15_图集类" in rel else "std"
            rows.append({"rel": rel, "web": web, "local": loc, "table": tab, "kind": kind})
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cat", default=None)
    ap.add_argument("-o", "--out", default=None)
    args = ap.parse_args()
    rows = scan(args.cat)
    std = [r for r in rows if r["kind"] == "std"]
    atlas = [r for r in rows if r["kind"] == "atlas"]
    out = []
    out.append("# 规范库「图表待补」清单（脚本生成：`python scripts/table_gaps.py`）\n")
    out.append("> 占位说明：`web` = 消防规范网表图（有外链，可下载转文字/表格）；`local` = md 包导出的相对路径图片占位（原图不在包内，需回源地/联网找图截取）；`table` = PDF 文字层表格 OCR 错乱被剔除（需回原 PDF 截图识读转表）。")
    out.append("> 处理原则（2026-12-20 用户要求）：用到的图表要联网搜/从原 PDF 截取、单独转成 md 文字表写回规范 md（紧随占位处），下次本地可直接检索；没处理的保留占位并标「待补」。\n")
    out.append("## 一、规范类（非图集）\n")
    out.append("| 文件 | web 表图 | local 图占位 | 【表】未转写 |")
    out.append("|---|---:|---:|---:|")
    for r in sorted(std, key=lambda r: -(r["web"] + r["local"] + r["table"])):
        out.append("| `%s` | %d | %d | %d |" % (r["rel"], r["web"], r["local"], r["table"]))
    out.append("\n合计：%d 个文件；web 表图 %d；local 图占位 %d；【表】未转写 %d。\n" % (
        len(std), sum(r["web"] for r in std), sum(r["local"] for r in std), sum(r["table"] for r in std)))
    out.append("## 二、图集类（整页图集图，按需截取，不批量转）\n")
    out.append("| 文件 | 图片占位 |")
    out.append("|---|---:|")
    for r in sorted(atlas, key=lambda r: -r["local"]):
        out.append("| `%s` | %d |" % (r["rel"], r["local"]))
    out.append("\n合计：%d 个图集 md，图片占位 %d 处。\n" % (len(atlas), sum(r["local"] for r in atlas)))
    text = "\n".join(out) + "\n"
    if args.out:
        keep = ""
        if os.path.exists(args.out):
            try:
                old = open(args.out, encoding="utf-8-sig", errors="replace").read().replace("\r\n", "\n")
                i = old.find("\n## 三、")
                if i != -1:
                    keep = old[i + 1:].rstrip() + "\n"
            except OSError:
                pass
        open(args.out, "w", encoding="utf-8", newline="\n").write(text + keep)
        print("written", args.out, len(text) + len(keep), "chars")
    else:
        print(text)


if __name__ == "__main__":
    main()
