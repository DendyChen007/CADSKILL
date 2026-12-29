#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""elev_frames.py — 放立面图/放立面框 步骤4：按 08-开工提问协议 在模型空间只画立面框几何。

用法:
  python elev_frames.py --config elev.json [--out-dxf out.dxf] [--dry-run]

elev.json 字段（单位 mm；坐标=模型空间，原点为立面框左下角、底板上侧边线 y=0）:
  source_dxf / out_dxf
  origin: [x0, y0]            第一张立面框左下角（默认 [0,0]）
  spacing: 1500               立面框之间水平间距（默认 1500）
  per_row: 0                  每排张数（0=全部单排）
  items: [
    {"name":"主卧","dir":"A",
     "wl":100,"wr":100,       左/右墙厚（从本立面看过去的左右）
     "width":3000,            净宽
     "height":2600,           层高 H（顶板底到 y=0 的结构高度）
     "t_top":200,"t_bottom":150,"ff":0,
     "turns":[500],           墙面转折线 x（绝对 x，从 0=左外皮起算；没有就不写）
     "door":{"x1":800,"x2":1700,"h":2100}   // 没有门洞不写
    }, ...
  ]

规则（08-开工提问协议 步骤4）:
  - 顶板/底板闭合矩形 + SOLID HATCH：BS-Walls-墙体（随层）、BS-Dorp Board-降板（色 253）
  - 左右墙矩形 x=0..WL / W-WR..W，y=0..H-Tt：BS-Walls-墙体
  - 完成地面线 x=WL..W-WR，y=Ff：0 层色 5
  - 转折线 x=turns，y=Ff..H-Tt：0 层色 2
  - 门洞：两条门边竖线 + 洞顶横线，BS-Walls-墙体，不画门扇
  - 不画标注/图名/图框/视口/家具
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

try:
    import ezdxf
except ImportError:  # pragma: no cover
    print("需要 ezdxf：python -m pip install ezdxf", file=sys.stderr)
    raise SystemExit(2)

L_WALL = "BS-Walls-墙体"
L_SLAB = "BS-Dorp Board-降板"


def _ensure_layers(doc):
    for name, color in ((L_WALL, 7), (L_SLAB, 253)):
        if name not in doc.layers:
            doc.layers.add(name, color=color)
    doc.layers.get(L_WALL).dxf.color = 256  # 随层
    doc.layers.get(L_SLAB).dxf.color = 253


def draw_frame(msp, item, ox, oy):
    wl = float(item.get("wl", 0))
    wr = float(item.get("wr", 0))
    width = float(item["width"])
    H = float(item["height"])
    Tt = float(item.get("t_top", 0))
    Tb = float(item.get("t_bottom", 0))
    Ff = float(item.get("ff", 0))
    W = wl + width + wr
    wall_attr = {"layer": L_WALL, "color": 256}
    slab_attr = {"layer": L_SLAB, "color": 253}

    def rect(x0, y0, x1, y1, attr):
        msp.add_lwpolyline([(ox + x0, oy + y0), (ox + x1, oy + y0),
                            (ox + x1, oy + y1), (ox + x0, oy + y1)],
                           close=True, dxfattribs=attr)

    # 1) 顶板 / 底板 闭合矩形（BS-Walls-墙体 随层）
    rect(0, H - Tt, W, H, wall_attr)      # 顶板
    rect(0, -Tb, W, 0, wall_attr)         # 底板
    # 2) 顶板 / 底板 SOLID HATCH（BS-Dorp Board-降板 色 253）
    for (x0, y0, x1, y1) in ((0, H - Tt, W, H), (0, -Tb, W, 0)):
        h = msp.add_hatch(dxfattribs=slab_attr)
        h.set_solid_fill(color=253)
        h.paths.add_polyline_path([(ox + x0, oy + y0), (ox + x1, oy + y0),
                                   (ox + x1, oy + y1), (ox + x0, oy + y1)], is_closed=True)
    # 3) 左右墙矩形
    rect(0, 0, wl, H - Tt, wall_attr)
    rect(W - wr, 0, W, H - Tt, wall_attr)
    # 4) 完成地面线
    msp.add_line((ox + wl, oy + Ff), (ox + W - wr, oy + Ff),
                 dxfattribs={"layer": "0", "color": 5})
    # 5) 墙面转折线
    for t in item.get("turns") or []:
        msp.add_line((ox + float(t), oy + Ff), (ox + float(t), oy + H - Tt),
                     dxfattribs={"layer": "0", "color": 2})
    # 6) 门洞：两条门边竖线 + 洞顶横线（不画门扇）
    door = item.get("door")
    if door:
        x1 = float(door["x1"])
        x2 = float(door["x2"])
        dh = float(door["h"])
        msp.add_line((ox + x1, oy + Ff), (ox + x1, oy + Ff + dh), dxfattribs=wall_attr)
        msp.add_line((ox + x2, oy + Ff), (ox + x2, oy + Ff + dh), dxfattribs=wall_attr)
        msp.add_line((ox + x1, oy + Ff + dh), (ox + x2, oy + Ff + dh), dxfattribs=wall_attr)
    return {"name": item.get("name", ""), "dir": item.get("dir", ""),
            "W": W, "H_total": H + Tb, "H_net": H - Tt - Ff}


def main(argv=None):
    ap = argparse.ArgumentParser(description="放立面框：按 08 协议画立面框几何（不画标注/图名/图框）")
    ap.add_argument("--config", required=True, help="立面框 JSON 参数文件")
    ap.add_argument("--out-dxf", default=None)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)

    cfg = json.load(open(args.config, encoding="utf-8"))
    src = cfg.get("source_dxf")
    if not src or not Path(src).is_file():
        raise SystemExit(f"source_dxf 不存在: {src}")
    out = args.out_dxf or cfg.get("out_dxf") or str(Path(src).with_name(Path(src).stem + "_elev.dxf"))
    origin = cfg.get("origin") or [0.0, 0.0]
    spacing = float(cfg.get("spacing", 1500.0))
    per_row = int(cfg.get("per_row", 0) or 0)
    items = cfg.get("items") or []
    if not items:
        raise SystemExit("items 为空：没有要画的立面")

    doc = ezdxf.readfile(src)
    _ensure_layers(doc)
    msp = doc.modelspace()

    x = float(origin[0])
    y = float(origin[1])
    col = 0
    row_h = 0.0
    report = []
    for item in items:
        info = draw_frame(msp, item, x, y)
        report.append(info)
        x += info["W"] + spacing
        row_h = max(row_h, info["H_total"] + float(item.get("t_bottom", 0)))
        col += 1
        if per_row and col >= per_row:
            col = 0
            x = float(origin[0])
            y += row_h + spacing
            row_h = 0.0
    if not args.dry_run:
        doc.saveas(out)
        print("saved", out)
    for r in report:
        print("%s %s  W=%.0f  总高=%.0f  净高=%.0f" % (r["name"], r["dir"], r["W"], r["H_total"], r["H_net"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
