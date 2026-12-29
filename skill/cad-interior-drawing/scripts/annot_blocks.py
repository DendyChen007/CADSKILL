# -*- coding: utf-8 -*-
"""annot_blocks.py — 自建纸面标注块 + 纸面文字重叠审计（零依赖，仅 ezdxf）

用途
  1) 材料索引标签：不再盲套模板里窄格属性块（长中文名会溢出/压字），
     用本脚本自建的宽格块 `DH-材料索引`（左格=编号，右格=材料名，
     下两行=英文/墙饰备注），随内容排版不会互相压。
  2) audit：扫描纸面空间 TEXT / MTEXT / INSERT ATTRIB 的估算包围盒，
     报告重叠项 —— 出图前自检、也用于修既有图纸的标签碰撞。

用法
  python annot_blocks.py audit <dxf> [--layout 布局1] [--layers SH-Notes-图签&文字,SH-文字-DDC]
  代码调用：
    from annot_blocks import create_material_tag_block, add_material_tag, check_paper_overlaps
"""
import sys
import math

try:
    import ezdxf
except Exception as ex:  # pragma: no cover
    ezdxf = None

CJK = lambda ch: ord(ch) > 0x2E7F


def text_width(s, h):
    """按字高 h 估算单行文字宽（mm）：中文/全角按 1.0h，ASCII 按 0.6h，空格 0.3h。"""
    w = 0.0
    for ch in s:
        if CJK(ch):
            w += 1.0 * h
        elif ch == " ":
            w += 0.3 * h
        else:
            w += 0.6 * h
    return w


# ---------------- 材料索引块（照模板正常样式：左格编号 | 右格序号，框下一行材料名） ----------------
TAG_BLOCK = "DH-材料索引"
# 与 152 模板 GA-材料索引 同几何：框 (0,-0.8)-(15.3,3.8)，竖线 x=6；WD 左格、01 右格、R 框下整行。
TAG_W = 15.3
TAG_FRAME_COLOR = 5          # 用户 2026-12-25：方框线用 5 号蓝色线（属性文字大小/颜色不变）
LEADER_DIMSTYLE = "HBA-LEADER"  # 索引线 = LEADER（LE/QLEADER 效果）
# 用户 m02081：材料标注箭头大小按底图 175 的 HBA_100 形式（纸面高 6.667mm = 20 单位 × 0.1 × 100/30）；
# 用户 m02986：箭头形式改用底图 175 自带的 CCD_Leader_Arrow 块（白色 ">" BYBLOCK）。
# 布局纸面按视口比例折算：dimscale = 100 / 视口分母（1:30 → 3.333，1:50 → 2.0），
# dimasz 按箭头块实际高度折算：dimasz = 6.667 / (块高 × dimscale)。
LEADER_ARROW_BLOCK = "CCD_Leader_Arrow"
LEADER_ARROW = 0.1            # 旧 tick 的 dimasz（保留兼容）
LEADER_ARROW_PAPER_H = 6.667  # 纸面箭头高度（mm）= 底图 HBA_100 tick 的纸面尺寸
LEADER_ARROW_SCALE_DIV = 100.0  # dimscale = 100 / 视口分母（1:30 → 3.333）
LEADER_LANDING = 15.0         # 用户 2026-12-25：折线“平行一段”（水平落线）固定 15mm（纸面尺寸）
TAG_POS = {
    # tag: (x 相对块, y 相对块, 字高)
    "WD": (1.0, 0.25, 2.5),    # 材料类别 ST / CT / WF
    "01": (9.46, 0.32, 2.5),   # 序号 01
    "R": (-0.11, -3.91, 2.0),  # 框下一行材料名（可写全名+备注，如「门槛石（余同未标）」）
}

# 锚点规则（用户 2026-12-25 定，随使用者布局框走、不写死坐标）：
#   标签列距“布局框”（本图 = 地面图视口矩形）左右各 TAG_MARGIN_FROM_FRAME = 50mm：
#   左列标签右边缘 = 视口左边线 − 50；右列标签左边缘 = 视口右边线 + 50。
TAG_MARGIN_FROM_FRAME = 50.0


def material_tag_columns(vp, margin=TAG_MARGIN_FROM_FRAME, tag_w=TAG_W):
    """按视口（布局框）纸面矩形算左右两列标签的插入 x：返回 {'L': x, 'R': x}。"""
    cx = vp.dxf.center.x
    w = vp.dxf.width
    return {"L": cx - w / 2.0 - margin - tag_w, "R": cx + w / 2.0 + margin}


def create_material_tag_block(doc, name=TAG_BLOCK):
    """自建材料索引块（若已存在直接返回）。返回 BlockLayout。"""
    if name in doc.blocks:
        return doc.blocks.get(name)
    blk = doc.blocks.new(name)
    blk.add_lwpolyline([(0, 3.8), (TAG_W, 3.8), (TAG_W, -0.8), (0, -0.8)], close=True,
                       dxfattribs={"layer": "0", "color": TAG_FRAME_COLOR})
    blk.add_line((6.0, -1.7), (6.0, 4.7), dxfattribs={"layer": "0", "color": TAG_FRAME_COLOR})
    for tag, (x, y, h) in TAG_POS.items():
        ad = blk.add_attdef(tag, (x, y), "", dxfattribs={"layer": "0", "height": h, "color": 0})
        ad.dxf.text = ""
    return blk


def ensure_material_tag_frame_color(doc, name=TAG_BLOCK, color=TAG_FRAME_COLOR):
    """块已存在时把方框/分隔线改成指定颜色（5 号蓝），属性文字不动（字号/颜色保持原样）。"""
    if name not in doc.blocks:
        return
    blk = doc.blocks.get(name)
    for e in blk:
        if e.dxftype() in ("LWPOLYLINE", "LINE"):
            e.dxf.color = color


def _block_height(doc, name):
    """块内图元 y 方向高度（LINE/SOLID/LWPOLYLINE），找不到返回 None。"""
    if name not in doc.blocks:
        return None
    ys = []
    for e in doc.blocks.get(name):
        t = e.dxftype()
        if t == "LINE":
            ys += [e.dxf.start.y, e.dxf.end.y]
        elif t == "SOLID":
            ys += [e.dxf.vtx0.y, e.dxf.vtx1.y, e.dxf.vtx2.y, e.dxf.vtx3.y]
        elif t == "LWPOLYLINE":
            ys += [p[1] for p in e.get_points()]
    return (max(ys) - min(ys)) if ys else None


def ensure_leader_style(doc, name=LEADER_DIMSTYLE, arrow_size=None, arrow_scale=None):
    """建/更新 LEADER 用的标注样式：箭头 = 底图 175 的 CCD_Leader_Arrow（白色 ">"，用户 m02986）。

    arrow_size: dimasz（不给则按箭头块高度折算，使纸面箭头高 = 6.667mm）
    arrow_scale: dimscale（默认 100/30 = 3.333，对应 1:30；1:50 用 100/50 = 2.0）
    """
    sc = arrow_scale if arrow_scale is not None else (LEADER_ARROW_SCALE_DIV / 30.0)
    if arrow_size is not None:
        sz = arrow_size
    else:
        h = _block_height(doc, LEADER_ARROW_BLOCK)
        if h is None and LEADER_ARROW_BLOCK != "HBA_Dimension_Tick":
            h = _block_height(doc, "HBA_Dimension_Tick")
        if not h:
            h = 1.704 if LEADER_ARROW_BLOCK == "CCD_Leader_Arrow" else 20.0
        sz = LEADER_ARROW_PAPER_H / (h * sc)
    if name in doc.dimstyles:
        ds = doc.dimstyles.get(name)
    else:
        if "HBA_50" in doc.dimstyles:
            ds = doc.dimstyles.duplicate_entry("HBA_50", name)
        else:
            ds = doc.dimstyles.new(name)
    ds.dxf.dimasz = sz
    ds.dxf.dimblk = LEADER_ARROW_BLOCK
    ds.dxf.dimscale = sc
    ds.dxf.dimtsz = 0.0
    ds.dxf.dimtxt = ds.dxf.get("dimtxt", 2.5) or 2.5
    ds.dxf.dimtad = 1
    ds.dxf.dimdec = 0
    ds.dxf.dimexe = 2.0
    ds.dxf.dimexo = 1.0
    ds.dxf.dimgap = 0.6
    return ds


def ensure_tick_block(doc, name=LEADER_ARROW_BLOCK):
    """确保箭头块存在：默认 CCD_Leader_Arrow（白色 ">"，照底图 175 定义，BYBLOCK color 0）；
    其他名字（如 HBA_Dimension_Tick）照底图 175 定义建（两条 LINE + SOLID 三角）。"""
    if name in doc.blocks:
        return doc.blocks.get(name)
    blk = doc.blocks.new(name)
    if name == "CCD_Leader_Arrow":
        blk.add_line((0.0, 0.0), (-1.0, 0.0), dxfattribs={"layer": "0", "color": 0})
        blk.add_solid([(-0.86, 0.67), (-0.6, 0.85), (0.0, 0.0), (-0.24, 0.0)],
                      dxfattribs={"layer": "0", "color": 0})
        blk.add_solid([(-0.86, -0.67), (-0.6, -0.85), (0.0, 0.0), (-0.24, 0.0)],
                      dxfattribs={"layer": "0", "color": 0})
        return blk
    blk.add_line((0.0, 0.0), (10.0, 0.0), dxfattribs={"layer": "0", "color": 0})
    blk.add_line((-10.0, 0.0), (0.0, 0.0), dxfattribs={"layer": "0", "color": 0})
    blk.add_solid([(-10.0, -7.0), (-7.0, -10.0), (7.0, 10.0), (10.0, 7.0)],
                  dxfattribs={"layer": "0", "color": 50})
    return blk


def add_material_tag(layout, doc, x, y, code, number, material,
                     layer="SH-Notes-图签&文字", block_name=TAG_BLOCK,
                     leader_from=None, leader_layer="0", marker=None, arrow_size=None,
                     arrow_scale=None):
    """在纸面 (x,y) 处插入一个材料索引标签（WD/01/R 三个属性），返回 INSERT 实体。

    leader_from: 纸面坐标 (px,py)，给出时画 CAD 的 LEADER（LE/QLEADER 效果）：
                 箭头端在材质点（px,py），线连到标签靠近材质一侧的竖边中点；箭头大小默认 1mm。
                 若标签中线的 y 与材质点 y 对齐 → 一段水平直线（平行标注）；
                 否则 → 折线（材质点 → 折点 → 水平短段 → 标签边），禁用单段斜直线
                 （用户 2026-12-25 规则：索引线不得为一段直线并且倾斜）。
    """
    create_material_tag_block(doc, block_name)
    ensure_material_tag_frame_color(doc, block_name)
    ensure_tick_block(doc)
    br = layout.add_blockref(block_name, (x, y), dxfattribs={"layer": layer, "color": 256})
    for tag, val in (("WD", code), ("01", number), ("R", material)):
        tx, ty, h = TAG_POS[tag]
        # 用户 m02081：材料标注属性块字 = 黄色 2 号色
        a = br.add_attrib(tag, val, (x + tx, y + ty),
                          dxfattribs={"layer": layer, "height": h, "color": 2})
        a.dxf.text = val
    if leader_from is not None:
        px, py = leader_from
        # 标签框 y 范围 -0.8..3.8，中线 y+1.5；取靠近材质点一侧的竖边
        ay = y + 1.5
        if px <= x + TAG_W / 2.0:
            ax = x                     # 材质在左 → 接左竖边
            bend_x = ax - LEADER_LANDING
        else:
            ax = x + TAG_W             # 材质在右 → 接右竖边
            bend_x = ax + LEADER_LANDING
        ensure_leader_style(doc, arrow_size=arrow_size, arrow_scale=arrow_scale)
        if abs(ay - py) < 0.05:
            verts = [(px, py), (ax, ay)]            # 平行直线
        else:
            verts = [(px, py), (bend_x, ay), (ax, ay)]  # 折线：斜段 + 水平落线
        ld = layout.add_leader(verts, dimstyle=LEADER_DIMSTYLE)
        ld.dxf.layer = leader_layer
        ld.dxf.color = 256
    return br


# ---------------- 纸面文字重叠审计 ----------------
def _text_bbox(e):
    """返回 (x0, y0, x1, y1, height, text) 或 None；只估单行，不旋转。"""
    t = e.dxftype()
    if t == "TEXT":
        if not (e.dxf.text or "").strip():
            return None
        h = e.dxf.get("height", 2.5)
        w = text_width(e.dxf.text, h)
        ix, iy = e.dxf.insert[0], e.dxf.insert[1]
        ha = e.dxf.get("halign", 0)
        va = e.dxf.get("valign", 0)
        if ha or va:
            ap = e.dxf.get("align_point", None)
            if ap is not None and (abs(ap[0]) > 1e-9 or abs(ap[1]) > 1e-9):
                ix, iy = ap[0], ap[1]
        if ha == 1:   # center
            ix -= w / 2
        elif ha == 2:  # right
            ix -= w
        elif ha == 4:  # middle
            ix -= w / 2
        if va == 2:   # middle
            iy -= h / 2
        elif va == 3:  # top
            iy -= h
        return (ix, iy, ix + w, iy + h, h, e.dxf.text)
    if t == "MTEXT":
        txt = e.plain_text()
        if not txt.strip():
            return None
        h = e.dxf.get("char_height", 2.5)
        lines = txt.splitlines() or [txt]
        w = max(text_width(ln, h) for ln in lines)
        lh = h * (e.dxf.get("line_spacing_factor", 1.0) or 1.0) * 1.25
        hh = lh * len(lines)
        ix, iy = e.dxf.insert[0], e.dxf.insert[1]
        ap = e.dxf.get("attachment_point", 1)  # 1=top-left
        row = (ap - 1) // 3
        # attachment: 1-3 top, 4-6 middle, 7-9 bottom
        if row == 0:
            y0 = iy - hh
        elif row == 1:
            y0 = iy - hh / 2
        else:
            y0 = iy
        return (ix, y0, ix + w, y0 + hh, h, txt.replace("\n", " / "))
    if t == "ATTRIB":
        if not (getattr(e.dxf, "text", "") or "").strip():
            return None
        h = e.dxf.get("height", 2.5)
        w = text_width(e.dxf.text, h)
        ix, iy = e.dxf.insert[0], e.dxf.insert[1]
        ha = e.dxf.get("halign", 0)
        va = e.dxf.get("valign", 0)
        if ha or va:
            ap = e.dxf.get("align_point", None)
            if ap is not None and (abs(ap[0]) > 1e-9 or abs(ap[1]) > 1e-9):
                ix, iy = ap[0], ap[1]
        if ha == 1 or ha == 4:
            ix -= w / 2
        elif ha == 2:
            ix -= w
        if va == 2:
            iy -= h / 2
        elif va == 3:
            iy -= h
        return (ix, iy, ix + w, iy + h, h, e.dxf.text)
    return None


def _iter_items(layout):
    for e in layout:
        bb = _text_bbox(e)
        if bb is not None:
            yield (e.dxf.layer, e.dxf.handle, bb)
        if e.dxftype() == "INSERT":
            for a in getattr(e, "attribs", []):
                bb = _text_bbox(a)
                if bb is not None:
                    yield (a.dxf.layer, e.dxf.handle, bb)


def check_paper_overlaps(layout, layers=None, pad=0.0, same_layer_only=False, limit=200):
    """返回纸面文字互相重叠的列表 [(a_text, b_text, area, a_bbox, b_bbox)...]。"""
    items = []
    for lay, h, (x0, y0, x1, y1, hh, txt) in _iter_items(layout):
        if layers and lay not in layers:
            continue
        items.append((lay, h, x0, y0, x1, y1, txt))
    out = []
    for i in range(len(items)):
        la, ha, ax0, ay0, ax1, ay1, ta = items[i]
        for j in range(i + 1, len(items)):
            lb, hb, bx0, by0, bx1, by1, tb = items[j]
            if same_layer_only and la != lb:
                continue
            ox = min(ax1, bx1) - max(ax0, bx0)
            oy = min(ay1, by1) - max(ay0, by0)
            if ox > pad and oy > pad:
                out.append((ta, tb, round(ox * oy, 2),
                            (round(ax0, 1), round(ay0, 1), round(ax1, 1), round(ay1, 1)),
                            (round(bx0, 1), round(by0, 1), round(bx1, 1), round(by1, 1))))
    out.sort(key=lambda r: -r[2])
    return out[:limit]


def audit(dxf_path, layout_name=None, layers=None):
    doc = ezdxf.readfile(dxf_path)
    names = [layout_name] if layout_name else [l.name for l in doc.layouts if l.name != "Model"]
    total = 0
    for nm in names:
        lay = doc.layouts.get(nm)
        ov = check_paper_overlaps(lay, layers)
        print(f"[{nm}] overlaps: {len(ov)}")
        for ta, tb, ar, ba, bb in ov:
            print(f"  area={ar} | {ta!r} {ba} <> {tb!r} {bb}")
        total += len(ov)
    return total


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "audit":
        lay = None
        layers = None
        a = sys.argv[2:]
        i = 0
        while i < len(a):
            if a[i] == "--layout" and i + 1 < len(a):
                lay = a[i + 1]; i += 2
            elif a[i] == "--layers" and i + 1 < len(a):
                layers = set(a[i + 1].split(",")); i += 2
            else:
                i += 1
        audit(sys.argv[2], lay, layers)
    else:
        print(__doc__)
