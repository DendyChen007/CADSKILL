#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""图集页号 → dsh-cad-kb 页码 定位（零依赖，随 skill 包走，不写死机器路径）。

用法：
  python atlas_kb.py --list                         列出插件里已收录的图集集合
  python atlas_kb.py 12J502-2 A30                   图集号 + 图集页号 → 插件页码（可直接 kb_page）
  python atlas_kb.py 12J502-2 45                    图集号 + PDF 页码 → 直接核对
  python atlas_kb.py 12J502-2 --kw 吊顶检修口        没有图集页号时：按关键词找候选页
  通用参数：--data-dir <目录>  --json  --limit N

数据目录取法（与 dsh-cad-kb 插件一致，换机器不用改脚本）：
  1. --data-dir
  2. 环境变量 DSH_CAD_KB_DATA
  3. 插件状态目录（%LOCALAPPDATA% / $HOME 下的 dsh-cad-kb）里 config.json 的 dataDir
  4. 插件状态目录下默认 data/
插件没装：--list 会明说；已用 kb_pack.py 打包的 pages.json 里的标签可离线解析。
"""
import argparse
import json
import os
import re
import sys
from pathlib import Path


def norm(s):
    return re.sub(r"\s+", " ", (s or "")).strip()


def default_state_dir():
    base = os.environ.get("LOCALAPPDATA") or os.environ.get("USERPROFILE") or os.environ.get("HOME") or str(Path.home())
    return Path(base) / "dsh-cad-kb"


def resolve_data_dir(explicit):
    if explicit:
        return Path(explicit)
    env = os.environ.get("DSH_CAD_KB_DATA")
    if env:
        return Path(env)
    state = default_state_dir()
    try:
        cfg = json.loads((state / "config.json").read_text(encoding="utf-8"))
        d = cfg.get("dataDir")
        if d and Path(d).is_dir():
            return Path(d)
    except Exception:
        pass
    return state / "data"


def load_json(path, default):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except Exception:
        return default


def load_catalog(data_dir):
    j = load_json(data_dir / "collections.json", [])
    return j if isinstance(j, list) else j.get("collections", [])


def find_collection(data_dir, cid):
    for c in load_catalog(data_dir):
        if str(c.get("id", "")).upper() == cid.upper():
            return c
    return None


def load_pages(data_dir, cid):
    j = load_json(data_dir / "collections" / cid / "pages.json", {})
    return j.get("pages", [])


def image_of(data_dir, cid, page):
    d = data_dir / "collections" / cid
    for prefix in ("p%03d" % page, "p%d" % page):
        for ext in (".webp", ".jpg", ".jpeg", ".png"):
            p = d / (prefix + ext)
            if p.exists():
                return str(p)
    return ""


def label_token(s):
    return re.sub(r"\s+", "", (s or "").upper())


def extract_labels(cid, pages):
    """从 pages.json 的文字层里认图集页号 → PDF 页。返回 {标签: [页...]}。
    已知页脚格式：
      12J502-2 / 13J502-3 等：'图集号 <图集号> A30 41'
      20J813：'20J813 4-19'
      13J502-1（OCR 乱）：'... C02 37 www...' 页脚行尾
    认不出（扫描件无文字层）就留空，由调用方回退关键词/目录。"""
    out = {}
    cid_u = re.escape(cid.upper())
    p1 = re.compile(r"图集号\s*" + cid_u + r"\s+([A-Z]{1,2}\d{1,3}|\d+\s*-\s*\d+)", re.I)
    p2 = re.compile(cid_u + r"\s+([A-Z]{1,2}\d{1,3}|\d+\s*-\s*\d+)", re.I)
    p3 = re.compile(r"([A-Z]\d{2})\s+\d{1,3}\s*(?:www|$)", re.I)
    for p in pages:
        page = p.get("page")
        t = p.get("text", "")
        m = p1.search(t) or p2.search(t)
        lab = m.group(1) if m else None
        if not lab:
            tail = t[-160:]
            m3 = p3.search(tail)
            if m3:
                lab = m3.group(1)
        if lab:
            out.setdefault(label_token(lab), []).append(page)
    return out


def tokenize(q):
    toks = []
    q = norm(q)
    for part in re.split(r"[\s,，。；;、/\\()（）【】\[\]{}<>《》\"'“”‘’|]+", q):
        if not part:
            continue
        toks.append(part.lower())
        for run in re.findall(r"[\u4e00-\u9fff]{2,}", part):
            for i in range(len(run) - 1):
                toks.append(run[i:i + 2])
    return list(dict.fromkeys(toks))


def keyword_search(pages, title, q, limit):
    toks = tokenize(q)
    whole = norm(q).lower()
    scored = []
    for p in pages:
        t = p.get("text", "").lower()
        score = 0
        if whole and whole in t:
            score += 10
        for tk in toks:
            c = t.count(tk)
            if c:
                score += min(c, 5)
        if title and any(tk in title.lower() for tk in toks):
            score += 2
        if score:
            scored.append((score, p))
    scored.sort(key=lambda x: (-x[0], x[1].get("page", 0)))
    return scored[:limit]


def snippet(text, q, width=70):
    t = norm(text)
    key = norm(q).lower()
    i = t.lower().find(key) if key else -1
    if i < 0:
        for tk in tokenize(q):
            i = t.lower().find(tk)
            if i >= 0:
                break
    if i < 0:
        return t[:width]
    a = max(0, i - width // 3)
    return ("…" if a else "") + t[a:a + width] + ("…" if a + width < len(t) else "")


def emit(obj, as_json, lines):
    if as_json:
        print(json.dumps(obj, ensure_ascii=False, indent=2))
    else:
        for line in lines:
            print(line)


def main():
    ap = argparse.ArgumentParser(description="图集号 + 图集页号 → dsh-cad-kb 页码")
    ap.add_argument("code", nargs="?", help="图集号，如 12J502-2")
    ap.add_argument("label", nargs="?", help="图集页号（A30 / 4-19）或 PDF 页码（45）")
    ap.add_argument("--kw", default="", help="关键词找候选页")
    ap.add_argument("--data-dir", default="")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--limit", type=int, default=8)
    ap.add_argument("--list", action="store_true", help="列出插件里已收录的图集集合")
    ap.add_argument("--all", action="store_true", help="配合 --list 使用：列出全部集合（含规范表格/扫描件）")
    args = ap.parse_args()

    data_dir = resolve_data_dir(args.data_dir)
    if not (data_dir / "collections.json").exists():
        sys.exit("找不到 dsh-cad-kb 数据目录：%s\n  （先装插件 dsh-cad-kb，或用 --data-dir / 环境变量 DSH_CAD_KB_DATA 指定）" % data_dir)
    cat = load_catalog(data_dir)

    if args.list or not args.code:
        rows = cat if args.all else [c for c in cat if c.get("type") == "atlas"]
        if not rows:
            print("（插件里没有匹配的集合）")
        for c in rows:
            print("%-18s %-8s %3d 页  %s" % (c.get("id"), c.get("type") or "", int(c.get("count") or 0), c.get("title") or ""))
        return

    c = find_collection(data_dir, args.code)
    if not c:
        ids = ", ".join(str(x.get("id")) for x in cat)
        sys.exit("没有集合 %s。可用集合：%s" % (args.code, ids))
    cid = c.get("id")
    pages = load_pages(data_dir, cid)
    if not pages:
        sys.exit("集合 %s 没有 pages.json / 页数据。" % cid)

    if args.kw:
        hits = keyword_search(pages, c.get("title", ""), args.kw, args.limit)
        if not hits:
            print("没搜到「%s」。可换关键词，或直接 kb_page %s <页码>。" % (args.kw, cid))
            return
        obj = [{"collection": cid, "page": p["page"], "score": s, "image": image_of(data_dir, cid, p["page"]),
                "snippet": snippet(p.get("text", ""), args.kw)} for s, p in hits]
        emit(obj, args.json, ["%-12s %3d 分=%d  %s" % (cid, o["page"], o["score"], o["snippet"]) for o in obj])
        return

    lab = args.label
    if lab is None:
        sys.exit("用法：atlas_kb.py <图集号> <页号/标签> 或 atlas_kb.py <图集号> --kw 关键词")

    # 纯数字：直接当 PDF 页码
    if re.fullmatch(r"\d{1,4}", lab.strip()):
        page = int(lab)
        valid = {p["page"] for p in pages}
        if page not in valid:
            sys.exit("%s 没有第 %d 页（共 %d 页）。" % (cid, page, len(pages)))
        obj = {"collection": cid, "page": page, "image": image_of(data_dir, cid, page),
               "title": c.get("title", ""), "matched_by": "pdf_page"}
        emit(obj, args.json, ["collection=%s page=%d" % (cid, page),
                              "image=%s" % obj["image"], "title=%s" % obj["title"]])
        return 0

    want = label_token(lab)
    labels = extract_labels(cid, pages)
    found = labels.get(want, [])
    if not found:
        # 容错：A30 / a-30 / A 30 都归一成 A30；也接受 "4-19"
        want2 = re.sub(r"[-_\s]", "", want)
        for k, v in labels.items():
            if re.sub(r"[-_\s]", "", k) == want2:
                found = v
                want = k
                break
    if not found:
        print("没在 %s 的文字层里认出图集页号「%s」（这本是扫描件，或该页没识别出页脚）。" % (cid, lab))
        print("回退：python atlas_kb.py %s --kw <关键词>，或用 kb_search 搜关键词，或 kb_page %s <PDF页码>。" % (cid, cid))
        return 2
    found = sorted(set(found))
    if len(found) > 1:
        print("「%s %s」命中多页：%s（请核对，或 kb_page 逐页看）。" % (cid, want, found))
    obj = [{"collection": cid, "label": want, "page": p, "image": image_of(data_dir, cid, p),
            "title": c.get("title", ""), "matched_by": "label"} for p in found]
    emit(obj if len(obj) > 1 else obj[0], args.json,
         ["collection=%s page=%d label=%s" % (cid, p, want) for p in found] +
         ["image=%s" % image_of(data_dir, cid, p) for p in found] +
         ["title=%s" % c.get("title", "")])
    return 0


if __name__ == "__main__":
    sys.exit(main() or 0)
