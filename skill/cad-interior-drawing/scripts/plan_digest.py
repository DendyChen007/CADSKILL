# -*- coding: utf-8 -*-
"""plan_digest.py -- one-command DXF drawing digest & semantic extraction.

Usage:
    python plan_digest.py DRAWING.dxf [-o OUT.md] [--json OUT.json] [--top N]

Extracts:
  * file / units / entity counts / layers / XREF-normalized logical layers / extents
  * closed-polyline room candidates with area, width x height
  * space / public-area labels with coordinates
  * semantic wall-based room measurements (shapely polygonize -> 4-way raycast fallback)
  * door / window code decoding (FM乙1124 -> 1100 x 2400 mm, etc.)
  * door triple-check pairing (nominal code vs finished gap vs structural gap vs nearby DIM)
  * evacuation door pairwise distances (< 12 m, flagging < 5 m)
  * non-numeric TEXT / MTEXT grouped by content & positioned
  * INSERT blocks, DIMENSION stats, layouts & titleblock ATTRIBs
"""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
from collections import Counter
from pathlib import Path

NUM_UNITS = {0: "unitless", 1: "inch", 2: "foot", 4: "mm", 5: "cm", 6: "m"}

TEXT_KEEP = re.compile(r"[\u4e00-\u9fff]|[A-Za-z]{1,4}\s?[-]?\s?\d{2,4}|[A-Za-z]{2,}")
NUM_ONLY = re.compile(r"^[\d\s.,:;+\-±%/×xX()\[\]]+$")

DOOR_WIN = re.compile(r"门|窗|FM|DYM|TLM|FDM|BYC|TLC|(?<![A-Za-z])[CM]\d{2,4}(?![0-9])", re.I)
FINISHED_LAYER = re.compile(r"FINISHED|完成面", re.I)
WALL_LAYER = re.compile(r"WALL|墙|FINISHED|完成面|WINDOW|门窗", re.I)
DIM_LAYER = re.compile(r"dim|尺寸", re.I)

DW_TAG_RE = re.compile(
    r"(?<![A-Za-z])(FM|FDM|DYM|TLM|TLC|BYC|LC|PC|M|C)(甲|乙|丙)?(\d{4})(?![0-9])",
    re.I,
)
DW_KIND_MAP = {
    "FM": "防火门",
    "FDM": "防盗门",
    "DYM": "单元门",
    "TLM": "推拉门",
    "TLC": "推拉窗",
    "BYC": "百叶窗",
    "LC": "连窗/落地窗",
    "PC": "飘窗/平开窗",
    "M": "门",
    "C": "窗",
}

SPACE_TAG_RE = re.compile(
    r"三合一前室|扩大前室|合用前室|防烟前室|消防电梯前室|前室|"
    r"防烟楼梯间|封闭楼梯间|剪刀楼梯间|楼梯间|电梯厅|大堂|门厅|走道|走廊|过道|"
    r"玄关|客厅|起居室|餐厅|客餐厅|厨房|主卫|客卫|次卫|卫生间|浴室|洗手间|公卫|"
    r"主卧|次卧|卧室|书房|儿童房|老人房|保姆房|衣帽间|储藏间|阳台|露台|"
    r"水暖井|强电井|弱电井|电井|水井|暖井|排风井|风井|烟道|管井|设备间|配电间|机房"
)

TITLEBLOCK_HINT_RE = re.compile(r"titl|title|图签|图框|a[0-4]|sheet|hba-drawing", re.I)


def clean_text(t: str) -> str:
    t = t or ""
    t = re.sub(r"\\[AaCcFfHhQqTtWw][^;]*;", "", t)
    t = t.replace("\\P", " ").replace("\\~", " ").replace("\\\\", "\\")
    t = re.sub(r"[{}]", "", t)
    t = t.replace("%%c", "Φ").replace("%%d", "°").replace("%%p", "±").replace("%%C", "Φ")
    return re.sub(r"\s+", " ", t).strip()


def normalize_layer_name(name: str) -> str:
    s = str(name or "0")
    if "$0$" in s:
        return s.split("$0$")[-1]
    return s


def decode_door_window_tag(text: str) -> list[dict]:
    out = []
    seen = set()
    for m in DW_TAG_RE.finditer(text or ""):
        prefix = m.group(1).upper()
        grade = m.group(2) or ""
        digits = m.group(3)
        w_mm = int(digits[:2]) * 100
        h_mm = int(digits[2:]) * 100
        if not (300 <= w_mm <= 6000 and 300 <= h_mm <= 5000):
            continue
        tag = f"{prefix}{grade}{digits}"
        if tag in seen:
            continue
        seen.add(tag)
        out.append({
            "tag": tag,
            "code": prefix,
            "kind": DW_KIND_MAP.get(prefix, "门窗"),
            "fire_grade": grade,
            "width_mm": w_mm,
            "height_mm": h_mm,
        })
    return out


def pt_xy(p):
    return (float(p[0]), float(p[1]))


def poly_area(pts):
    a = 0.0
    n = len(pts)
    for i in range(n):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % n]
        a += x1 * y2 - x2 * y1
    return abs(a) / 2.0


def entity_pts(e):
    t = e.dxftype()
    if t == "LWPOLYLINE":
        return [(float(x), float(y)) for x, y in e.get_points("xy")]
    if t == "POLYLINE":
        return [(float(v.dxf.location.x), float(v.dxf.location.y)) for v in e.vertices]
    if t == "LINE":
        return [pt_xy(e.dxf.start), pt_xy(e.dxf.end)]
    return []


def entity_segments(e):
    t = e.dxftype()
    pts = entity_pts(e)
    if len(pts) < 2:
        return []
    segs = [(pts[i], pts[i + 1]) for i in range(len(pts) - 1)]
    if t in ("LWPOLYLINE", "POLYLINE") and is_closed_poly(e, t) and len(pts) >= 3:
        if math.hypot(pts[-1][0] - pts[0][0], pts[-1][1] - pts[0][1]) > 1e-3:
            segs.append((pts[-1], pts[0]))
    return [s for s in segs if math.hypot(s[1][0] - s[0][0], s[1][1] - s[0][1]) > 10.0]


def entity_bbox(e, t):
    try:
        if t in ("LINE", "LWPOLYLINE", "POLYLINE"):
            pts = entity_pts(e)
            if pts:
                bx = [p[0] for p in pts]
                by = [p[1] for p in pts]
                return (min(bx), min(by), max(bx), max(by))
        elif t in ("CIRCLE", "ARC"):
            c = e.dxf.center
            r = float(e.dxf.radius)
            return (float(c[0]) - r, float(c[1]) - r, float(c[0]) + r, float(c[1]) + r)
        elif t in ("INSERT", "TEXT", "MTEXT"):
            p = e.dxf.insert
            return (float(p[0]), float(p[1]), float(p[0]), float(p[1]))
    except Exception:
        pass
    return None


def is_closed_poly(e, t):
    if t == "LWPOLYLINE":
        return bool(e.closed)
    if t == "POLYLINE":
        return bool(getattr(e, "is_closed", getattr(e, "closed", False)))
    return False


def extract_insert_attribs(e) -> dict[str, str]:
    out = {}
    try:
        for att in getattr(e, "attribs", []):
            tag = str(getattr(att.dxf, "tag", "") or "").strip()
            val = clean_text(str(getattr(att.dxf, "text", "") or ""))
            if tag and val:
                out[tag] = val
    except Exception:
        pass
    return out


def collect_wall_segments_levels(segs, wall_levels: Counter):
    for (x1, y1), (x2, y2) in segs:
        if abs(y1 - y2) < 1.0 and abs(x1 - x2) > 50:
            wall_levels[("H", round(y1, 0))] += 1
        elif abs(x1 - x2) < 1.0 and abs(y1 - y2) > 50:
            wall_levels[("V", round(x1, 0))] += 1


def _raycast_single(pt, segs, max_dist=15000.0):
    px, py = pt
    best = {"+x": None, "-x": None, "+y": None, "-y": None}
    for (x1, y1), (x2, y2) in segs:
        if (y1 - py) * (y2 - py) <= 0 and abs(y2 - y1) > 1e-6:
            t = (py - y1) / (y2 - y1)
            if 0.0 <= t <= 1.0:
                ix = x1 + t * (x2 - x1)
                dx = ix - px
                if 20.0 < dx <= max_dist and (best["+x"] is None or dx < best["+x"]):
                    best["+x"] = dx
                elif -max_dist <= dx < -20.0 and (best["-x"] is None or -dx < best["-x"]):
                    best["-x"] = -dx
        if (x1 - px) * (x2 - px) <= 0 and abs(x2 - x1) > 1e-6:
            t = (px - x1) / (x2 - x1)
            if 0.0 <= t <= 1.0:
                iy = y1 + t * (y2 - y1)
                dy = iy - py
                if 20.0 < dy <= max_dist and (best["+y"] is None or dy < best["+y"]):
                    best["+y"] = dy
                elif -max_dist <= dy < -20.0 and (best["-y"] is None or -dy < best["-y"]):
                    best["-y"] = -dy
    return best


def _raycast_orthogonal(pt, segs, max_dist=15000.0):
    """四向正交射线投射；若中心射线正对门洞缺口，自动偏移多条并行射线取最近墙面。"""
    px, py = pt
    best = _raycast_single(pt, segs, max_dist)
    for off in (-200.0, 200.0, -450.0, 450.0):
        if best["+x"] is None or best["-x"] is None:
            r = _raycast_single((px, py + off), segs, max_dist)
            if best["+x"] is None and r["+x"] is not None:
                best["+x"] = r["+x"]
            if best["-x"] is None and r["-x"] is not None:
                best["-x"] = r["-x"]
        if best["+y"] is None or best["-y"] is None:
            r = _raycast_single((px + off, py), segs, max_dist)
            if best["+y"] is None and r["+y"] is not None:
                best["+y"] = r["+y"]
            if best["-y"] is None and r["-y"] is not None:
                best["-y"] = r["-y"]
    if all(v is not None for v in best.values()):
        w = best["+x"] + best["-x"]
        d = best["+y"] + best["-y"]
        return round(w, 0), round(d, 0), round((w * d) / 1e6, 2)
    return None


def _build_polygons(segs):
    if not segs or len(segs) > 4000:
        return []
    try:
        from shapely.geometry import LineString
        from shapely.ops import polygonize, unary_union
        merged = unary_union([LineString([a, b]) for a, b in segs])
        polys = [p for p in polygonize(merged) if 1e6 <= p.area <= 2e9]
        polys.sort(key=lambda p: p.area)
        return polys
    except Exception:
        return []


def measure_rooms_by_walls(space_tags, finished_segs, structural_segs):
    if not space_tags or (not finished_segs and not structural_segs):
        return []
    fin_polys = _build_polygons(finished_segs) if finished_segs else []
    str_polys = _build_polygons(structural_segs) if structural_segs else []
    try:
        from shapely.geometry import Point
        has_shapely = True
    except Exception:
        has_shapely = False

    results = []
    for st in space_tags[:80]:
        px, py = st["x"], st["y"]
        measured = None
        if has_shapely:
            pt = Point(px, py)
            for basis, polys in (("finished", fin_polys), ("structural", str_polys)):
                hit = next((p for p in polys if p.contains(pt)), None)
                if hit is not None:
                    minx, miny, maxx, maxy = hit.bounds
                    measured = {
                        "room": st["text"],
                        "label": st["label"],
                        "x": px,
                        "y": py,
                        "width_mm": round(maxx - minx, 0),
                        "depth_mm": round(maxy - miny, 0),
                        "area_m2": round(hit.area / 1e6, 2),
                        "basis": basis,
                        "method": "polygon",
                    }
                    break
        if measured is None:
            for basis, segs in (("finished", finished_segs), ("structural", structural_segs)):
                if not segs:
                    continue
                rc = _raycast_orthogonal((px, py), segs)
                if rc is not None:
                    w, d, area = rc
                    if 0.5 <= area <= 2000:
                        measured = {
                            "room": st["text"],
                            "label": st["label"],
                            "x": px,
                            "y": py,
                            "width_mm": w,
                            "depth_mm": d,
                            "area_m2": area,
                            "basis": basis,
                            "method": "raycast",
                        }
                        break
        if measured is not None:
            results.append(measured)
    return results


def _find_nearest_wall_gap(pt, segs, nominal_w, radius=2500.0):
    """在 pt 附近寻找同轴墙端对之间的门洞开口距离（优先靠近 nominal_w）。"""
    px, py = pt
    eps = [((a[0], a[1]), (b[0], b[1])) for a, b in segs]
    # 收集水平与垂直线段的端点
    h_segs = []
    v_segs = []
    for (x1, y1), (x2, y2) in eps:
        if abs(y1 - y2) < 5.0 and abs(x2 - x1) > 80.0:
            if abs((y1 + y2) / 2 - py) <= radius:
                h_segs.append((min(x1, x2), max(x1, x2), (y1 + y2) / 2))
        elif abs(x1 - x2) < 5.0 and abs(y2 - y1) > 80.0:
            if abs((x1 + x2) / 2 - px) <= radius:
                v_segs.append((min(y1, y2), max(y1, y2), (x1 + x2) / 2))

    best = None
    best_score = 1e18
    # 水平方向洞口：两条近共线水平线段，中间留空
    for i in range(len(h_segs)):
        a1, a2, ay = h_segs[i]
        for j in range(i + 1, len(h_segs)):
            b1, b2, by = h_segs[j]
            if abs(ay - by) > 30.0:
                continue
            left_end, right_start = (a2, b1) if a2 <= b1 else (b2, a1)
            gap = right_start - left_end
            if not (450.0 <= gap <= 4500.0):
                continue
            mid_x = (left_end + right_start) / 2.0
            mid_y = (ay + by) / 2.0
            dist = math.hypot(mid_x - px, mid_y - py)
            if dist > radius:
                continue
            score = dist + abs(gap - nominal_w) * 1.5
            if score < best_score:
                best_score = score
                best = round(gap, 0)

    # 垂直方向洞口
    for i in range(len(v_segs)):
        a1, a2, ax = v_segs[i]
        for j in range(i + 1, len(v_segs)):
            b1, b2, bx = v_segs[j]
            if abs(ax - bx) > 30.0:
                continue
            bot_end, top_start = (a2, b1) if a2 <= b1 else (b2, a1)
            gap = top_start - bot_end
            if not (450.0 <= gap <= 4500.0):
                continue
            mid_x = (ax + bx) / 2.0
            mid_y = (bot_end + top_start) / 2.0
            dist = math.hypot(mid_x - px, mid_y - py)
            if dist > radius:
                continue
            score = dist + abs(gap - nominal_w) * 1.5
            if score < best_score:
                best_score = score
                best = round(gap, 0)
    return best


def pair_door_openings(dw_decoded, finished_segs, structural_segs, dim_anchors):
    out = []
    for d in dw_decoded:
        if d["code"] in ("C", "TLC", "BYC", "LC", "PC"):
            continue
        nom_w = float(d["width_mm"])
        for smp in d.get("samples", [])[:4]:
            pt = (float(smp["x"]), float(smp["y"]))
            fin_gap = _find_nearest_wall_gap(pt, finished_segs, nom_w) if finished_segs else None
            str_gap = _find_nearest_wall_gap(pt, structural_segs, nom_w) if structural_segs else None
            # 寻找 1500mm 内量测值接近标称宽度的标注
            near_dim = None
            near_score = 1e18
            for dm in dim_anchors:
                dist = math.hypot(dm["x"] - pt[0], dm["y"] - pt[1])
                if dist > 1800.0 or not (450.0 <= dm["val"] <= 4500.0):
                    continue
                sc = dist + abs(dm["val"] - nom_w) * 1.2
                if sc < near_score:
                    near_score = sc
                    near_dim = round(dm["val"], 0)
            delta = round(nom_w - fin_gap, 0) if fin_gap is not None else None
            if delta is None:
                status = "no_finished_gap"
            elif 0 <= delta <= 160:
                status = "normal_finish_allowance"
            else:
                status = "review_needed"
            out.append({
                "tag": d["tag"],
                "nominal_width_mm": int(nom_w),
                "finished_gap_mm": int(fin_gap) if fin_gap is not None else None,
                "structural_gap_mm": int(str_gap) if str_gap is not None else None,
                "nearby_dim_mm": int(near_dim) if near_dim is not None else None,
                "delta_mm": int(delta) if delta is not None else None,
                "status": status,
                "at": [round(pt[0], 0), round(pt[1], 0)],
            })
    return out[:100]


def measure_evac_door_pairs(dw_decoded):
    pts = []
    for d in dw_decoded:
        if d["code"] not in ("FM", "DYM"):
            continue
        for smp in d.get("samples", []):
            pts.append({"tag": d["tag"], "x": float(smp["x"]), "y": float(smp["y"])})
    pairs = []
    for i in range(len(pts)):
        for j in range(i + 1, len(pts)):
            dist = math.hypot(pts[i]["x"] - pts[j]["x"], pts[i]["y"] - pts[j]["y"])
            if 200.0 <= dist <= 12000.0:
                pairs.append({
                    "a": pts[i]["tag"],
                    "b": pts[j]["tag"],
                    "dist_mm": round(dist, 0),
                    "dist_m": round(dist / 1000.0, 2),
                    "lt_5m": dist < 5000.0,
                })
    pairs.sort(key=lambda x: x["dist_mm"])
    return pairs[:50]


def main(argv=None):
    import ezdxf

    ap = argparse.ArgumentParser(description="One-command DXF drawing digest & semantic analysis")
    ap.add_argument("dxf")
    ap.add_argument("-o", "--out", default=None)
    ap.add_argument("--json", dest="json_out", default=None)
    ap.add_argument("--top", type=int, default=40)
    args = ap.parse_args(argv)

    src = Path(args.dxf)
    doc = ezdxf.readfile(str(src))
    msp = doc.modelspace()
    units = NUM_UNITS.get(int(doc.header.get("$INSUNITS", 0) or 0), "unitless")

    counts = Counter()
    layers = Counter()
    logical_layers = Counter()
    texts = []
    rooms = []
    inserts = Counter()
    dw_names = Counter()
    dim_styles = Counter()
    dim_vals = []
    dim_anchors = []
    wall_levels = Counter()
    finished_segs = []
    structural_segs = []
    insert_samples = []
    titleblocks = []
    space_tags = []
    dw_decoded_map = {}

    def ingest_geom(e, lay):
        segs = entity_segments(e)
        if not segs:
            return
        if FINISHED_LAYER.search(lay):
            if len(finished_segs) < 5000:
                finished_segs.extend(segs)
            collect_wall_segments_levels(segs, wall_levels)
        elif WALL_LAYER.search(lay):
            if len(structural_segs) < 5000:
                structural_segs.extend(segs)
            collect_wall_segments_levels(segs, wall_levels)

    xs, ys = [], []
    for e in msp:
        t = e.dxftype()
        counts[t] += 1
        lay = getattr(e.dxf, "layer", "0")
        layers[lay] += 1
        logical_layers[normalize_layer_name(lay)] += 1

        if t == "TEXT":
            txt = clean_text(e.dxf.text)
            texts.append({
                "t": txt, "layer": lay,
                "x": round(float(e.dxf.insert[0]), 1), "y": round(float(e.dxf.insert[1]), 1),
            })
        elif t == "MTEXT":
            txt = clean_text(e.text)
            texts.append({
                "t": txt, "layer": lay,
                "x": round(float(e.dxf.insert[0]), 1), "y": round(float(e.dxf.insert[1]), 1),
            })
        elif t in ("LWPOLYLINE", "POLYLINE"):
            ingest_geom(e, lay)
            if is_closed_poly(e, t):
                pts = entity_pts(e)
                if len(pts) >= 3:
                    area = poly_area(pts)
                    if area > 1e6:
                        bx = [p[0] for p in pts]
                        by = [p[1] for p in pts]
                        w = max(bx) - min(bx)
                        h = max(by) - min(by)
                        rooms.append({
                            "layer": lay, "area_m2": round(area / 1e6, 2),
                            "w": round(w, 0), "h": round(h, 0),
                            "x": round(min(bx), 0), "y": round(min(by), 0),
                            "pts": len(pts),
                        })
        elif t == "LINE":
            ingest_geom(e, lay)
        elif t == "INSERT":
            name = e.dxf.name
            inserts[name] += 1
            if WALL_LAYER.search(lay) or WALL_LAYER.search(name):
                try:
                    for ve in e.virtual_entities():
                        if ve.dxftype() in ("LINE", "LWPOLYLINE", "POLYLINE"):
                            vlay = getattr(ve.dxf, "layer", lay)
                            if vlay == "0":
                                vlay = lay
                            ingest_geom(ve, vlay)
                except Exception:
                    pass
            if DOOR_WIN.search(name):
                dw_names[name] += 1
                if len(insert_samples) < 300:
                    insert_samples.append({
                        "name": name, "layer": lay,
                        "x": round(float(e.dxf.insert[0]), 0), "y": round(float(e.dxf.insert[1]), 0),
                        "rot": round(float(e.dxf.rotation), 1),
                    })
                for dec in decode_door_window_tag(name):
                    rec = dw_decoded_map.setdefault(dec["tag"], {**dec, "count": 0, "sources": set(), "samples": []})
                    rec["count"] += 1
                    rec["sources"].add("block")
                    if len(rec["samples"]) < 8:
                        rec["samples"].append({"x": round(float(e.dxf.insert[0]), 0), "y": round(float(e.dxf.insert[1]), 0)})
            atts = extract_insert_attribs(e)
            if atts and (TITLEBLOCK_HINT_RE.search(name) or any(k in "".join(atts.keys()).upper() for k in ("TITLE", "SHEET", "SCALE", "图名", "图号", "比例"))):
                titleblocks.append({
                    "space": "Model",
                    "block": name,
                    "layer": lay,
                    "attribs": atts,
                })
        elif t == "DIMENSION":
            try:
                m = e.get_measurement()
                if isinstance(m, (int, float)):
                    mv = float(m)
                    dim_vals.append(mv)
                    mp = getattr(e.dxf, "text_midpoint", None) or getattr(e.dxf, "defpoint", None)
                    if mp is not None and len(dim_anchors) < 2000:
                        dim_anchors.append({"x": float(mp[0]), "y": float(mp[1]), "val": mv})
            except Exception:
                pass
            st = getattr(e.dxf, "dimstyle", "") or ""
            dim_styles[(st, lay)] += 1

        bb = entity_bbox(e, t)
        if bb:
            xs.extend((bb[0], bb[2]))
            ys.extend((bb[1], bb[3]))

    layouts = []
    for lo in doc.layouts:
        if lo.name.lower() == "model":
            continue
        vp_cnt = 0
        frame_cnt = 0
        for e in lo:
            et = e.dxftype()
            if et == "VIEWPORT":
                vp_cnt += 1
            elif et == "INSERT":
                bname = e.dxf.name
                if re.search(r"A[0-4]|图框|frame", bname, re.I):
                    frame_cnt += 1
                atts = extract_insert_attribs(e)
                if atts and (TITLEBLOCK_HINT_RE.search(bname) or any(k in "".join(atts.keys()).upper() for k in ("TITLE", "SHEET", "SCALE", "图名", "图号", "比例", "PROJECT", "项目"))):
                    titleblocks.append({
                        "space": lo.name,
                        "block": bname,
                        "layer": getattr(e.dxf, "layer", "0"),
                        "attribs": atts,
                    })
        layouts.append({"name": lo.name, "entities": len(lo), "viewports": vp_cnt, "frames": frame_cnt})

    seen = Counter()
    texts_positioned = []
    for d in texts:
        t = d["t"]
        if not t or NUM_ONLY.match(t):
            continue
        if DIM_LAYER.search(d["layer"]) and len(t) <= 8:
            continue
        if not TEXT_KEEP.search(t):
            continue
        seen[t] += 1
        if len(texts_positioned) < 2000:
            texts_positioned.append(d)
        if len(t) <= 20:
            ms = SPACE_TAG_RE.search(t)
            if ms and len(space_tags) < 300:
                space_tags.append({"label": ms.group(0), "text": t, "layer": d["layer"], "x": d["x"], "y": d["y"]})
        for dec in decode_door_window_tag(t):
            rec = dw_decoded_map.setdefault(dec["tag"], {**dec, "count": 0, "sources": set(), "samples": []})
            rec["count"] += 1
            rec["sources"].add("text")
            if len(rec["samples"]) < 8:
                rec["samples"].append({"x": d["x"], "y": d["y"]})

    tag_list = [{"t": k, "n": v} for k, v in seen.most_common()]
    dw_decoded = sorted(
        (
            {
                "tag": v["tag"],
                "code": v["code"],
                "kind": v["kind"],
                "fire_grade": v["fire_grade"],
                "width_mm": v["width_mm"],
                "height_mm": v["height_mm"],
                "count": v["count"],
                "sources": sorted(v["sources"]),
                "samples": v["samples"],
            }
            for v in dw_decoded_map.values()
        ),
        key=lambda x: (-x["count"], x["tag"]),
    )
    wall_levels_top = [{"axis": k[0], "coord": k[1], "count": v} for k, v in wall_levels.most_common(60)]

    # 语义计算：开放墙围合房间净尺寸、门洞三方配对、疏散门间距
    room_measurements = measure_rooms_by_walls(space_tags, finished_segs, structural_segs)
    door_triple_check = pair_door_openings(dw_decoded, finished_segs, structural_segs, dim_anchors)
    evac_door_distances = measure_evac_door_pairs(dw_decoded)

    uniq = {}
    for r in rooms:
        key = (r["layer"], round(r["x"], -1), round(r["y"], -1), round(r["w"], -1), round(r["h"], -1))
        if key not in uniq:
            uniq[key] = r
    rooms_u = sorted(uniq.values(), key=lambda r: -r["area_m2"])

    out = {
        "file": str(src), "dxfversion": doc.dxfversion, "units": units,
        "entities": len(msp), "types": dict(counts.most_common()),
        "layers": dict(layers.most_common(80)),
        "logical_layers": dict(logical_layers.most_common(80)),
        "layer_total": len(layers),
        "extents_guess": [round(min(xs), 0), round(min(ys), 0), round(max(xs), 0), round(max(ys), 0)] if xs else None,
        "rooms": rooms_u[:400],
        "room_measurements": room_measurements[:100],
        "space_tags": space_tags[:300],
        "texts_keep": tag_list[:1500],
        "texts_positioned": texts_positioned,
        "inserts": dict(inserts.most_common(200)),
        "door_windows": dict(dw_names.most_common(150)),
        "door_window_samples": insert_samples[:300],
        "door_window_decoded": dw_decoded[:200],
        "door_triple_check": door_triple_check,
        "evac_door_distances": evac_door_distances,
        "wall_levels_top": wall_levels_top,
        "layouts": layouts,
        "titleblocks": titleblocks[:60],
        "dims": {
            "by_style_layer": {f"{k[0]}|{k[1]}": v for k, v in dim_styles.most_common(60)},
            "values_min": round(min(dim_vals), 1) if dim_vals else None,
            "values_max": round(max(dim_vals), 1) if dim_vals else None,
            "count": len(dim_vals),
        },
    }

    json_out = Path(args.json_out) if args.json_out else (Path(args.out).with_suffix(".json") if args.out else src.with_suffix(".digest.json"))
    if json_out.parent and not json_out.parent.exists():
        json_out.parent.mkdir(parents=True, exist_ok=True)
    json_out.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")

    L = []
    L.append(f"# DXF digest: {src.name}")
    L.append(f"- version {doc.dxfversion} | units {units} | modelspace {len(msp)} entities | layers {len(layers)} (logical {len(logical_layers)})")
    if out["extents_guess"]:
        b = out["extents_guess"]
        L.append(f"- extent guess x {b[0]}..{b[2]} y {b[1]}..{b[3]} ({b[2]-b[0]:.0f} x {b[3]-b[1]:.0f})")
    L.append("- types: " + ", ".join(f"{k} {v}" for k, v in counts.most_common(12)))
    L.append("- top layers: " + "; ".join(f"{k} {v}" for k, v in layers.most_common(min(args.top, 25))))
    L.append("")
    L.append(f"## Closed polyline rooms / outlines (area > 1 m2): {len(rooms_u)} unique")
    for r in rooms_u[:min(args.top, 60)]:
        L.append(f"- {r['area_m2']} m2 | {r['w']:.0f} x {r['h']:.0f} | at ({r['x']:.0f},{r['y']:.0f}) | {r['layer']}")
    L.append("")
    if room_measurements:
        L.append(f"## Semantic room measurements (wall-enclosed): {len(room_measurements)}")
        for rm in room_measurements[:min(args.top, 40)]:
            L.append(f"- {rm['room']} | {rm['width_mm']:.0f} x {rm['depth_mm']:.0f} mm ({rm['area_m2']} m2) | {rm['basis']}/{rm['method']}")
        L.append("")
    if space_tags:
        L.append(f"## Space / public-area tags: {len(space_tags)}")
        for s in space_tags[:min(args.top, 50)]:
            L.append(f"- {s['text']} ({s['label']}) | at ({s['x']:.0f},{s['y']:.0f}) | {s['layer']}")
        L.append("")
    if dw_decoded:
        L.append(f"## Door / window tags decoded (structural dm -> mm): {len(dw_decoded)} unique")
        for d in dw_decoded[:min(args.top, 50)]:
            g = f"{d['fire_grade']}级" if d["fire_grade"] else ""
            L.append(f"- {d['tag']} ({g}{d['kind']}) = {d['width_mm']} x {d['height_mm']} mm | x{d['count']} ({','.join(d['sources'])})")
        L.append("")
    if door_triple_check:
        L.append(f"## Door opening triple-check: {len(door_triple_check)}")
        for tc in door_triple_check[:min(args.top, 30)]:
            L.append(
                f"- {tc['tag']} | nominal={tc['nominal_width_mm']} | finished={tc['finished_gap_mm']} "
                f"| structural={tc['structural_gap_mm']} | dim={tc['nearby_dim_mm']} | delta={tc['delta_mm']} | {tc['status']}"
            )
        L.append("")
    if evac_door_distances:
        L.append(f"## Evacuation door pairwise distances (<12m): {len(evac_door_distances)}")
        for ep in evac_door_distances[:20]:
            flag = " [LT_5M]" if ep["lt_5m"] else ""
            L.append(f"- {ep['a']} <-> {ep['b']}: {ep['dist_mm']:.0f} mm ({ep['dist_m']} m){flag}")
        L.append("")
    L.append(f"## Door / window / tagged blocks: {len(dw_names)} names, {sum(dw_names.values())} inserts")
    for k, v in dw_names.most_common(min(args.top, 50)):
        L.append(f"- {k} x{v}")
    L.append("")
    if layouts or titleblocks:
        L.append(f"## Layouts ({len(layouts)}) & titleblocks ({len(titleblocks)})")
        for lo in layouts[:20]:
            L.append(f"- Layout `{lo['name']}` | ents {lo['entities']} | viewports {lo['viewports']} | frames {lo['frames']}")
        for tb in titleblocks[:10]:
            pairs = ", ".join(f"{k}={v}" for k, v in list(tb["attribs"].items())[:8])
            L.append(f"- Titleblock [{tb['space']}] `{tb['block']}`: {pairs}")
        L.append("")
    L.append(f"## TEXT / MTEXT kept ({len(seen)} unique, top {min(args.top, 80)}):")
    for t in tag_list[:min(args.top, 80)]:
        L.append(f"- {t['t']} x{t['n']}")
    L.append("")
    L.append(f"## DIMENSION: {out['dims']['count']} measured | range {out['dims']['values_min']}..{out['dims']['values_max']}")
    for k, v in dim_styles.most_common(min(args.top, 20)):
        L.append(f"- {k[0]} | {k[1]} | x{v}")
    L.append("")
    L.append(f"JSON: {json_out}")

    text = "\n".join(L)
    if args.out:
        out_md = Path(args.out)
        if out_md.parent and not out_md.parent.exists():
            out_md.parent.mkdir(parents=True, exist_ok=True)
        out_md.write_text(text, encoding="utf-8")
    print(text[:12000])
    return 0


if __name__ == "__main__":
    sys.exit(main())
