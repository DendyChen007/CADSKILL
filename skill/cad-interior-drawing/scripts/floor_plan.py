# -*- coding: utf-8 -*-
"""floor_plan.py -- 通用地面铺装图绘制工具（模型填充 + 地砖网格 + 门槛石 + 尺寸 + 纸面标注）

用法:
  python floor_plan.py --config config.json [--out-dxf out.dxf] [--debug-pick]

config.json 字段（模型坐标=mm；纸面坐标由视口自动换算）:
  source_dxf / out_dxf / layout / vp_id(默认3)
  brush_dxf            笔刷 DXF（从中复制自定义 HATCH 图案定义）
  brush_patterns       要复制的图案名（默认 ["大理石1","大理石2"]）
  title                {"keyword":"地面铺设图","old_scale":"1:60","scale":"1:50"}
  freeze_vp_ids        其它图框视口 id（冻结 FC 层），默认 [2]
  rooms:
    "<key>": {
      "label": "餐厅+客厅+玄关",
      "ext": [[x,y],...], "holes": [[[x,y],...],...],
      "clip": {"ext":[...], "holes":[...]}      可选：填充/网格/尺寸裁剪多边形（如完成面）
      "start": [x, y, px, py],                 起铺点 + 网格步距（px, py）
      "start_kind": "yang"|"yin"|"none",        起铺点符号（阳角三箭头/阴角两箭头）
      "start_arrows": ["right","up","down"],    可选：显式箭头方向
      "fill": {"pattern":"DOLMIT","scale":15,"angle":90,"style":1},   可选：房间满铺填充
      "dims": true,                             是否出地面规格尺寸链
      "module": "800"                           可选：尺寸链说明
    }
  floors: [ {"name":..,"poly":[[x,y],..],"pattern":"大理石2","scale":1,"angle":0,"style":0} ]
  thresholds: {"doors": [["书房门","h",a,b,c,e], ...], "fill": {"pattern":"大理石1","scale":150,"angle":90}}
  dims: {"offs":[150,250,300,...], "shower_specs": [["v",a,b,pos], ...]}
  materials: [ {"name":"书房","wd":"WF","no":"01","label":"强化地板","at":[x,y],"col":"L"} ]
  slopes: [ {"name":"主卫淋浴","drain":[x,y],"kind":"up|down|left|right|auto","region":"bath_master"} ]
  elevations: [ {"name":"书房","at":[x,y],"text":"±0.000","region":"study"} ]
"""
import argparse, bisect, json, math, os, sys
import ezdxf
from ezdxf import bbox as ebbox
from shapely.geometry import (Polygon, LineString, box, MultiPolygon,
                              MultiLineString, GeometryCollection)

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(HERE)
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import annot_blocks as AB

L_FILL = "FC-Floor-地面填充"
L_LINE = "FC-Floor-地面线"
L_DIM = "FC-DIM-地面尺寸定位"
L_NOTE = "SH-Notes-图签&文字"
L_TXT = "SH-文字-DDC"

DEBUG_PICK = False


def segs_from_inter(inter):
    out = []
    if inter.is_empty:
        return out
    if isinstance(inter, LineString):
        out.append(inter)
    elif isinstance(inter, (MultiLineString, GeometryCollection)):
        for g in inter.geoms:
            if isinstance(g, LineString):
                out.append(g)
    return out


def longest_seg(inter):
    ss = segs_from_inter(inter)
    if not ss:
        return None
    return max(ss, key=lambda s: s.length)


def poly_from(d):
    if d is None:
        return None
    pg = Polygon(d["ext"], d.get("holes") or [])
    if not pg.is_valid:
        pg = pg.buffer(0)
    return pg


def main():
    global DEBUG_PICK
    ap = argparse.ArgumentParser(description="通用地面铺装图绘制工具")
    ap.add_argument("--config", required=True)
    ap.add_argument("--out-dxf", default=None)
    ap.add_argument("--debug-pick", action="store_true")
    args = ap.parse_args()
    DEBUG_PICK = args.debug_pick

    CFG = json.load(open(args.config, encoding="utf-8"))
    DXF_IN = CFG["source_dxf"]
    DXF_OUT = args.out_dxf or CFG.get("out_dxf") or os.path.splitext(DXF_IN)[0] + "_ground.dxf"
    LAYOUT = CFG.get("layout", "布局1")
    VP_ID = int(CFG.get("vp_id", 3))

    doc = ezdxf.readfile(DXF_IN)
    msp = doc.modelspace()
    ps = doc.layouts.get(LAYOUT)
    if ps is None:
        raise SystemExit("layout not found: " + LAYOUT)

    # ---- layers ----
    if L_LINE not in doc.layers:
        doc.layers.add(L_LINE, color=137, linetype="Continuous")
    for nm in (L_FILL, L_DIM, L_LINE):
        if nm not in doc.layers:
            doc.layers.add(nm, color=250)
        ly = doc.layers.get(nm)
        print("layer", nm, "color", ly.dxf.color, "lt", ly.dxf.linetype)

    # ---- rooms ----
    ROOMS = CFG.get("rooms", {})
    POLY, CLIP, START = {}, {}, {}
    for key, r in ROOMS.items():
        pg = poly_from({"ext": r["ext"], "holes": r.get("holes") or []})
        if pg is None or pg.is_empty:
            print("WARN room empty", key)
            continue
        POLY[key] = pg
        cp = poly_from(r.get("clip"))
        if cp is None or cp.is_empty:
            CLIP[key] = pg
        else:
            inter = pg.intersection(cp)
            if isinstance(inter, MultiPolygon):
                parts = sorted(inter.geoms, key=lambda g: -g.area)
                print("clip parts", key, [round(g.area / 1e6, 3) for g in parts])
                inter = parts[0]
            if isinstance(inter, Polygon) and not inter.is_empty:
                CLIP[key] = inter
                print("clip", key, round(inter.area / 1e6, 2), "m2")
            else:
                CLIP[key] = pg
                print("WARN clip empty", key)
        if r.get("start"):
            START[key] = tuple(r["start"])

    # ---- brush pattern definitions ----
    BRUSH_DEFS = {}
    brush_dxf = CFG.get("brush_dxf")
    brush_patterns = CFG.get("brush_patterns") or ["大理石1", "大理石2"]
    if brush_dxf and os.path.exists(brush_dxf):
        _bdoc = ezdxf.readfile(brush_dxf)
        for _h in _bdoc.modelspace().query("HATCH"):
            _nm = _h.dxf.pattern_name
            if _nm in brush_patterns and _nm not in BRUSH_DEFS and _h.pattern is not None and len(_h.pattern.lines):
                _ext = ebbox.extents([_h])
                BRUSH_DEFS[_nm] = dict(
                    lines=[(ln.angle, (ln.base_point.x, ln.base_point.y), (ln.offset.x, ln.offset.y),
                            list(ln.dash_length_items)) for ln in _h.pattern.lines],
                    scale=_h.dxf.pattern_scale, angle=_h.dxf.pattern_angle,
                    pattern_type=_h.dxf.pattern_type, hatch_style=_h.dxf.hatch_style,
                    bbox=(_ext.extmin.x, _ext.extmin.y),
                )
                print("brush def", _nm, "lines", len(BRUSH_DEFS[_nm]["lines"]),
                      "scale", BRUSH_DEFS[_nm]["scale"], "angle", BRUSH_DEFS[_nm]["angle"],
                      "ptype", BRUSH_DEFS[_nm]["pattern_type"])
    elif brush_dxf:
        print("WARN brush dxf missing", brush_dxf)

    # ---- hatch helper ----
    def add_hatch(pg, pattern, scale, angle, style=0):
        h = msp.add_hatch(color=256, dxfattribs={"layer": L_FILL})
        bd = BRUSH_DEFS.get(pattern)
        pts = [(round(x, 1), round(y, 1)) for x, y in pg.exterior.coords]
        if bd is not None:
            bx0 = min(p[0] for p in pts)
            by0 = min(p[1] for p in pts)
            dx = bx0 - bd["bbox"][0]
            dy = by0 - bd["bbox"][1]
            defs = [(ang, (bp[0] + dx, bp[1] + dy), off, list(dash))
                    for ang, bp, off, dash in bd["lines"]]
            h.set_pattern_fill(pattern, scale=1.0, angle=0.0, style=style,
                               pattern_type=2, definition=defs)
            h.dxf.pattern_scale = float(scale)
            h.dxf.pattern_angle = float(angle)
            h.dxf.pattern_type = 2
            print("brush hatch", pattern, "lines", len(defs), "scale", scale, "angle", angle)
        else:
            h.set_pattern_fill(pattern, scale=scale, angle=angle)
        h.dxf.color = 256
        h.dxf.hatch_style = style
        h.paths.add_polyline_path(pts, is_closed=True, flags=1)
        for r in pg.interiors:
            hp = [(round(x, 1), round(y, 1)) for x, y in r.coords]
            h.paths.add_polyline_path(hp, is_closed=True, flags=0)
        return h

    # ---- wall-face coordinate snapping ----
    def is_wall_layer(n):
        n = (n or "").upper()
        if n.startswith("WINDOW_TEXT"):
            return False
        return any(k in n for k in ("WALL", "WZ-奇", "TCHSYS"))

    # wall coords only within the drawing's viewport model range (avoid stray geometry elsewhere)
    _vp0 = None
    for e in ps.query("VIEWPORT"):
        if e.dxf.id == VP_ID:
            _vp0 = e
            break
    if _vp0 is not None:
        _vc0 = _vp0.dxf.view_center_point
        _vw0 = _vp0.dxf.view_height * (_vp0.dxf.width / _vp0.dxf.height)
        _vx0, _vx1 = _vc0.x - _vw0 / 2.0, _vc0.x + _vw0 / 2.0
        _vy0, _vy1 = _vc0.y - _vp0.dxf.view_height / 2.0, _vc0.y + _vp0.dxf.view_height / 2.0
    else:
        _vx0, _vx1, _vy0, _vy1 = -1e18, 1e18, -1e18, 1e18
    _xs, _ys = set(), set()
    for e in msp:
        if not is_wall_layer(e.dxf.layer):
            continue
        t = e.dxftype()
        pts = []
        if t == "LINE":
            pts = [e.dxf.start, e.dxf.end]
        elif t == "LWPOLYLINE":
            pts = list(e.vertices())
        elif t == "POLYLINE":
            pts = [v.dxf.location for v in e.vertices]
        for p in pts:
            x, y = (p.x, p.y) if hasattr(p, "x") else (p[0], p[1])
            if not (_vx0 <= x <= _vx1 and _vy0 <= y <= _vy1):
                continue
            _xs.add(round(x, 1))
            _ys.add(round(y, 1))
    WALL_X = sorted(_xs)
    WALL_Y = sorted(_ys)
    print("wall coords", len(WALL_X), len(WALL_Y))

    def snap(v, arr, tol=30.0):
        i = bisect.bisect_left(arr, v)
        cand = [arr[j] for j in (i - 1, i, i + 1) if 0 <= j < len(arr)]
        if not cand:
            return round(v, 1)
        best = min(cand, key=lambda c: abs(c - v))
        return best if abs(best - v) <= tol else round(v, 1)

    # ---- 1) room fills ----
    for key, r in ROOMS.items():
        f = r.get("fill")
        if f and key in CLIP:
            add_hatch(CLIP[key], f["pattern"], float(f.get("scale", 1.0)),
                      float(f.get("angle", 0.0)), style=int(f.get("style", 0)))
            print("room hatch", key, r.get("label", key), f["pattern"], f.get("scale"), f.get("angle"),
                  round(CLIP[key].area / 1e6, 2), "m2")

    # ---- 2) extra floors (shower stone / strips) ----
    for fl in CFG.get("floors", []):
        pg = Polygon(fl["poly"]).buffer(0)
        add_hatch(pg, fl["pattern"], float(fl.get("scale", 1.0)),
                  float(fl.get("angle", 0.0)), style=int(fl.get("style", 0)))
        print("floor hatch", fl.get("name", ""), fl["pattern"], fl.get("scale"), fl.get("angle"),
              round(pg.area / 1e6, 3), "m2")

    # ---- 3) tile grid lines ----
    lines_added = set()

    def add_line(p1, p2, layer):
        key = (layer, round(p1[0], 1), round(p1[1], 1), round(p2[0], 1), round(p2[1], 1))
        rkey = (layer, key[3], key[4], key[1], key[2])
        if key in lines_added or rkey in lines_added:
            return 0
        lines_added.add(key)
        msp.add_line((round(p1[0], 1), round(p1[1], 1)), (round(p2[0], 1), round(p2[1], 1)),
                     dxfattribs={"layer": layer, "color": 256})
        return 1

    def grid(poly, xb, yb, px, py, label):
        minx, miny, maxx, maxy = poly.bounds
        n = 0
        for k in range(math.ceil((minx - xb) / px), math.floor((maxx - xb) / px) + 1):
            x = xb + k * px
            for s in segs_from_inter(LineString([(x, miny - 50), (x, maxy + 50)]).intersection(poly)):
                if s.length > 30:
                    n += add_line((x, s.coords[0][1]), (x, s.coords[-1][1]), L_FILL)
        for k in range(math.ceil((miny - yb) / py), math.floor((maxy - yb) / py) + 1):
            y = yb + k * py
            for s in segs_from_inter(LineString([(minx - 50, y), (maxx + 50, y)]).intersection(poly)):
                if s.length > 30:
                    n += add_line((s.coords[0][0], y), (s.coords[-1][0], y), L_FILL)
        print("tile grid", label, n, "lines")

    for key, r in ROOMS.items():
        if key in START and key in CLIP:
            grid(CLIP[key], *START[key], r.get("label", key))

    # ---- 4) threshold stone lines + hatch ----
    TH = CFG.get("thresholds") or {}
    doors = TH.get("doors") or []
    nt = 0
    for d in doors:
        nm, ori, a, b, c, e = d
        if ori == "h":
            nt += add_line((c, a), (e, a), L_LINE)
            nt += add_line((c, b), (e, b), L_LINE)
            nt += add_line((c, a), (c, b), L_LINE)
            nt += add_line((e, a), (e, b), L_LINE)
        else:
            nt += add_line((a, c), (a, e), L_LINE)
            nt += add_line((b, c), (b, e), L_LINE)
            nt += add_line((a, c), (b, c), L_LINE)
            nt += add_line((a, e), (b, e), L_LINE)
        print("threshold", nm)
    print("threshold lines", nt)

    th_fill = TH.get("fill")
    if th_fill:
        for d in doors:
            nm, ori, a, b, c, e = d
            pg = Polygon([(c, a), (e, a), (e, b), (c, b)]) if ori == "h" else \
                Polygon([(a, c), (b, c), (b, e), (a, e)])
            add_hatch(pg, th_fill["pattern"], float(th_fill.get("scale", 1.0)),
                      float(th_fill.get("angle", 0.0)), style=0)
            print("threshold hatch", nm, round(pg.area / 1e6, 3), "m2")

    # ---- viewport mapping model -> paper ----
    vp = None
    for e in ps.query("VIEWPORT"):
        if e.dxf.id == VP_ID:
            vp = e
            break
    if vp is None:
        raise SystemExit("viewport id %s not found" % VP_ID)
    p2m = vp.dxf.height / vp.dxf.view_height
    cx, cy = vp.dxf.center.x, vp.dxf.center.y
    vc = vp.dxf.view_center_point
    print("vp", VP_ID, "p2m", p2m, "center", (cx, cy), "vc", (vc.x, vc.y))
    VP_RECT = (cx - vp.dxf.width / 2.0, cy - vp.dxf.height / 2.0,
               cx + vp.dxf.width / 2.0, cy + vp.dxf.height / 2.0)

    def m2p(x, y):
        return (cx + (x - vc.x) * p2m, cy + (y - vc.y) * p2m)

    DIM_PBOX = []
    DIM_TXT_BOXES = []
    DIM_LINE_BOXES = []
    AVOID_PAPER = []
    AVOID_LINES = []
    TAG_BOXES = []
    SLOPE_BOXES = []
    SLOPE_TXT_BOXES = []
    SLOPE_SEGS = []
    SYM_BOXES = []
    ELEV_BOXES = []
    SHOWER_DIM_BOXES = []
    LEAD_SEGS = []

    def _fmt_num(v):
        s = f"{abs(v):.1f}".rstrip("0").rstrip(".")
        return s if s else "0"

    def _txt_w(v):
        return len(_fmt_num(v)) * 0.6 * 2.5

    def _seg_text_box(kind, a, b, base, v):
        mid = (a + b) / 2.0
        w = _txt_w(b - a)
        if kind == "h":
            mx, my = m2p(mid, v)
            return box(mx - w / 2.0, my + 0.6, mx + w / 2.0, my + 3.1)
        mx, my = m2p(v, mid)
        return box(mx - 3.0, my - w / 2.0, mx - 0.5, my + w / 2.0)

    def _chain_text_boxes(kind, span, nodes, base, v):
        segs = []
        if nodes:
            if nodes[0] - span[0] > 0.5:
                segs.append((span[0], nodes[0]))
            for a, b in zip(nodes, nodes[1:]):
                segs.append((a, b))
            if span[1] - nodes[-1] > 0.5:
                segs.append((nodes[-1], span[1]))
        else:
            segs.append((span[0], span[1]))
        return [_seg_text_box(kind, a, b, base, v) for a, b in segs]

    # ---- 5) dimensions ----
    dim_count = 0
    dim_errors = 0

    def dim_h(xs, xe, y, ydim, text="<>"):
        nonlocal dim_count, dim_errors
        mc = msp.add_linear_dim(base=((xs + xe) / 2, ydim), p1=(xs, y), p2=(xe, y), angle=0,
                                dimstyle="HBA_50", text=text, dxfattribs={"layer": L_DIM})
        try:
            d = mc.render()
            dim_count += 1
            ent = getattr(d, "dimension", d)
            bb = ebbox.extents([ent])
            if bb.has_data:
                a_ = m2p(bb.extmin.x, bb.extmin.y)
                b_ = m2p(bb.extmax.x, bb.extmax.y)
                DIM_PBOX.append(box(a_[0], a_[1], b_[0], b_[1]))
            DIM_TXT_BOXES.append(_seg_text_box("h", xs, xe, y, ydim))
            pa = m2p(xs, ydim)
            pb = m2p(xe, ydim)
            DIM_LINE_BOXES.append(box(min(pa[0], pb[0]), pa[1] - 0.25, max(pa[0], pb[0]), pa[1] + 0.25))
        except Exception as ex:
            dim_errors += 1
            print("dimH fail", xs, xe, ex)

    def dim_v(ys, ye, x, xdim, text="<>"):
        nonlocal dim_count, dim_errors
        mc = msp.add_linear_dim(base=(xdim, (ys + ye) / 2), p1=(x, ys), p2=(x, ye), angle=90,
                                dimstyle="HBA_50", text=text, dxfattribs={"layer": L_DIM})
        try:
            d = mc.render()
            dim_count += 1
            ent = getattr(d, "dimension", d)
            bb = ebbox.extents([ent])
            if bb.has_data:
                a_ = m2p(bb.extmin.x, bb.extmin.y)
                b_ = m2p(bb.extmax.x, bb.extmax.y)
                DIM_PBOX.append(box(a_[0], a_[1], b_[0], b_[1]))
            DIM_TXT_BOXES.append(_seg_text_box("v", ys, ye, x, xdim))
            pa = m2p(xdim, ys)
            pb = m2p(xdim, ye)
            DIM_LINE_BOXES.append(box(pa[0] - 0.25, min(pa[1], pb[1]), pa[0] + 0.25, max(pa[1], pb[1])))
        except Exception as ex:
            dim_errors += 1
            print("dimV fail", ys, ye, ex)

    # obstacle boxes (drains / water) -- only these layers are visible in the floor viewport
    OBS_KEYS = ("地漏", "Water-给排水")
    obstacles = []
    for e in msp:
        lay = e.dxf.layer
        if not any(k in lay for k in OBS_KEYS):
            continue
        try:
            bb = ebbox.extents([e])
            if not bb.has_data:
                continue
            if (bb.extmax.x - bb.extmin.x) > 8000 or (bb.extmax.y - bb.extmin.y) > 8000:
                continue
            obstacles.append(box(bb.extmin.x, bb.extmin.y, bb.extmax.x, bb.extmax.y))
        except Exception:
            pass
    print("obstacle boxes", len(obstacles))

    def lines_in(anchor, pitch, lo, hi, margin=29.0):
        k0 = math.ceil((lo + margin - anchor) / pitch)
        k1 = math.floor((hi - margin - anchor) / pitch)
        return [anchor + k * pitch for k in range(k0, k1 + 1)]

    def _dimline_ok(pbuf, pts, obst, n=41):
        L = LineString(pts)
        trim = 150.0
        if L.length > 2 * trim + 50:
            sub = LineString([L.interpolate(trim), L.interpolate(L.length - trim)])
        else:
            sub = L
        for k in range(n):
            t = k / float(n - 1)
            if not pbuf.contains(sub.interpolate(t, normalized=True)):
                return False
        for o in obst:
            if L.intersects(o):
                return False
        return True

    DIM_CFG = CFG.get("dims") or {}
    OFFS = DIM_CFG.get("offs") or [150, 250, 300, 400, 550, 700, 850, 1000, 1150, 1300,
                                    1450, 1600, 1800, 2000, 2300, 2600, 3000, 3400]
    SHOWER_DIM_SPECS = DIM_CFG.get("shower_specs") or []

    def _pick_dim_offset(poly, pts_maker, base, pref_sign, obst, kind=None, span=None, nodes=None):
        pbuf = poly.buffer(-110.0)
        for sign in (pref_sign, -pref_sign):
            for d in OFFS:
                v = base + sign * d
                tbs = []
                if kind in ("h", "v") and span is not None:
                    tbs = _chain_text_boxes(kind, span, nodes, base, v)
                    hit = None
                    for t_ in tbs:
                        for u_ in AVOID_PAPER:
                            if t_.intersects(u_.buffer(0.2)):
                                hit = u_
                                break
                        if hit is not None:
                            break
                    if hit is not None:
                        if DEBUG_PICK:
                            print("  pick", kind, round(v, 1), "reject paper",
                                  [round(q, 1) for q in hit.bounds])
                        continue
                    hit = None
                    for t_ in tbs:
                        for u_ in (DIM_TXT_BOXES + SHOWER_DIM_BOXES + ELEV_BOXES +
                                   TAG_BOXES + SYM_BOXES + SLOPE_TXT_BOXES):
                            if t_.intersects(u_.buffer(0.2)):
                                hit = u_
                                break
                        if hit is not None:
                            break
                    if hit is not None:
                        if DEBUG_PICK:
                            print("  pick", kind, round(v, 1), "reject text overlap",
                                  [round(q, 1) for q in hit.bounds])
                        continue
                if _dimline_ok(pbuf, pts_maker(v), obst):
                    return v
                if DEBUG_PICK:
                    print("  pick", kind, round(v, 1), "reject dimline")
        if DEBUG_PICK:
            print("  pick none", base + pref_sign * 300.0)
        return None

    def module_chain(poly, xb, yb, px, py, spec, label):
        minx, miny, maxx, maxy = poly.bounds
        cen = poly.centroid
        near = [o for o in obstacles if o.intersects(box(minx - 200, miny - 200, maxx + 200, maxy + 200))]
        # horizontal chain
        cands = []
        for y in lines_in(yb, py, miny, maxy):
            seg = longest_seg(LineString([(minx - 10, y), (maxx + 10, y)]).intersection(poly))
            if seg:
                cands.append((seg.length, y, seg))
        cands.sort(key=lambda t: -t[0])
        best = None
        for L_, y, seg in cands:
            xs, xe = sorted([seg.coords[0][0], seg.coords[-1][0]])
            xs, xe = snap(xs, WALL_X, 10.0), snap(xe, WALL_X, 10.0)
            gx_ = lines_in(xb, px, xs, xe)
            ydim = _pick_dim_offset(poly, lambda v, xs=xs, xe=xe: [(xs, v), (xe, v)], y,
                                    1.0 if cen.y > y else -1.0, near, "h", (xs, xe), gx_)
            if ydim is not None:
                best = (y, seg, ydim, xs, xe)
                break
        if best is None and cands:
            L_, y, seg = cands[0]
            xs, xe = sorted([seg.coords[0][0], seg.coords[-1][0]])
            xs, xe = snap(xs, WALL_X, 10.0), snap(xe, WALL_X, 10.0)
            best = (y, seg, y + (300.0 if cen.y > y else -300.0), xs, xe)
            print("WARN dim fallback h", label)
        if best:
            yg, seg, ydim, xs, xe = best
            gx = lines_in(xb, px, xs, xe)
            if gx:
                if gx[0] - xs > 0.5:
                    dim_h(xs, gx[0], yg, ydim)
                for a, b in zip(gx, gx[1:]):
                    dim_h(a, b, yg, ydim)
                if xe - gx[-1] > 0.5:
                    dim_h(gx[-1], xe, yg, ydim)
            else:
                dim_h(xs, xe, yg, ydim)
            print(f"module_x {label}: line y={yg:.1f} seg {xs:.1f}..{xe:.1f} ydim={ydim:.1f} "
                  f"nodes {len(gx)} cuts L={gx[0]-xs if gx else 0:.1f} R={xe-gx[-1] if gx else 0:.1f}")
        # vertical chain
        cands = []
        for x in lines_in(xb, px, minx, maxx):
            seg = longest_seg(LineString([(x, miny - 10), (x, maxy + 10)]).intersection(poly))
            if seg:
                cands.append((seg.length, x, seg))
        cands.sort(key=lambda t: -t[0])
        best = None
        for L_, x, seg in cands:
            ys, ye = sorted([seg.coords[0][1], seg.coords[-1][1]])
            ys, ye = snap(ys, WALL_Y, 10.0), snap(ye, WALL_Y, 10.0)
            gy_ = lines_in(yb, py, ys, ye)
            xdim = _pick_dim_offset(poly, lambda v, ys=ys, ye=ye: [(v, ys), (v, ye)], x,
                                    1.0 if cen.x > x else -1.0, near, "v", (ys, ye), gy_)
            if xdim is not None:
                best = (x, seg, xdim, ys, ye)
                break
        if best is None and cands:
            L_, x, seg = cands[0]
            ys, ye = sorted([seg.coords[0][1], seg.coords[-1][1]])
            ys, ye = snap(ys, WALL_Y, 10.0), snap(ye, WALL_Y, 10.0)
            best = (x, seg, x + (300.0 if cen.x > x else -300.0), ys, ye)
            print("WARN dim fallback v", label)
        if best:
            xg, seg, xdim, ys, ye = best
            gy = lines_in(yb, py, ys, ye)
            if gy:
                if gy[0] - ys > 0.5:
                    dim_v(ys, gy[0], xg, xdim)
                for a, b in zip(gy, gy[1:]):
                    dim_v(a, b, xg, xdim)
                if ye - gy[-1] > 0.5:
                    dim_v(gy[-1], ye, xg, xdim)
            else:
                dim_v(ys, ye, xg, xdim)
            print(f"module_y {label}: line x={xg:.1f} seg {ys:.1f}..{ye:.1f} xdim={xdim:.1f} "
                  f"nodes {len(gy)} cuts B={gy[0]-ys if gy else 0:.1f} T={ye-gy[-1] if gy else 0:.1f}")

    def build_dims():
        AVOID_PAPER[:] = list(TAG_BOXES) + list(SLOPE_BOXES) + list(SYM_BOXES)
        AVOID_LINES[:] = []
        for key, r in ROOMS.items():
            if r.get("dims", True) and key in START and key in CLIP:
                module_chain(CLIP[key], *START[key], r.get("module", ""), r.get("label", key))
        for spec in SHOWER_DIM_SPECS:
            kind, a_, b_, d_ = spec
            if kind == "v":
                dim_v(a_, b_, d_, d_)
            else:
                dim_h(a_, b_, d_, d_)
            SHOWER_DIM_BOXES.append(_seg_text_box(kind, a_, b_, d_, d_))
            print("shower dim", kind, a_, b_, "at", d_)
        print("dims added", dim_count, "errors", dim_errors)
        bad = 0
        ann_txt = list(TAG_BOXES) + list(SLOPE_TXT_BOXES) + list(SYM_BOXES)
        for i, db in enumerate(DIM_TXT_BOXES):
            hit = False
            for j, db2 in enumerate(DIM_TXT_BOXES):
                if i != j and db.intersects(db2):
                    hit = True
                    break
            if not hit:
                for ab in ann_txt:
                    if db.intersects(ab):
                        hit = True
                        break
            if hit:
                bad += 1
                print("WARN dim text overlaps", [round(v, 1) for v in db.bounds])
        lead_hits = 0
        for db in DIM_PBOX:
            for sg in SLOPE_SEGS:
                if sg.intersects(db):
                    lead_hits += 1
                    break
        print("dim-text overlaps:", bad, "(slope-line crossings, info only:", lead_hits, ")")

    # ---- 6) paper space annotations ----
    def add_ref(bname, ins, attrs, rotation=0.0, xscale=1.0, yscale=1.0):
        blk = doc.blocks.get(bname)
        if blk is None:
            print("MISSING BLOCK", bname)
            return None
        br = ps.add_blockref(bname, ins, dxfattribs={"layer": L_NOTE, "rotation": rotation,
                                                     "xscale": xscale, "yscale": yscale})
        rad = math.radians(rotation)
        ca, sa = math.cos(rad), math.sin(rad)
        for atd in blk.query("ATTDEF"):
            tag = atd.dxf.tag
            if tag not in attrs:
                continue
            ha = atd.dxf.get("halign", 0)
            va = atd.dxf.get("valign", 0)
            base = atd.dxf.get("align_point", atd.dxf.insert) if (ha or va) else atd.dxf.insert
            ox = base.x * xscale
            oy = base.y * yscale
            wx = ins[0] + ox * ca - oy * sa
            wy = ins[1] + ox * sa + oy * ca
            a = br.add_attrib(tag, attrs[tag], insert=(wx, wy))
            a.dxf.layer = L_NOTE
            try:
                a.dxf.height = atd.dxf.height
                st = atd.dxf.get("style", "")
                if st:
                    a.dxf.style = st
                a.dxf.rotation = atd.dxf.get("rotation", 0.0) + rotation
                a.dxf.width = atd.dxf.get("width", 1.0)
                if ha or va:
                    a.dxf.halign = ha
                    a.dxf.valign = va
                    a.dxf.align_point = (wx, wy)
            except Exception:
                pass
        return br

    nref = 0
    # slope block: DDC attribute centered above the stem (only this output DXF)
    blk_slope = doc.blocks.get("找坡符号")
    if blk_slope is not None:
        for atd in blk_slope.query("ATTDEF"):
            if atd.dxf.tag == "DDC":
                atd.dxf.halign = 1
                atd.dxf.valign = 0
                atd.dxf.insert = (3.736, 1.80)
                atd.dxf.align_point = (3.736, 1.80)

    # 6a) material tags
    mat_spaces = CFG.get("materials") or []
    if mat_spaces:
        col_x = AB.material_tag_columns(vp)
        print("material columns x:", {k: round(v, 2) for k, v in col_x.items()},
              "vp x-range", round(cx - vp.dxf.width / 2, 2), round(cx + vp.dxf.width / 2, 2))
        min_gap = 11.5
        for col in ("L", "R"):
            items = []
            for m in mat_spaces:
                if m.get("col", "L") == col:
                    p = m2p(*m["at"])
                    items.append((m, p))
            items.sort(key=lambda t: -t[1][1])
            y = None
            for m, p in items:
                desired = p[1] - 1.5
                y = desired if y is None else min(desired, y - min_gap)
                x = col_x[col]
                AB.add_material_tag(ps, doc, x, y, m["wd"], m["no"], m["label"], layer=L_NOTE,
                                    leader_from=p, leader_layer="0", arrow_size=None,
                                    arrow_scale=100.0 / (vp.dxf.view_height / vp.dxf.height))
                nref += 1
                TAG_BOXES.append(box(x - 0.5, y - 4.6, x + AB.TAG_W + 0.6, y + 5.0))
                ay = y + 1.5
                if p[0] <= x + AB.TAG_W / 2.0:
                    ax = x
                    bend_x = ax - AB.LEADER_LANDING
                else:
                    ax = x + AB.TAG_W
                    bend_x = ax + AB.LEADER_LANDING
                if abs(ay - p[1]) < 0.05:
                    LEAD_SEGS.append([(p[0], p[1]), (ax, ay)])
                else:
                    LEAD_SEGS.append([(p[0], p[1]), (bend_x, ay), (ax, ay)])
                print("material", m.get("name", ""), m["label"], m["wd"], m["no"],
                      "paper", (round(x, 1), round(y, 1)), "src", (round(p[0], 1), round(p[1], 1)))

    # 6b) slope symbols (block `找坡符号`, DDC = i=1%)
    def _ray_dist(poly_, p, d):
        L = LineString([p, (p[0] + d[0] * 1e6, p[1] + d[1] * 1e6)])
        inter = poly_.intersection(L)
        tmax = 0.0
        geoms = [inter]
        if hasattr(inter, "geoms"):
            geoms = list(inter.geoms)
        for g in geoms:
            if g.is_empty:
                continue
            coords = getattr(g, "coords", None)
            if coords is not None:
                for x, y in coords:
                    t = (x - p[0]) * d[0] + (y - p[1]) * d[1]
                    if t > tmax:
                        tmax = t
            else:
                for x, y in g.exterior.coords:
                    t = (x - p[0]) * d[0] + (y - p[1]) * d[1]
                    if t > tmax:
                        tmax = t
        return tmax

    def _auto_slope_kind(drain, region_key):
        pg = CLIP.get(region_key) or POLY.get(region_key)
        if pg is None:
            return "down"
        p = (drain[0], drain[1])
        dists = {"up": _ray_dist(pg, p, (0, 1)), "down": _ray_dist(pg, p, (0, -1)),
                 "right": _ray_dist(pg, p, (1, 0)), "left": _ray_dist(pg, p, (-1, 0))}
        far = max(dists, key=dists.get)
        # far wall is in direction `far`; arrow points from far wall toward drain = opposite
        return {"up": "down", "down": "up", "right": "left", "left": "right"}[far]

    for sl in CFG.get("slopes", []):
        nm = sl.get("name", "")
        dx_, dy_ = sl["drain"]
        kind = sl.get("kind", "auto")
        if kind == "auto":
            kind = _auto_slope_kind((dx_, dy_), sl.get("region"))
        px, py = m2p(dx_, dy_)
        if kind == "up":
            rot, xs_ = 270.0, 1.0
            ins = (px - 1.2728, py - 2.0 + 0.1616)
            sb = box(px - 0.7, py - 2.0, px + 0.7, py + 5.15)
            tx, ty = px + 0.527, py - 5.574
            tb = box(tx - 1.0, ty - 3.0, tx + 1.0, ty + 3.0)
            SLOPE_SEGS.append(LineString([(px, py - 9.15), (px, py - 2.0)]))
        elif kind == "down":
            rot, xs_ = 90.0, 1.0
            ins = (px + 1.2728, py + 2.0 - 0.1616)
            sb = box(px - 0.7, py - 5.15, px + 0.7, py + 2.0)
            tx, ty = px - 0.527, py + 5.574
            tb = box(tx - 1.0, ty - 3.0, tx + 1.0, ty + 3.0)
            SLOPE_SEGS.append(LineString([(px, py + 9.15), (px, py + 2.0)]))
        elif kind == "left":
            rot, xs_ = 0.0, 1.0
            ins = (px + 2.0 - 0.1616, py - 1.2728)
            sb = box(px - 5.15, py - 0.7, px + 2.0, py + 0.7)
            tx, ty = px + 5.574, py + 0.527
            tb = box(tx - 3.0, ty - 1.0, tx + 3.0, ty + 1.0)
            SLOPE_SEGS.append(LineString([(px + 9.15, py), (px + 2.0, py)]))
        else:  # right
            rot, xs_ = 0.0, -1.0
            ins = (px - 2.0 + 0.1616, py - 1.2728)
            sb = box(px - 2.0, py - 0.7, px + 5.15, py + 0.7)
            tx, ty = px - 5.574, py + 0.527
            tb = box(tx - 3.0, ty - 1.0, tx + 3.0, ty + 1.0)
            SLOPE_SEGS.append(LineString([(px - 9.15, py), (px - 2.0, py)]))
        add_ref("找坡符号", ins, {"DDC": sl.get("text", "i=1%")}, rotation=rot, xscale=xs_)
        SLOPE_TXT_BOXES.append(tb)
        SLOPE_BOXES.append(sb.union(tb))
        print("slope", nm, kind, "ins", (round(ins[0], 3), round(ins[1], 3)), "rot", rot, "xs", xs_,
              "text", (round(tx, 2), round(ty, 2)))

    # 6c) elevation placement helpers
    elevs = CFG.get("elevations") or []

    def elev_parts(px, py, txt="-0.015"):
        w = 0.6 * 2.0 * len(txt)
        tri = box(px - 2.002, py, px + 2.002, py + 2.5)
        tb = box(px + 11.815 - w, py + 3.0, px + 11.815, py + 5.0)
        return [tri, tb]

    def elev_box(px, py):
        return box(px - 2.002, py, px + 11.815, py + 5.0)

    nudge = [(0, 0), (0, 9), (0, -9), (0, 18), (0, -18), (9, 0), (-9, 0), (9, 9), (-9, 9),
             (9, -18), (-9, -18), (0, 27), (0, -27), (18, 9), (-18, 9), (18, -18), (-18, -18),
             (0, 36), (0, -36), (18, 27), (-18, 27), (18, -27), (-18, -27)]

    def box_in_vp(b):
        return (VP_RECT[0] <= b.bounds[0] and b.bounds[2] <= VP_RECT[2] and
                VP_RECT[1] <= b.bounds[1] and b.bounds[3] <= VP_RECT[3])

    def box_hits(b):
        def _hit(tag, u):
            if DEBUG_PICK:
                print("    elev hit", tag, [round(q, 2) for q in u.bounds],
                      "box", [round(q, 2) for q in b.bounds])
            return True
        for d_ in DIM_TXT_BOXES:
            if b.intersects(d_):
                return _hit("DIM_TXT", d_)
        for d_ in DIM_LINE_BOXES:
            if b.intersects(d_):
                return _hit("DIM_LINE", d_)
        for d_ in TAG_BOXES:
            if b.intersects(d_):
                return _hit("TAG", d_)
        for d_ in SLOPE_TXT_BOXES:
            if b.intersects(d_):
                return _hit("SLOPE_TXT", d_)
        for d_ in ELEV_BOXES:
            if b.intersects(d_):
                return _hit("ELEV", d_)
        for d_ in SHOWER_DIM_BOXES:
            if b.intersects(d_):
                return _hit("SHOWER_DIM", d_)
        for d_ in SYM_BOXES:
            if b.intersects(d_):
                return _hit("SYM", d_)
        bb2 = b.buffer(0.15)
        for sg in LEAD_SEGS:
            if LineString(sg).intersects(bb2):
                return _hit("LEAD", box(*LineString(sg).bounds))
        return False

    def elev_ok(px, py, txt, reg):
        parts = elev_parts(px, py, txt)
        for b in parts:
            if not box_in_vp(b) or box_hits(b):
                return False
            if reg is not None and not reg.contains(b):
                return False
        return True

    ROOM_PAPER = {}
    for _k in set(e.get("region") for e in elevs if e.get("region")):
        _p = POLY.get(_k)
        if _p is None:
            continue
        _ext = [m2p(x, y) for x, y in _p.exterior.coords]
        _holes = [[m2p(x, y) for x, y in h.coords] for h in _p.interiors]
        ROOM_PAPER[_k] = Polygon(_ext, _holes).buffer(-0.3)

    # 6d) start point symbols (QIPU) at grid intersections, arrows = tile laying directions
    ARROW_CN = {"right": "右", "left": "左", "up": "上", "down": "下"}
    ARROW_VEC = {"right": (1, 0), "left": (-1, 0), "up": (0, 1), "down": (0, -1)}

    def _make_start_block(name, arrows):
        if doc.blocks.get(name) is not None:
            return name
        blk = doc.blocks.new(name=name)
        a = {"layer": "0", "color": 2}
        blk.add_circle((0, 0), 0.6, dxfattribs=a)
        blk.add_line((-0.6, 0), (0.6, 0), dxfattribs=a)
        blk.add_line((0, -0.6), (0, 0.6), dxfattribs=a)
        L = 5.0
        for dx, dy in arrows:
            tip = (dx * L, dy * L)
            blk.add_line((0, 0), tip, dxfattribs=a)
            sz, hw = 1.2, 0.65
            bx, by = tip[0] - dx * sz, tip[1] - dy * sz
            px_, py_ = -dy, dx
            blk.add_line(tip, (bx + px_ * hw, by + py_ * hw), dxfattribs=a)
            blk.add_line(tip, (bx - px_ * hw, by - py_ * hw), dxfattribs=a)
        return name

    for key, r in ROOMS.items():
        sk = r.get("start_kind", "none")
        if sk not in ("yang", "yin") or key not in START:
            continue
        arrows = r.get("start_arrows")
        if not arrows:
            arrows = ["right", "up"] if sk == "yin" else ["right", "up", "down"]
        bn = "QIPU-" + ("阳角" if sk == "yang" else "阴角") + "-" + "".join(ARROW_CN[a] for a in arrows)
        _make_start_block(bn, [ARROW_VEC[a] for a in arrows])
        sx, sy = m2p(START[key][0], START[key][1])
        ps.add_blockref(bn, (sx, sy), dxfattribs={"layer": L_NOTE})
        SYM_BOXES.append(box(sx - 5.6, sy - 5.6, sx + 5.6, sy + 5.6))
        print("start symbol", r.get("label", key), bn, (round(sx, 2), round(sy, 2)))

    # dims first (avoiding slope / tags / start symbols), then elevations (avoiding dims etc.)
    build_dims()
    for el in elevs:
        nm = el.get("name", "")
        mx, my = el["at"]
        val = el["text"]
        px, py = m2p(mx, my)
        chosen = None
        rk = el.get("region")
        reg = ROOM_PAPER.get(rk) if rk else None
        for dx_, dy_ in nudge:
            cand = (px + dx_, py + dy_)
            if elev_ok(cand[0], cand[1], val, reg):
                chosen = cand
                break
        if chosen is None and reg is not None:
            rx0, ry0, rx1, ry1 = reg.bounds
            cands = []
            x = rx0 + 2.002
            while x <= rx1 - 11.815:
                y = ry0
                while y <= ry1 - 5.0:
                    cands.append(((x - px) ** 2 + (y - py) ** 2, x, y))
                    y += 0.5
                x += 0.5
            cands.sort()
            for d2, x, y in cands:
                if elev_ok(x, y, val, reg):
                    chosen = (x, y)
                    break
        if chosen is None:
            cands = []
            x = VP_RECT[0] + 2.002
            while x <= VP_RECT[2] - 11.815:
                y = VP_RECT[1]
                while y <= VP_RECT[3] - 5.0:
                    cands.append(((x - px) ** 2 + (y - py) ** 2, x, y))
                    y += 0.5
                x += 0.5
            cands.sort()
            for d2, x, y in cands:
                parts = elev_parts(x, y, val)
                if not all(box_in_vp(b) and not box_hits(b) for b in parts):
                    continue
                ok_room = True
                if reg is not None:
                    for b in parts:
                        if reg.intersects(b) and not reg.contains(b):
                            ok_room = False
                        elif not reg.contains(b) and reg.distance(b) > 14.0:
                            ok_room = False
                if ok_room:
                    chosen = (x, y)
                    print("NOTE elev placed outside room", nm, "dist", round(d2 ** 0.5, 1))
                    break
        if chosen is None:
            chosen = (px, py)
            print("WARN elev no clear spot", nm)
        add_ref("A2 Floor ref", chosen, {"%%P0.000": val})
        ELEV_BOXES.append(elev_box(*chosen))
        nref += 1
        print("elev", nm, val, "paper", (round(chosen[0], 1), round(chosen[1], 1)),
              "shift", (round(chosen[0] - px, 1), round(chosen[1] - py, 1)))
    print("paper refs", nref)

    # ---- 7) freeze floor layers in other frames' viewports ----
    for e in ps.query("VIEWPORT"):
        if e.dxf.id in (CFG.get("freeze_vp_ids") or [2]):
            fl = list(e.frozen_layers)
            for nm in (L_FILL, L_DIM, L_LINE):
                if nm not in fl:
                    fl.append(nm)
            e.frozen_layers = fl
            print("vp", e.dxf.id, "frozen now", len(fl), [x for x in fl if x.startswith("FC-")])
        elif e.dxf.id == VP_ID:
            fl = list(e.frozen_layers)
            # 地面视口必须显示 FF-Floor-平面地面线、冻结 FC-Ltg-地面灯具（152 / 05.127 实测）
            if "FF-Floor-平面地面线" in fl:
                fl.remove("FF-Floor-平面地面线")
            if "FC-Ltg-地面灯具" in {l.dxf.name for l in doc.layers} and "FC-Ltg-地面灯具" not in fl:
                fl.append("FC-Ltg-地面灯具")
            e.frozen_layers = fl
            print("vp", VP_ID, "frozen FC:", [x for x in fl if x.startswith("FC-")])

    # ---- 7c) 所有分图视口锁定；门扇图层只在第一张平面布置图显示（其余视口冻结） ----
    door_layers = [n for n in ("DS-Doors-门板", "DS-Doorswings-门轨迹线") if n in {l.dxf.name for l in doc.layers}]
    for e in ps.query("VIEWPORT"):
        if e.dxf.id == 1:
            continue
        e.dxf.flags = int(e.dxf.flags) | 0x4000  # 视口缩放锁定（同 05.127/152 底图）
        if e.dxf.id != 2:
            fl = list(e.frozen_layers)
            for nm in door_layers:
                if nm not in fl:
                    fl.append(nm)
            e.frozen_layers = fl
    print("vp lock + door-leaf freeze done:", door_layers)

    # ---- 7b) 点图视口：FF-Furn-活动家具 视口颜色覆盖 ACI 251 淡显（不改图层颜色） ----
    if "FF-Furn-活动家具" in {l.dxf.name for l in doc.layers}:
        title_mts = [t for t in ps.query("MTEXT") if "比例" in (t.text or "") and t.dxf.layer == "SH-Notes-图签&文字"]
        vps_all = [v for v in ps.query("VIEWPORT") if v.dxf.id != 1]
        ovl = doc.layers.get("FF-Furn-活动家具").get_vp_overrides()
        hit = []
        for t in title_mts:
            if any(k in (t.text or "") for k in ("灯具定位图", "开关连线图", "强弱电点位图", "给排水定位图")):
                if not vps_all:
                    break
                vp = min(vps_all, key=lambda v: abs(v.dxf.center.x - t.dxf.insert.x))
                ovl.set_color(vp.dxf.handle, 251)
                hit.append((vp.dxf.id, round(t.dxf.insert.x, 1)))
        ovl.commit()
        print("FF-Furn 251 overrides:", hit)

    # ---- title scale ----
    tcfg = CFG.get("title") or {}
    if tcfg:
        kw = tcfg.get("keyword", "地面铺设图")
        old = tcfg.get("old_scale", "1:60")
        new = tcfg.get("scale", "1:50")
        for e in ps.query("MTEXT"):
            if kw in (e.text or "") and old in (e.text or ""):
                e.text = e.text.replace(old, new)
                print("title MTEXT scale fixed ->", repr(e.text))

    # ---- save ----
    doc.saveas(DXF_OUT)
    print("saved", DXF_OUT)
    print("model entities", len(msp), "layout entities", len(ps))
    from collections import Counter
    c = Counter((e.dxf.layer, e.dxftype()) for e in msp if e.dxf.layer in (L_FILL, L_LINE, L_DIM))
    print("new model entities:", dict(c))
    ov = AB.check_paper_overlaps(ps, layers={L_NOTE, L_TXT})
    print("paper annotation overlaps:", len(ov))
    for ta, tb, ar, ba, bb in ov[:20]:
        print("  overlap", ar, repr(ta), ba, "<>", repr(tb), bb)


if __name__ == "__main__":
    main()
