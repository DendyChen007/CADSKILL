#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""plan_set.py — 05 平面系统图「一步到位」：放 8 张分图框 → 8 个视口 + 图层冻结 → 图名/比例/下划线 → 平面尺寸定位图标注。

用法:
  python plan_set.py work/xx.dxf --out work/xx_set.dxf [--layout 布局1] [--copies 8]
        [--gap 15] [--frame-width 594] [--frame-height 420] [--scale auto]
        [--no-dims] [--dims-spec dims.json] [--dims-offset 250] [--dims-total 550]

做四件事（全部按 cad-interior-drawing skill 的 12/10/04 口径）:
  1) 放框：调用 plan_frames.main —— 复制平面布置图 XREF 图框排 8 张（间距 15，步距 609），
     图号 -01~-08 顺延、图名按标准顺序、TITLONE SREFF FF/FD/FC/RC/CL/CG/EM/WA、
     图名 MTEXT + 下划线 LINE、布局外附带块（zhouxianchicun 等）随框复制；
  2) 视口：以底图 VP2（平面布置图视口）为基准，中心 +609*i 新建 VP3~VP9（同大小/同比例/同视心），
     全部视口缩放锁定（flags |= 0x4000），按 12 §二 表冻结图层：
        - 门扇图层 DS-Doors-门板 / DS-Doorswings-门轨迹线 只在第 1 张（VP2）显示，第 2 张起冻结；
        - 地面铺设图（第 3 张）显示 FF-Floor-平面地面线、不显示 FC-Ltg-地面灯具；
        - FF-Furn-活动家具 在第 2 张起视口单独 251 号色淡显；
  3) 图名：按 152 宽度映射设 MTEXT 宽度（平面尺寸定位图/地面铺设图 39.6、强弱电 51.59、其余 29.57），
     比例文字改成本图视口实际比例（1:30 / 1:50），下划线 55mm 随字；
  4) 标注：调用 plan_dim.main 画平面尺寸定位图尺寸（默认 HBA_<比例>、层 FD-DIM-平面尺寸定位、
     内缩 250 链 + 550 总尺寸 + 门洞断点 + 0/5 尾数；可用 --dims-spec 传显式尺寸表）。

注意：只改 DXF 副本；DWG→DXF 用 dwg2dxf.ps1，改完回 DWG 用 accoreconsole/COM 另存。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import tempfile
from pathlib import Path

try:
    import ezdxf
except ImportError:  # pragma: no cover
    print("需要 ezdxf：python -m pip install ezdxf", file=sys.stderr)
    raise SystemExit(2)

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import plan_frames
import plan_dim

TITLE_LAYER = plan_frames.TITLE_LAYER

BASE = [
    "BS-Walls-墙体", "BS-WALL-新建墙体", "FD-FINISHED-完成面", "SH-Notes-图签&文字",
    "SH-Refe-索引", "SH-Grid-Dim-轴线标注",
    "BS-Col-结构柱", "BS-Col-Hatch-结构柱填充",
]
FLOOR_LAYERS = ["FC-Floor-地面填充", "FC-Floor-地面线", "FC-Floor-地花粗线", "FC-DIM-地面尺寸定位"]
SHOWN = {
    2: BASE + ["FD-DIM-平面尺寸定位"],
    3: BASE + FLOOR_LAYERS + ["FC-Floor-地漏", "FF-Floor-平面地面线"],
    4: BASE + ["RC-18Norm-顶面造型标准线", "RC-Ltg-灯具", "RC-DIM-天花尺寸定位", "EC-Elec-顶面机电"],
    5: BASE + ["RC-18Norm-顶面造型标准线", "RC-Ltg-灯具", "RC-DIM-灯具尺寸定位", "EC-Elec-顶面机电", "FF-Furn-活动家具"],
    6: BASE + ["RC-18Norm-顶面造型标准线", "RC-Ltg-灯具", "EC-Elec-顶面机电", "CG-Elec-开关",
               "CG-Elec-开关连线", "CG-DIM-开关尺寸定位", "FF-Furn-活动家具"],
    7: BASE + ["EM-Elec-插座", "EM-DIM-插座尺寸定位", "FF-Furn-活动家具"],
    8: BASE + ["FC-Floor-地漏", "WA-Water-给排水", "WA-DIM-给排水尺寸定位", "FF-Furn-活动家具"],
}
KEEP = {"0", "Defpoints", "WINDOW", "BS-Window-CW-窗体", "DS-Doors-门套",
        "DS-Doors-门板", "DS-Doorswings-门轨迹线"}
DOOR_LEAF_LAYERS = ["DS-Doors-门板", "DS-Doorswings-门轨迹线"]
PLAN_FREEZE = ["FC-Floor-地面填充", "FC-Floor-地面线", "FC-Floor-地花粗线", "FC-DIM-地面尺寸定位"]
LOCK = 0x4000


def _source_vp(lo):
    vps = [v for v in lo.query("VIEWPORT") if v.dxf.id != 1]
    for v in vps:
        if v.dxf.id == 2:
            return v
    if vps:
        return min(vps, key=lambda v: v.dxf.center.x)
    raise SystemExit("布局里找不到分图视口（VP2 平面布置图视口）")


def _title_name(txt):
    m = re.search(r";([^;\\]+?)\\P", txt)
    if m:
        return m.group(1).strip()
    m = re.search(r";([^;\\]+?)$", txt)
    return m.group(1).strip() if m else txt


def _titles(lo, scale_str):
    n = 0
    for mt in lo.query("MTEXT"):
        if "比例" not in mt.dxf.text or mt.dxf.layer != TITLE_LAYER:
            continue
        nm = _title_name(mt.dxf.text)
        plan_frames._set_mtext_name(mt, nm, scale_str)
        mt.dxf.width = plan_frames._title_width(nm)
        plan_frames._ensure_underline(lo, mt)
        n += 1
    return n


def main(argv=None):
    ap = argparse.ArgumentParser(description="05 平面系统图一步到位：放框 + 视口冻结 + 图名 + 尺寸标注")
    ap.add_argument("dxf")
    ap.add_argument("--out", required=True)
    ap.add_argument("--layout", default=None)
    ap.add_argument("--copies", type=int, default=8)
    ap.add_argument("--gap", type=float, default=15.0)
    ap.add_argument("--frame-width", type=float, default=594.0)
    ap.add_argument("--frame-height", type=float, default=420.0)
    ap.add_argument("--names", default=None)
    ap.add_argument("--sreff", default=None)
    ap.add_argument("--prefix", default=None)
    ap.add_argument("--scale", default="auto", help="auto=按底图 VP2 视口推算；也可写 30/50")
    ap.add_argument("--no-dims", action="store_true")
    ap.add_argument("--dims-spec", default=None)
    ap.add_argument("--dims-offset", type=float, default=250.0)
    ap.add_argument("--dims-total", type=float, default=550.0)
    ap.add_argument("--src-layer", default=r"FD-FINISHED|完成面")
    ap.add_argument("--wall-layer", default=r"BS-Walls-墙体|BS-WALL-新建墙体")
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args(argv)

    src = Path(args.dxf)
    if not src.is_file():
        raise SystemExit(f"找不到输入 DXF：{src}")
    out = Path(args.out)

    # ---- 0) 读底图，定比例（按底图 VP2 视口）----
    doc0 = ezdxf.readfile(str(src))
    lo0 = plan_frames._find_layout(doc0, args.layout)
    layout_name = lo0.name
    vp0 = _source_vp(lo0)
    h = float(vp0.dxf.height)
    scale = int(round(float(vp0.dxf.view_height) / h)) if str(args.scale).lower() == "auto" else int(args.scale)
    scale_str = f"1:{scale}"
    step = args.frame_width + args.gap
    print(f"底图视口 VP{vp0.dxf.id} 比例 {scale_str}（view_height {vp0.dxf.view_height:.0f} / 高 {h:.2f}）")

    # ---- 1) 放框（plan_frames）----
    tmp = Path(tempfile.gettempdir()) / (out.stem + "_frames.dxf")
    pf_args = [str(src), "--out", str(tmp), "--layout", layout_name,
               "--gap", str(args.gap), "--frame-width", str(args.frame_width),
               "--frame-height", str(args.frame_height), "--copies", str(args.copies),
               "--scale", scale_str]
    if args.names:
        pf_args += ["--names", args.names]
    if args.sreff:
        pf_args += ["--sreff", args.sreff]
    if args.prefix:
        pf_args += ["--prefix", args.prefix]
    if args.force:
        pf_args += ["--force"]
    rc = plan_frames.main(pf_args)
    if rc:
        raise SystemExit("plan_frames 失败")
    doc = ezdxf.readfile(str(tmp))
    lo = doc.layout(layout_name)

    # ---- 2) 视口 + 图层冻结 + 锁定 ----
    vps = list(lo.query("VIEWPORT"))
    vp0 = _source_vp(lo)
    all_layers = {l.dxf.name for l in doc.layers}
    base_flags = int(vp0.dxf.flags) | LOCK
    vp0.dxf.flags = base_flags
    vp0.frozen_layers = set(vp0.frozen_layers) | set(PLAN_FREEZE)
    made_vp = []
    for sheet in range(2, args.copies + 1):
        target_id = sheet + 1
        vp = next((v for v in vps if v.dxf.id == target_id), None)
        cx = float(vp0.dxf.center.x) + step * (sheet - 1)
        cy = float(vp0.dxf.center.y)
        if vp is None:
            vp = lo.add_viewport(center=(cx, cy),
                                 size=(float(vp0.dxf.width), float(vp0.dxf.height)),
                                 view_center_point=vp0.dxf.view_center_point,
                                 view_height=float(vp0.dxf.view_height),
                                 dxfattribs={"layer": vp0.dxf.layer, "flags": base_flags})
            if vp.dxf.id != target_id:
                vp.dxf.id = target_id
            made_vp.append(target_id)
            vps.append(vp)
        else:
            vp.dxf.center = (cx, cy)
            vp.dxf.width = float(vp0.dxf.width)
            vp.dxf.height = float(vp0.dxf.height)
            vp.dxf.view_center_point = vp0.dxf.view_center_point
            vp.dxf.view_height = float(vp0.dxf.view_height)
        vp.dxf.flags = base_flags
        shown = SHOWN.get(sheet) or SHOWN[((sheet - 1) % 8) + 1]
        frozen = all_layers - set(shown) - KEEP
        frozen |= set(DOOR_LEAF_LAYERS)  # 门扇/门轨迹线：第 2 张起全部冻结（仅平面布置图显示）
        vp.frozen_layers = frozen
        print(f"VP sheet {sheet} id {vp.dxf.id} center ({cx:.1f},{cy:.1f}) vh {vp.dxf.view_height:.0f} flags {vp.dxf.flags} frozen {len(frozen)}")

    # 家具淡显：第 2 张起视口单独 251 色
    layer = doc.layers.get("FF-Furn-活动家具")
    if layer is not None:
        ov = layer.get_vp_overrides()
        for vp in lo.query("VIEWPORT"):
            if vp.dxf.id >= 3:
                ov.set_color(vp.dxf.handle, 251)
        ov.commit()

    # ---- 3) 图名宽度 / 比例 / 下划线 ----
    nt = _titles(lo, scale_str)
    print("titles fixed:", nt)

    out.parent.mkdir(parents=True, exist_ok=True)
    doc.saveas(str(out))
    print("saved frames+viewports ->", out)

    # ---- 4) 平面尺寸定位图标注（plan_dim）----
    if not args.no_dims:
        pd_args = [str(out), "-o", str(out), "--scale", str(scale),
                   "--src-layer", args.src_layer, "--wall-layer", args.wall_layer,
                   "--offset", str(args.dims_offset), "--total-offset", str(args.dims_total)]
        if args.dims_spec:
            pd_args += ["--spec", args.dims_spec]
        rc = plan_dim.main(pd_args)
        if rc:
            raise SystemExit("plan_dim 失败")
    try:
        tmp.unlink()
    except OSError:
        pass
    print("plan_set done ->", out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
