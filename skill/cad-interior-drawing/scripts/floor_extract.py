# -*- coding: utf-8 -*-
"""floor_extract.py -- 从平面系统图底图 DXF 自动提取地面铺装图需要的几何。

输出 floor_extract.json：
  vp        : 地面铺装图视口（纸面中心/纸面尺寸/模型视图中心/模型范围/比例 p2m）
  region    : 模型坐标范围 [x0,y0,x1,y1]（= 视口视图范围）
  labels    : 房间名文字位置 {name: [x, y]}（取 FF-TXT 图层房间名）
  groups    : 房间连通组 {gid: {names:[...], poly:{ext,holes}, clip:{ext,holes}, finished:bool}}
  openings  : 墙线缺口（门洞/窗洞/大开口）[{ori,x0,x1,y0,y1,len}]
  drains    : 地漏/给排水点 [{layer,name,xy,rot,cls}]
  fd_polys  : FD-FINISHED-完成面 拼出的闭合轮廓（模型坐标）

用法：
  python floor_extract.py --dxf <底图.dxf> --out floor_extract.json [--work <目录>]
                          [--layout 布局1] [--title-kw 地面铺设图] [--label-layer FF-TXT]
                          [--res 5.0] [--max-gap 3600]

依赖：ezdxf、numpy、Pillow、scipy、shapely（与 build_floor 相同环境）。
"""
import argparse, json, math, os, sys

import ezdxf
import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage
from shapely.geometry import Polygon, box, MultiPolygon, LineString, GeometryCollection, Point
from shapely.ops import unary_union, polygonize

# ---------------------------------------------------------------- helpers
ROOM_NAME_KEYS = ("客厅", "餐厅", "厨房", "主卧", "次卧", "书房", "主卫", "公卫", "玄关",
                  "开敞阳台", "阳台", "走廊", "过道", "衣帽间", "储物间", "设备平台", "空中花园", "飘窗")


def is_wall_layer(n):
    """墙体/门窗图层判断（与 05.127 extract_rooms 一致，门块当作墙闭合门洞）。"""
    n = (n or "").upper()
    if n.startswith("WINDOW_TEXT") or "门窗编号" in n or n == "BS-WINDOW-CW-窗体":
        return False
    keys = ("WALL", "WINDOW", "WIND", "WZ-奇", "幕", "DOOR", "DOR", "DS-DOORS", "窗", "门",
            "TCHSYS", "WINLIB", "GLAZ")
    if any(k.upper() in n for k in keys):
        return True
    if n in ("FF-FLOOR-平面地面线", "FF-FLOOR-飘窗", "BS-WALL-新建墙体", "EVTR", "LVTRY"):
        return True
    return False


def find_ground_vp(doc, layout_name, title_kw):
    """地面铺装图视口：布局里含 title_kw 的 MTEXT/TEXT 最近的 VIEWPORT（id>1）。"""
    ps = doc.layouts.get(layout_name)
    if ps is None:
        raise SystemExit("找不到布局 " + layout_name)
    title_pt = None
    for e in ps.query("MTEXT TEXT"):
        t = e.dxf.get("text", "") if e.dxftype() == "MTEXT" else e.dxf.get("text", "")
        if title_kw and title_kw in (t or ""):
            title_pt = e.dxf.insert
            break
    vps = [v for v in ps.query("VIEWPORT") if v.dxf.id > 1]
    if not vps:
        raise SystemExit("布局里没有 VIEWPORT")
    if title_pt is not None:
        vp = min(vps, key=lambda v: (v.dxf.center.x - title_pt.x) ** 2 + (v.dxf.center.y - title_pt.y) ** 2)
    else:
        vp = max(vps, key=lambda v: v.dxf.id)
    return ps, vp


def snap_interval_dict(segs, tol=0.6):
    """轴对齐线段 → {coord: [(lo, hi), ...]}（竖线 key=x，横线 key=y）。
    坐标按 tol 聚类（CAD 里常有 0.1mm 抖动，如 -93428.7 与 -93428.8 实为同一条线），
    聚类键取该簇内出现次数最多的坐标。"""
    raw_v, raw_h = [], []
    for (x1, y1), (x2, y2) in segs:
        if abs(x1 - x2) <= tol and abs(y1 - y2) > tol:
            raw_v.append((round(x1, 1), min(y1, y2), max(y1, y2)))
        elif abs(y1 - y2) <= tol and abs(x1 - x2) > tol:
            raw_h.append((round(y1, 1), min(x1, x2), max(x1, x2)))

    def cluster(raw):
        raw.sort()
        groups = []
        for k, lo, hi in raw:
            if groups and k - groups[-1][-1][0] <= tol:
                groups[-1].append((k, lo, hi))
            else:
                groups.append([(k, lo, hi)])
        d = {}
        for g in groups:
            cnt = {}
            for k, _, _ in g:
                cnt[k] = cnt.get(k, 0) + 1
            key = max(cnt.items(), key=lambda kv: (kv[1], -kv[0]))[0]
            for _, lo, hi in g:
                d.setdefault(key, []).append((lo, hi))
        return d

    dv, dh = cluster(raw_v), cluster(raw_h)

    # 端点吸附到垂直方向的聚类键（否则 0.1mm 抖动会让横竖线端点差 0.04mm，polygonize 闭不上）
    def snap_ends(d, keys):
        keys = sorted(keys)
        out = {}
        for k, iv in d.items():
            ni = []
            for lo, hi in iv:
                nlo = min(keys, key=lambda q: abs(q - lo)) if keys else round(lo, 1)
                nhi = min(keys, key=lambda q: abs(q - hi)) if keys else round(hi, 1)
                nlo = nlo if abs(nlo - lo) <= tol else round(lo, 1)
                nhi = nhi if abs(nhi - hi) <= tol else round(hi, 1)
                ni.append((nlo, nhi))
            out[k] = ni
        return out

    dv = snap_ends(dv, dh.keys())
    dh = snap_ends(dh, dv.keys())
    return dv, dh


def merge_intervals(iv):
    out = []
    for a, b in sorted(iv):
        if out and a <= out[-1][1] + 1.0:
            out[-1] = (out[-1][0], max(out[-1][1], b))
        else:
            out.append((a, b))
    return out


def gaps_from_dict(d, max_gap, min_gap=60.0, min_side=0.0):
    """沿同一条坐标线找缺口（门洞/窗洞/大开口）。返回 [(coord, g0, g1, len)]。
    min_side：缺口两侧的线段至少一侧长度 ≥ min_side（用于排除 30mm 完成面 tick 之间的假缺口）。"""
    out = []
    for k, iv in d.items():
        m = merge_intervals(iv)
        for (a0, a1), (b0, b1) in zip(m, m[1:]):
            g = b0 - a1
            if min_side and max(a1 - a0, b1 - b0) < min_side:
                continue
            if min_gap < g <= max_gap:
                out.append((k, a1, b0, g))
    return out


def paired_gaps(d, max_gap, min_gap=500.0, max_thick=300.0, tol=80.0):
    """只保留「成对」缺口：同向两条平行墙线（间距 60..max_thick）上有同一段缺口（起止 ±tol）——
    这是墙体被门/窗/推拉门打断的签名；单条线上的缺口（转角缺口、开放通道）不封。
    每段缺口只与最近的那条平行线配对（避免多线互配爆炸）。返回 [(k1, k2, a, b, g)]。"""
    gaps = gaps_from_dict(d, max_gap, min_gap)
    by_k = {}
    for k, a, b, g in gaps:
        by_k.setdefault(k, []).append((a, b, g))
    out = []
    seen = set()
    ks = sorted(by_k)
    for k1 in ks:
        for a1, b1, g1 in by_k[k1]:
            cands = []
            for k2 in ks:
                if k2 == k1:
                    continue
                dk = abs(k2 - k1)
                if dk < 60.0 or dk > max_thick:
                    continue
                for a2, b2, g2 in by_k[k2]:
                    if abs(a1 - a2) <= tol and abs(b1 - b2) <= tol:
                        cands.append((dk, k2, a2, b2))
            if not cands:
                continue
            cands.sort()
            dk, k2, a2, b2 = cands[0]
            ka, kb = min(k1, k2), max(k1, k2)
            key = (ka, kb, round((a1 + a2) / 2, 1), round((b1 + b2) / 2, 1))
            if key in seen:
                continue
            seen.add(key)
            out.append((ka, kb, round((a1 + a2) / 2, 1), round((b1 + b2) / 2, 1),
                        round((g1 + g2) / 2, 1)))
    return out


def end_gaps(d, perp, max_gap, min_gap=500.0, max_thick=300.0, tol=80.0, min_len=250.0):
    """墙端门洞候选：两条平行墙线同时在同一坐标处终止（门洞一侧无墙段），端头墙段长度
    ≥ min_len，且垂直方向最近的交叉墙线在 min_gap..max_gap 内并覆盖两线——如公卫门
    （x=503238.6/503338.6 都止于 y=-95828.7，对面是 y=-94708.7 的横墙）。
    注意：这只是候选，main 里用「能否把混在一起的两个房间分开」验证后才真正封。"""
    out = []
    seen = set()
    ks = sorted(d)
    for k1 in ks:
        iv1 = merge_intervals(d[k1])
        if not iv1:
            continue
        for k2 in ks:
            if k2 <= k1:
                continue
            dk = k2 - k1
            if dk < 60.0 or dk > max_thick:
                continue
            iv2 = merge_intervals(d[k2])
            if not iv2:
                continue
            # 只在「两线同时终止的端头」找：top 端 / bottom 端
            for end in ("top", "bottom"):
                e1 = iv1[-1][1] if end == "top" else iv1[0][0]
                e2 = iv2[-1][1] if end == "top" else iv2[0][0]
                if abs(e1 - e2) > tol:
                    continue
                l1 = iv1[-1][1] - iv1[-1][0] if end == "top" else iv1[0][1] - iv1[0][0]
                l2 = iv2[-1][1] - iv2[-1][0] if end == "top" else iv2[0][1] - iv2[0][0]
                if l1 < min_len or l2 < min_len:
                    continue
                # 端头外侧不能再有该线的延续
                if end == "top" and any(lo > e1 + tol for lo, hi in iv1 + iv2):
                    continue
                if end == "bottom" and any(hi < e1 - tol for lo, hi in iv1 + iv2):
                    continue
                # 垂直墙线中找最近的、覆盖 [k1,k2] 的线
                best = None
                for pk in sorted(perp):
                    if end == "top":
                        gap = pk - e1
                    else:
                        gap = e1 - pk
                    if gap < min_gap or gap > max_gap:
                        continue
                    cov = any(lo - tol <= k1 and hi + tol >= k2 for lo, hi in merge_intervals(perp[pk]))
                    if not cov:
                        continue
                    if best is None or gap < best[0]:
                        best = (gap, pk)
                if best is None:
                    continue
                gap, pk = best
                a, b = (e1, pk) if end == "top" else (pk, e1)
                key = (round(k1, 1), round(k2, 1), round(a, 1), round(b, 1))
                if key in seen:
                    continue
                seen.add(key)
                out.append((round(k1, 1), round(k2, 1), round(a, 1), round(b, 1), round(gap, 1)))
    return out


def mask_polys(mask, x0, y1, RES):
    """布尔栅格 → shapely 多边形（行游程 → box 并集）。"""
    boxes = []
    for j in np.where(mask.any(axis=1))[0]:
        row = mask[j]
        d = np.diff(np.concatenate(([0], row.astype(np.int8), [0])))
        starts = np.where(d == 1)[0]
        ends = np.where(d == -1)[0]
        for i0, i1 in zip(starts, ends):
            xa = x0 + RES * i0 - RES / 2
            xb = x0 + RES * i1 - RES / 2
            ya = y1 - RES * j - RES / 2
            yb = y1 - RES * j + RES / 2
            boxes.append(box(xa, ya, xb, yb))
    if not boxes:
        return None
    return unary_union(boxes)


def geom_to_poly(geom, min_area=0.05):
    """统一成单个最大 Polygon；面积小于 min_area 的部分丢掉。"""
    if geom is None or geom.is_empty:
        return None
    parts = []
    if isinstance(geom, Polygon):
        parts = [geom]
    elif isinstance(geom, MultiPolygon):
        parts = list(geom.geoms)
    elif isinstance(geom, GeometryCollection):
        parts = [g for g in geom.geoms if isinstance(g, Polygon)]
    parts = [p for p in parts if p.area >= min_area]
    if not parts:
        return None
    return max(parts, key=lambda p: p.area)


def poly_to_json(pg):
    ext = [[round(x, 1), round(y, 1)] for x, y in pg.exterior.coords]
    holes = [[[round(x, 1), round(y, 1)] for x, y in r.coords]
             for r in pg.interiors if Polygon(r).area > 0.05]
    return {"ext": ext, "holes": holes, "area": round(pg.area / 1e6, 3)}


def convex_corners(pg):
    """外环凸角顶点（阳角，内角 < 180°），多边形先归一化为 CCW。"""
    if pg.exterior.is_ccw is False:
        pg = pg.reverse()
    co = list(pg.exterior.coords)[:-1]
    out = []
    n = len(co)
    for i in range(n):
        x0, y0 = co[i - 1]; x1, y1 = co[i]; x2, y2 = co[(i + 1) % n]
        cr = (x1 - x0) * (y2 - y1) - (y1 - y0) * (x2 - x1)
        if cr > 1e-6:
            out.append((round(x1, 1), round(y1, 1)))
    return out


def corner_cuts(pg, c, tile):
    """起铺点 c 按 tile(px,py) 铺排时，四边最靠墙的切砖尺寸 [左,右,下,上]（整砖=满砖尺寸）。"""
    cx, cy = c; px, py = tile
    minx, miny, maxx, maxy = pg.bounds
    def cut(diff, p):
        r = diff % p
        return p if r < 0.5 else r
    return [cut(cx - minx, px), cut(maxx - cx, px), cut(cy - miny, py), cut(maxy - cy, py)]


def pick_tile_start(pg, tile, doors=None, max_shift=500.0, finished=False):
    """自动选起铺点：
    - 有完成面的空间（厨卫）：门洞所在墙线延长线上、非门洞端点的完成面角点，取最小 (x,y)；
      即「最靠近门一侧短墙体的完成面交点」。
    - 无完成面的开放空间（客厅等）：凸角（阳角）里选四边切砖最小值最大的；再按门洞墙线
      做 ≤500mm 的对齐（避免门洞边出现 <1/3 砖的窄条）。返回 (x, y, cuts, kind)。"""
    doors = doors or []
    minx, miny, maxx, maxy = pg.bounds
    # 只考虑本房间附近的墙线（门洞中点距多边形 ≤ 400mm），避免别的房间/格栅线干扰
    near_zone = pg.buffer(400.0)
    dsel = []
    for d_ in doors:
        if d_["ori"] == "h":
            mx, my = (d_["c"] + d_["e"]) / 2.0, (d_["a"] + d_["b"]) / 2.0
        else:
            mx, my = (d_["a"] + d_["b"]) / 2.0, (d_["c"] + d_["e"]) / 2.0
        if near_zone.contains(Point(mx, my)):
            dsel.append(d_)
    doors = dsel
    if finished:
        best = None
        for d_ in doors:
            ori = d_["ori"]
            if ori == "h":
                wall_v = d_["a"]; lo, hi = min(d_["c"], d_["e"]), max(d_["c"], d_["e"])
                for x, y in list(pg.exterior.coords):
                    if abs(y - wall_v) <= 0.5 and not (lo - 0.5 <= x <= hi + 0.5):
                        if minx - 0.5 <= x <= maxx + 0.5:
                            cand = (round(x, 1), round(y, 1))
                            if best is None or cand < best:
                                best = cand
            else:
                wall_v = d_["a"]; lo, hi = min(d_["c"], d_["e"]), max(d_["c"], d_["e"])
                for x, y in list(pg.exterior.coords):
                    if abs(x - wall_v) <= 0.5 and not (lo - 0.5 <= y <= hi + 0.5):
                        if miny - 0.5 <= y <= maxy + 0.5:
                            cand = (round(x, 1), round(y, 1))
                            if best is None or cand < best:
                                best = cand
        if best is not None:
            return best[0], best[1], corner_cuts(pg, best, tile), "yin"
    # 开放空间：凸角 + 切砖 ≥ 1/3
    cands = []
    for c in convex_corners(pg):
        cuts = corner_cuts(pg, c, tile)
        if min(cuts) >= tile[0] / 3.0 - 0.01:
            cands.append((min(cuts), c, cuts))
    if cands:
        cands.sort(key=lambda t: (-t[0], t[1][0], t[1][1]))
        best_c = cands[0][1]
    else:
        best_c = convex_corners(pg)[0] if convex_corners(pg) else (round(minx, 1), round(miny, 1))
    cx, cy = best_c
    # 门洞墙线对齐（≤500mm 内最近的门洞线，偏移 < tile/3 时把网格线对齐到门洞线）
    for axis, coord in (("y", cy), ("x", cx)):
        near = []
        for d_ in doors:
            for v in (d_["a"], d_["b"]):
                diff = abs(v - coord)
                if 0.5 < diff <= max_shift and diff < tile[1 if axis == "y" else 0] / 3.0:
                    near.append((diff, v))
        if near:
            near.sort()
            if axis == "y":
                cy = near[0][1]
            else:
                cx = near[0][1]
    return round(cx, 1), round(cy, 1), corner_cuts(pg, (cx, cy), tile), "yang"


def main():
    ap = argparse.ArgumentParser(description="地面铺装图底图几何提取")
    ap.add_argument("--dxf", required=True)
    ap.add_argument("--out", default="floor_extract.json")
    ap.add_argument("--work", default=None, help="中间文件（栅格图/lab.npy）输出目录，默认 = out 所在目录")
    ap.add_argument("--layout", default="布局1")
    ap.add_argument("--title-kw", default="地面铺设图")
    ap.add_argument("--label-layer", default="FF-TXT")
    ap.add_argument("--res", type=float, default=5.0)
    ap.add_argument("--max-gap", type=float, default=3600.0)
    ap.add_argument("--room-keys", default=",".join(ROOM_NAME_KEYS))
    args = ap.parse_args()

    work = args.work or os.path.dirname(os.path.abspath(args.out))
    os.makedirs(work, exist_ok=True)
    doc = ezdxf.readfile(args.dxf)
    msp = doc.modelspace()
    ps, vp = find_ground_vp(doc, args.layout, args.title_kw)
    p2m = vp.dxf.height / vp.dxf.view_height
    cx, cy = vp.dxf.center.x, vp.dxf.center.y
    vc = vp.dxf.view_center_point
    vw = vp.dxf.width / p2m
    vh = vp.dxf.height / p2m
    x0, x1 = vc.x - vw / 2, vc.x + vw / 2
    y0, y1 = vc.y - vh / 2, vc.y + vh / 2
    print(f"ground vp id={vp.dxf.id} paper center=({cx:.2f},{cy:.2f}) p2m={p2m} view=({vc.x:.1f},{vc.y:.1f}) {vw:.0f}x{vh:.0f}")

    # ---------- room labels (FF-TXT) ----------
    keys = [k.strip() for k in args.room_keys.split(",") if k.strip()]
    labels = {}
    for e in msp.query("TEXT MTEXT"):
        lay = e.dxf.layer or ""
        if args.label_layer not in lay:
            continue
        t = (e.dxf.text if e.dxftype() == "TEXT" else e.text) or ""
        t = t.strip()
        if t not in keys:
            continue
        p = e.dxf.insert
        if not (x0 <= p.x <= x1 and y0 <= p.y <= y1):
            continue
        # 同一名字多个文字 → 取离视口中心最近的
        d2 = (p.x - vc.x) ** 2 + (p.y - vc.y) ** 2
        if t not in labels or d2 < labels[t][2]:
            labels[t] = [round(p.x, 1), round(p.y, 1), d2]
    labels = {k: v[:2] for k, v in labels.items()}
    print("room labels", {k: v for k, v in labels.items()})
    if not labels:
        raise SystemExit("没有找到房间名文字（--label-layer " + args.label_layer + "）")

    # ---------- wall raster (same rule as extract_rooms) ----------
    RES = args.res
    rx0, ry0, rx1, ry1 = x0, y0, x1, y1
    W = int(round((rx1 - rx0) / RES)); H = int(round((ry1 - ry0) / RES))
    img = Image.new("L", (W, H), 0)
    dr = ImageDraw.Draw(img)

    def px(x, y):
        return ((x - rx0) / RES, (ry1 - y) / RES)

    def plot_line(a, b, w=2):
        dr.line([px(*a), px(*b)], fill=255, width=w)

    def plot_polyline(pts, w=2):
        if len(pts) >= 2:
            dr.line([px(x, y) for x, y in pts], fill=255, width=w, joint="curve")

    wall_segs = []
    blk_has_door = {}

    def has_door(nm):
        if nm in blk_has_door:
            return blk_has_door[nm]
        res = False
        try:
            blk = doc.blocks.get(nm)
        except Exception:
            blk = None
        if blk is not None:
            for e in blk:
                if e.dxftype() == "INSERT":
                    if has_door(e.dxf.name):
                        res = True; break
                elif e.dxf.layer in ("DS-Doors-门板", "DS-Doors-门套"):
                    res = True; break
        blk_has_door[nm] = res
        return res

    def collect(container, depth=0):
        inner = depth > 0
        for e in container:
            t = e.dxftype(); lay = e.dxf.layer
            if "门板" in lay:
                continue
            if not inner and (lay == "0" or lay.startswith("DS-Doors")):
                continue
            if t == "LINE":
                if is_wall_layer(lay) or (inner and lay == "0"):
                    s, t2 = e.dxf.start, e.dxf.end
                    if ((rx0 - 50 <= s.x <= rx1 + 50 and ry0 - 50 <= s.y <= ry1 + 50) or
                            (rx0 - 50 <= t2.x <= rx1 + 50 and ry0 - 50 <= t2.y <= ry1 + 50)):
                        plot_line((s.x, s.y), (t2.x, t2.y))
                        wall_segs.append(((s.x, s.y), (t2.x, t2.y)))
            elif t in ("LWPOLYLINE", "POLYLINE"):
                if is_wall_layer(lay) or (inner and lay == "0"):
                    if t == "LWPOLYLINE":
                        pts = [(q[0], q[1]) for q in e.get_points("xy")]; cl = e.closed
                    else:
                        pts = [(v.dxf.location.x, v.dxf.location.y) for v in e.vertices]; cl = e.is_closed
                    if any(rx0 <= q[0] <= rx1 and ry0 <= q[1] <= ry1 for q in pts):
                        if cl:
                            pts = pts + [pts[0]]
                        plot_polyline(pts)
                        for a, b in zip(pts, pts[1:]):
                            wall_segs.append((a, b))
            elif t in ("ARC", "CIRCLE"):
                if is_wall_layer(lay):
                    c = e.dxf.center
                    if rx0 - 50 <= c.x <= rx1 + 50 and ry0 - 50 <= c.y <= ry1 + 50:
                        r = e.dxf.radius
                        if t == "ARC":
                            a0, a1 = e.dxf.start_angle, e.dxf.end_angle
                        else:
                            a0, a1 = 0, 360
                        if a1 < a0:
                            a1 += 360
                        pts = [(c.x + r * math.cos(math.radians(a)), c.y + r * math.sin(math.radians(a)))
                               for a in np.linspace(a0, a1, max(8, int((a1 - a0) / 6) + 2))]
                        plot_polyline(pts)
            elif t == "INSERT":
                nm = e.dxf.name
                if "AVE_" in nm or "AR3_INFO" in nm or nm.startswith("$equip$") or nm == "*U43790":
                    continue
                if not (is_wall_layer(lay) or (lay == "0" and has_door(nm)) or lay == "DS-Doors-门套"):
                    continue
                if depth > 3:
                    continue
                p0 = e.dxf.insert
                if not (rx0 - 3000 <= p0.x <= rx1 + 3000 and ry0 - 3000 <= p0.y <= ry1 + 3000):
                    continue
                try:
                    ents = e.virtual_entities()
                except Exception:
                    continue
                collect(ents, depth + 1)

    collect(msp, 0)

    # ---------- auto close wall gaps (doors/windows/wide openings) ----------
    # 只封「成对缺口」（墙体被门/窗打断：两条平行墙线同一段缺口），不封单线缺口（开放通道）
    vs, hs = snap_interval_dict(wall_segs)
    pv = paired_gaps(vs, args.max_gap)
    ph = paired_gaps(hs, args.max_gap)
    ev = end_gaps(vs, hs, args.max_gap)
    eh = end_gaps(hs, vs, args.max_gap)
    openings = []
    doors = []

    def add_gap_v(c, draw=True):
        k1, k2, a, b, g = c
        if draw:
            plot_line((k1, a), (k1, b), 3)
            plot_line((k2, a), (k2, b), 3)
        openings.append({"ori": "v", "x0": round(min(k1, k2), 1), "x1": round(max(k1, k2), 1),
                         "y0": a, "y1": b, "len": g})
        doors.append({"ori": "v", "a": round(min(k1, k2), 1), "b": round(max(k1, k2), 1), "c": a, "e": b})

    def add_gap_h(c, draw=True):
        k1, k2, a, b, g = c
        if draw:
            plot_line((a, k1), (b, k1), 3)
            plot_line((a, k2), (b, k2), 3)
        openings.append({"ori": "h", "x0": a, "x1": b, "y0": round(min(k1, k2), 1),
                         "y1": round(max(k1, k2), 1), "len": g})
        doors.append({"ori": "h", "a": round(min(k1, k2), 1), "b": round(max(k1, k2), 1), "c": a, "e": b})

    for c in pv:
        add_gap_v(c)
    for c in ph:
        add_gap_h(c)
    # 单线缺口（墙只画了一条线、另一侧是开放空间/阳台/设备平台，如厨房→设备平台的 1800 门洞）：
    # 在墙上补一条线封上（墙上的门洞仍然分隔两侧空间）。
    _paired = [(round(c[0], 1), round(c[2], 1), round(c[3], 1)) for c in pv] + \
              [(round(c[0], 1), round(c[2], 1), round(c[3], 1)) for c in ph]
    _single = []
    for k, a, b, g in gaps_from_dict(vs, args.max_gap, 500.0):
        if (round(k, 1), round(a, 1), round(b, 1)) in _paired:
            continue
        plot_line((k, a), (k, b), 3)
        _single.append(("v", k, a, b, g))
        openings.append({"ori": "v", "x0": round(k, 1), "x1": round(k, 1), "y0": a, "y1": b, "len": g})
    for k, a, b, g in gaps_from_dict(hs, args.max_gap, 500.0):
        if (round(k, 1), round(a, 1), round(b, 1)) in _paired:
            continue
        plot_line((a, k), (b, k), 3)
        _single.append(("h", k, a, b, g))
        openings.append({"ori": "h", "x0": a, "x1": b, "y0": round(k, 1), "y1": round(k, 1), "len": g})
    if _single:
        print("single-line gaps closed", _single)
    print("wall gaps closed", len(openings), "(paired v", len(pv), "h", len(ph),
          "; end candidates v", len(ev), "h", len(eh), ")")

    # ---------- label raster ----------
    arr = np.array(img) > 0
    free = ~arr
    lab, n = ndimage.label(free)
    print("raster labels", n, "size", W, H)

    def seed_label(x, y, labarr=None):
        la = lab if labarr is None else labarr
        i, j = px(x, y)
        i, j = int(i), int(j)
        if 0 <= j < H and 0 <= i < W and la[j, i] > 0:
            return int(la[j, i])
        r = int(1500 / RES)
        for dj in range(-r, r + 1):
            for di in range(-r, r + 1):
                jj, ii = j + dj, i + di
                if 0 <= jj < H and 0 <= ii < W and la[jj, ii] > 0:
                    return int(la[jj, ii])
        return 0

    def compute_seed_lab(labarr=None):
        sl = {}
        for nm, (sx, sy) in labels.items():
            l = seed_label(sx, sy, labarr)
            if l:
                sl[nm] = l
            else:
                print("SEED FAIL", nm)
        return sl

    seed_lab = compute_seed_lab()

    # ---------- targeted repair: 湿区(卫/厨)被并进开放空间时，用墙端门洞候选把它封开 ----------
    # 墙端门洞（如公卫门：两侧墙线同时止于门洞边）在墙线里没有「成对缺口」，
    # 只对「封了以后能把混在一起的房间分开」的候选动手，避免误封装饰线/挡水条。
    def relabel_with(cands_lines):
        im2 = img.copy()
        dr2 = ImageDraw.Draw(im2)
        for a_, b_ in cands_lines:
            dr2.line([px(*a_), px(*b_)], fill=255, width=3)
        return ndimage.label(np.array(im2) == 0)[0]

    cand_list = []
    for c in ev:
        k1, k2, a, b, g = c
        cand_list.append(("v", c, [((k1, a), (k1, b)), ((k2, a), (k2, b))]))
    for c in eh:
        k1, k2, a, b, g = c
        cand_list.append(("h", c, [((a, k1), (b, k1)), ((a, k2), (b, k2))]))
    for _round in range(4):
        lab_names = {}
        for nm, l in seed_lab.items():
            lab_names.setdefault(l, []).append(nm)
        fixed = False
        for l, names in lab_names.items():
            wet = [nm for nm in names if ("卫" in nm or "厨" in nm)]
            if len(names) < 2 or not wet:
                continue
            ys_, xs_ = np.where(lab == l)
            bx0 = rx0 + xs_.min() * RES; bx1 = rx0 + xs_.max() * RES
            by1 = ry1 - ys_.min() * RES; by0 = ry1 - ys_.max() * RES
            for kind, c, lines in cand_list:
                k1, k2, a, b, g = c
                # 候选须在该组 bbox 附近
                cx_ = (k1 + k2) / 2 if kind == "v" else (a + b) / 2
                cy_ = (a + b) / 2 if kind == "v" else (k1 + k2) / 2
                if not (bx0 - 100 <= cx_ <= bx1 + 100 and by0 - 100 <= cy_ <= by1 + 100):
                    continue
                if not (400.0 <= g <= 2000.0):
                    continue
                lab2 = relabel_with(lines)
                sl2 = {}
                for nm in names:
                    sx, sy = labels[nm]
                    sl2[nm] = seed_label(sx, sy, lab2)
                wet_labs = set(sl2[nm] for nm in wet)
                other_labs = set(sl2[nm] for nm in names if nm not in wet)
                if len(wet_labs) == len(wet) and not (wet_labs & other_labs) and len(other_labs) >= 1:
                    # 接受：真正画上并更新 label
                    if kind == "v":
                        add_gap_v(c, draw=True)
                    else:
                        add_gap_h(c, draw=True)
                    lab = lab2
                    seed_lab = compute_seed_lab(lab)
                    print("repair: closed wall-end door", kind, c, "to split", names)
                    fixed = True
                    break
            if fixed:
                break
        if not fixed:
            break

    # ---------- merge unlabeled sub-regions into adjacent labeled room ----------
    # 例：淋浴区被挡水条（画在墙层）围合、没有房间名标签，但它是卫生间的一部分 → 并回相邻卫生间。
    labeled = set(seed_lab.values())
    dil_iters = max(1, int(300.0 / RES))
    border_ids = set(np.unique(np.concatenate([lab[0, :], lab[-1, :], lab[:, 0], lab[:, -1]])).tolist())
    border_ids.discard(0)
    for _mround in range(6):
        merged_any = False
        for l in range(1, int(lab.max()) + 1):
            m = (lab == l)
            area_px = int(m.sum())
            if area_px == 0 or l in labeled or l in border_ids:
                continue
            if area_px * RES * RES < 0.04e6:
                continue
            ys_, xs_ = np.where(m)
            ub = (rx0 + xs_.min() * RES, rx0 + xs_.max() * RES, ry1 - ys_.max() * RES, ry1 - ys_.min() * RES)
            dil = ndimage.binary_dilation(m, iterations=dil_iters)
            hit = lab[dil & ~m]
            hit = hit[hit > 0]
            if hit.size == 0:
                continue
            vals, cnt = np.unique(hit, return_counts=True)
            best = None
            for v, c in zip(vals, cnt):
                if int(v) in labeled:
                    if best is None or c > best[1]:
                        best = (int(v), int(c))
            if best is None:
                continue
            v, c = best
            mv = (lab == v)
            area_v = int(mv.sum())
            yv, xv = np.where(mv)
            vb = (rx0 + xv.min() * RES, rx0 + xv.max() * RES, ry1 - yv.max() * RES, ry1 - yv.min() * RES)
            shared_len = c * RES / dil_iters
            within = (ub[0] >= vb[0] - 2500 and ub[2] <= vb[2] + 2500 and
                      ub[1] <= vb[1] + 2500 and ub[3] >= vb[3] - 2500)
            if shared_len >= 300.0 and area_px <= 1.2 * area_v and within:
                lab[lab == l] = v
                print("merge unlabeled region -> label", v, "area", round(area_px * RES * RES / 1e6, 2),
                      "shared", round(shared_len, 0))
                merged_any = True
                break
        if not merged_any:
            break

    # 连通组：同一 label 的房间名合为一组（如 餐厅+客厅+玄关 开放空间）
    lab_names = {}
    for nm, l in seed_lab.items():
        lab_names.setdefault(l, []).append(nm)
    print("room groups", {l: ns for l, ns in lab_names.items()})

    groups = {}
    used = set()
    for l, names in lab_names.items():
        gid = None
        # 组 id：优先用已知英文名（若 extract 里没有，就用第一个房间名拼音序号）
        gid = "g%03d" % l
        used.add(gid)
        mask = (lab == l)
        geom = mask_polys(mask, rx0, ry1, RES)
        pg = geom_to_poly(geom)
        if pg is None:
            print("WARN empty poly", gid, names); continue
        pg = pg.buffer(-3, join_style=2).buffer(3, join_style=2).simplify(12, preserve_topology=True)
        pg = geom_to_poly(pg)
        groups[gid] = {"names": names, "poly": poly_to_json(pg), "seed_lab": l}
        print("group", gid, names, "area", round(pg.area / 1e6, 3), "bbox", tuple(round(v, 1) for v in pg.bounds))

    # ---------- FD-FINISHED 完成面 → 闭合轮廓 ----------
    fd_segs = []
    for e in msp:
        lay = e.dxf.layer or ""
        if "FD-FINISHED" not in lay:
            continue
        t = e.dxftype()
        pts_list = []
        if t == "LINE":
            pts_list.append([(e.dxf.start.x, e.dxf.start.y), (e.dxf.end.x, e.dxf.end.y)])
        elif t == "LWPOLYLINE":
            pts = [(q[0], q[1]) for q in e.get_points("xy")]
            if e.closed:
                pts.append(pts[0])
            pts_list.append(pts)
        for pts in pts_list:
            for a, b in zip(pts, pts[1:]):
                if (min(a[0], b[0]) <= rx1 + 200 and max(a[0], b[0]) >= rx0 - 200 and
                        min(a[1], b[1]) <= ry1 + 200 and max(a[1], b[1]) >= ry0 - 200):
                    fd_segs.append((a, b))
    fvs, fhs = snap_interval_dict(fd_segs)
    fgv = gaps_from_dict(fvs, args.max_gap, 30.0, min_side=100.0)
    fgh = gaps_from_dict(fhs, args.max_gap, 30.0, min_side=100.0)
    # 用聚类后的坐标重建 FD 线（消除 0.1mm 抖动，保证 polygonize 端点相接）
    fd_lines = []
    for k, iv in fvs.items():
        for lo, hi in merge_intervals(iv):
            fd_lines.append(LineString([(k, lo), (k, hi)]))
    for k, iv in fhs.items():
        for lo, hi in merge_intervals(iv):
            fd_lines.append(LineString([(lo, k), (hi, k)]))
    for k, a, b, g in fgv:
        fd_lines.append(LineString([(k, a), (k, b)]))
    for k, a, b, g in fgh:
        fd_lines.append(LineString([(a, k), (b, k)]))
    fd_polys = []
    if fd_lines:
        merged = unary_union(fd_lines)
        for p in polygonize(merged):
            if p.area >= 0.05e6:
                fd_polys.append(p)
    fd_polys.sort(key=lambda p: -p.area)
    print("FD segs", len(fd_segs), "gaps closed", len(fgv) + len(fgh), "FD polys",
          [(round(p.area / 1e6, 2), tuple(round(v, 1) for v in p.bounds)) for p in fd_polys])
    fd_lines_all = [(k, a, b) for k, a, b, g in fgv] + [(k, a, b) for k, a, b, g in fgh]
    fd_coords = {"v": sorted(set(round(k, 1) for k, iv in fvs.items())),
                 "h": sorted(set(round(k, 1) for k, iv in fhs.items()))}

    # ---------- doors: snap face to FD line if FD sits just outside the wall face (≤60mm) ----------
    for d_ in doors:
        coords = fd_coords[d_["ori"]]
        for side in ("a", "b"):
            v = d_[side]
            near = [c for c in coords if abs(c - v) <= 60.0 and c != v]
            if near:
                d_[side] = min(near, key=lambda c: abs(c - v))
    print("doors", [(d_["ori"], d_["a"], d_["b"], d_["c"], d_["e"]) for d_ in doors])

    # 每个房间组 ∩ 完成面轮廓（取相交面积最大的一个）
    for gid, g in groups.items():
        pg = Polygon(g["poly"]["ext"], g["poly"]["holes"])
        best = None
        for fp in fd_polys:
            inter = pg.intersection(fp)
            ip = geom_to_poly(inter, min_area=0.02)
            if ip is not None and ip.area >= 0.5 * pg.area:
                if best is None or ip.area > best[0]:
                    best = (ip.area, ip)
        if best is not None:
            g["clip"] = poly_to_json(best[1])
            g["finished"] = True
            print("finished clip", gid, round(best[0] / 1e6, 2), "m2")
        else:
            g["clip"] = g["poly"]
            g["finished"] = False

    # ---------- auto start points per group ----------
    BATH_KEYS = ("卫", "洗手间", "WC")
    for gid, g in groups.items():
        pg = Polygon(g["clip"]["ext"], g["clip"]["holes"])
        is_bath = any(any(k in nm for k in BATH_KEYS) for nm in g["names"])
        tile = (800.0, 400.0) if is_bath else (800.0, 800.0)
        try:
            sx, sy, cuts, kind = pick_tile_start(pg, tile, doors, finished=bool(g.get("finished")))
        except Exception as ex:
            print("WARN start fail", gid, ex); continue
        g["start"] = {"xy": [sx, sy], "tile": [tile[0], tile[1]], "kind": kind, "cuts": [round(c, 1) for c in cuts]}
        print("start", gid, g["names"], (sx, sy), tile, "cuts", [round(c, 1) for c in cuts], kind)

    # ---------- drains ----------
    drains = []
    for e in msp:
        if e.dxftype() != "INSERT":
            continue
        lay = e.dxf.layer or ""
        if ("地漏" not in lay) and ("给排水" not in lay):
            continue
        p = e.dxf.insert
        if not (x0 <= p.x <= x1 and y0 <= p.y <= y1):
            continue
        nm = e.dxf.name
        cls = "drain"
        if nm == "WS" or "立管" in nm:
            cls = "pipe"
        drains.append({"layer": lay, "name": nm, "xy": [round(p.x, 1), round(p.y, 1)],
                       "rot": round(e.dxf.rotation, 1), "cls": cls})
    print("drains", len(drains))

    # ---------- write json ----------
    out = {
        "source_dxf": os.path.abspath(args.dxf),
        "layout": args.layout,
        "vp": {"id": vp.dxf.id, "center": [cx, cy], "width": vp.dxf.width, "height": vp.dxf.height,
               "view_center": [vc.x, vc.y], "view_w": vw, "view_h": vh, "p2m": p2m,
               "frozen_layers": list(vp.frozen_layers)},
        "region": [rx0, ry0, rx1, ry1],
        "labels": labels,
        "groups": groups,
        "doors": doors,
        "openings": openings,
        "drains": drains,
        "fd_polys": [poly_to_json(p) for p in fd_polys],
    }
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1)
    np.save(os.path.join(work, "lab.npy"), lab)
    print("saved", args.out)


if __name__ == "__main__":
    main()
