#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 PDF / 图片 打包进 dsh-cad-kb 图片知识库（本地图片 + 文字层索引）。

用法：
  python kb_pack.py <pdf> --id 12J304 --title "12J304 图集名称" [--type atlas|standard|table|image]
                   [--pages 1-20,35] [--width 1200] [--quality 72] [--format webp|jpg] [--note "说明"]
  python kb_pack.py --image <jpg/png> --id 表格-xxx --title "标题" [--page 1] [--text "该页文字说明"]

输出（dataDir = 插件 data 目录；默认取 %LOCALAPPDATA%\\dsh-cad-kb\\config.json 里的 dataDir）：
  collections.json
  collections/<id>/pNNN.webp（默认；--format jpg 时 pNNN.jpg）
  collections/<id>/pages.json   （每页文字层，供 kb_search / kb_page 用）
依赖：pypdfium2 + Pillow（pip install pypdfium2 Pillow；可用环境变量 CAD_PYLIBS 指定额外的库目录）。
"""
import argparse
import datetime
import json
import os
import re
import shutil
import sys

for _p in filter(None, [os.environ.get("CAD_PYLIBS", "")]):
    if os.path.isdir(_p) and _p not in sys.path:
        sys.path.append(_p)


def default_data_dir():
    cfg = os.path.join(os.environ.get("LOCALAPPDATA", ""), "dsh-cad-kb", "config.json")
    try:
        with open(cfg, "r", encoding="utf-8") as f:
            d = json.load(f).get("dataDir")
            if d and os.path.isdir(d):
                return d
    except Exception:
        pass
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(here, "data")


def norm_text(s):
    return re.sub(r"\s+", " ", (s or "").replace("\u3000", " ")).strip()


def parse_pages(spec, n_total):
    if not spec or spec == "all":
        return list(range(1, n_total + 1))
    rng = []
    for part in str(spec).split(","):
        a, _, b = part.partition("-")
        if not a.strip():
            continue
        try:
            rng += list(range(int(a), int(b or a) + 1))
        except ValueError:
            pass
    return [p for p in rng if 1 <= p <= n_total]


def load_catalog(data_dir):
    f = os.path.join(data_dir, "collections.json")
    try:
        with open(f, "r", encoding="utf-8") as fp:
            j = json.load(fp)
        return j if isinstance(j, list) else (j.get("collections") or [])
    except Exception:
        return []


def save_catalog(data_dir, cat):
    os.makedirs(data_dir, exist_ok=True)
    with open(os.path.join(data_dir, "collections.json"), "w", encoding="utf-8") as fp:
        json.dump(cat, fp, ensure_ascii=False, indent=2)


def upsert_collection(data_dir, cid, title, ctype, note, source, count=None):
    cat = load_catalog(data_dir)
    row = next((c for c in cat if c.get("id") == cid), None)
    if row is None:
        row = {"id": cid, "added": datetime.date.today().isoformat()}
        cat.append(row)
    row.update({"title": title, "type": ctype, "note": note or row.get("note", ""), "source": source or row.get("source", "")})
    if count is not None:
        row["count"] = int(count)
    save_catalog(data_dir, cat)
    return row


def _save_img(pil, outdir, page, args):
    """保存页面图：默认 webp（体积约为 jpg 一半），--format jpg 兼容旧数据。"""
    from PIL import Image
    if pil.mode != "RGB":
        pil = pil.convert("RGB")
    fmt = getattr(args, "format", "webp") or "webp"
    ext = ".jpg" if fmt == "jpg" else ".webp"
    path = os.path.join(outdir, "p%03d%s" % (page, ext))
    if ext == ".jpg":
        pil.save(path, "JPEG", quality=args.quality, optimize=True, progressive=True)
    else:
        pil.save(path, "WEBP", quality=args.quality, method=4)
    return path, ext


def sanitize_id(cid):
    cid = str(cid or "").strip()
    if not cid:
        sys.exit("集合 id 不能为空。")
    if ".." in cid or "/" in cid or "\\" in cid or re.search(r'[<>:"|?*\x00-\x1f]', cid):
        sys.exit("非法集合 id（不能包含 .. / \\ 或系统保留字符）：%s" % cid)
    return cid


def pack_pdf(args, data_dir):
    import pypdfium2 as pdfium

    cid = sanitize_id(args.id or re.sub(r"[^0-9A-Za-z\u4e00-\u9fff_-]+", "-", os.path.splitext(os.path.basename(args.pdf))[0]))
    outdir = os.path.join(data_dir, "collections", cid)
    os.makedirs(outdir, exist_ok=True)
    pdf = pdfium.PdfDocument(args.pdf)
    try:
        n_total = len(pdf)
        pages = parse_pages(args.pages, n_total)
        old = {}
        pj = os.path.join(outdir, "pages.json")
        if os.path.exists(pj):
            try:
                with open(pj, "r", encoding="utf-8") as fp:
                    old = {p["page"]: p for p in json.load(fp).get("pages", [])}
            except Exception:
                old = {}
        entries = dict(old)
        ext = ".webp" if (getattr(args, "format", "webp") or "webp") != "jpg" else ".jpg"
        for p in pages:
            page = pdf[p - 1]
            w, h = page.get_size()
            scale = min(args.width / max(w, 1.0), 4.0)
            pil = page.render(scale=scale).to_pil()
            _save_img(pil, outdir, p, args)
            try:
                tp = page.get_textpage()
                txt = norm_text(tp.get_text_range())[:4000]
            except Exception:
                txt = ""
            entries[p] = {"page": p, "text": txt}
    finally:
        try:
            pdf.close()
        except Exception:
            pass
    # 只保留已渲染页（两种扩展名都认）
    keep = []
    for p in sorted(entries):
        if os.path.exists(os.path.join(outdir, "p%03d%s" % (p, ext))) or os.path.exists(os.path.join(outdir, "p%03d.jpg" % p)) or os.path.exists(os.path.join(outdir, "p%03d.webp" % p)):
            keep.append(entries[p])
    with open(pj, "w", encoding="utf-8") as fp:
        json.dump({"id": cid, "title": args.title or cid, "pages": keep}, fp, ensure_ascii=False, separators=(",", ":"))
    upsert_collection(data_dir, cid, args.title or cid, args.type, args.note, os.path.basename(args.pdf), count=len(keep))
    print("packed pdf -> %s (%d/%d 页, %s)" % (outdir, len(keep), n_total, ext))


def pack_image(args, data_dir):
    from PIL import Image
    cid = sanitize_id(args.id or os.path.splitext(os.path.basename(args.image))[0])
    outdir = os.path.join(data_dir, "collections", cid)
    os.makedirs(outdir, exist_ok=True)
    page = int(args.page or 1)
    with Image.open(args.image) as src:
        _save_img(src, outdir, page, args)
    pj = os.path.join(outdir, "pages.json")
    pages = {}
    if os.path.exists(pj):
        try:
            with open(pj, "r", encoding="utf-8") as fp:
                pages = {p["page"]: p for p in json.load(fp).get("pages", [])}
        except Exception:
            pages = {}
    pages[page] = {"page": page, "text": norm_text(args.text or "")}
    with open(pj, "w", encoding="utf-8") as fp:
        json.dump({"id": cid, "title": args.title or cid, "pages": [pages[k] for k in sorted(pages)]}, fp, ensure_ascii=False, separators=(",", ":"))
    upsert_collection(data_dir, cid, args.title or cid, args.type or "image", args.note, os.path.basename(args.image), count=len(pages))
    print("packed image -> %s/p%03d" % (outdir, page))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pdf", nargs="?", help="PDF 文件")
    ap.add_argument("--image", help="单张图片（jpg/png）")
    ap.add_argument("--id", help="集合 id（如 12J304 或 表格-xxx）")
    ap.add_argument("--title", help="集合标题")
    ap.add_argument("--type", default="atlas", help="atlas|standard|table|image")
    ap.add_argument("--pages", default="all")
    ap.add_argument("--width", type=int, default=1200)
    ap.add_argument("--quality", type=int, default=72)
    ap.add_argument("--format", default="webp", choices=["webp", "jpg"])
    ap.add_argument("--page", type=int, default=1)
    ap.add_argument("--text", default="")
    ap.add_argument("--note", default="")
    ap.add_argument("--data-dir", default="")
    args = ap.parse_args()
    data_dir = args.data_dir or default_data_dir()
    if args.image:
        pack_image(args, data_dir)
    elif args.pdf:
        if not os.path.exists(args.pdf):
            sys.exit("PDF 不存在: " + args.pdf)
        pack_pdf(args, data_dir)
    else:
        ap.print_help()


if __name__ == "__main__":
    main()
