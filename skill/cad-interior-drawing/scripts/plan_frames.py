#!/usr/bin/env python3
"""plan_frames.py — 「放平面系统图 / 放平面框」协议：复制平面布置图的外部参照图框，往后排 8 张分图框。

规则（2026-12-29 用户定）：
  - 开工给完整平面布置图；命中「放平面系统图 / 放平面框」等关键词时：
  - 以平面布置图图框（外部参照 XREF）为源，往后（布局 +X 方向）排 8 张分图框；
  - 图框间距 15mm（A2 宽 594 → 步距 609mm）；
  - 同时复制图名 MTEXT、图名下划线 LINE（SH-Notes-图签&文字 层，x-54~x+1，y-0.8）、图名/图号属性块（图号2 / 图名）与图签 TITLONE；
  - 图号尾号 -01~-08 顺延（前缀沿用源图号，如 AP1-01 → AP1-02…AP1-08；超过 8 张继续 -09、-10…，不设上限），图名按顺序自动填：
      01 平面布置图 / 02 平面尺寸定位图 / 03 地面铺设图 / 04 天花布置图 /
      05 灯具定位图 / 06 开关连线图 / 07 强弱电点位图 / 08 给排水定位图
  - 图框始终是 XREF 参照（复制的是 XREF 的 INSERT 块引用，不是把图框内容复制进来）。

用法：
  python plan_frames.py <in.dxf> --out <out.dxf> [--layout 布局1] [--gap 15] [--frame-width 594]
                        [--prefix AP1] [--copies 8] [--names "平面布置图,平面尺寸定位图,..."] [--force]

注意：只改 DXF 副本；DWG→DXF 用 dwg2dxf.ps1，改完回 DWG 用 CAD 另存。
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

try:
    import ezdxf
    from ezdxf import bbox as _bbox
except ImportError:  # pragma: no cover
    print("需要 ezdxf：python -m pip install ezdxf", file=sys.stderr)
    raise SystemExit(2)

DEFAULT_NAMES = [
    "平面布置图",
    "平面尺寸定位图",
    "地面铺设图",
    "天花布置图",
    "灯具定位图",
    "开关连线图",
    "强弱电点位图",
    "给排水定位图",
]
# 152 实测 TITLONE SREFF 顺序
DEFAULT_SREFF = ["FF", "FD", "FC", "RC", "CL", "CG", "EM", "WA"]


def _attr_map(ins):
    return {a.dxf.tag: a.dxf.text for a in ins.attribs}


def _find_layout(doc, layout_name=None):
    if layout_name:
        if layout_name in doc.layout_names():
            return doc.layout(layout_name)
        raise SystemExit(f"找不到布局：{layout_name}（现有：{doc.layout_names()}）")
    best = None
    for name in doc.layout_names():
        if name.lower() == "model":
            continue
        lo = doc.layout(name)
        score = 0
        for e in lo.query("INSERT"):
            am = _attr_map(e)
            if "平面布置图" in (am.get("图名") or "") or "平面布置图" in (am.get("图号2") or ""):
                score += 2
            if "平面布置图" in e.dxf.name:
                score += 1
        for t in lo.query("MTEXT"):
            if "平面布置图" in t.dxf.text:
                score += 1
        if score and (best is None or score > best[0]):
            best = (score, lo)
    if best is None:
        raise SystemExit("布局里找不到「平面布置图」图名/图号，请用 --layout 指定布局")
    return best[1]


def _nearest(entities, x, y):
    if not entities:
        return None
    return min(
        entities,
        key=lambda e: (e.dxf.insert.x - x) ** 2 + (e.dxf.insert.y - y) ** 2,
    )


def _is_frame_insert(e):
    """图框 XREF 的 INSERT（无属性；块名含「图框」或 A2参照…；不能只判 A2，A$C15cf6a20 也含 A2）。"""
    name = e.dxf.name or ""
    if e.attribs:
        return False
    return ("图框" in name) or name.upper().startswith("A2参照")


def _frame_for_tb(frames, tb, frame_width):
    """图名图号块在图框右边（tb.x ≈ frame.x + 594），按这个偏移找它的图框。"""
    if not frames:
        return None
    return min(
        frames,
        key=lambda e: abs(e.dxf.insert.x - (tb.dxf.insert.x - frame_width))
        + abs(e.dxf.insert.y - tb.dxf.insert.y) * 0.01,
    )


def _title_blocks(lo):
    out = []
    for e in lo.query("INSERT"):
        am = _attr_map(e)
        if "图名" in am and ("图号2" in am or "图号" in am):
            out.append(e)
    return out


def _num_key(am):
    return am.get("图号2") or am.get("图号") or ""


def _parse_prefix(num_val):
    m = re.match(r"^(.*)-(\d+)$", (num_val or "").strip())
    return m.group(1) if m else None


# 图名 MTEXT 宽度（照 152 实测）：7 字图名 39.6，强弱电点位图 51.59，其余 29.57。
# 宽度不够会被折成两行、下划线穿字（用户 m02081 打回）；改名后必须同步设宽度。
TITLE_WIDTH = {
    "平面布置图": 29.57, "平面尺寸定位图": 39.6, "地面铺设图": 39.6, "天花布置图": 29.57,
    "灯具定位图": 29.57, "开关连线图": 29.57, "强弱电点位图": 51.59, "给排水定位图": 29.57,
    "综合点位图": 39.6, "14#强弱电点位图": 39.9,
}


def _title_width(name):
    nm = name or ""
    for pre in ("奇数层", "偶数层", "175户型"):
        nm = nm.replace(pre, "")
    nm = nm.strip()
    if nm in TITLE_WIDTH:
        return TITLE_WIDTH[nm]
    # 含「强弱电」的按 51.59；6 字及以上 39.6；否则 29.57
    if "强弱电" in nm:
        return 51.59
    return 39.6 if len(nm) >= 6 else 29.57


def _set_mtext_name(mtext, new_name, scale=None):
    txt = mtext.dxf.text
    head, sep, tail = txt.partition("\\P")
    if not sep:
        # 没有 \P：只替换第一行
        mtext.dxf.text = new_name
        try:
            mtext.dxf.width = _title_width(new_name)
        except Exception:
            pass
        return
    if ";" in head:
        pre, _, _old = head.rpartition(";")
        head = pre + ";" + new_name
    else:
        head = new_name
    if scale:
        tail = re.sub(r"比例[:：]\s*[0-9.]+(?:\s*[:：]\s*[0-9.]+)?", f"比例：{scale}", tail)
    mtext.dxf.text = head + sep + tail
    try:
        mtext.dxf.width = _title_width(new_name)
    except Exception:
        pass


def _set_tb_attrs(tb, num, name):
    for a in tb.attribs:
        if a.dxf.tag in ("图号2", "图号"):
            a.dxf.text = num
        elif a.dxf.tag == "图名":
            a.dxf.text = name


def _set_tit_attrs(tit, sreff):
    for a in tit.attribs:
        if a.dxf.tag == "SREFF":
            a.dxf.text = sreff
        elif a.dxf.tag == "SHEETNO":
            a.dxf.text = "-"


def _group_for_tb(lo, tb, frame_width):
    """取图名图号块所属图框及邻近的 TITLONE、图名 MTEXT。"""
    tx, ty = tb.dxf.insert.x, tb.dxf.insert.y
    frames = [e for e in lo.query("INSERT") if _is_frame_insert(e)]
    frame = _frame_for_tb(frames, tb, frame_width)
    if frame is None:
        return None, None, None
    fx, fy = frame.dxf.insert.x, frame.dxf.insert.y
    tits = [e for e in lo.query("INSERT") if (e.dxf.name or "").upper() == "TITLONE"]
    tit = _nearest(tits, fx + 251, fy)
    nm = (_attr_map(tb).get("图名") or "").strip()
    core = nm
    for p in ("奇数层", "偶数层"):
        if core.startswith(p):
            core = core[len(p):]
    mts = [
        t for t in lo.query("MTEXT")
        if "比例" in t.dxf.text and ((core and core in t.dxf.text) or (nm and nm in t.dxf.text))
    ]
    mt = _nearest(mts, fx + 296, fy)
    return frame, tit, mt


TITLE_LAYER = "SH-Notes-图签&文字"


def _underline_for(lo, mt):
    """找图名 MTEXT 下方的下划线 LINE（SH-Notes 层，x-54 ~ x+1，y-0.8）。"""
    if mt is None:
        return None
    x, y = mt.dxf.insert.x, mt.dxf.insert.y
    for e in lo.query("LINE"):
        if e.dxf.layer != TITLE_LAYER:
            continue
        x0, x1 = sorted((e.dxf.start.x, e.dxf.end.x))
        if abs(e.dxf.start.y - (y - 0.73)) <= 1.5 and abs(x0 - (x - 54)) <= 6 and abs(x1 - (x + 1)) <= 6:
            return e
    return None


def _ensure_underline(lo, mt):
    """图名下划线缺失则补一条（照 05.127 / 152 实测：55mm，SH-Notes-图签&文字，随层色，
    位置 x-54~x+1、y-0.73 —— 随字走）。"""
    ul = _underline_for(lo, mt)
    x, y = mt.dxf.insert.x, mt.dxf.insert.y
    if ul is None:
        ul = lo.add_line((x - 54.0, y - 0.73), (x + 1.0, y - 0.73),
                         dxfattribs={"layer": TITLE_LAYER, "color": 256})
    else:
        ul.dxf.start = (x - 54.0, y - 0.73, 0.0)
        ul.dxf.end = (x + 1.0, y - 0.73, 0.0)
        ul.dxf.color = 256
    return ul


def _copy_and_move(ent, lo, dx, dy):
    cp = ent.copy()
    lo.add_entity(cp)
    if dx or dy:
        cp.translate(dx, dy, 0)
    return cp


def _frame_attachments(doc, lo, frame, frame_width, frame_height):
    """布局外、但内容落在源图框内的块引用（如 zhouxianchicun 轴线尺寸、zhouxian1 轴线辅助）：
    复制图框时必须一并复制到后面每张分图。判据：插入点在框外、内容包围盒在框内。"""
    fx, fy = frame.dxf.insert.x, frame.dxf.insert.y
    x0, y0, x1, y1 = fx, fy, fx + frame_width, fy + frame_height
    out = []
    for e in lo.query("INSERT"):
        if e is frame or _is_frame_insert(e):
            continue
        if (e.dxf.name or "").upper() == "TITLONE":
            continue
        if _attr_map(e):
            continue
        try:
            ext = _bbox.extents([e])
        except Exception:
            continue
        if not ext.has_data:
            continue
        inside = (ext.extmin.x >= x0 - 2 and ext.extmax.x <= x1 + 2
                  and ext.extmin.y >= y0 - 2 and ext.extmax.y <= y1 + 2)
        outside = not (x0 <= e.dxf.insert.x <= x1 and y0 <= e.dxf.insert.y <= y1)
        if inside and outside:
            out.append(e)
    return out


def _ensure_attachments(lo, attachments, step, copies):
    """把图框附带的布局外块（zhouxianchicun 等）复制到第 2..copies 个槽位（已有则跳过）。"""
    made = 0
    for att in attachments:
        ax = att.dxf.insert.x
        for i in range(1, copies):
            tx = ax + i * step
            exists = any(
                abs(a.dxf.insert.x - tx) < 1.0 and a.dxf.name == att.dxf.name
                for a in lo.query("INSERT")
            )
            if not exists:
                _copy_and_move(att, lo, i * step, 0)
                made += 1
    return made


def main(argv=None):
    ap = argparse.ArgumentParser(description="放平面系统图：复制平面布置图 XREF 图框往后排 8 张分图框（可 --copies 更多，图号顺延）")
    ap.add_argument("dxf", help="输入 DXF 副本")
    ap.add_argument("--out", required=True, help="输出 DXF")
    ap.add_argument("--layout", default=None, help="布局名（默认自动找含平面布置图的布局）")
    ap.add_argument("--gap", type=float, default=15.0, help="图框间距 mm（默认 15）")
    ap.add_argument("--frame-width", type=float, default=594.0, help="A2 图框宽 mm（默认 594）")
    ap.add_argument("--frame-height", type=float, default=420.0, help="A2 图框高 mm（默认 420；用于识别图框附带的布局外块）")
    ap.add_argument("--prefix", default=None, help="图号前缀（默认取源图号2 如 AP1-01 → AP1）")
    ap.add_argument("--names", default=None, help="逗号分隔的分图名（默认标准 8 个，超过 8 张按此顺序循环）")
    ap.add_argument("--sreff", default=None, help="逗号分隔的 TITLONE SREFF（默认 FF,FD,FC,RC,CL,CG,EM,WA，超过 8 张循环）")
    ap.add_argument("--copies", type=int, default=8, help="分图框总数（默认 8，含平面布置图 -01；超过 8 则图号继续 -09、-10…）")
    ap.add_argument("--scale", default="1:50", help="新分图图名下方的比例（默认 1:50；源图名图框不动）")
    ap.add_argument("--force", action="store_true", help="已有 8 张分图时仍执行（可能产生重复）")
    args = ap.parse_args(argv)

    base_names = [n.strip() for n in args.names.split(",") if n.strip()] if args.names else DEFAULT_NAMES[:]
    base_sreffs = [s.strip() for s in args.sreff.split(",") if s.strip()] if args.sreff else DEFAULT_SREFF[:]
    if not base_names or not base_sreffs:
        raise SystemExit("--names/--sreff 不能为空")
    # 超过 8 张继续加：图号 -09、-10… 不设上限；图名/SREFF 默认按标准 8 个循环
    names = [base_names[i % len(base_names)] for i in range(args.copies)]
    sreffs = [base_sreffs[i % len(base_sreffs)] for i in range(args.copies)]

    src = Path(args.dxf)
    if not src.is_file():
        raise SystemExit(f"找不到输入 DXF：{src}")
    doc = ezdxf.readfile(str(src))
    lo = _find_layout(doc, args.layout)

    tblocks = _title_blocks(lo)
    if not tblocks:
        raise SystemExit("布局里找不到带 图名/图号2 属性的图名图号块")

    # 源：图名含 平面布置图 的图名图号块
    src_tb = None
    for e in tblocks:
        if "平面布置图" in (_attr_map(e).get("图名") or ""):
            src_tb = e
            break
    if src_tb is None:
        raise SystemExit("找不到「平面布置图」图名图号块")
    src_am = _attr_map(src_tb)
    prefix = args.prefix or _parse_prefix(_num_key(src_am)) or "AP1"
    # 图名前缀（「奇数层平面布置图」→ 奇数层；纯「平面布置图」则无前缀）
    src_name = (src_am.get("图名") or "").strip()
    name_prefix = src_name.replace("平面布置图", "").strip() if src_name != "平面布置图" else ""
    if name_prefix:
        names = [n if n.startswith(name_prefix) else name_prefix + n for n in names]

    # 已完成检查（按图号尾号，152 的图名带「1#155户型」前缀也能识别）
    existing_nums = {_num_key(_attr_map(e)) for e in tblocks}
    existing = {(_attr_map(e).get("图名") or "").strip() for e in tblocks}
    all_title_mts = [t for t in lo.query("MTEXT") if "比例" in t.dxf.text and t.dxf.layer == TITLE_LAYER]

    tx, ty = src_tb.dxf.insert.x, src_tb.dxf.insert.y
    frames = [e for e in lo.query("INSERT") if _is_frame_insert(e)]
    src_frame = _frame_for_tb(frames, src_tb, args.frame_width)
    if src_frame is None:
        raise SystemExit("布局里找不到图框参照（A2参照图框——勿删）INSERT")
    fx, fy = src_frame.dxf.insert.x, src_frame.dxf.insert.y
    titlones = [e for e in lo.query("INSERT") if (e.dxf.name or "").upper() == "TITLONE"]
    src_tit = _nearest(titlones, fx + 251, fy)
    mtexts = [t for t in lo.query("MTEXT") if "平面布置图" in t.dxf.text and "比例" in t.dxf.text]
    src_mt = _nearest(mtexts, fx + 296, fy)
    if src_mt is None:
        raise SystemExit("布局里找不到「平面布置图」图名 MTEXT")
    src_ul = _ensure_underline(lo, src_mt)
    step = args.frame_width + args.gap
    # 图框附带的布局外块（如 zhouxianchicun 轴线尺寸）：随图框一起复制到后面每张
    attachments = _frame_attachments(doc, lo, src_frame, args.frame_width, args.frame_height)

    if not args.force and (
        all(f"{prefix}-{i + 1:02d}" in existing_nums for i in range(args.copies))
        or all(n in existing for n in names)
    ):
        missing_ul = [t for t in all_title_mts if _underline_for(lo, t) is None]
        for t in missing_ul:
            _ensure_underline(lo, t)
        made = _ensure_attachments(lo, attachments, step, args.copies)
        if missing_ul or made:
            out = Path(args.out)
            out.parent.mkdir(parents=True, exist_ok=True)
            doc.saveas(str(out))
            print(f"已存在 {args.copies} 张分图，补 {len(missing_ul)} 条图名下划线、{made} 个布局外附带块 → {out}")
        else:
            print(f"已存在 {args.copies} 张分图（图号 {prefix}-01~{prefix}-{args.copies:02d}），跳过（--force 可强制执行）")
        return 0

    print(f"源图框：{src_frame.dxf.name} @ ({fx:.1f},{fy:.1f})；图名块 @ ({tx:.1f},{ty:.1f})；"
          f"前缀 {prefix}；步距 {step:g}mm（{args.frame_width:g}+{args.gap:g}）；"
          f"布局外附带块 {len(attachments)} 个")

    created = 0
    for i in range(args.copies):
        num = f"{prefix}-{i + 1:02d}"
        name = names[i]
        if i == 0:
            _set_tb_attrs(src_tb, num, name)
            if src_tit is not None:
                _set_tit_attrs(src_tit, sreffs[i])
            _set_mtext_name(src_mt, base_names[i])
            continue

        dx = i * step
        if not args.force and num in existing_nums:
            # 已有同号分图：不新建，把它的图框组挪到第 i 个槽位并改好图名/图号
            old_tb = next(e for e in tblocks if _num_key(_attr_map(e)) == num)
            old_frame, old_tit, old_mt = _group_for_tb(lo, old_tb, args.frame_width)
            old_ul = _ensure_underline(lo, old_mt)
            shift = (tx + dx) - old_tb.dxf.insert.x
            if abs(shift) > 1e-6:
                for e in (old_tb, old_frame, old_tit, old_mt, old_ul):
                    if e is not None:
                        e.translate(shift, 0, 0)
            _set_tb_attrs(old_tb, num, name)
            if old_tit is not None:
                _set_tit_attrs(old_tit, sreffs[i])
            if old_mt is not None:
                _set_mtext_name(old_mt, base_names[i % len(base_names)], args.scale)
            print(f"图号 {num} 已存在，已挪到第 {i + 1} 槽并更新图名「{name}」")
            continue
        # 1) XREF 图框引用（复制 INSERT，不复制图框内容）
        _copy_and_move(src_frame, lo, dx, 0)
        # 2) 图名/图号属性块
        cp_tb = _copy_and_move(src_tb, lo, dx, 0)
        _set_tb_attrs(cp_tb, num, name)
        # 3) TITLONE 图签
        if src_tit is not None:
            cp_tit = _copy_and_move(src_tit, lo, dx, 0)
            _set_tit_attrs(cp_tit, sreffs[i])
        # 4) 图名 MTEXT + 下划线 LINE（少下划线 = 不合格）
        cp_mt = _copy_and_move(src_mt, lo, dx, 0)
        _set_mtext_name(cp_mt, base_names[i % len(base_names)], args.scale)
        _copy_and_move(src_ul, lo, dx, 0)
        created += 1

    made_att = _ensure_attachments(lo, attachments, step, args.copies)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    doc.saveas(str(out))
    print(f"完成：{out}（新建 {created} 张分图框 + 沿用平面布置图 -01，共 {args.copies} 张；图号 {prefix}-01~{prefix}-{args.copies:02d}）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
