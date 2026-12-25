# -*- coding: utf-8 -*-
"""legend_place.py -- 图例库放置工具（源：references/examples/图例学习.dwg）

用法:
  python scripts/legend_place.py list [--legend 灯具图例]
  python scripts/legend_place.py place <目标.dxf> --legend 灯具图例 --items 嵌入式筒灯,嵌入式射灯 --at 4200,-500 [--out 输出.dxf]
  python scripts/legend_place.py place <目标.dxf> --legend 墙体图例 --whole --at 4200,-500 [--out 输出.dxf]

规则（见 references/11-图例做法.md）：
  - 图标块/图元从源 DWG（转 DXF 缓存 work/legend_src/）整体复制（ezdxf Importer），不手画；
  - 文字用 DDC-标准、字高按源、层 SH-Notes-图签&文字、color 256；
  - 单项模式：图标 + 名称文字按行竖排（行距 6mm）；--no-text 只放图标；
  - 整表模式（--whole）：复制整张表（含表线/注释），左下角对齐 --at；
  - 默认另存 <目标>_legend.dxf，不覆盖目标；--out 可指定。
"""
import argparse
import json
import os
import subprocess
import sys

import ezdxf
from ezdxf import bbox as ebbox
from ezdxf.addons import Importer

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(HERE)
MANIFEST = os.path.join(SKILL, "references", "examples", "图例学习_manifest.json")
SRC_DWG = os.path.join(SKILL, "references", "examples", "图例学习.dwg")
SRC_DXF = os.path.join(SKILL, "work", "legend_src", "图例学习.dxf")
LAYER = "SH-Notes-图签&文字"
STYLE = "DDC-标准"
NOTES_Y0 = {"地面铺装图例": -284.0, "综合天花图例": -312.0, "开关图例": -332.0, "强弱电图例": -360.0}


def load_manifest():
    with open(MANIFEST, encoding="utf-8") as f:
        return json.load(f)


def ensure_src_dxf():
    if os.path.exists(SRC_DXF):
        return SRC_DXF
    os.makedirs(os.path.dirname(SRC_DXF), exist_ok=True)
    ps1 = os.path.join(HERE, "dwg2dxf.ps1")
    cmd = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", ps1,
           "-InDwg", SRC_DWG, "-OutDxf", SRC_DXF,
           "-WorkDir", os.path.join(SKILL, "work", "legend_src")]
    subprocess.run(cmd, check=True)
    if not os.path.exists(SRC_DXF):
        raise SystemExit("图例源 DWG 转 DXF 失败: " + SRC_DWG)
    return SRC_DXF


def ebox(e):
    try:
        ex = ebbox.extents([e])
        if not ex.has_data:
            return None
        return (ex.extmin.x, ex.extmin.y, ex.extmax.x, ex.extmax.y)
    except Exception:
        return None


def is_table_line(e, tb):
    if e.dxftype() not in ("LINE", "LWPOLYLINE"):
        return False
    if e.dxf.get("color", 256) != 252:
        return False
    x0, y0, x1, y1 = tb
    w = x1 - x0
    h = y1 - y0
    if e.dxftype() == "LINE":
        p, q = e.dxf.start, e.dxf.end
        if abs(p.y - q.y) < 0.01 and abs(p.x - q.x) > 0.5 * w:
            return True
        if abs(p.x - q.x) < 0.01 and abs(p.y - q.y) > 0.3 * h:
            return True
    else:
        pts = [(p[0], p[1]) for p in e.get_points()]
        for a, b in zip(pts, pts[1:] + pts[:1]):
            if abs(a[1] - b[1]) < 0.01 and abs(a[0] - b[0]) > 0.5 * w:
                return True
            if abs(a[0] - b[0]) < 0.01 and abs(a[1] - b[1]) > 0.3 * h:
                return True
    return False


def find_legend(m, name):
    name = name.strip()
    for l in m["legends"]:
        if l["name"] == name:
            return l
    for l in m["legends"]:
        if name in l["name"] or l["name"] in name:
            return l
    raise SystemExit("找不到图例: %s（可选: %s）" % (name, "、".join(x["name"] for x in m["legends"])))


def iter_items(l):
    """yield (row, cell_idx, text_dict) for every text label in the legend."""
    for r in l["rows"]:
        for ci, c in enumerate(r["cells"]):
            for t in c["texts"]:
                yield r, ci, t


def cmd_list(args):
    m = load_manifest()
    for l in m["legends"]:
        if args.legend and args.legend not in l["name"] and l["name"] not in args.legend:
            continue
        print("== %s ==  bbox=%s  cols=%s" % (l["name"], l["bbox"], [round(c, 1) for c in l["cols"]]))
        for r, ci, t in iter_items(l):
            print("  [%s] %s  (h=%s)" % (r["y"], t["t"], t.get("h")))


def ensure_layer_style(src_doc, tgt_doc):
    if LAYER not in tgt_doc.layers:
        tgt_doc.layers.add(LAYER, color=7)
    if STYLE not in tgt_doc.styles:
        try:
            f = src_doc.styles.get(STYLE).dxf.font
        except Exception:
            f = "txt.shx"
        tgt_doc.styles.add(STYLE, font=f)


def _collect(src_msp, tb, x_lo, x_hi, y_lo, y_hi):
    out = []
    for e in src_msp:
        if e.dxftype() in ("TEXT", "MTEXT"):
            continue
        if is_table_line(e, tb):
            continue
        ex = ebox(e)
        if not ex:
            continue
        cx = (ex[0] + ex[2]) / 2.0
        cy = (ex[1] + ex[3]) / 2.0
        if x_lo <= cx <= x_hi and y_lo <= cy <= y_hi:
            out.append(e)
    return out


def pick_icon_entities(src_msp, legend, row, cell_idx, text_xy, src_doc):
    """取图例项的图标实体。

    1) 按清单的行 / 单元格：同格有图标就用同格，否则往左找有图标的格；实体按中心归属，
       行高 > 8mm 的合并格再按文字 y ± 2.6mm 过滤。
    2) 自由排版（给排水）图标在文字下方：文字正下方 ±4mm / 9mm 内找。
    3) 兜底：文字左侧 30mm、同行 ±2.6mm。
    """
    tx0, ty0 = text_xy
    tb = legend["bbox"]
    cells = row["cells"]
    yb, ya = row["y"]
    merged = (ya - yb) > 8.0
    y_lo = (ty0 - 2.6) if merged else (yb - 0.3)
    y_hi = (ty0 + 2.6) if merged else (ya + 0.3)

    cell = cells[cell_idx]
    if not cell["icons"]:
        for k in range(cell_idx - 1, -1, -1):
            if cells[k]["icons"]:
                cell = cells[k]
                break
        else:
            if cell_idx > 0:
                cell = cells[0]
    xa, xb = cell["x"]
    out = _collect(src_msp, tb, xa - 0.5, xb + 0.5, y_lo, y_hi)
    if out:
        return out
    # 自由排版：图标在文字正下方
    out = _collect(src_msp, tb, tx0 - 4.0, tx0 + 4.0, ty0 - 9.0, ty0 - 0.5)
    if out:
        return out
    return _collect(src_msp, tb, tx0 - 30.0, tx0 - 0.5, ty0 - 2.6, ty0 + 2.6)


def add_text(tgt_msp, txt, x, y, h):
    t = tgt_msp.add_text(txt, dxfattribs={"height": float(h or 2.0), "style": STYLE,
                                          "layer": LAYER, "color": 256})
    t.dxf.insert = (x, y, 0)
    return t


def place_items(src_doc, tgt_doc, importer, legend, labels, tx, ty, scale=1.0, with_text=True):
    src_msp = src_doc.modelspace()
    tgt_msp = tgt_doc.modelspace()
    placed = []
    y = ty
    for lab in labels:
        hit = None
        for r, ci, t in iter_items(legend):
            if lab == t["t"] or lab in t["t"]:
                hit = (r, ci, t)
                break
        if hit is None:
            print("  WARN 找不到图例项: %s" % lab)
            continue
        r, ci, t = hit
        ents = pick_icon_entities(src_msp, legend, r, ci, t["xy"], src_doc)
        if not ents:
            print("  WARN 图例项无图标: %s" % lab)
            continue
        boxes = [ebox(e) for e in ents]
        boxes = [b for b in boxes if b]
        bx0 = min(b[0] for b in boxes)
        by0 = min(b[1] for b in boxes)
        bx1 = max(b[2] for b in boxes)
        by1 = max(b[3] for b in boxes)
        bcx, bcy = (bx0 + bx1) / 2.0, (by0 + by1) / 2.0
        dx = tx - bcx
        dy = y - bcy
        for e in ents:
            before = len(tgt_msp)
            importer.import_entity(e, tgt_msp)
            new_e = tgt_msp[-1] if len(tgt_msp) > before else None
            if new_e is None:
                continue
            if scale != 1.0:
                if new_e.dxftype() == "INSERT":
                    new_e.dxf.xscale = new_e.dxf.get("xscale", 1.0) * scale
                    new_e.dxf.yscale = new_e.dxf.get("yscale", 1.0) * scale
                else:
                    new_e.scale_uniform(scale)
            new_e.translate(dx, dy, 0)
        w = (bx1 - bx0) * scale
        if with_text:
            add_text(tgt_msp, t["t"], tx + w / 2.0 + 2.0, y - 0.8, t.get("h") or 2.0)
        placed.append(t["t"])
        y -= 6.0
    return placed


def place_whole(src_doc, tgt_doc, importer, legend, tx, ty, scale=1.0):
    src_msp = src_doc.modelspace()
    tgt_msp = tgt_doc.modelspace()
    x0, y0, x1, y1 = legend["bbox"]
    ny = NOTES_Y0.get(legend["name"], y0)
    if ny < y0:
        y0 = ny
    dx = tx - x0
    dy = ty - y0
    n = 0
    for e in src_msp:
        ex = ebox(e)
        if not ex:
            continue
        if ex[2] < x0 - 0.05 or ex[0] > x1 + 0.05 or ex[3] < y0 - 0.05 or ex[1] > y1 + 0.05:
            continue
        before = len(tgt_msp)
        importer.import_entity(e, tgt_msp)
        new_e = tgt_msp[-1] if len(tgt_msp) > before else None
        if new_e is None:
            continue
        if scale != 1.0:
            if new_e.dxftype() == "INSERT":
                new_e.dxf.xscale = new_e.dxf.get("xscale", 1.0) * scale
                new_e.dxf.yscale = new_e.dxf.get("yscale", 1.0) * scale
            else:
                new_e.scale_uniform(scale)
        new_e.translate(dx, dy, 0)
        n += 1
    return n


def cmd_place(args):
    m = load_manifest()
    legend = find_legend(m, args.legend)
    tgt_path = os.path.abspath(args.target)
    if not os.path.exists(tgt_path):
        raise SystemExit("目标 DXF 不存在: " + tgt_path)
    out_path = os.path.abspath(args.out) if args.out else os.path.splitext(tgt_path)[0] + "_legend.dxf"
    src_dxf = ensure_src_dxf()
    src_doc = ezdxf.readfile(src_dxf)
    tgt_doc = ezdxf.readfile(tgt_path)
    ensure_layer_style(src_doc, tgt_doc)
    importer = Importer(src_doc, tgt_doc)
    at_vals = []
    for v in args.at:
        at_vals.extend(x for x in v.replace("，", ",").split(",") if x.strip())
    if len(at_vals) != 2:
        raise SystemExit("--at 需要两个坐标 X,Y（如 --at 4200,-500）")
    tx, ty = float(at_vals[0]), float(at_vals[1])
    try:
        if args.whole:
            n = place_whole(src_doc, tgt_doc, importer, legend, tx, ty, args.scale)
            print("placed whole %s: %d entities -> %s" % (legend["name"], n, out_path))
        else:
            labels = [x.strip() for x in args.items.split(",")] if args.items else [t["t"] for _, _, t in iter_items(legend)]
            placed = place_items(src_doc, tgt_doc, importer, legend, labels, tx, ty, args.scale, not args.no_text)
            print("placed %d items: %s -> %s" % (len(placed), "、".join(placed), out_path))
    finally:
        importer.finalize()
    tgt_doc.saveas(out_path)


def main():
    ap = argparse.ArgumentParser(description="图例库放置工具（源：图例学习.dwg）")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("list")
    p.add_argument("--legend", default="")
    p = sub.add_parser("place")
    p.add_argument("target")
    p.add_argument("--legend", required=True)
    p.add_argument("--items", default="")
    p.add_argument("--whole", action="store_true")
    p.add_argument("--at", nargs="+", required=True, metavar="X,Y")
    p.add_argument("--scale", type=float, default=1.0)
    p.add_argument("--no-text", action="store_true")
    p.add_argument("--out", default="")
    a = ap.parse_args()
    if a.cmd == "list":
        cmd_list(a)
    else:
        cmd_place(a)


if __name__ == "__main__":
    main()
