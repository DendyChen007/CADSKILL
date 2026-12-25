#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""规范库检索（省 token）：只输出命中行，不通读规范 md。

支持 3 种条文格式：
  1. 加粗摘录：- **5.5.2** 条文内容
  2. 纯编号全文：5.5.2 条文内容（覆盖 GB50016 / GB55037 / GB50222 / GB55038 等 87+ 本规范）
  3. 中文章节条文：第一条 条文内容

用法：
  python scripts/search_std.py 5.5.2                     # 按条文号（可多个：5.5.2 7.4.5）
  python scripts/search_std.py 5.5.2 --std GB50016 --body # 限定规范 + 输出条文全文
  python scripts/search_std.py --name 栏杆 照明           # 规范名 / 标准号 / 清单条目
  python scripts/search_std.py --kw 前室 净宽 --all       # 关键词 AND 匹配（默认 OR）
  python scripts/search_std.py --list                    # 列出分类文件夹与文件数
选项：--cat 01_防火类 限定分类；--std 词 限定规范；--max N；--json 机器可读输出。
退出码：0 有命中 / 1 无命中。
"""
import argparse
import csv
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _paths import skill_root

ROOT = skill_root() / "references" / "standards"
BOLD_RE = re.compile(r"^- \*\*([^*]{1,24})\*\*[ \t]*(.*)$")
NUM_EXTRACT_RE = re.compile(r"(\d+(?:\.\d+){1,5}[A-Za-z]?|第[一二三四五六七八九十百零\d]+条)")
PLAIN_NUM_RE = re.compile(r"^[ \t]*(\d+(?:\.\d+){1,5}[A-Za-z]?)[\s\u3000]+(.*)$")
CN_CLAUSE_RE = re.compile(r"^[ \t]*(第[一二三四五六七八九十百零\d]+条)[\s\u3000]+(.*)$")
TOC_RE = re.compile(r"\.{4,}|…{2,}|·{4,}")
EXCLUDE = ("_模板-规范文件.md",)

SYNONYM_GROUPS = [
    ["卫生间", "厕所", "公厕", "盥洗室", "浴室", "洗手间"],
    ["前室", "合用前室", "防烟前室", "扩大前室", "三合一前室"],
    ["栏杆", "护栏", "栏板", "扶手"],
    ["走道", "走廊", "过道", "通道"],
    ["吊顶", "天花", "顶棚"],
    ["疏散门", "安全出口", "防火门", "户门", "单元门"],
    ["无障碍", "轮椅", "坡道", "盲道", "抓杆"],
    ["楼梯", "楼梯间", "梯段", "踏步", "休息平台", "剪刀梯"],
    ["地面", "楼地面", "防滑", "地砖", "石材", "自流平"],
    ["隔墙", "隔断", "轻质隔墙", "石膏板"],
    ["防水", "泛水", "止水坎", "上翻", "地漏"],
    ["门厅", "大堂", "玄关"],
    ["管井", "水井", "电井", "强电井", "弱电井", "水暖井"],
    ["消火栓", "消防箱", "灭火器", "喷淋"],
    ["照明", "灯具", "照度", "应急照明"],
    ["窗台", "凸窗", "飘窗", "落地窗", "安全玻璃"],
    ["净宽", "净高", "净距", "通行净宽"],
    ["厨房", "燃气", "烟道", "排烟"],
    ["隔声", "隔音", "噪声", "撞击声"],
    ["燃烧性能", "防火等级", "不燃", "难燃"],
]


def expand_synonyms(terms):
    out = []
    seen = {t.lower() for t in terms}
    for raw in terms:
        t = (raw or "").lower().strip()
        if len(t) < 2:
            continue
        for grp in SYNONYM_GROUPS:
            if any(w.lower() == t or w.lower() in t for w in grp):
                for w in grp:
                    wl = w.lower()
                    if wl not in seen:
                        seen.add(wl)
                        out.append(w)
    return out


def cmd_check(args):
    items = []
    nat = ROOT / "national" / "06-国标检查项速查表.csv"
    loc = ROOT / "local" / "00-地方检查项速查表.csv"
    if nat.exists():
        with open(nat, encoding="utf-8-sig", newline="") as fp:
            for r in csv.DictReader(fp):
                if not r.get("编号") and not r.get("检查项"):
                    continue
                items.append({
                    "id": r.get("编号", ""),
                    "scope": "national",
                    "region": "国标",
                    "building": r.get("建筑类型", ""),
                    "drawing": r.get("图纸类型", ""),
                    "item": r.get("检查项", ""),
                    "rule": r.get("判定标准", ""),
                    "standard": r.get("依据规范", ""),
                    "clause": r.get("条文号", ""),
                    "level": r.get("强制属性", ""),
                    "note": r.get("备注", ""),
                })
    if loc.exists():
        with open(loc, encoding="utf-8-sig", newline="") as fp:
            for r in csv.DictReader(fp):
                if not r.get("编号") and not r.get("检查项"):
                    continue
                items.append({
                    "id": r.get("编号", ""),
                    "scope": "local",
                    "region": r.get("适用地区", "地方"),
                    "building": r.get("建筑类型", ""),
                    "drawing": r.get("图纸类型", ""),
                    "item": r.get("检查项", ""),
                    "rule": r.get("判定标准", ""),
                    "standard": r.get("依据规范", ""),
                    "clause": r.get("条文号", ""),
                    "level": r.get("强制属性", ""),
                    "note": r.get("备注", ""),
                })
    terms = [t.lower() for t in args.terms]
    syns = [s.lower() for s in expand_synonyms(terms)] if terms else []
    hits = []
    for x in items:
        if args.region and args.region not in x["region"]:
            continue
        if args.building and args.building not in x["building"]:
            continue
        if args.drawing and args.drawing not in x["drawing"]:
            continue
        if terms:
            hay = " ".join([x["id"], x["region"], x["building"], x["drawing"], x["item"],
                            x["rule"], x["standard"], x["clause"], x["level"], x["note"]]).lower()
            exact_ok = all(t in hay for t in terms) if args.all else any(t in hay for t in terms)
            syn_ok = any(s in hay for s in syns)
            if not exact_ok and not syn_ok:
                continue
        hits.append(x)
    shown = hits if (args.max == 0) else hits[:args.max]
    if args.json:
        print(json.dumps({"total": len(hits), "expanded": syns, "items": shown}, ensure_ascii=False))
        return 0 if hits else 1
    if not hits:
        print("[无命中] 速查表未找到匹配检查项")
        return 1
    for x in shown:
        print("[{}][{}/{}/{}] {}（{}）".format(x["id"], x["region"], x["building"], x["drawing"], x["item"], x["level"]))
        print("    判定：{}".format(x["rule"]))
        print("    依据：{}  条文 {}".format(x["standard"], x["clause"]))
    if syns:
        print("[已扩展同义词：{}]".format("、".join(syns[:8])))
    print("[命中 %d 条，显示 %d 条]" % (len(hits), len(shown)))
    return 0


def norm_clause(s):
    """归一化条文号：去空白、统一小数点、转小写（保留小数点分隔，避免 3.1.1 误命中 3.11）。"""
    t = re.sub(r"\s+", "", s or "")
    t = t.replace("．", ".").replace("·", ".")
    return t.lower()


def norm_alnum(s):
    return re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", (s or "").lower())


def iter_md(cat=None):
    out = []
    for dp, _, fn in os.walk(ROOT):
        for f in fn:
            if not f.endswith(".md") or f in EXCLUDE:
                continue
            p = os.path.join(dp, f)
            rel = os.path.relpath(p, ROOT).replace("\\", "/")
            if cat and not rel.startswith("分类索引/" + cat + "/"):
                continue
            out.append((rel, p))
    out.sort()
    return out


def read(p):
    try:
        with open(p, encoding="utf-8-sig", errors="replace") as fp:
            return fp.read()
    except OSError:
        return ""


def is_ledger(rel):
    f = rel.rsplit("/", 1)[-1]
    return f.startswith("00-") or f == "_模板-规范文件.md"


def head_meta(text, rel=""):
    name, num, status = "", "", ""
    lines = text.splitlines()[:40]
    for line in lines:
        if not name:
            m = re.match(r"^#\s*《(.+?)》\s*(.*?)\s*$", line)
            if m:
                name = m.group(1).strip()
                num = m.group(2).replace("（全文 md）", "").strip()
            else:
                m2 = re.match(r"^#\s+(.+?)\s*$", line)
                if m2 and not name and len(m2.group(1)) <= 60:
                    cand = m2.group(1).strip()
                    if cand not in ("前言", "目录", "目次", "中华人民共和国国家标准", "中华人民共和国行业标准"):
                        name = cand
        m = re.match(r"^>\s*分类[：:]\s*([0-9A-Za-z_\u4e00-\u9fff]+)", line)
        if m and not status:
            status = m.group(1).strip()
        for key in ("名称", "编号", "状态"):
            m = re.match(r"\|\s*" + key + r"\s*\|\s*([^|]+?)\s*\|", line)
            if m:
                val = m.group(1).strip()
                if key == "名称" and not name:
                    name = val
                elif key == "编号" and not num:
                    num = val
                elif key == "状态" and not status:
                    status = val
    if not num:
        head_blob = "\n".join([os.path.basename(rel)] + lines[:20])
        mc = re.search(
            r"((?:GB|JGJ|CJJ|DGJ|DB|RFJ|T/CECS|TCECS|JC/T|JCGT)(?:/T)?\s*[-—–]?\s*\d{2,5}(?:\s*[-—–]\s*\d{2,4})?)",
            head_blob,
            re.I,
        )
        if mc:
            num = mc.group(1).strip()
    if not status and rel.startswith("分类索引/"):
        parts = rel.split("/")
        if len(parts) >= 2:
            status = parts[1]
    if not name and rel:
        name = os.path.splitext(os.path.basename(rel))[0]
    return name or num, num, status


def match_std_filter(std_filter, rel, text):
    if not std_filter:
        return True
    needle_low = std_filter.lower()
    needle_al = norm_alnum(std_filter)
    hay_rel = rel.lower()
    if needle_low in hay_rel or (needle_al and needle_al in norm_alnum(rel)):
        return True
    name, num, _ = head_meta(text, rel)
    hay_meta = (name + " " + num).lower()
    if needle_low in hay_meta or (needle_al and needle_al in norm_alnum(hay_meta)):
        return True
    return False


def is_clause_boundary(line, kind):
    s = line.strip()
    if not s:
        return False
    if s.startswith("#"):
        return True
    if kind == "bold":
        return bool(BOLD_RE.match(line))
    if kind == "num":
        if TOC_RE.search(line):
            return False
        return bool(PLAIN_NUM_RE.match(line)) or bool(BOLD_RE.match(line))
    if kind == "cn":
        if TOC_RE.search(line):
            return False
        return bool(CN_CLAUSE_RE.match(line)) or bool(BOLD_RE.match(line))
    return False


def match_clause_line(line):
    """返回 (kind, clause_num, body) 或 None。"""
    mb = BOLD_RE.match(line)
    if mb:
        label = mb.group(1).strip()
        ne = NUM_EXTRACT_RE.search(label)
        if ne:
            return "bold", ne.group(1), mb.group(2).strip()
        return "bold", label, mb.group(2).strip()
    if TOC_RE.search(line):
        return None
    mn = PLAIN_NUM_RE.match(line)
    if mn:
        return "num", mn.group(1).strip(), mn.group(2).strip()
    mc = CN_CLAUSE_RE.match(line)
    if mc:
        return "cn", mc.group(1).strip(), mc.group(2).strip()
    return None


def cmd_clause(args, files):
    want = {norm_clause(n) for n in args.terms}
    hits = []
    for rel, p in files:
        if is_ledger(rel):
            continue
        text = read(p)
        if args.std and not match_std_filter(args.std, rel, text):
            continue
        lines = text.splitlines()
        for i, line in enumerate(lines):
            parsed = match_clause_line(line)
            if not parsed:
                continue
            kind, num, body = parsed
            if norm_clause(num) not in want:
                continue
            entry_text = body if args.body else body[:150]
            if args.body:
                j = i + 1
                while j < len(lines) and not is_clause_boundary(lines[j], kind):
                    if lines[j].strip():
                        entry_text += "\n    " + lines[j].strip()
                    j += 1
            hits.append({"rel": rel, "line": i + 1, "num": num, "kind": kind, "text": entry_text})
    if args.max and args.max > 0 and len(hits) > args.max and not args.body:
        shown = hits[:args.max]
    else:
        shown = hits
    if args.json:
        print(json.dumps(shown, ensure_ascii=False))
        return 0 if hits else 1
    if not hits:
        print("[无命中] 库内没有条文号 " + " / ".join(args.terms) + "（可能待学或未入库；不要猜，查库外并告知未入库）")
        return 1
    for h in shown:
        print("{}:{}  {}  {}".format(h["rel"], h["line"], h["num"], h["text"]))
    if len(shown) < len(hits):
        print("[命中 %d 条，显示前 %d 条；可加 --max 0 显示全部]" % (len(hits), len(shown)))
    else:
        print("[命中 %d 条]" % len(hits))
    return 0


def cmd_name(args, files):
    terms = [t.lower() for t in args.terms]
    hits = []
    for rel, p in files:
        text = read(p)
        if args.std and not match_std_filter(args.std, rel, text):
            continue
        if is_ledger(rel):
            if not rel.startswith("分类索引/"):
                continue
            lines = text.splitlines()
            for i, line in enumerate(lines):
                if any(t in line.lower() for t in terms):
                    hits.append((rel, i + 1, "清单", line.strip()[:180]))
            continue
        name, num, status = head_meta(text, rel)
        hay = (name + " " + num + " " + rel).lower()
        if any(t in hay for t in terms):
            hits.append((rel, 1, "规范", "名称=%s 编号=%s 分类/状态=%s" % (name, num, status)))
    hits.sort(key=lambda h: (0 if h[2] == "规范" else 1, h[0], h[1]))
    if args.json:
        print(json.dumps(hits, ensure_ascii=False))
        return 0 if hits else 1
    if not hits:
        print("[无命中] 名称 " + " / ".join(args.terms))
        return 1
    for rel, ln, kind, line in hits:
        if kind == "清单":
            print("{}:{}  [清单] {}".format(rel, ln, line))
        else:
            print("{}  [{}] {}".format(rel, kind, line))
    print("[命中 %d 处]" % len(hits))
    return 0


def cmd_kw(args, files):
    terms = [t.lower() for t in args.terms]
    syns = [s.lower() for s in expand_synonyms(terms)] if args.syn else []
    total = 0
    out = []
    for rel, p in files:
        if is_ledger(rel):
            continue
        text = read(p)
        if args.std and not match_std_filter(args.std, rel, text):
            continue
        lines = text.splitlines()
        for i, line in enumerate(lines):
            low = line.lower()
            matched = all(t in low for t in terms) if args.all else any(t in low for t in terms)
            if not matched and syns:
                matched = any(s in low for s in syns)
            if matched:
                total += 1
                if args.max == 0 or len(out) < args.max:
                    ctx = ""
                    if args.ctx:
                        lo = max(0, i - args.ctx)
                        hi = min(len(lines), i + args.ctx + 1)
                        ctx = "\n    " + "\n    ".join(l.strip() for l in lines[lo:hi] if l.strip())
                    out.append("{}:{}  {}{}".format(rel, i + 1, line.strip()[:160], ctx))
    if args.json:
        print(json.dumps(out, ensure_ascii=False))
        return 0 if out else 1
    if not out:
        print("[无命中] 关键词 " + " / ".join(args.terms))
        return 1
    for o in out:
        print(o)
    if syns:
        print("[已扩展同义词：{}]".format("、".join(syns[:8])))
    print("[命中 %d 处，显示 %d]" % (total, len(out)))
    return 0


def cmd_list():
    idx = ROOT / "分类索引"
    for d in sorted(os.listdir(idx)):
        dp = idx / d
        if dp.is_dir():
            n = sum(1 for f in os.listdir(dp) if f.endswith(".md") and f != "00-清单.md")
            print("%s  %d 个 md" % (d, n))
    return 0


def main():
    ap = argparse.ArgumentParser(description="cad-interior-drawing 规范库检索")
    ap.add_argument("terms", nargs="*", help="条文号（默认模式）或 --name/--kw 的词")
    ap.add_argument("--name", action="store_true", help="按规范名/编号/清单条目检索")
    ap.add_argument("--kw", action="store_true", help="全文关键词检索")
    ap.add_argument("--syn", action="store_true", help="关键词模式启用专业同义词扩展")
    ap.add_argument("--check", action="store_true", help="检索国标+地方审查检查项速查表 CSV（默认含同义词扩展）")
    ap.add_argument("--region", default=None, help="速查表模式限定地区，如 山东/江苏/国标")
    ap.add_argument("--building", default=None, help="速查表模式限定建筑类型，如 住宅/通用")
    ap.add_argument("--drawing", default=None, help="速查表模式限定图种，如 平面/装修")
    ap.add_argument("--all", action="store_true", help="关键词/速查表模式使用 AND 匹配")
    ap.add_argument("--body", action="store_true", help="条文模式输出条文全文")
    ap.add_argument("--ctx", type=int, default=0, help="关键词模式上下文行数")
    ap.add_argument("--max", type=int, default=20, help="最多输出条数（0 为不限）")
    ap.add_argument("--cat", default=None, help="限定分类文件夹，如 01_防火类")
    ap.add_argument("--std", default=None, help="限定规范名/标准号关键词，如 GB50016")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--list", action="store_true", help="列出分类")
    args = ap.parse_args()
    if args.list:
        return cmd_list()
    if args.check:
        return cmd_check(args)
    if not args.terms:
        ap.print_help()
        return 1
    files = iter_md(args.cat)
    if args.name:
        return cmd_name(args, files)
    if args.kw:
        return cmd_kw(args, files)
    return cmd_clause(args, files)


if __name__ == "__main__":
    sys.exit(main())
