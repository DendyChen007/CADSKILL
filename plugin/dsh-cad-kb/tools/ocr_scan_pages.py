#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""批量调用 Windows.Media.Ocr（zh-Hans-CN）给 dsh-cad-kb 中空白文字层的扫描页补全 OCR 文字。

用法：
  python tools/ocr_scan_pages.py --data-dir "<data目录>" [--workers 4] [--batch-size 40] [--only id1,id2]
"""
import argparse
import concurrent.futures
import json
import os
import pathlib
import re
import subprocess
import sys
import tempfile
import time

from PIL import Image

RE_CJK_GAP = re.compile(
    r"(?<=[\u4e00-\u9fff《》【】（）「」：；，。、！？—])\s+(?=[\u4e00-\u9fff《》【】（）「」：；，。、！？—])"
)
RE_PUNCT_GAP = re.compile(r"(?<=[\u4e00-\u9fff])\s+(?=[0-9A-Za-z])|(?<=[0-9A-Za-z])\s+(?=[\u4e00-\u9fff])")


def clean_ocr_text(s: str) -> str:
    t = str(s or "").replace("\r\n", " ").replace("\n", " ").replace("\t", " ")
    t = re.sub(r"\s+", " ", t).strip()
    # 多次收紧中文单字间的 OCR 空格
    for _ in range(3):
        t = RE_CJK_GAP.sub("", t)
    t = RE_PUNCT_GAP.sub(" ", t)
    return re.sub(r"\s+", " ", t).strip()[:4000]


def find_page_image(col_dir: pathlib.Path, page_no: int):
    for prefix in (f"p{page_no:03d}", f"p{page_no}"):
        for ext in (".webp", ".jpg", ".jpeg", ".png"):
            p = col_dir / (prefix + ext)
            if p.exists():
                return p
    return None


def run_batch(batch_idx: int, tasks: list, ps_script: pathlib.Path, work_root: pathlib.Path, lang: str):
    batch_dir = work_root / f"batch_{batch_idx:03d}"
    batch_dir.mkdir(parents=True, exist_ok=True)
    manifest = []
    temp_files = []
    try:
        for item in tasks:
            key = item["key"]
            img_path = pathlib.Path(item["img"])
            png_path = batch_dir / (re.sub(r"[^A-Za-z0-9_.-]+", "_", key) + ".png")
            try:
                with Image.open(img_path) as im:
                    if im.mode != "RGB":
                        im = im.convert("RGB")
                    # Windows OCR 对极小图识别率偏低，对超大边略微限制到 1800px
                    if max(im.size) > 1800:
                        im.thumbnail((1800, 1800), Image.Resampling.LANCZOS)
                    im.save(png_path, "PNG")
                manifest.append({"key": key, "path": str(png_path)})
                temp_files.append(png_path)
            except Exception:
                pass
        if not manifest:
            return batch_idx, {}, 0, len(tasks)

        man_file = batch_dir / "manifest.json"
        out_file = batch_dir / "out.json"
        man_file.write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")

        cmd = [
            "powershell.exe",
            "-NoProfile",
            "-ExecutionPolicy", "Bypass",
            "-File", str(ps_script),
            "-ManifestPath", str(man_file),
            "-OutPath", str(out_file),
            "-LangTag", lang,
        ]
        r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
        if r.returncode != 0 or not out_file.exists():
            return batch_idx, {}, 0, len(tasks)
        raw_res = json.loads(out_file.read_text(encoding="utf-8-sig"))
        cleaned = {k: clean_ocr_text(v) for k, v in raw_res.items()}
        ok_nonempty = sum(1 for v in cleaned.values() if v)
        return batch_idx, cleaned, ok_nonempty, len(tasks) - ok_nonempty
    finally:
        for f in temp_files:
            try:
                f.unlink()
            except Exception:
                pass
        for name in ("manifest.json", "out.json"):
            try:
                (batch_dir / name).unlink()
            except Exception:
                pass
        try:
            batch_dir.rmdir()
        except Exception:
            pass


def main():
    ap = argparse.ArgumentParser(description="使用 Windows.Media.Ocr 批量回填空白扫描页文字层")
    ap.add_argument("--data-dir", required=True)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--batch-size", type=int, default=40)
    ap.add_argument("--lang", default="zh-Hans-CN")
    ap.add_argument("--only", default="")
    args = ap.parse_args()

    t0 = time.time()
    data_dir = pathlib.Path(args.data_dir)
    cols_dir = data_dir / "collections"
    cat_path = data_dir / "collections.json"
    ps_script = pathlib.Path(__file__).resolve().parent / "win_ocr_batch.ps1"
    if not ps_script.exists():
        sys.exit(f"Missing OCR helper: {ps_script}")

    only_set = {x.strip() for x in args.only.split(",") if x.strip()}
    catalog = json.loads(cat_path.read_text(encoding="utf-8"))

    tasks = []
    col_pages_cache = {}
    for c in catalog:
        cid = c["id"]
        if only_set and cid not in only_set:
            continue
        col_dir = cols_dir / cid
        pj = col_dir / "pages.json"
        if not pj.exists():
            continue
        data = json.loads(pj.read_text(encoding="utf-8"))
        pages = data.get("pages", [])
        col_pages_cache[cid] = data
        for p in pages:
            if (p.get("text") or "").strip():
                continue
            pg_no = int(p["page"])
            img = find_page_image(col_dir, pg_no)
            if img is not None:
                tasks.append({"cid": cid, "page": pg_no, "key": f"{cid}::{pg_no}", "img": str(img)})

    print(f"Found {len(tasks)} empty-text scan pages across {len({t['cid'] for t in tasks})} collections.")
    if not tasks:
        return 0

    batches = [tasks[i:i + args.batch_size] for i in range(0, len(tasks), args.batch_size)]
    all_ocr = {}
    total_ok = 0
    total_empty = 0

    with tempfile.TemporaryDirectory(prefix="cadkb_ocr_") as td:
        work_root = pathlib.Path(td)
        with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as ex:
            futs = [
                ex.submit(run_batch, idx, batch, ps_script, work_root, args.lang)
                for idx, batch in enumerate(batches)
            ]
            done_cnt = 0
            for fut in concurrent.futures.as_completed(futs):
                idx, res, ok_n, emp_n = fut.result()
                all_ocr.update(res)
                total_ok += ok_n
                total_empty += emp_n
                done_cnt += 1
                print(f"  batch {done_cnt}/{len(batches)} (#{idx}) done: recognized={ok_n}, empty/fail={emp_n}", flush=True)

    # 回填各集合 pages.json（只填原来为空且 OCR 非空的页）
    updated_counts = {}
    for t in tasks:
        cid, pg_no, key = t["cid"], t["page"], t["key"]
        txt = all_ocr.get(key, "")
        if not txt:
            continue
        data = col_pages_cache[cid]
        for p in data.get("pages", []):
            if int(p["page"]) == pg_no and not (p.get("text") or "").strip():
                p["text"] = txt
                p["ocr"] = True
                updated_counts[cid] = updated_counts.get(cid, 0) + 1
                break

    for cid, cnt in sorted(updated_counts.items()):
        pj = cols_dir / cid / "pages.json"
        with open(pj, "w", encoding="utf-8") as fp:
            json.dump(col_pages_cache[cid], fp, ensure_ascii=False, separators=(",", ":"))
        row = next((c for c in catalog if c.get("id") == cid), None)
        if row is not None:
            note = str(row.get("note") or "")
            tag = f"Windows离线OCR补全{cnt}页"
            if "Windows离线OCR" not in note:
                row["note"] = (note + "；" if note else "") + tag
        print(f"  updated [{cid}]: +{cnt} OCR pages")

    with open(cat_path, "w", encoding="utf-8") as fp:
        json.dump(catalog, fp, ensure_ascii=False, indent=2)

    elapsed = time.time() - t0
    print(f"\nDONE in {elapsed:.1f}s: target={len(tasks)}, filled={sum(updated_counts.values())}, empty={total_empty}, updated_cols={len(updated_counts)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
