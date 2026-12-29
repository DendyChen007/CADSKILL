#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""plan_dim.py -- 平面尺寸定位图尺寸标注（05.127 口径）：内缩 250 尺寸链 + 550 总尺寸 + 门洞断点 + 0/5 尾数 + HBA_<比例>。

用法:
  python scripts/plan_dim.py work/xx.dxf [-o out.dxf] [--scale 30|auto]
        [--dim-layer FD-DIM-平面尺寸定位] [--offset 250] [--total-offset 550]
        [--src-layer FD-FINISHED|完成面] [--wall-layer BS-Walls-墙体|BS-WALL-新建墙体]
        [--spec dims.json] [--keep-existing] [--no-total] [--dry-run]

口径（浩森 05.127 实测，见 references/12-平面尺寸定位图做法）:
  - 完成面 H/V 段 → 合并共线 → 在完成面转折点、墙体门洞边线处断开 → 每段 0/5 尾数才标注；
  - 尺寸线内缩 offset(默认 250) 到室内（按该段哪侧是室内决定 ±offset）；
  - 闭合完成面多段线外接框出总尺寸：水平上下内缩 total_offset(550)，垂直左侧外置 340；
  - 门洞总宽 = 墙体边线断点之间的完成面段（门洞边竖线已作为断点）；
  - 只标 0/5 尾数；非 0/5 段写入 skipped_non5，绝不暗改几何、绝不强改文字覆写；
  - --spec 模式：JSON 显式给出尺寸 [[p1x,p1y],[p2x,p2y],[bx,by],angle]（最可控，等价 05.127 手工标注）。
"""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cad_edit

LAYER_DIM = "FD-DIM-平面尺寸定位"


def _iter_segments(msp, pat, min_len, clip=None):
    """返回 H 段 (y,x1,x2)、V 段 (x,y1,y2)、闭合多段线列表。
    clip=(minx,maxx,miny,maxy)：只保留落在底图视口模型范围内的段（避免图上远处无关图形被标注）。"""
    rx = re.compile(pat, re.I)
    h_raw, v_raw, polys = [], [], []
    for e in msp:
        lay = getattr(e.dxf, "layer", "0")
        if not rx.search(lay):
            continue
        t = e.dxftype()
        pts = []
        closed = False
        if t == "LINE":
            pts = [(float(e.dxf.start[0]), float(e.dxf.start[1])),
                   (float(e.dxf.end[0]), float(e.dxf.end[1]))]
        elif t == "LWPOLYLINE":
            pts = [(float(x), float(y)) for x, y in e.get_points("xy")]
            closed = bool(e.closed)
        elif t == "POLYLINE":
            pts = [(float(v.dxf.location.x), float(v.dxf.location.y)) for v in e.vertices]
            closed = bool(getattr(e, "is_closed", False))
        if not pts:
            continue
        if closed and len(pts) >= 3:
            if clip is None or all(clip[0] - 2 <= p[0] <= clip[1] + 2 and clip[2] - 2 <= p[1] <= clip[3] + 2 for p in pts):
                polys.append(pts)
            pts = pts + [pts[0]]
        for i in range(len(pts) - 1):
            x1, y1 = pts[i]
            x2, y2 = pts[i + 1]
            if clip is not None and not (clip[0] - 2 <= x1 <= clip[1] + 2 and clip[0] - 2 <= x2 <= clip[1] + 2
                                         and clip[2] - 2 <= y1 <= clip[3] + 2 and clip[2] - 2 <= y2 <= clip[3] + 2):
                continue
            if abs(y1 - y2) < 1.0 and abs(x2 - x1) >= min_len:
                h_raw.append((round((y1 + y2) / 2.0, 1), min(x1, x2), max(x1, x2)))
            elif abs(x1 - x2) < 1.0 and abs(y2 - y1) >= min_len:
                v_raw.append((round((x1 + x2) / 2.0, 1), min(y1, y2), max(y1, y2)))
    return h_raw, v_raw, polys


def _view_clip(doc, scale):
    """底图分图视口（VP2）的模型范围：view_center ± 半宽/半高（模型 mm），外扩 200mm。"""
    for name in doc.layout_names():
        if name.lower() == "model":
            continue
        lo = doc.layout(name)
        for vp in lo.query("VIEWPORT"):
            if vp.dxf.id != 2:
                continue
            cx, cy = float(vp.dxf.view_center_point.x), float(vp.dxf.view_center_point.y)
            hw = float(vp.dxf.width) * scale / 2.0
            hh = float(vp.dxf.view_height) / 2.0
            return (cx - hw - 200.0, cx + hw + 200.0, cy - hh - 200.0, cy + hh + 200.0)
    return None


def _merge_colinear(items):
    buckets = {}
    for coord, a, b in items:
        buckets.setdefault(round(coord, 0), []).append((a, b))
    merged = []
    for coord, spans in buckets.items():
        spans.sort()
        cur_a, cur_b = spans[0]
        for a, b in spans[1:]:
            if a <= cur_b + 2.0:
                cur_b = max(cur_b, b)
            else:
                merged.append((float(coord), cur_a, cur_b))
                cur_a, cur_b = a, b
        merged.append((float(coord), cur_a, cur_b))
    return merged


def _jamb_points(msp, pat, min_len, clip=None):
    """墙线端点：H 墙 (y,x1,x2)、V 墙 (x,y1,y2)（用于门洞断点）。"""
    h, v, _ = _iter_segments(msp, pat, min_len, clip)
    return h, v


def _dim_centers(msp, layer=None):
    out = []
    for e in msp.query("DIMENSION"):
        if layer and e.dxf.layer != layer:
            continue
        try:
            p2 = e.dxf.defpoint2
            p3 = e.dxf.defpoint3
            out.append(((float(p2[0]) + float(p3[0])) / 2.0,
                        (float(p2[1]) + float(p3[1])) / 2.0, float(e.get_measurement())))
        except Exception:
            pass
    return out


def _auto_scale(doc):
    for name in doc.layout_names():
        if name.lower() == "model":
            continue
        lo = doc.layout(name)
        for vp in lo.query("VIEWPORT"):
            if vp.dxf.id == 1:
                continue
            h = float(vp.dxf.height)
            if h > 0:
                return max(1, int(round(float(vp.dxf.view_height) / h)))
    return 50


def main(argv=None):
    import ezdxf

    ap = argparse.ArgumentParser(description="平面尺寸定位图尺寸标注（05.127 口径：250 链 + 550 总 + 0/5 尾数）")
    ap.add_argument("dxf")
    ap.add_argument("-o", "--out", default=None)
    ap.add_argument("--scale", default="auto", help="比例数字（30/50/…）或 auto=按布局视口推算")
    ap.add_argument("--src-layer", default=r"FD-FINISHED|完成面", help="完成面图层正则")
    ap.add_argument("--wall-layer", default=r"BS-Walls-墙体|BS-WALL-新建墙体", help="墙线图层正则（门洞断点）")
    ap.add_argument("--dim-layer", default=LAYER_DIM)
    ap.add_argument("--offset", type=float, default=250.0, help="室内尺寸链内缩距离（默认 250）")
    ap.add_argument("--total-offset", type=float, default=550.0, help="总尺寸内缩/外置距离（默认 550）")
    ap.add_argument("--min-len", type=float, default=80.0, help="最短可标段长（默认 80，05.127 有 80 的墙垛/门垛段）")
    ap.add_argument("--gap-max", type=float, default=3000.0, help="同线相邻两段之间的门洞/空档补标上限（默认 3000）")
    ap.add_argument("--dedupe", type=float, default=80.0)
    ap.add_argument("--spec", default=None, help="JSON 显式尺寸表 [[[x1,y1],[x2,y2],[bx,by],angle],...]")
    ap.add_argument("--no-total", action="store_true")
    ap.add_argument("--keep-existing", action="store_true", help="保留该层已有标注（默认清掉重画，幂等）")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)

    src = Path(args.dxf)
    if not src.exists():
        sys.exit(f"DXF 不存在: {src}")
    doc = ezdxf.readfile(str(src))
    msp = doc.modelspace()

    scale = args.scale
    if str(scale).lower() == "auto":
        scale = _auto_scale(doc)
    scale = int(scale)

    tpl_layers = cad_edit.load_template_layers()
    tpl_styles = cad_edit.load_template_dimstyles()
    sty_name, _ = cad_edit.ensure_hba_dimstyle(doc, scale, tpl_styles)
    cad_edit.ensure_layer(doc, args.dim_layer, tpl_layers)

    if not args.keep_existing:
        old = [e for e in msp.query("DIMENSION") if e.dxf.layer == args.dim_layer]
        for e in old:
            msp.delete_entity(e)
        if old:
            print("removed old dims on", args.dim_layer, ":", len(old))

    existing = _dim_centers(msp, args.dim_layer)
    added, skipped_dup, skipped_non5 = 0, 0, []

    def is_dup(cx, cy, length):
        for ex, ey, elen in existing:
            if math.hypot(cx - ex, cy - ey) < args.dedupe and abs(length - elen) < args.dedupe:
                return True
        return False

    def place(p1, p2, base, angle, axis, measured):
        nonlocal added, skipped_dup
        cx = (p1[0] + p2[0]) / 2.0
        cy = (p1[1] + p2[1]) / 2.0
        length = measured
        rounded = int(round(length))
        if is_dup(cx, cy, length):
            skipped_dup += 1
            return
        if abs(rounded) % 5 != 0:
            skipped_non5.append({"axis": axis, "measured": round(length, 2),
                                 "rounded_mm": rounded, "at": [round(cx, 0), round(cy, 0)]})
            return
        if not args.dry_run:
            dim = msp.add_linear_dim(base=base, p1=p1, p2=p2, angle=angle,
                                     dimstyle=sty_name, dxfattribs={"layer": args.dim_layer})
            dim.render()
        existing.append((cx, cy, length))
        added += 1

    if args.spec:
        spec = json.load(open(args.spec, encoding="utf-8"))
        if isinstance(spec, dict):
            spec = spec.get("dims", [])
        for row in spec:
            p1, p2, base, angle = row[0], row[1], row[2], float(row[3])
            measured = abs((p2[0] - p1[0]) if int(angle) == 0 else (p2[1] - p1[1]))
            place(tuple(p1), tuple(p2), tuple(base), angle, "H" if int(angle) == 0 else "V", measured)
    else:
        clip = _view_clip(doc, scale)
        if clip:
            print("clip model range:", [round(v, 1) for v in clip])
        h_raw, v_raw, polys = _iter_segments(msp, args.src_layer, args.min_len, clip)
        wh, wv = _jamb_points(msp, args.wall_layer, 1.0, clip)
        h_segs = _merge_colinear(h_raw)
        v_segs = _merge_colinear(v_raw)

        def breaks_h(y, x1, x2):
            pts = set()
            for (yy, a, b) in h_raw:
                if abs(yy - y) <= 1.0:
                    pts.add(round(a, 1)); pts.add(round(b, 1))
            for (yy, a, b) in wh:
                if abs(yy - y) <= 1.0:
                    pts.add(round(a, 1)); pts.add(round(b, 1))
            for (x, y1, y2) in v_raw + wv:
                if y1 - 2.0 <= y <= y2 + 2.0:
                    pts.add(round(x, 1))
            return sorted(p for p in pts if x1 + 1.0 < p < x2 - 1.0)

        def breaks_v(x, y1, y2):
            pts = set()
            for (xx, a, b) in v_raw:
                if abs(xx - x) <= 1.0:
                    pts.add(round(a, 1)); pts.add(round(b, 1))
            for (xx, a, b) in wv:
                if abs(xx - x) <= 1.0:
                    pts.add(round(a, 1)); pts.add(round(b, 1))
            for (y, x1, x2) in h_raw + wh:
                if x1 - 2.0 <= x <= x2 + 2.0:
                    pts.add(round(y, 1))
            return sorted(p for p in pts if y1 + 1.0 < p < y2 - 1.0)

        # 室内方向：H 段某侧存在平行完成面段 → 该侧为室内
        def side_h(y, a, b):
            below = any(yy < y - 1 and min(b, bb) - max(a, aa) > 0.5 * (b - a) for (yy, aa, bb) in h_segs)
            above = any(yy > y + 1 and min(b, bb) - max(a, aa) > 0.5 * (b - a) for (yy, aa, bb) in h_segs)
            return (-1 if below else (1 if above else -1))

        def side_v(x, a, b):
            right = any(xx > x + 1 and min(b, bb) - max(a, aa) > 0.5 * (b - a) for (xx, aa, bb) in v_segs)
            left = any(xx < x - 1 and min(b, bb) - max(a, aa) > 0.5 * (b - a) for (xx, aa, bb) in v_segs)
            return (1 if right else (-1 if left else -1))

        for (y, x1, x2) in h_segs:
            pts = [x1] + breaks_h(y, x1, x2) + [x2]
            sgn = side_h(y, x1, x2)
            for i in range(len(pts) - 1):
                a, b = pts[i], pts[i + 1]
                if b - a < args.min_len:
                    continue
                place((a, y), (b, y), ((a + b) / 2.0, y + sgn * args.offset), 0, "H", b - a)
        for (x, y1, y2) in v_segs:
            pts = [y1] + breaks_v(x, y1, y2) + [y2]
            sgn = side_v(x, y1, y2)
            for i in range(len(pts) - 1):
                a, b = pts[i], pts[i + 1]
                if b - a < args.min_len:
                    continue
                place((x, a), (x, b), (x + sgn * args.offset, (a + b) / 2.0), 90, "V", b - a)

        # 门洞/空档补标：同一坐标线上相邻两段完成面之间的缺口（门洞总宽 = 墙洞边之间的完成面段）
        for (y, x1, x2) in h_segs:
            nxt = [(a, b) for (yy, a, b) in h_segs if abs(yy - y) <= 1.0 and a > x2 - 1.0]
            if not nxt:
                continue
            a2, b2 = min(nxt)
            gap = a2 - x2
            if 20.0 <= gap <= args.gap_max:
                sgn = side_h(y, x2, a2)
                place((x2, y), (a2, y), ((x2 + a2) / 2.0, y + sgn * args.offset), 0, "H", gap)
        for (x, y1, y2) in v_segs:
            nxt = [(a, b) for (xx, a, b) in v_segs if abs(xx - x) <= 1.0 and a > y2 - 1.0]
            if not nxt:
                continue
            a2, b2 = min(nxt)
            gap = a2 - y2
            if 20.0 <= gap <= args.gap_max:
                sgn = side_v(x, y2, a2)
                place((x, y2), (x, a2), (x + sgn * args.offset, (y2 + a2) / 2.0), 90, "V", gap)

        if not args.no_total:
            # 闭合多段线优先；没有闭合完成面（175 是两条开口多段线）时用完成面段的外接框
            boxes = []
            for pts in polys:
                xs = [p[0] for p in pts]; ys = [p[1] for p in pts]
                boxes.append((min(xs), max(xs), min(ys), max(ys)))
            if not boxes and (h_segs or v_segs):
                xs = [x for (_, a, b) in h_segs for x in (a, b)] + [x for (x, _, _) in v_segs]
                ys = [y for (y, _, _) in h_segs] + [y for (_, a, b) in v_segs for y in (a, b)]
                boxes.append((min(xs), max(xs), min(ys), max(ys)))
            for (minx, maxx, miny, maxy) in boxes:
                if maxx - minx >= args.min_len:
                    place((minx, maxy), (maxx, maxy),
                          ((minx + maxx) / 2.0, maxy - args.total_offset), 0, "H", maxx - minx)
                    place((minx, miny), (maxx, miny),
                          ((minx + maxx) / 2.0, miny + args.total_offset), 0, "H", maxx - minx)
                if maxy - miny >= args.min_len:
                    place((minx, miny), (minx, maxy),
                          (minx - 340.0, (miny + maxy) / 2.0), 90, "V", maxy - miny)

    target = backup = None
    if not args.dry_run:
        out_p = Path(args.out) if args.out else None
        target, backup = cad_edit.safe_save(doc, src, out_p)

    print(json.dumps({
        "ok": True, "dry_run": args.dry_run, "scale": scale, "dimstyle": sty_name,
        "dim_layer": args.dim_layer, "offset": args.offset, "total_offset": args.total_offset,
        "added": added, "skipped_dup": skipped_dup, "skipped_non5": skipped_non5[:50],
        "target": str(target) if target else None, "backup": str(backup) if backup else None,
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
