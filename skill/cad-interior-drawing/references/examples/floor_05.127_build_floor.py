# -*- coding: utf-8 -*-
"""05.127 标准层户型平面系统图 —— 地面铺装图（模型绘制 + 布局1第二个图框显示 + 标注）
依据 152 首层户型地面铺装图学习模板。
"""
import json, math, os, sys, ezdxf
from shapely.geometry import Polygon, LineString, box, MultiPolygon, MultiLineString, GeometryCollection
sys.path.insert(0, os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "scripts")))
import annot_blocks as AB

W = r"C:\Users\陈泽禹\.dsh\skills\cad-interior-drawing\work\05.127地面铺装图-20261224"
DXF_IN = W + r"\05.127标准层户型平面系统图.dxf"
DXF_OUT = W + r"\05.127标准层户型平面系统图_ground.dxf"

doc = ezdxf.readfile(DXF_IN)
msp = doc.modelspace()
ps = doc.layouts.get("布局1")

rooms = json.load(open(W + r"\rooms.json", encoding="utf-8"))
def room_poly(g):
    p = rooms[g][0]
    pg = Polygon(p["ext"], p["holes"])
    if not pg.is_valid:
        pg = pg.buffer(0)
    return pg
POLY = {g: room_poly(g) for g in rooms}

# ---- 绿色完成面线（FD-FINISHED-完成面，比墙皮内缩 30mm）：只存在于厨房/主卫/公卫 ----
# 用户 2026-12-25：地面地砖填充线段以绿色完成面为第一优先级，不跨过完成面顶到黄色原始墙体线；
# 若该空间无完成面线则可以到头（客厅/餐厅/玄关/书房/主卧/次卧/阳台无完成面线 → 仍到墙皮）。
# 以下闭合轮廓由 FD-FINISHED-完成面 层线段拼合（门洞/开口处沿完成面延长线闭合）。
FINISHED = {
    "kitchen": [(505158.6, -93428.7), (504568.6, -93428.7), (504568.6, -92288.8),
                (505368.6, -92288.8), (505368.6, -91838.8), (506618.6, -91838.8),
                (507458.6, -91838.8), (508128.6, -91838.8), (508128.6, -93428.7),
                (507558.6, -93428.7)],
    "bath_master": [(503208.6, -98368.7), (503208.6, -98388.7), (500868.6, -98388.7),
                    (500868.6, -96638.7), (502958.6, -96638.7), (502958.6, -96888.7),
                    (503208.6, -96888.7), (503208.6, -97518.7)],
    "bath_pub": [(503208.6, -95828.7), (503208.6, -96398.7), (502368.6, -96398.7),
                 (502368.6, -95608.7), (502208.6, -95608.7), (502208.6, -96398.7),
                 (501118.6, -96398.7), (501118.6, -96138.7), (500868.6, -96138.7),
                 (500868.6, -94738.7), (502208.6, -94738.7), (502208.6, -94758.7),
                 (502368.6, -94758.7), (502368.6, -94708.7), (503208.6, -94708.7)],
}
CLIP = {g: POLY[g] for g in POLY}
for _k, _pts in FINISHED.items():
    _fp = Polygon(_pts).buffer(0)
    _inter = POLY[_k].intersection(_fp)
    if isinstance(_inter, MultiPolygon):
        _parts = sorted(_inter.geoms, key=lambda g: -g.area)
        print("finished clip parts", _k, [round(g.area / 1e6, 3) for g in _parts])
        _inter = _parts[0]
    if isinstance(_inter, Polygon) and not _inter.is_empty:
        CLIP[_k] = _inter
        print("finished clip", _k, round(_inter.area / 1e6, 2), "m2")
    else:
        print("WARN finished clip empty", _k)

# ---- 起铺点（用户 2026-12-25 新规）----
# 客厅：以客厅阳角为 800×800 起始交汇点，左右上下铺排；
#       用户 2026-12-25 14:17：原 y=-97338.7 离次卧门口外侧墙体 y=-97428.7 只差 90（<1/3 整砖），
#       整体排版线下移 90 → y=-97428.7，与次卧门口外侧墙体平齐，不留 90 空档；
#       下移后客厅上下切砖：南 497.4 / 北 662.6，左右 396.4 / 402.5，均 ≥ 266.7。
# 厨房：最靠近门一侧短墙（西墙）完成面交点 (504568.6,-93428.7)。
# 主卫/公卫：门侧短墙（东墙 x=503208.6 完成面）与南墙完成面交点：(503208.6,-98388.7) / (503208.6,-96398.7)。
START = {
    "tile_main": (504538.6, -97428.7, 800, 800),
    "kitchen": (504568.6, -93428.7, 800, 800),
    "bath_master": (503208.6, -98388.7, 800, 400),
    "bath_pub": (503208.6, -96398.7, 800, 400),
}

# ---- layers ----
if "FC-Floor-地面线" not in doc.layers:
    doc.layers.add("FC-Floor-地面线", color=137, linetype="Continuous")
for nm in ("FC-Floor-地面填充", "FC-DIM-地面尺寸定位", "FC-Floor-地面线"):
    ly = doc.layers.get(nm)
    print("layer", nm, "color", ly.dxf.color, "lt", ly.dxf.linetype)

L_FILL = "FC-Floor-地面填充"
L_LINE = "FC-Floor-地面线"
L_DIM = "FC-DIM-地面尺寸定位"
L_NOTE = "SH-Notes-图签&文字"
L_TXT = "SH-文字-DDC"

# ---- brush pattern definitions (用户笔刷文件 CAD材质填充笔刷版.dwg → brush.dxf) ----
# 自定义图案（大理石1/大理石2）不在 ezdxf 内置图案库里，只写名字会回落 ANSI31 单线；
# 必须把笔刷 HATCH 里的 pattern 定义（pattern.lines）原样复制过来——等价于 CAD 里把笔刷填充 MA 刷过去。
BRUSH_DXF = os.path.join(W, "brush", "brush.dxf")
BRUSH_DEFS = {}
if os.path.exists(BRUSH_DXF):
    from ezdxf import bbox as _bb
    _bdoc = ezdxf.readfile(BRUSH_DXF)
    for _h in _bdoc.modelspace().query("HATCH"):
        _nm = _h.dxf.pattern_name
        if _nm in ("大理石1", "大理石2") and _nm not in BRUSH_DEFS and _h.pattern is not None and len(_h.pattern.lines):
            _ext = _bb.extents([_h])
            BRUSH_DEFS[_nm] = dict(
                lines=[(ln.angle, (ln.base_point.x, ln.base_point.y), (ln.offset.x, ln.offset.y), list(ln.dash_length_items))
                       for ln in _h.pattern.lines],
                scale=_h.dxf.pattern_scale, angle=_h.dxf.pattern_angle,
                pattern_type=_h.dxf.pattern_type, hatch_style=_h.dxf.hatch_style,
                bbox=(_ext.extmin.x, _ext.extmin.y),
            )
            print("brush def", _nm, "lines", len(BRUSH_DEFS[_nm]["lines"]), "scale", BRUSH_DEFS[_nm]["scale"],
                  "angle", BRUSH_DEFS[_nm]["angle"], "ptype", BRUSH_DEFS[_nm]["pattern_type"])

# ---- hatch helper ----
def add_hatch(pg, pattern, scale, angle, style=0):
    h = msp.add_hatch(color=256, dxfattribs={"layer": L_FILL})
    bd = BRUSH_DEFS.get(pattern)
    pts = [(round(x, 1), round(y, 1)) for x, y in pg.exterior.coords]
    if bd is not None:
        # 笔刷定义里的 pattern.lines 已是 scale/angle 变换后的有效定义（AutoCAD 写盘即如此），
        # 所以按 factor=1/angle=0 原样写入，再单独把 pattern_scale/angle/pattern_type 写成笔刷值；
        # 基点整体平移，使图案相对目标边界左下角的相位与笔刷色块一致。
        bx0 = min(p[0] for p in pts); by0 = min(p[1] for p in pts)
        dx = bx0 - bd["bbox"][0]; dy = by0 - bd["bbox"][1]
        defs = [(ang, (bp[0] + dx, bp[1] + dy), off, list(dash)) for ang, bp, off, dash in bd["lines"]]
        h.set_pattern_fill(pattern, scale=1.0, angle=0.0, style=style, pattern_type=2, definition=defs)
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


# ---- wall-face coordinate snapping for clean dim values ----
import bisect
def is_wall_layer(n):
    n = (n or "").upper()
    if n.startswith("WINDOW_TEXT"): return False
    return any(k in n for k in ("WALL","WZ-奇","TCHSYS"))
_xs, _ys = set(), set()
for e in msp:
    lay = e.dxf.layer
    if not is_wall_layer(lay): continue
    t = e.dxftype()
    pts = []
    if t == "LINE":
        pts = [e.dxf.start, e.dxf.end]
    elif t == "LWPOLYLINE":
        pts = list(e.vertices())
    elif t == "POLYLINE":
        pts = [v.dxf.location for v in e.vertices]
    for p in pts:
        if hasattr(p, "x"):
            x, y = p.x, p.y
        else:
            x, y = p[0], p[1]
        if 499000 < x < 514000 and -105000 < y < -89000:
            _xs.add(round(x, 1)); _ys.add(round(y, 1))
WALL_X = sorted(_xs); WALL_Y = sorted(_ys)
print("wall coords", len(WALL_X), len(WALL_Y))
def snap(v, arr, tol=30.0):
    i = bisect.bisect_left(arr, v)
    cand = [arr[j] for j in (i - 1, i, i + 1) if 0 <= j < len(arr)]
    if not cand: return round(v, 1)
    best = min(cand, key=lambda c: abs(c - v))
    return best if abs(best - v) <= tol else round(v, 1)

# ---- 1) wood floors: study/master/bed2 -> DOLMIT 15 @90 ----
for g in ("study", "master", "bed2"):
    add_hatch(POLY[g], "DOLMIT", 15.0, 90.0, style=1)
    print("wood hatch", g, round(POLY[g].area/1e6, 2), "m2")

# ---- 2) shower stone: 用户 2026-12-25 笔刷规则（CAD材质填充笔刷版.dwg）----
#   淋浴房挡水条边线开始往内填「石材填充2」：笔刷无字面「石材填充2」标签，按 agent 规则②取
#   石材/大理石数字族 → 大理石填充2 = pattern 大理石2, scale 1, angle 0；挡水条本身沿用 AR-CONC。
stone_polys = []
# 主卫
stone_polys.append(("主卫淋浴地面", Polygon([(500918.6,-97408.7),(502078.6,-97408.7),(502078.6,-96738.7),(500918.6,-96738.7)]), "大理石2", 1.0, 0.0))
stone_polys.append(("主卫挡水条南", Polygon([(500868.6,-97538.7),(502208.6,-97538.7),(502208.6,-97458.7),(500868.6,-97458.7)]), "AR-CONC", 1.0, 0.0))
stone_polys.append(("主卫挡水条东", Polygon([(502128.6,-97458.7),(502208.6,-97458.7),(502208.6,-96638.7),(502128.6,-96638.7)]), "AR-CONC", 1.0, 0.0))
# 公卫
stone_polys.append(("公卫淋浴地面", Polygon([(500918.6,-95668.7),(501983.6,-95668.7),(501983.6,-96298.7),(501168.6,-96298.7),(501168.6,-96088.7),(500918.6,-96088.7)]), "大理石2", 1.0, 0.0))
stone_polys.append(("公卫挡水条北", Polygon([(500868.6,-95618.7),(502113.6,-95618.7),(502113.6,-95538.7),(500868.6,-95538.7)]), "AR-CONC", 1.0, 0.0))
stone_polys.append(("公卫挡水条东", Polygon([(502033.6,-95618.7),(502113.6,-95618.7),(502113.6,-96398.7),(502033.6,-96398.7)]), "AR-CONC", 1.0, 0.0))
for nm, pg, pat_, sc_, ang_ in stone_polys:
    add_hatch(pg, pat_, sc_, ang_, style=0)
    print("stone hatch", nm, pat_, sc_, ang_, round(pg.area/1e6, 3), "m2")

# ---- 3) tile grid lines on FC-Floor-地面填充 ----
lines_added = set()
def add_line(p1, p2, layer):
    key = (layer, round(p1[0],1), round(p1[1],1), round(p2[0],1), round(p2[1],1))
    rkey = (layer, key[3], key[4], key[1], key[2])
    if key in lines_added or rkey in lines_added:
        return 0
    lines_added.add(key)
    msp.add_line((round(p1[0],1), round(p1[1],1)), (round(p2[0],1), round(p2[1],1)),
                 dxfattribs={"layer": layer, "color": 256})
    return 1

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

grid(CLIP["tile_main"], *START["tile_main"], "餐厅+客厅+玄关 800")
grid(CLIP["kitchen"], *START["kitchen"], "厨房 800")
grid(CLIP["bath_master"], *START["bath_master"], "主卫 800x400")
grid(CLIP["bath_pub"], *START["bath_pub"], "公卫 800x400")

# ---- 4) threshold stone lines on FC-Floor-地面线 ----
# 用户 2026-12-25：门槛石线 = 墙体两侧之间（跨墙厚）的线，画在门洞两端门垛处（各 2 条短横/竖线）
doors = [
    ("书房门", "h", -94528.7, -94708.7, 503358.6, 504308.6),
    # 公卫门/主卫门：卫生间侧（西侧）墙皮 x=503238.6 有绿色完成面线 x=503208.6（内缩30）→ 门槛石从完成面起算
    ("公卫门", "v", 503208.6, 503338.6, -95828.7, -94708.7),
    ("主卫门", "v", 503208.6, 503338.6, -97438.7, -98368.7),
    ("主卧套间门", "h", -97338.7, -97438.7, 503373.6, 504323.6),
    # 厨房推拉门：厨房侧（北侧）墙皮 y=-93458.7 有绿色完成面线 y=-93428.7 → 门槛石从完成面起算
    ("厨房推拉门", "h", -93428.7, -93558.7, 505158.6, 507558.6),
    ("入户门", "h", -95978.7, -96158.7, 510858.6, 511958.6),
    ("次卧门", "h", -97428.7, -97608.7, 509438.6, 510388.6),
    ("客厅阳台门", "h", -101128.7, -101348.7, 505288.6, 508588.6),
]
nt = 0
for nm, ori, a, b, c, e in doors:
    if ori == "h":
        # 横墙门：a,b=墙两面 y；c,e=洞口两端 x
        # 门槛石线 = 沿门洞两侧墙皮的长线 + 门垛处跨墙厚的端线（闭合矩形，4 条）
        nt += add_line((c, a), (e, a), L_LINE)
        nt += add_line((c, b), (e, b), L_LINE)
        nt += add_line((c, a), (c, b), L_LINE)
        nt += add_line((e, a), (e, b), L_LINE)
    else:
        # 竖墙门：a,b=墙两面 x；c,e=洞口两端 y
        nt += add_line((a, c), (a, e), L_LINE)
        nt += add_line((b, c), (b, e), L_LINE)
        nt += add_line((a, c), (b, c), L_LINE)
        nt += add_line((a, e), (b, e), L_LINE)
    print("threshold", nm)
print("threshold lines", nt)

# ---- 4b) threshold stone hatch: 门槛石线范围内填「石材填充1」 ----
# 用户 2026-12-25 笔刷规则：石材填充1 → 大理石填充1 = pattern 大理石1, scale 150, angle 90
for nm, ori, a, b, c, e in doors:
    if ori == "h":
        pg = Polygon([(c, a), (e, a), (e, b), (c, b)])
    else:
        pg = Polygon([(a, c), (b, c), (b, e), (a, e)])
    add_hatch(pg, "大理石1", 150.0, 90.0, style=0)
    print("threshold hatch", nm, round(pg.area/1e6, 3), "m2")

# ---- viewport (frame 2) mapping model -> paper ----
vp = None
for e in ps.query("VIEWPORT"):
    if e.dxf.id == 3:
        vp = e; break
assert vp is not None
p2m = vp.dxf.height / vp.dxf.view_height
cx, cy = vp.dxf.center.x, vp.dxf.center.y
vc = vp.dxf.view_center_point
print("vp3 p2m", p2m, "center", (cx, cy), "vc", (vc.x, vc.y))
VP_RECT = (cx - vp.dxf.width / 2.0, cy - vp.dxf.height / 2.0, cx + vp.dxf.width / 2.0, cy + vp.dxf.height / 2.0)

def m2p(x, y):
    return (cx + (x - vc.x) * p2m, cy + (y - vc.y) * p2m)

from ezdxf import bbox as ebbox
DIM_PBOX = []   # paper-space bbox of every ground dimension (used to keep elevation tags clear)
AVOID_PAPER = []   # paper-space boxes that dimensions must not cover (elevation / slope / material tags)
AVOID_LINES = []   # paper-space leader polylines that dimensions must not cover

def dim_box_h(xs, xe, y, ydim):
    """纸面近似包围盒：水平尺寸（界线 + 尺寸线 + 上方文字）"""
    a = m2p(xs, y); b = m2p(xe, y); c = m2p((xs + xe) / 2.0, ydim)
    return box(a[0] - 0.5, min(a[1], c[1]) - 0.5, b[0] + 0.5, max(a[1], c[1] + 3.6))

def dim_box_v(ys, ye, x, xdim):
    """纸面近似包围盒：竖向尺寸（界线 + 尺寸线 + 左侧文字）"""
    a = m2p(x, ys); b = m2p(x, ye); c = m2p(xdim, (ys + ye) / 2.0)
    return box(min(a[0], c[0] - 3.6), a[1] - 0.5, max(a[0], c[0]) + 0.5, b[1] + 0.5)

DIM_TXT_BOXES = []   # 每个尺寸文字（纸面）的近似盒，用户要求尺寸文字不得互相重合
DIM_LINE_BOXES = []  # 每根尺寸线（纸面细条），标高块三角不得压在尺寸线上

def _fmt_num(v):
    s = f"{abs(v):.1f}".rstrip("0").rstrip(".")
    return s if s else "0"

def _txt_w(v):
    """HBA_50 纸面字高 2.5mm，数字宽约 0.6h/字（按实际字宽估，不加多余余量）"""
    return len(_fmt_num(v)) * 0.6 * 2.5

def _seg_text_box(kind, a, b, base, v):
    """单段尺寸文字的纸面近似盒（按文字实际长度算：水平在尺寸线上方居中；竖向在尺寸线左侧竖排）"""
    mid = (a + b) / 2.0
    w = _txt_w(b - a)
    if kind == "h":
        mx, my = m2p(mid, v)
        return box(mx - w / 2.0, my + 0.6, mx + w / 2.0, my + 3.1)
    mx, my = m2p(v, mid)
    return box(mx - 3.0, my - w / 2.0, mx - 0.5, my + w / 2.0)

def _chain_text_boxes(kind, span, nodes, base, v):
    """候选尺寸链各段文字的纸面近似盒（水平：尺寸线上方居中；竖向：尺寸线左侧竖排）。"""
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

def _dim_text_box(kind, a, b, base, v):
    return _seg_text_box(kind, a, b, base, v)

# ---- 5) dimensions on FC-DIM-地面尺寸定位, HBA_50 ----
dim_count = 0
dim_errors = 0
def dim_h(xs, xe, y, ydim, text="<>"):
    global dim_count, dim_errors
    mc = msp.add_linear_dim(base=((xs + xe) / 2, ydim), p1=(xs, y), p2=(xe, y), angle=0,
                            dimstyle="HBA_50", text=text,
                            dxfattribs={"layer": L_DIM})
    try:
        d = mc.render()
        dim_count += 1
        ent = getattr(d, "dimension", d)
        bb = ebbox.extents([ent])
        if bb.has_data:
            a_ = m2p(bb.extmin.x, bb.extmin.y); b_ = m2p(bb.extmax.x, bb.extmax.y)
            DIM_PBOX.append(box(a_[0], a_[1], b_[0], b_[1]))
        DIM_TXT_BOXES.append(_dim_text_box("h", xs, xe, y, ydim))
        pa = m2p(xs, ydim); pb = m2p(xe, ydim)
        DIM_LINE_BOXES.append(box(min(pa[0], pb[0]), pa[1] - 0.25, max(pa[0], pb[0]), pa[1] + 0.25))
    except Exception as ex:
        dim_errors += 1; print("dimH fail", xs, xe, ex)

def dim_v(ys, ye, x, xdim, text="<>"):
    global dim_count, dim_errors
    mc = msp.add_linear_dim(base=(xdim, (ys + ye) / 2), p1=(x, ys), p2=(x, ye), angle=90,
                            dimstyle="HBA_50", text=text,
                            dxfattribs={"layer": L_DIM})
    try:
        d = mc.render()
        dim_count += 1
        ent = getattr(d, "dimension", d)
        bb = ebbox.extents([ent])
        if bb.has_data:
            a_ = m2p(bb.extmin.x, bb.extmin.y); b_ = m2p(bb.extmax.x, bb.extmax.y)
            DIM_PBOX.append(box(a_[0], a_[1], b_[0], b_[1]))
        DIM_TXT_BOXES.append(_dim_text_box("v", ys, ye, x, xdim))
        pa = m2p(xdim, ys); pb = m2p(xdim, ye)
        DIM_LINE_BOXES.append(box(pa[0] - 0.25, min(pa[1], pb[1]), pa[0] + 0.25, max(pa[1], pb[1])))
    except Exception as ex:
        dim_errors += 1; print("dimV fail", ys, ye, ex)

# ---- obstacle boxes (fixtures / furniture / drains / door panels) so dims don't cover them ----
# 地面铺设图视口已冻结 FF-Fixt/FF-Furn/FF-Equip/DS-Doors-门板，家具洁具在图面上不显示，
# 只有地漏符号（FC-Floor-地漏 / WA-Water-给排水）是图面可见的图块，尺寸线只需避让它们。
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

def longest_seg(inter):
    ss = segs_from_inter(inter)
    if not ss:
        return None
    return max(ss, key=lambda s: s.length)

def lines_in(anchor, pitch, lo, hi, margin=29.0):
    """网格线位置：anchor + k*pitch，严格落在 (lo+margin, hi-margin) 内。"""
    k0 = math.ceil((lo + margin - anchor) / pitch)
    k1 = math.floor((hi - margin - anchor) / pitch)
    return [anchor + k * pitch for k in range(k0, k1 + 1)]

def _dimline_ok(pbuf, pts, obst, n=41):
    """尺寸线两端各让 150mm（尺寸界线位置贴边墙），中段采样点须全在按 120mm 内缩的房间地板里，
    且整条线不压洁具/家具/地漏/门板。"""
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

DEBUG_PICK = bool(os.environ.get("DEBUG_PICK"))
def _paper_ok(b):
    """候选尺寸的纸面近似包围盒不得压标高块 / 找坡块 / 材质标签 / 索引线"""
    for ab in AVOID_PAPER:
        if b.intersects(ab):
            if DEBUG_PICK: print("    paper hit box", [round(q,1) for q in ab.bounds])
            return False
    bb2 = b.buffer(0.3)
    for ln in AVOID_LINES:
        if ln.intersects(bb2):
            if DEBUG_PICK: print("    paper hit line", [round(q,1) for q in ln.bounds])
            return False
    return True

def _pick_dim_offset(poly, pts_maker, base, pref_sign, obst, kind=None, span=None, nodes=None):
    """尺寸线偏移：从 base 往首选侧（偏房间质心）找第一个不穿淋浴/地漏/墙、且纸面不压标高/找坡/标签/索引线、
    且尺寸文字不与已有尺寸文字/淋浴尺寸/标注文字重合的偏移；都不行再换另一侧。"""
    pbuf = poly.buffer(-110.0)
    # 用户 2026-12-25 15:30（m05206）：尺寸偏移改回原样（150 起），不要贴到地面材料线（网格线）上
    offs = [150, 250, 300, 400, 550, 700, 850, 1000, 1150, 1300, 1450, 1600, 1800, 2000, 2300, 2600, 3000, 3400]
    for sign in (pref_sign, -pref_sign):
        for d in offs:
            v = base + sign * d
            tbs = []
            if kind in ("h", "v") and span is not None:
                tbs = _chain_text_boxes(kind, span, nodes, base, v)
                # 1) 纸面避让（标高/找坡文字/材质标签/起铺点符号）：只按尺寸文字盒判，不按整段尺寸包围盒
                hit = None
                for t_ in tbs:
                    for u_ in AVOID_PAPER:
                        if t_.intersects(u_.buffer(0.2)):
                            hit = u_; break
                    if hit is not None:
                        break
                if hit is not None:
                    if DEBUG_PICK: print("  pick", kind, round(v,1), "reject paper", [round(q,1) for q in hit.bounds])
                    continue
                # 2) 尺寸文字不得与已有尺寸文字/淋浴尺寸/标高块/起铺点/找坡文字重合
                hit = None
                for t_ in tbs:
                    for u_ in DIM_TXT_BOXES + SHOWER_DIM_BOXES + ELEV_BOXES + TAG_BOXES + SYM_BOXES + SLOPE_TXT_BOXES:
                        if t_.intersects(u_.buffer(0.2)):
                            hit = u_; break
                    if hit is not None:
                        break
                if hit is not None:
                    if DEBUG_PICK: print("  pick", kind, round(v,1), "reject text overlap", [round(q,1) for q in hit.bounds])
                    continue
            if _dimline_ok(pbuf, pts_maker(v), obst):
                return v
            if DEBUG_PICK: print("  pick", kind, round(v,1), "reject dimline")
    if DEBUG_PICK: print("  pick none", base + pref_sign * 300.0)
    return None

def module_chain(poly, xb, yb, px, py, spec, label):
    """地面规格尺寸（用户 2026-12-25 定）：尺寸端点必须落在地砖网格线的交点上，
    沿一根网格线、量相邻网格交点之间的整砖尺寸（800 / 400）；
    同时补齐两端切砖尺寸：最外一根网格线 → 边墙/完成面/地面线，不得漏标最后一根线到边的尺寸。
    尺寸线位置自动避让淋浴/洁具/家具/地漏/门板，不穿墙（用户 2026-12-25 10:42 要求）。"""
    minx, miny, maxx, maxy = poly.bounds
    cen = poly.centroid
    near = [o for o in obstacles if o.intersects(box(minx - 200, miny - 200, maxx + 200, maxy + 200))]
    # --- 水平链：在房内水平网格线里按长度从长到短试，选第一条能放下尺寸线的（不压找坡/标高/地漏、不穿淋浴） ---
    cands = []
    for y in lines_in(yb, py, miny, maxy):
        seg = longest_seg(LineString([(minx - 10, y), (maxx + 10, y)]).intersection(poly))
        if seg:
            cands.append((seg.length, y, seg))
    cands.sort(key=lambda t: -t[0])
    best = None
    for L_, y, seg in cands:
        xs, xe = sorted([seg.coords[0][0], seg.coords[-1][0]])
        # 切砖端点吸附墙皮/门槛石线坐标（栅格内缩 7.5mm → 量到真实墙皮，卫生间东端即门槛石线 503238.6）
        xs, xe = snap(xs, WALL_X, 10.0), snap(xe, WALL_X, 10.0)
        gx_ = lines_in(xb, px, xs, xe)
        ydim = _pick_dim_offset(poly, lambda v, xs=xs, xe=xe: [(xs, v), (xe, v)], y,
                                1.0 if cen.y > y else -1.0, near, "h", (xs, xe), gx_)
        if ydim is not None:
            best = (y, seg, ydim, xs, xe); break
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
                dim_h(xs, gx[0], yg, ydim)          # 左端切砖：边墙/完成面 → 首根网格线
            for a, b in zip(gx, gx[1:]):
                dim_h(a, b, yg, ydim)
            if xe - gx[-1] > 0.5:
                dim_h(gx[-1], xe, yg, ydim)         # 右端切砖：末根网格线 → 边墙/完成面
        else:
            dim_h(xs, xe, yg, ydim)
        print(f"module_x {label}: line y={yg:.1f} seg {xs:.1f}..{xe:.1f} ydim={ydim:.1f} nodes {len(gx)} cuts L={gx[0]-xs if gx else 0:.1f} R={xe-gx[-1] if gx else 0:.1f}")
    # --- 竖向链：在房内竖向网格线里按长度从长到短试 ---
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
            best = (x, seg, xdim, ys, ye); break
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
                dim_v(ys, gy[0], xg, xdim)          # 下端切砖
            for a, b in zip(gy, gy[1:]):
                dim_v(a, b, xg, xdim)
            if ye - gy[-1] > 0.5:
                dim_v(gy[-1], ye, xg, xdim)         # 上端切砖
        else:
            dim_v(ys, ye, xg, xdim)
        print(f"module_y {label}: line x={xg:.1f} seg {ys:.1f}..{ye:.1f} xdim={xdim:.1f} nodes {len(gy)} cuts B={gy[0]-ys if gy else 0:.1f} T={ye-gy[-1] if gy else 0:.1f}")

# ---- 5) dimensions 的创建放到纸面标注（材质索引/找坡/标高）之后执行，见下方 build_dims()，
#         这样尺寸线位置可以主动避让纸面上的标高块/找坡块/索引线，避免相互压字 ----
# 用户 2026-12-25 15:30（m05206）：淋浴/挡水条尺寸改回原固定位置（(10) 版），不再做候选选择器
SHOWER_DIM_SPECS = [
    ("v", -97408.7, -96738.7, 501950),   # 主卫淋浴地面深 670
    ("v", -97538.7, -97458.7, 502330),   # 主卫挡水条宽 80
    ("v", -96298.7, -95668.7, 501930),   # 公卫淋浴地面深 630
    ("h", 500918.6, 501168.6, -96150),   # 公卫淋浴缺口宽 250
    ("v", -95618.7, -95538.7, 502330),   # 公卫挡水条宽 80
]
SHOWER_DIM_BOXES = []

def build_dims():
    """地面尺寸标注：先建纸面标注，再放尺寸，尺寸线自动避让纸面标高/找坡/索引线与地漏符号"""
    AVOID_PAPER[:] = list(TAG_BOXES) + list(SLOPE_BOXES) + list(SYM_BOXES)
    AVOID_LINES[:] = []   # 材质索引线从材质中心拉出、必穿平面，用户只要求尺寸不压标高块/找坡块/图块，不避索引线
    module_chain(CLIP["tile_main"], *START["tile_main"], "800", "餐厅+客厅+玄关")
    module_chain(CLIP["kitchen"], *START["kitchen"], "800", "厨房")
    module_chain(CLIP["bath_master"], *START["bath_master"], "800x400", "主卫")
    module_chain(CLIP["bath_pub"], *START["bath_pub"], "800x400", "公卫")
    for kind, a_, b_, d_ in SHOWER_DIM_SPECS:
        if kind == "v":
            dim_v(a_, b_, d_, d_)
        else:
            dim_h(a_, b_, d_, d_)
        SHOWER_DIM_BOXES.append(_seg_text_box(kind, a_, b_, d_, d_))
        print("shower dim", kind, a_, b_, "at", d_)
    print("dims added", dim_count, "errors", dim_errors)
    # 复核（用户 2026-12-25 14:17：尺寸标注文字不得重合）：
    # ① 尺寸文字盒之间两两不重合；② 尺寸文字盒不与标高块/起铺点/找坡文字/材质标签重合
    bad = 0
    ann_txt = list(TAG_BOXES) + list(SLOPE_TXT_BOXES) + list(SYM_BOXES)
    for i, db in enumerate(DIM_TXT_BOXES):
        hit = False
        for j, db2 in enumerate(DIM_TXT_BOXES):
            if i != j and db.intersects(db2):
                hit = True; break
        if not hit:
            for ab in ann_txt:
                if db.intersects(ab):
                    hit = True; break
        if hit:
            bad += 1
            print("WARN dim text overlaps", [round(v, 1) for v in db.bounds])
    # 信息项：尺寸线/界线穿过找坡箭杆（细线，无法避免，不计错）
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
        print("MISSING BLOCK", bname); return None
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
TAG_BOXES = []
LEAD_SEGS = []
SLOPE_BOXES = []
ELEV_BOXES = []

# 找坡符号：输出文档里的 DDC 属性改为中心对齐、放杆中上方（字在中间；只改本输出 DXF）
blk_slope = doc.blocks.get("找坡符号")
if blk_slope is not None:
    for atd in blk_slope.query("ATTDEF"):
        if atd.dxf.tag == "DDC":
            atd.dxf.halign = 1
            atd.dxf.valign = 0
            atd.dxf.insert = (3.736, 1.80)
            atd.dxf.align_point = (3.736, 1.80)

# ---- 6a) material tags first (paper space), record boxes & leader segments ----
# 每个空间地面材质中心点(模型) -> 布局外空白边材料索引标签（用户 2026-12-25 定）
mat_spaces = [
    # name, WD, number, label, material centre (model), column
    ("书房",      "WF", "01", "强化地板",            (502178, -93392),     "L"),
    ("公卫",      "CT", "01", "地砖(400*800)",       (502726, -95273),     "L"),
    ("公卫挡水条", "ST", "02", "人造石(挡水条)",       (501490, -95578),     "L"),
    ("公卫淋浴",  "ST", "01", "石材(淋浴房地面)",     (501416, -95966),     "L"),
    ("主卫淋浴",  "ST", "01", "石材(淋浴房地面)",     (501499, -97074),     "L"),
    ("门槛石",    "ST", "01", "门槛石（余同未标）",   (503848.6, -97388.7), "L"),
    ("主卫",      "CT", "01", "地砖(400*800)",       (501932, -97924),     "L"),
    ("主卧",      "WF", "01", "强化地板",            (502205, -100498),    "L"),
    ("厨房",      "CT", "01", "地砖(800*800)",       (506350, -92600),     "R"),
    ("餐厅",      "CT", "01", "地砖(800*800)",       (505733, -95254),     "R"),
    ("玄关",      "CT", "01", "地砖(800*800)",       (510895, -96943),     "R"),
    ("客厅",      "CT", "01", "地砖(800*800)",       (505926, -99309),     "R"),
    ("次卧",      "WF", "01", "强化地板",            (510544, -99561),     "R"),
]
# 标签列锚点：距“布局框”（地面图视口矩形）左右各 50mm，随视口实时算，不写死坐标
col_x = AB.material_tag_columns(vp)
print("material columns x:", {k: round(v, 2) for k, v in col_x.items()},
      "vp x-range", round(cx - vp.dxf.width / 2, 2), round(cx + vp.dxf.width / 2, 2))
min_gap = 11.5
for col in ("L", "R"):
    items = []
    for nm, wd, num, label, src, c in mat_spaces:
        if c == col:
            p = m2p(*src)
            items.append((nm, wd, num, label, src, p))
    items.sort(key=lambda t: -t[5][1])   # top -> bottom
    y = None
    for nm, wd, num, label, src, p in items:
        desired = p[1] - 1.5            # attach y+1.5 == source py -> horizontal leader
        y = desired if y is None else min(desired, y - min_gap)
        x = col_x[col]
        AB.add_material_tag(ps, doc, x, y, wd, num, label, layer=L_NOTE,
                            leader_from=p, leader_layer="0", arrow_size=AB.LEADER_ARROW)
        nref += 1
        TAG_BOXES.append(box(x - 0.5, y - 4.6, x + AB.TAG_W + 0.6, y + 5.0))
        ay = y + 1.5
        if p[0] <= x + AB.TAG_W / 2.0:
            ax = x; bend_x = ax - AB.LEADER_LANDING
        else:
            ax = x + AB.TAG_W; bend_x = ax + AB.LEADER_LANDING
        if abs(ay - p[1]) < 0.05:
            LEAD_SEGS.append([(p[0], p[1]), (ax, ay)])
        else:
            LEAD_SEGS.append([(p[0], p[1]), (bend_x, ay), (ax, ay)])
        print("material", nm, label, wd, num, "paper", (round(x, 1), round(y, 1)),
              "src", (round(p[0], 1), round(p[1], 1)))

# ---- 6b) slope symbols: `找坡符号` 块（用户 m05206：改回原样式，不修改样式，只增加主卫右侧上边一个地漏找坡）----
# 块几何：箭尖 local (0.1616,1.2728) 指向 -x，杆长到 x=7.311；DDC 文字中心 local (3.736,1.80)
# 放置公式（px,py = m2p(地漏模型点)）：up → rot270 ins=(px-1.2728, py-2.0+0.1616)；
# down → rot90 ins=(px+1.2728, py+2.0-0.1616)；right → rot0 xscale=-1 ins=(px-2.0+0.1616, py-1.2728)
SLOPE_TXT_BOXES = []
SLOPE_SEGS = []
SHOWER_M = Polygon([(500918.6, -96638.7), (502078.6, -96638.7), (502078.6, -97408.7), (500918.6, -97408.7)])
SHOWER_P = Polygon([(500868.6, -95538.7), (502113.6, -95538.7), (502113.6, -96398.7), (500868.6, -96398.7)])
slopes = [
    ("主卫淋浴", 501408.6, -96638.7, "up"),
    ("公卫淋浴", 501621.1, -96398.7, "down"),
    ("主卫干区", 501218.6, -98218.7, "right"),
    ("公卫干区", 503038.6, -96048.7, "down"),
    ("主卫右上", 502308.6, -96638.7, "up"),      # 新增：主卫右侧上边地漏 WA A$C223C6360
]
for nm, dx_, dy_, kind in slopes:
    px, py = m2p(dx_, dy_)
    if kind == "up":
        rot, xs_ = 270.0, 1.0
        ins = (px - 1.2728, py - 2.0 + 0.1616)
        sb = box(px - 0.7, py - 2.0, px + 0.7, py + 5.15)
        tx, ty = px + 0.527, py - 5.574
        tb = box(tx - 1.0, ty - 3.0, tx + 1.0, ty + 3.0)   # 字高 2.0，竖排后横向半宽 1.0
        SLOPE_SEGS.append(LineString([(px, py - 2.0), (px, py + 5.15)]))
    elif kind == "down":
        rot, xs_ = 90.0, 1.0
        ins = (px + 1.2728, py + 2.0 - 0.1616)
        sb = box(px - 0.7, py - 5.15, px + 0.7, py + 2.0)
        tx, ty = px - 0.527, py + 5.574
        tb = box(tx - 1.0, ty - 3.0, tx + 1.0, ty + 3.0)
        SLOPE_SEGS.append(LineString([(px, py + 2.0), (px, py - 5.15)]))
    else:  # right
        rot, xs_ = 0.0, -1.0
        ins = (px - 2.0 + 0.1616, py - 1.2728)
        sb = box(px - 2.0, py - 0.7, px + 5.15, py + 0.7)
        tx, ty = px - 5.574, py + 0.527
        tb = box(tx - 3.0, ty - 1.0, tx + 3.0, ty + 1.0)
        SLOPE_SEGS.append(LineString([(px - 2.0, py), (px + 5.15, py)]))
    add_ref("找坡符号", ins, {"DDC": "i=1%"}, rotation=rot, xscale=xs_)
    SLOPE_TXT_BOXES.append(tb)
    SLOPE_BOXES.append(sb.union(tb))
    print("slope", nm, kind, "ins", (round(ins[0], 3), round(ins[1], 3)), "rot", rot, "xs", xs_,
          "text", (round(tx, 2), round(ty, 2)))

# ---- 6c) elevations (A2 Floor ref) avoiding dims / tags / leaders / slope blocks ----
elevs = [
    ("书房", 502400, -93200, "±0.000"),
    ("厨房", 506300, -92600, "±0.000"),
    ("餐厅", 506300, -95500, "±0.000"),
    ("客厅", 506300, -99500, "±0.000"),
    ("玄关", 511300, -96800, "±0.000"),
    ("主卧", 502500, -100000, "±0.000"),
    ("次卧", 510800, -99200, "±0.000"),
    ("主卫", 502400, -98000, "-0.015"),
    ("公卫", 502400, -95100, "-0.015"),
    ("主卫淋浴", 501950, -97340, "-0.025"),
    ("公卫淋浴", 501750, -96200, "-0.025"),
    ("开敞阳台", 506800, -101900, "-0.015"),
]
def elev_parts(px, py, txt="-0.015"):
    """A2 Floor ref 实际占用两块：三角符号 (x -2.002..2.002, y 0..2.5)；
    文字右对齐到 (11.815, 3.0) 基线、字高 2.0（HB25Small）。中间 px+2..px+4.6 是空的。"""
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
        if DEBUG_PICK or os.environ.get("DEBUG_HIT"):
            print("    elev hit", tag, [round(q, 2) for q in u.bounds], "box", [round(q, 2) for q in b.bounds])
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
    # 注：找坡杆线从材质中心穿过房间，标高块无法全部避开（公卫干区空间过窄），
    # 与用户此前认可的 (8) 版一致：标高块只避尺寸/找坡文字/起铺点/材质标签/索引线，不避杆线本身。
    return False
def elev_ok(px, py, txt, reg):
    parts = elev_parts(px, py, txt)
    for b in parts:
        if not box_in_vp(b) or box_hits(b):
            return False
        if reg is not None and not reg.contains(b):
            return False
    return True
# 房间（纸面坐标）多边形：标高块必须整块落在自己房间内，且不压尺寸/标签/找坡/引线/其它标高
ROOMKEY = {"书房": "study", "厨房": "kitchen", "餐厅": "tile_main", "客厅": "tile_main",
           "玄关": "tile_main", "主卧": "master", "次卧": "bed2", "主卫": "bath_master",
           "公卫": "bath_pub", "主卫淋浴": "bath_master", "公卫淋浴": "bath_pub"}
ROOM_PAPER = {}
for _k in set(ROOMKEY.values()):
    if _k in ("shower_m", "shower_p"):
        continue
    _p = POLY[_k]
    _ext = [m2p(x, y) for x, y in _p.exterior.coords]
    _holes = [[m2p(x, y) for x, y in h.coords] for h in _p.interiors]
    ROOM_PAPER[_k] = Polygon(_ext, _holes).buffer(-0.3)
ROOM_PAPER["shower_m"] = Polygon([m2p(x, y) for x, y in SHOWER_M.exterior.coords])
ROOM_PAPER["shower_p"] = Polygon([m2p(x, y) for x, y in SHOWER_P.exterior.coords])
# ---- 6d) 起铺点符号（用户 2026-12-25 14:17 截图口径）：放在各空间起铺网格线交点上，
#         箭头方向 = 铺贴延伸方向（随起铺点阳角/阴角位置镜像，不写标题文字）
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

# 客厅阳角（西北角，铺贴向东/北/南延伸）：右 + 上 + 下
SYM_YANG_RUD = _make_start_block("QIPU-阳角-右上下", [(1, 0), (0, 1), (0, -1)])
# 厨房阴角（西南角，铺贴向东/北延伸）：右 + 上
SYM_YIN_RU = _make_start_block("QIPU-阴角-右上", [(1, 0), (0, 1)])
# 主卫/公卫阴角（东南角，铺贴向西/北延伸）：左 + 上
SYM_YIN_LU = _make_start_block("QIPU-阴角-左上", [(-1, 0), (0, 1)])
SYM_BOXES = []
start_syms = [
    ("客厅阳角起铺点", SYM_YANG_RUD, "tile_main"),
    ("厨房阴角起铺点", SYM_YIN_RU, "kitchen"),
    ("主卫阴角起铺点", SYM_YIN_LU, "bath_master"),
    ("公卫阴角起铺点", SYM_YIN_LU, "bath_pub"),
]
for nm_, bn_, key in start_syms:
    sx, sy = m2p(START[key][0], START[key][1])
    ps.add_blockref(bn_, (sx, sy), dxfattribs={"layer": L_NOTE})
    SYM_BOXES.append(box(sx - 5.6, sy - 5.6, sx + 5.6, sy + 5.6))
    print("start symbol", nm_, (round(sx, 2), round(sy, 2)))

# 先画地面尺寸（避让找坡/材质标签/起铺点符号），再放标高块（避让尺寸 + 找坡 + 标签 + 索引线）
build_dims()
for nm, mx, my, val in elevs:
    px, py = m2p(mx, my)
    chosen = None
    rk = ROOMKEY.get(nm)
    reg = ROOM_PAPER.get(rk) if rk else None
    for dx_, dy_ in nudge:                       # 先试原位附近的小挪动
        cand = (px + dx_, py + dy_)
        if elev_ok(cand[0], cand[1], val, reg):
            chosen = cand; break
    if chosen is None and reg is not None:       # 再在本房间内按离原位最近的网格点找空位（按距离排序，找到即停）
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
                chosen = (x, y); break
    if chosen is None:                           # 房间内放不下：在视口内找离原位最近、不压墙线的空位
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
                        ok_room = False            # 不允许压在房间边界墙线上
                    elif not reg.contains(b) and reg.distance(b) > 14.0:
                        ok_room = False            # 不跑到别的房间去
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

try:
    with open(os.path.join(W, "dbg_boxes.json"), "w", encoding="utf-8") as fh:
        json.dump({"dim": [list(b.bounds) for b in DIM_PBOX],
                   "tag": [list(b.bounds) for b in TAG_BOXES],
                   "slope": [list(b.bounds) for b in SLOPE_BOXES],
                   "elev": [list(b.bounds) for b in ELEV_BOXES],
                   "sym": [list(b.bounds) for b in SYM_BOXES],
                   "lead": LEAD_SEGS}, fh, ensure_ascii=False, indent=1)
except Exception as ex:
    print("dbg dump fail", ex)

# ---- 7) freeze floor layers in other frames' viewports (VP id2 = frame1 平面布置图) ----
for e in ps.query("VIEWPORT"):
    if e.dxf.id == 2:
        fl = list(e.frozen_layers)
        for nm in (L_FILL, L_DIM, L_LINE):
            if nm not in fl:
                fl.append(nm)
        e.frozen_layers = fl
        print("vp2 frozen now", len(fl), [x for x in fl if x.startswith("FC-")])
    elif e.dxf.id == 3:
        fl = list(e.frozen_layers)
        print("vp3 frozen FC:", [x for x in fl if x.startswith("FC-")])

# ---- title scale text: frame2 ground plan is 1:50 (viewport p2m=0.02) ----
for e in ps.query("MTEXT"):
    if "地面铺设图" in (e.text or "") and "1:60" in (e.text or ""):
        e.text = e.text.replace("1:60", "1:50")
        print("title MTEXT scale fixed ->", repr(e.text))

# ---- save ----
doc.saveas(DXF_OUT)
print("saved", DXF_OUT)
print("model entities", len(msp), "layout entities", len(ps))
from collections import Counter
c = Counter((e.dxf.layer, e.dxftype()) for e in msp if e.dxf.layer in (L_FILL, L_LINE, L_DIM))
print("new model entities:", dict(c))
# paper-space annotation overlap audit (our tags only)
ov = AB.check_paper_overlaps(ps, layers={L_NOTE, L_TXT})
print("paper annotation overlaps:", len(ov))
for ta, tb, ar, ba, bb in ov[:20]:
    print("  overlap", ar, repr(ta), ba, "<>", repr(tb), bb)
