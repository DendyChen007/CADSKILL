#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""plan_dim.py -- 批量合规尺寸标注工具（严守 0/5 尾数红线 + 自动去重 + HBA_<比例> 样式）。

特性：
  - 提取源层（默认匹配 FD-FINISHED / 完成面）上的水平与垂直主墙段，自动合并共线连续段。
  - 仅对量测值取整后尾数为 0 或 5 的墙段自动放置线性标注。
  - 非 0/5 尾数段绝不暗改几何、绝不强改文字覆写，而是汇总写入 skipped_non5 清单供设计师核对墙线。
  - 自动去重：与已有 DIMENSION 端点/中点距离 < --dedupe 时跳过。
  - 原地写回前自动备份；支持 --dry-run 仅预览不写入。

用法：
  python scripts/plan_dim.py work/xx.dxf [-o out.dxf] [--scale 50] [--src-layer FD-FINISHED] [--dry-run]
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


def _extract_hv_segs(msp, src_layer_pat: str, min_len: float):
    pat = re.compile(src_layer_pat, re.I)
    h_raw = []
    v_raw = []
    for e in msp:
        lay = getattr(e.dxf, "layer", "0")
        if not pat.search(lay):
            continue
        t = e.dxftype()
        pts = []
        if t == "LINE":
            pts = [(float(e.dxf.start[0]), float(e.dxf.start[1])), (float(e.dxf.end[0]), float(e.dxf.end[1]))]
        elif t == "LWPOLYLINE":
            pts = [(float(x), float(y)) for x, y in e.get_points("xy")]
            if e.closed and len(pts) >= 3:
                pts.append(pts[0])
        elif t == "POLYLINE":
            pts = [(float(v.dxf.location.x), float(v.dxf.location.y)) for v in e.vertices]
            if getattr(e, "is_closed", False) and len(pts) >= 3:
                pts.append(pts[0])
        for i in range(len(pts) - 1):
            x1, y1 = pts[i]
            x2, y2 = pts[i + 1]
            if abs(y1 - y2) < 1.0 and abs(x2 - x1) >= min_len:
                h_raw.append((round((y1 + y2) / 2.0, 1), min(x1, x2), max(x1, x2)))
            elif abs(x1 - x2) < 1.0 and abs(y2 - y1) >= min_len:
                v_raw.append((round((x1 + x2) / 2.0, 1), min(y1, y2), max(y1, y2)))

    def merge_colinear(items):
        buckets = {}
        for coord, a, b in items:
            key = round(coord, 0)
            buckets.setdefault(key, []).append((a, b))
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

    return merge_colinear(h_raw), merge_colinear(v_raw)


def _existing_dim_centers(msp):
    centers = []
    for e in msp.query("DIMENSION"):
        try:
            p2 = getattr(e.dxf, "defpoint2", None)
            p3 = getattr(e.dxf, "defpoint3", None)
            if p2 is not None and p3 is not None:
                centers.append(((float(p2[0]) + float(p3[0])) / 2.0, (float(p2[1]) + float(p3[1])) / 2.0, float(e.get_measurement())))
        except Exception:
            pass
    return centers


def main(argv=None):
    import ezdxf

    ap = argparse.ArgumentParser(description="批量合规尺寸标注（仅标注 0/5 尾数墙段）")
    ap.add_argument("dxf")
    ap.add_argument("-o", "--out", default=None)
    ap.add_argument("--scale", type=int, default=50)
    ap.add_argument("--src-layer", default=r"FD-FINISHED|完成面", help="源层正则")
    ap.add_argument("--dim-layer", default="FD-DIM-尺寸")
    ap.add_argument("--offset", type=float, default=350.0)
    ap.add_argument("--min-len", type=float, default=200.0)
    ap.add_argument("--dedupe", type=float, default=80.0)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)

    src = Path(args.dxf)
    if not src.exists():
        sys.exit(f"DXF 不存在: {src}")
    doc = ezdxf.readfile(str(src))
    msp = doc.modelspace()

    tpl_layers = cad_edit.load_template_layers()
    tpl_styles = cad_edit.load_template_dimstyles()
    sty_name, _ = cad_edit.ensure_hba_dimstyle(doc, args.scale, tpl_styles)
    cad_edit.ensure_layer(doc, args.dim_layer, tpl_layers)

    h_segs, v_segs = _extract_hv_segs(msp, args.src_layer, args.min_len)
    existing = _existing_dim_centers(msp)

    added = 0
    skipped_dup = 0
    skipped_non5 = []

    def is_dup(cx, cy, length):
        for ex, ey, elen in existing:
            if math.hypot(cx - ex, cy - ey) < args.dedupe and abs(length - elen) < args.dedupe:
                return True
        return False

    for y, x1, x2 in h_segs:
        length = x2 - x1
        rounded = int(round(length))
        cx, cy = (x1 + x2) / 2.0, y
        if is_dup(cx, cy, length):
            skipped_dup += 1
            continue
        if abs(rounded) % 5 != 0:
            skipped_non5.append({"axis": "H", "measured": round(length, 2), "rounded_mm": rounded, "at": [round(cx, 0), round(cy, 0)]})
            continue
        if not args.dry_run:
            dim = msp.add_linear_dim(
                base=(cx, y - args.offset),
                p1=(x1, y),
                p2=(x2, y),
                dimstyle=sty_name,
                dxfattribs={"layer": args.dim_layer},
            )
            dim.render()
        existing.append((cx, cy, length))
        added += 1

    for x, y1, y2 in v_segs:
        length = y2 - y1
        rounded = int(round(length))
        cx, cy = x, (y1 + y2) / 2.0
        if is_dup(cx, cy, length):
            skipped_dup += 1
            continue
        if abs(rounded) % 5 != 0:
            skipped_non5.append({"axis": "V", "measured": round(length, 2), "rounded_mm": rounded, "at": [round(cx, 0), round(cy, 0)]})
            continue
        if not args.dry_run:
            dim = msp.add_linear_dim(
                base=(x + args.offset, cy),
                p1=(x, y1),
                p2=(x, y2),
                angle=90,
                dimstyle=sty_name,
                dxfattribs={"layer": args.dim_layer},
            )
            dim.render()
        existing.append((cx, cy, length))
        added += 1

    target = None
    backup = None
    if not args.dry_run:
        out_p = Path(args.out) if args.out else None
        target, backup = cad_edit.safe_save(doc, src, out_p)

    print(json.dumps({
        "ok": True,
        "dry_run": args.dry_run,
        "dimstyle": sty_name,
        "dim_layer": args.dim_layer,
        "added": added,
        "skipped_dup": skipped_dup,
        "skipped_non5": skipped_non5[:50],
        "target": str(target) if target else None,
        "backup": str(backup) if backup else None,
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
