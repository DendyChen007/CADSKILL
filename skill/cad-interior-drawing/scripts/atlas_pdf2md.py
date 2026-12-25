#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""图集 PDF → 单页/逐页图片（默认写到系统临时目录，**不写入 skill**；skill 保持轻量可分享）。

用法：
  python atlas_pdf2md.py <pdf文件或文件夹> [--pages 12] [--width 1600] [--quality 82]
                          [--out 外部目录] [--force]

输出：<out>/图片/<编号>/pNNN.jpg、pages.json、<编号>_页图.md
  out 默认 = 系统临时目录\cad_atlas_pages（按需现转，用完可删；不落进 skill）
  图集 PDF 原件放 skill 外任意目录，skill 里只留文字 md。
依赖：pypdfium2 + Pillow。
"""
import argparse
import json
import os
import re
import sys
import tempfile

for _p in filter(None, [os.environ.get("CAD_PYLIBS", "")]):
    if os.path.isdir(_p) and _p not in sys.path:
        sys.path.append(_p)

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKILL_ATLAS = os.path.join(BASE, "references", "standards", "分类索引", "15_图集类")

CODE_RE = re.compile(r"((?:\d{2}[A-Z]{1,3}\d{2,3})(?:-\d+)?|RFJ\d{2}-\d{4}|[A-Z]{2,4}\d{2,3}-\d{4})")


def code_of(name):
    m = CODE_RE.search(name)
    return m.group(1) if m else None


def norm_text(s):
    return re.sub(r"\s+", " ", (s or "").replace("\u3000", " ")).strip()


def atlas_title(code):
    if os.path.isdir(SKILL_ATLAS):
        for f in os.listdir(SKILL_ATLAS):
            if f.endswith(".md") and not f.endswith("_页图.md") and f != "00-清单.md" and code_of(f) == code:
                t = re.sub(r"^.*?" + re.escape(code) + r"[-_ ]*", "", f[:-3]).strip(" -_《》")
                if t:
                    return t
    return ""


def render_pdf(pdf_path, code, imgdir, max_width=1600, quality=82, force=False, pages=None):
    import pypdfium2 as pdfium

    out = os.path.join(imgdir, code)
    os.makedirs(out, exist_ok=True)
    pdf = pdfium.PdfDocument(pdf_path)
    n_total = len(pdf)
    rng = range(1, n_total + 1)
    if pages:
        rng = []
        for part in str(pages).split(","):
            a, _, b = part.partition("-")
            if not a.strip():
                continue
            try:
                rng += list(range(int(a), int(b or a) + 1))
            except ValueError:
                print("忽略无效页码范围：%s" % part)
        rng = [p for p in rng if 1 <= p <= n_total]
    entries = []
    for p in rng:
        img_name = "p%03d.jpg" % p
        img_path = os.path.join(out, img_name)
        if force or not os.path.exists(img_path):
            page = pdf[p - 1]
            w, h = page.get_size()
            scale = min(max_width / max(w, 1.0), 4.0)
            pil = page.render(scale=scale).to_pil()
            if pil.mode != "RGB":
                pil = pil.convert("RGB")
            pil.save(img_path, "JPEG", quality=quality, optimize=True)
        try:
            tpage = pdf[p - 1].get_textpage()
            txt = norm_text(tpage.get_text_range())[:800]
        except Exception:
            txt = ""
        entries.append({"page": p, "img": img_name, "text": txt})
    pdf.close()
    jpath = os.path.join(out, "pages.json")
    old = {}
    if os.path.exists(jpath):
        try:
            with open(jpath, encoding="utf-8") as fp:
                old = {e["page"]: e for e in json.load(fp)}
        except Exception:
            old = {}
    for e in entries:
        old[e["page"]] = e
    all_entries = [old[k] for k in sorted(old)]
    with open(jpath, "w", encoding="utf-8") as fp:
        json.dump(all_entries, fp, ensure_ascii=False, indent=1)
    return {"code": code, "pages": len(all_entries), "total_pages": n_total, "dir": out, "pdf": os.path.basename(pdf_path), "entries": entries}


def write_page_md(out_root, code, title, info):
    p = os.path.join(out_root, code + "_页图.md")
    entries = info["entries"]
    total = info.get("total_pages", len(entries))
    lines = ["# %s%s — 页图（临时，按需现转）" % (code, (" " + title) if title else ""), ""]
    lines.append("> 页图由 `%s` 逐页转出，共 %d 页中的 %d 页；图片在 `图片/%s/`。" % (info.get("pdf", ""), total, len(entries), code))
    lines.append("")
    for e in entries:
        lines.append("## 第 %d 页" % e["page"])
        lines.append("")
        lines.append("![%s 第%d页](图片/%s/%s)" % (code, e["page"], code, e["img"]))
        lines.append("")
    with open(p, "w", encoding="utf-8") as fp:
        fp.write("\n".join(lines))
    return p


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("src", help="PDF 文件或包含 PDF 的文件夹")
    ap.add_argument("--width", type=int, default=1600, help="页图最大宽度 px（默认 1600）")
    ap.add_argument("--quality", type=int, default=82, help="JPEG 质量（默认 82）")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--pages", default="", help="只转指定页，如 12 或 12-15 或 1,3,5")
    ap.add_argument("--out", default="", help="输出根目录（默认系统临时目录，不写入 skill）")
    a = ap.parse_args()

    out_root = os.path.abspath(a.out) if a.out else os.path.join(tempfile.gettempdir(), "cad_atlas_pages")
    imgdir = os.path.join(out_root, "图片")

    src = os.path.abspath(a.src)
    pdfs = []
    if os.path.isdir(src):
        for root, _, fs in os.walk(src):
            for f in fs:
                if f.lower().endswith(".pdf"):
                    pdfs.append(os.path.join(root, f))
    elif src.lower().endswith(".pdf"):
        pdfs = [src]
    if not pdfs:
        print("未找到 PDF:", src)
        sys.exit(1)

    for pdf in sorted(pdfs):
        code = code_of(os.path.basename(pdf))
        if not code:
            print("跳过（文件名里没识别到图集编号）:", pdf)
            continue
        info = render_pdf(pdf, code, imgdir, a.width, a.quality, a.force, a.pages or None)
        info["title"] = atlas_title(code)
        md = write_page_md(out_root, code, info["title"], info)
        print("OK %s  页数 %d  ->  %s" % (code, len(info["entries"]), info["dir"]))
        print("    md: %s" % md)
    print("提示：输出在临时目录，未写入 skill（skill 只留文字 md）。")


if __name__ == "__main__":
    main()
