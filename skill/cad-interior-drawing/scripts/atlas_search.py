#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""图集页图检索（读现转临时目录 <tmp>/cad_atlas_pages/图片/<编号>/pages.json 的文字层）。

用法：
  python atlas_search.py --code 12J304 --kw 楼1        # 找命中页
  python atlas_search.py --code 12J304 --kw 楼1 --img  # 顺带输出图片绝对路径（可直接发用户）
  python atlas_search.py --code 12J304                 # 列出已现转页数
  python atlas_search.py --dir 其它输出目录 --kw 词
"""
import argparse
import json
import os
import sys
import tempfile


def default_dir():
    return os.path.join(tempfile.gettempdir(), "cad_atlas_pages", "图片")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default="", help="图片根目录（默认系统临时目录 cad_atlas_pages/图片）")
    ap.add_argument("--code", default="")
    ap.add_argument("--kw", default="")
    ap.add_argument("--max", type=int, default=15)
    ap.add_argument("--img", action="store_true")
    a = ap.parse_args()
    imgdir = os.path.abspath(a.dir) if a.dir else default_dir()
    if not os.path.isdir(imgdir):
        print("还没有现转页图（先用 atlas_pdf2md.py 从 PDF 转）")
        return 0
    codes = sorted(os.listdir(imgdir))
    if a.code:
        codes = [c for c in codes if c == a.code]

    def load(c):
        p = os.path.join(imgdir, c, "pages.json")
        if not os.path.exists(p):
            return None
        try:
            with open(p, encoding="utf-8") as fp:
                j = json.load(fp)
            if isinstance(j, list):
                return j
            if isinstance(j, dict):
                return j.get("pages") or []
            return None
        except Exception:
            return None

    if not a.kw:
        for c in codes:
            es = load(c)
            if es:
                print("%-12s %3d 页  %s" % (c, len(es), os.path.join(imgdir, c)))
        return 0
    kws = [k.strip() for k in a.kw.replace("，", " ").split() if k.strip()]
    total_hits = 0
    shown = 0
    for c in codes:
        es = load(c)
        if not es:
            continue
        for e in es:
            t = e.get("text", "")
            if all(k.lower() in t.lower() for k in kws):
                total_hits += 1
                if shown < a.max:
                    shown += 1
                    print("[%s 第%d页] %s" % (c, e["page"], t[:140]))
                    if a.img:
                        img_name = e.get("img") or ("p%03d.webp" % e["page"])
                        print("    %s" % os.path.join(imgdir, c, img_name).replace("\\", "/"))
    if total_hits == 0:
        print("未命中（该页可能没有文字层，试试换关键词或直接按页看）")
    elif total_hits > shown:
        print("... 共 %d 页命中，只显示前 %d 页" % (total_hits, shown))
    return 0


if __name__ == "__main__":
    sys.exit(main())
