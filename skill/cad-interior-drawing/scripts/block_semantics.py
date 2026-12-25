# -*- coding: utf-8 -*-
"""块语义识别：动态块 / 属性块 / 嵌套块 / MINSERT 的展开、属性配对与语义推断。

为什么要有它：ezdxf 直接读 INSERT 只能拿到块名和少量 DXF 字段；匿名动态块（*U / *D）、
属性默认值（ATTDEF）、可见性/拉伸后的当前几何、MINSERT 阵列都要单独处理，否则会漏读
标高等符号和块内文字。本模块统一这三件事，供 plan_digest / 审查 / 出图自检复用。

用法：
  python block_semantics.py digest <dxf> [--layout Model] [--region x0 x1 y0 y1] [--limit 30]
  python block_semantics.py insert <dxf> <handle> [--layout Model]

API：
  expand_geometry(insert) -> [virtual entities]   # 当前显示状态（含动态块、MINSERT 阵列、嵌套）
  attrib_values(insert) -> (values_dict, missing_tags, extra_tags)
  classify(doc, insert) -> {'kind': 标高|找坡|材料索引|节点索引|门窗|文字|块, ...}
  digest(doc, layout_name='Model', region=None) -> dict
"""
from __future__ import annotations

import collections
import re
import sys

try:
    import ezdxf
except Exception:  # pragma: no cover
    ezdxf = None

ROOM_WORDS = ("客厅", "餐厅", "厨房", "书房", "卧室", "主卧", "次卧", "主卫", "公卫", "玄关",
              "阳台", "花园", "卫生间", "电梯", "楼梯", "前室", "井", "飘窗")
ELEV_RE = re.compile(r"^%%P|^[±+\-]\d+\.\d+$|^i=", re.I)


def expand_geometry(insert):
    """返回 INSERT 当前显示状态的虚拟实体（含动态块当前形态、MINSERT 阵列、嵌套块）。"""
    out = []
    try:
        inserts = list(insert.multi_insert()) if getattr(insert, "mcount", 1) > 1 else [insert]
    except Exception:
        inserts = [insert]
    for ins in inserts:
        try:
            for e in ins.virtual_entities():
                if e.dxftype() == "INSERT":
                    out.extend(expand_geometry(e))
                else:
                    out.append(e)
        except Exception:
            pass
    return out


def attrib_values(insert):
    """属性配对：返回 (values, missing_tags, extra_tags)。

    values  = 实际 ATTRIB 值 + 块定义里 ATTDEF 的默认值（ATTRIB 优先）
    missing = 块定义有 ATTDEF 但该 INSERT 没带的 tag（不含常量属性）
    extra   = 该 INSERT 带了但块定义没有的 tag
    """
    doc = insert.doc
    blk = doc.blocks.get(insert.dxf.name)
    defaults, const = {}, set()
    if blk is not None:
        for ad in blk.query("ATTDEF"):
            tag = ad.dxf.tag
            if getattr(ad.dxf, "flags", 0) & 2:  # 常量属性
                const.add(tag)
                defaults[tag] = ad.dxf.text
            else:
                defaults[tag] = ad.dxf.get("text", "")
    actual = {}
    for a in insert.attribs:
        actual[a.dxf.tag] = a.dxf.text
    values = dict(defaults)
    values.update(actual)
    missing = [t for t in defaults if t not in actual and t not in const]
    extra = [t for t in actual if t not in defaults]
    return values, missing, extra


def _texts_of(ents):
    out = []
    for e in ents:
        t = e.dxftype()
        if t == "TEXT":
            out.append(e.dxf.text)
        elif t == "MTEXT":
            out.append(e.plain_text())
    return out


def classify(doc, insert):
    """语义推断：按属性 tag/值、块名、几何/文字特征归类（不依赖固定块名）。"""
    vals, missing, extra = attrib_values(insert)
    tags = set(vals)
    blk = doc.blocks.get(insert.dxf.name) if doc is not None else None
    bname = (insert.dxf.name or "")
    anon = bname.startswith("*")
    desc = ""
    if blk is not None:
        desc = (blk.block.dxf.get("description", "") or "")
    ents = expand_geometry(insert)
    texts = _texts_of(ents)
    allvals = " ".join(list(vals.values()) + texts)

    kind = "块"
    if {"DDC"} & tags or re.search(r"i=\d", allvals, re.I) or "找坡" in bname + desc:
        kind = "找坡"
    elif any("%%P" in t or t.upper().startswith("%%P") for t in tags) or "标高" in bname + desc \
            or re.search(r"\d\.\d{3}", allvals):
        # 标高符号：带 %%P 属性，或块内文字是 ±0.000 / -0.015 这种
        kind = "标高"
    elif {"WD", "R"} <= tags or {"WD"} & tags and "材料" in bname + desc:
        kind = "材料索引"
    elif {"图号", "编号"} <= tags:
        kind = "节点索引"
    elif any(w in bname + desc + " ".join(texts) for w in ROOM_WORDS) and any(len(t) <= 6 for t in texts):
        kind = "文字"
    elif any(k in bname.upper() + desc for k in ("DOOR", "WIN", "门", "窗", "TLM", "MLC")):
        kind = "门窗"
    return {
        "kind": kind, "name": bname, "anon": anon, "desc": desc,
        "attribs": vals, "missing": missing, "extra": extra,
        "n_geom": len(ents), "types": dict(collections.Counter(e.dxftype() for e in ents)),
        "texts": texts[:5],
    }


def _insert_bbox(insert):
    xs, ys = [], []
    for e in expand_geometry(insert):
        t = e.dxftype()
        try:
            if t == "LINE":
                xs += [e.dxf.start.x, e.dxf.end.x]; ys += [e.dxf.start.y, e.dxf.end.y]
            elif t == "LWPOLYLINE":
                for p in e.get_points():
                    xs.append(p[0]); ys.append(p[1])
            elif t in ("CIRCLE", "ARC"):
                c = e.dxf.center; r = e.dxf.radius
                xs += [c.x - r, c.x + r]; ys += [c.y - r, c.y + r]
            elif t == "TEXT":
                xs.append(e.dxf.insert.x); ys.append(e.dxf.insert.y)
            elif t == "MTEXT":
                xs.append(e.dxf.insert.x); ys.append(e.dxf.insert.y)
            elif t == "SOLID":
                for v in ("vtx0", "vtx1", "vtx2", "vtx3"):
                    p = e.dxf.get(v); xs.append(p.x); ys.append(p.y)
        except Exception:
            pass
    if not xs:
        p = insert.dxf.insert
        return (p.x, p.y, p.x, p.y)
    return (min(xs), min(ys), max(xs), max(ys))


def digest(doc, layout_name="Model", region=None, limit=30):
    """扫描布局内所有 INSERT，按块名分组统计，并推断语义。"""
    layout = doc.layout(layout_name)
    rows = []
    for ins in layout.query("INSERT"):
        bb = _insert_bbox(ins)
        if region:
            x0, x1, y0, y1 = region
            if bb[2] < x0 or bb[0] > x1 or bb[3] < y0 or bb[1] > y1:
                continue
        info = classify(doc, ins)
        info["bbox"] = tuple(round(v, 2) for v in bb)
        info["handle"] = ins.dxf.handle
        rows.append(info)
    groups = collections.defaultdict(list)
    for r in rows:
        groups[(r["name"], r["kind"])].append(r)
    summary = []
    for (name, kind), rs in sorted(groups.items(), key=lambda kv: -len(kv[1])):
        attrsets = collections.Counter(tuple(sorted(r["attribs"].keys())) for r in rs)
        sample = None
        if rs[0]["attribs"]:
            sample = rs[0]["attribs"]
        summary.append({
            "name": name, "kind": kind, "count": len(rs),
            "anon": rs[0]["anon"],
            "attrib_keys": attrsets.most_common(3),
            "sample": sample,
            "missing": sum(1 for r in rs if r["missing"]),
            "n_geom": rs[0]["n_geom"], "types": rs[0]["types"],
        })
    return {"total": len(rows), "groups": summary[:limit], "rows": rows}


def _parse_region(s):
    if not s:
        return None
    v = [float(x) for x in re.split(r"[,\s]+", s.strip()) if x]
    if len(v) != 4:
        raise SystemExit("--region 要 4 个数：x0 x1 y0 y1")
    return v


def main():
    import argparse
    ap = argparse.ArgumentParser(description="块语义识别：动态块/属性块/嵌套/MINSERT")
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("digest")
    d.add_argument("dxf")
    d.add_argument("--layout", default="Model")
    d.add_argument("--region", default="")
    d.add_argument("--limit", type=int, default=30)
    ins = sub.add_parser("insert")
    ins.add_argument("dxf")
    ins.add_argument("handle")
    ins.add_argument("--layout", default="Model")
    a = ap.parse_args()
    if ezdxf is None:
        raise SystemExit("需要 ezdxf")
    doc = ezdxf.readfile(a.dxf)
    if a.cmd == "digest":
        res = digest(doc, a.layout, _parse_region(a.region), a.limit)
        print("INSERT total:", res["total"])
        for g in res["groups"]:
            attrs = ", ".join(f"{'+'.join(k)}×{v}" for k, v in g["attrib_keys"])
            print(f"{g['count']:5d}  {g['kind']:<6} {g['name']}"
                  f"{' (匿名)' if g['anon'] else ''}  几何{g['n_geom']} 缺属性{g['missing']}"
                  + (f"  属性[{attrs}]" if attrs else ""))
            if g["sample"]:
                print("        样例:", g["sample"])
    else:
        layout = doc.layout(a.layout)
        for e in layout.query("INSERT"):
            if e.dxf.handle.upper() == a.handle.upper():
                import pprint
                pprint.pprint(classify(doc, e))
                return
        print("未找到 handle", a.handle)


if __name__ == "__main__":
    main()
