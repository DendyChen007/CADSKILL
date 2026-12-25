#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""批量抓取规范 md 中的公开外链表图/示意图并离线转为 webp 集合入库 dsh-cad-kb。

特性：
  - 不改动任何原始规范 .md 文件。
  - 自动生成与 server.mjs codeVariants() 精确匹配的 collection_id，避免与现有集合冲突。
  - 为每张图片记录精确元数据：{page, url, clause, refs, text}，支撑条文内嵌精确配图与 MCP 自动带图。
  - 并发下载（默认 6 线程），自动重试，断点续传（已存在 pNNN.webp 自动跳过）。
  - 透明通道（RGBA/LA/P）自动合成到纯白底再转 RGB，防止公式/示意图变黑。

用法：
  python tools/fetch_web_figs.py --standards "<分类索引目录>" --data-dir "<data目录>"
"""
import argparse
import concurrent.futures
import datetime
import io
import json
import os
import pathlib
import re
import sys
import urllib.error
import urllib.request

from PIL import Image

RE_WEB_IMG = re.compile(r"!\[[^\]]*\]\((https?://[^)\s]+)\)")
RE_BOLD_CLAUSE = re.compile(r"^[-*]\s*\*\*([^*]{1,24})\*\*\s*(.*)$")
RE_PLAIN_CLAUSE = re.compile(r"^(\d+(?:\.\d+){1,5}[A-Za-z]?)[\s\u3000]+(.*)$")
RE_NUM_EXTRACT = re.compile(r"(\d+(?:\.\d+){1,5}[A-Za-z]?)")
RE_FIG_REF = re.compile(r"(?:图|表)\s*\d+(?:\.\d+){0,4}(?:-\d+)?")
RE_TOC = re.compile(r"\.{4,}|…{2,}|·{4,}")

ID_MAP = {
    "GB 55036-2022": "GB55036-2022",
    "GB 55003-2021": "GB55003-2021",
    "GB 55002-2021": "GB55002-2021",
    "GB 55015-2021": "GB55015-2021",
    "GB 55021-2021": "GB55021-2021",
    "GB 55005-2021": "GB55005-2021",
    "GB 55008-2021": "GB55008-2021",
    "GB 55007-2021": "GB55007-2021",
    "GB 55004-2021": "GB55004-2021",
    "JGJ-T 470-2019": "JGJT470-2019",
    "GB 50736-2012": "GB50736-2012",
    "GB 55009-2021": "GB55009-2021",
    "GB-T 7588.1-2020": "GBT7588.1-2020",
    "GB 6566-2010": "GB6566-2010",
    "GB-T 50034-2024": "GBT50034-2024",
    "GB 50300-2013": "GB50300-2013",
    "JGJ 100-2015": "JGJ100-2015",
}


def guess_collection_id(stem: str) -> str:
    for k, v in ID_MAP.items():
        if k in stem:
            return v
    m = re.search(r"([A-Z]{2,5}(?:[-/][A-Z])?\s*[\d.]+-\d{4})", stem, re.I)
    if m:
        return re.sub(r"[^A-Za-z0-9.-]+", "", m.group(1)).upper()
    return re.sub(r"[^A-Za-z0-9\u4e00-\u9fff_-]+", "-", stem)[:32]


def clean_ctx_line(s: str) -> str:
    s = RE_WEB_IMG.sub("", s)
    s = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", s)
    s = re.sub(r"\s+", " ", s.replace("\u3000", " ")).strip()
    return s


def extract_clause_from_line(line: str) -> str:
    s = line.strip()
    mb = RE_BOLD_CLAUSE.match(s)
    if mb:
        mn = RE_NUM_EXTRACT.search(mb.group(1))
        return mn.group(1) if mn else ""
    if RE_TOC.search(s):
        return ""
    mp = RE_PLAIN_CLAUSE.match(s)
    if mp:
        return mp.group(1)
    return ""


def parse_md_web_images(md_path: pathlib.Path):
    text = md_path.read_text(encoding="utf-8-sig", errors="replace")
    lines = text.splitlines()
    cur_heading = ""
    cur_clause = ""
    seen_urls = set()
    items = []
    raw_count = 0

    for i, raw_line in enumerate(lines):
        s = raw_line.strip()
        if s.startswith("#"):
            cur_heading = re.sub(r"^#+\s*", "", s).strip()
        cl = extract_clause_from_line(s)
        if cl:
            cur_clause = cl

        matches = RE_WEB_IMG.findall(raw_line)
        if not matches:
            continue
        raw_count += len(matches)

        # 上下文：前后 3 行
        lo = max(0, i - 3)
        hi = min(len(lines), i + 4)
        ctx_parts = []
        refs = []
        for j in range(lo, hi):
            cleaned = clean_ctx_line(lines[j])
            if cleaned:
                ctx_parts.append(cleaned)
            for r in RE_FIG_REF.findall(cleaned):
                nr = re.sub(r"\s+", "", r)
                if nr not in refs:
                    refs.append(nr)
        ctx_text = " ".join(ctx_parts)
        if cur_heading and cur_heading not in ctx_text:
            ctx_text = f"{cur_heading} | {ctx_text}"
        ctx_text = ctx_text[:320]

        for url in matches:
            if url in seen_urls:
                continue
            seen_urls.add(url)
            items.append({
                "page": len(items) + 1,
                "url": url,
                "clause": cur_clause,
                "refs": refs[:12],
                "text": ctx_text,
            })
    return raw_count, items


def download_and_save_webp(item, out_dir: pathlib.Path, max_width: int, quality: int, timeout: int, retries: int):
    page = item["page"]
    url = item["url"]
    dst = out_dir / f"p{page:03d}.webp"
    if dst.exists() and dst.stat().st_size > 0:
        return page, True, "cached", dst.stat().st_size

    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
        "Referer": "https://gf.cabr-fire.com/",
    }
    last_err = ""
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                if resp.status != 200:
                    last_err = f"HTTP {resp.status}"
                    continue
                data = resp.read()
            if not data:
                last_err = "empty body"
                continue
            with Image.open(io.BytesIO(data)) as im:
                if im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info):
                    rgba = im.convert("RGBA")
                    bg = Image.new("RGB", rgba.size, (255, 255, 255))
                    bg.paste(rgba, mask=rgba.split()[-1])
                    rgb = bg
                elif im.mode != "RGB":
                    rgb = im.convert("RGB")
                else:
                    rgb = im.copy()
                if rgb.width > max_width:
                    new_h = max(1, int(round(rgb.height * (max_width / rgb.width))))
                    rgb = rgb.resize((max_width, new_h), Image.Resampling.LANCZOS)
                tmp = out_dir / f".tmp_p{page:03d}.webp"
                rgb.save(tmp, "WEBP", quality=quality, method=4)
                if dst.exists():
                    dst.unlink()
                tmp.rename(dst)
                return page, True, "ok", dst.stat().st_size
        except Exception as e:
            last_err = str(e)
    return page, False, last_err, 0


def main():
    ap = argparse.ArgumentParser(description="批量离线抓取规范 md 中的公开外链表图/示意图")
    ap.add_argument("--standards", required=True, help="分类索引目录路径")
    ap.add_argument("--data-dir", required=True, help="dsh-cad-kb data 目录路径")
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--width", type=int, default=1200)
    ap.add_argument("--quality", type=int, default=75)
    ap.add_argument("--timeout", type=int, default=20)
    ap.add_argument("--retries", type=int, default=3)
    ap.add_argument("--only", default="", help="可选：只抓指定 collection_id（逗号分隔）")
    args = ap.parse_args()

    std_root = pathlib.Path(args.standards)
    data_dir = pathlib.Path(args.data_dir)
    cols_dir = data_dir / "collections"
    cols_dir.mkdir(parents=True, exist_ok=True)
    cat_path = data_dir / "collections.json"

    catalog = json.loads(cat_path.read_text(encoding="utf-8")) if cat_path.exists() else []
    only_set = {x.strip() for x in args.only.split(",") if x.strip()}

    targets = []
    for p in sorted(std_root.rglob("*.md")):
        if p.name.startswith("00-"):
            continue
        raw_cnt, items = parse_md_web_images(p)
        if not items:
            continue
        cid = guess_collection_id(p.stem)
        if only_set and cid not in only_set:
            continue
        targets.append((cid, p, raw_cnt, items))

    print(f"Found {len(targets)} standards with web images.")
    grand_ok = 0
    grand_fail = 0
    grand_bytes = 0
    failures = []
    summary_rows = []
    today = datetime.date.today().isoformat()

    for cid, md_path, raw_cnt, items in targets:
        out_dir = cols_dir / cid
        out_dir.mkdir(parents=True, exist_ok=True)
        ok_items = []
        col_ok = col_fail = col_cached = col_bytes = 0

        with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as ex:
            futs = {
                ex.submit(download_and_save_webp, it, out_dir, args.width, args.quality, args.timeout, args.retries): it
                for it in items
            }
            results = {}
            for fut in concurrent.futures.as_completed(futs):
                it = futs[fut]
                page, ok, status, sz = fut.result()
                results[page] = (ok, status, sz, it)

        # 按原顺序整理有效页，避免因个别失败造成跳号（保持已下载文件与页码一致）
        for it in items:
            page = it["page"]
            ok, status, sz, _ = results[page]
            if ok:
                ok_items.append(it)
                col_ok += 1
                col_bytes += sz
                if status == "cached":
                    col_cached += 1
            else:
                col_fail += 1
                failures.append({"collection": cid, "page": page, "url": it["url"], "error": status})

        # 写 pages.json
        pj = out_dir / "pages.json"
        with open(pj, "w", encoding="utf-8") as fp:
            json.dump({"id": cid, "title": md_path.stem, "pages": ok_items}, fp, ensure_ascii=False, separators=(",", ":"))

        # 更新 collections.json（存在则更新，保持其余集合不变）
        row = next((c for c in catalog if c.get("id") == cid), None)
        if row is None:
            row = {"id": cid, "added": today}
            catalog.append(row)
        row.update({
            "title": md_path.stem,
            "type": "standard",
            "note": f"外链离线补图（{col_ok} 张 webp，含条文/图号/URL 映射）",
            "source": "https://gf.cabr-fire.com/",
            "count": len(ok_items),
        })

        grand_ok += col_ok
        grand_fail += col_fail
        grand_bytes += col_bytes
        summary_rows.append((cid, raw_cnt, len(items), col_ok, col_fail, round(col_bytes / 1024 / 1024, 2)))
        print(f"  [{cid:16s}] refs={raw_cnt:3d} uniq={len(items):3d} ok={col_ok:3d} (cached={col_cached:3d}) fail={col_fail:2d} size={col_bytes/1024/1024:.2f} MB")

    # 保存更新后的 collections.json
    with open(cat_path, "w", encoding="utf-8") as fp:
        json.dump(catalog, fp, ensure_ascii=False, indent=2)

    print(f"\nDONE: total_ok={grand_ok}, total_fail={grand_fail}, total_size={grand_bytes/1024/1024:.2f} MB, collections_total={len(catalog)}")
    if failures:
        print(f"FAILURES ({len(failures)}):")
        for f in failures[:20]:
            print(" ", f)
        fail_log = data_dir / "fetch_web_figs_failures.json"
        with open(fail_log, "w", encoding="utf-8") as fp:
            json.dump(failures, fp, ensure_ascii=False, indent=2)
        print(f"Full failure log written to: {fail_log}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
