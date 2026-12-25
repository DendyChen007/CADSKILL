# -*- coding: utf-8 -*-
"""floor_config.py -- 从 floor_extract.json 生成 floor_plan.py 的配置骨架。

用法:
  python floor_config.py --extract floor_extract.json --dxf 底图.dxf --out config.json
      [--layout 布局1] [--title-kw 地面铺设图] [--vp-id N]
      [--wood-kw "卧,书房"] [--threshold-pattern 大理石1]

做的事:
  - rooms  : groups -> ext/holes/clip(完成面)/start(起铺点+步距)/start_kind/start_arrows(按起铺点四周室内测试)
             木地板房间（label 含 wood-kw）默认 fill=DOLMIT 15/90 style1，且不出尺寸链（dims=False）
  - thresholds.doors : extract.doors 过滤到房间多边形附近并去重 -> [[name, ori, a, b, c, e], ...]
  - slopes : extract.drains 中落在房间内/边界上的地漏 -> kind=auto（floor_plan 自动取最远墙方向）
  - elevations : 每个房间一个 ±0.000（位置=房间内代表点），卫生间/淋浴等由人再改
  - dims.offs / title / freeze_vp_ids / brush_dxf 给默认值

生成后请人工复核（自动识图是 best-effort）：
  - rooms 边界（公卫/走廊/淋浴 常需手动改 poly 或另加 floors）
  - slopes 的地漏清单与 kind（auto 是「离地漏最远的墙指向地漏」，与个别参考图可能不同）
  - materials（材质索引标签）为空，需按用户给的材质表填
  - elevations 的 -0.015 / -0.025 等数值
"""
import argparse, json, os, sys

import ezdxf
from shapely.geometry import Polygon, Point, box
from shapely.ops import unary_union

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(HERE)
if HERE not in sys.path:
    sys.path.insert(0, HERE)
from floor_extract import find_ground_vp

DEFAULT_OFFS = [150, 250, 300, 400, 550, 700, 850, 1000, 1150, 1300, 1450, 1600,
                1800, 2000, 2300, 2600, 3000, 3400]
DIRS = [("right", (1, 0)), ("left", (-1, 0)), ("up", (0, 1)), ("down", (0, -1))]


def _poly(d):
    if not d:
        return None
    pg = Polygon(d["ext"], d.get("holes") or [])
    if not pg.is_valid:
        pg = pg.buffer(0)
    return pg


def main():
    ap = argparse.ArgumentParser(description="floor_extract.json -> floor_plan config 骨架")
    ap.add_argument("--extract", required=True)
    ap.add_argument("--dxf", required=True, help="底图 DXF（用于找视口/冻结视口列表）")
    ap.add_argument("--out", required=True)
    ap.add_argument("--layout", default="布局1")
    ap.add_argument("--title-kw", default="地面铺设图")
    ap.add_argument("--vp-id", type=int, default=None)
    ap.add_argument("--wood-kw", default="卧,书房")
    ap.add_argument("--threshold-pattern", default="大理石1")
    ap.add_argument("--threshold-scale", type=float, default=150.0)
    ap.add_argument("--threshold-angle", type=float, default=90.0)
    args = ap.parse_args()

    ext = json.load(open(args.extract, encoding="utf-8"))
    doc = ezdxf.readfile(args.dxf)
    ps, vp = find_ground_vp(doc, args.layout, args.title_kw)
    vp_id = args.vp_id or vp.dxf.id
    p2m = (ext.get("vp") or {}).get("p2m")
    if not p2m:
        p2m = vp.dxf.view_height / max(vp.dxf.height, 1e-9)
    freeze_ids = sorted(v.dxf.id for v in ps.query("VIEWPORT") if v.dxf.id > 1 and v.dxf.id != vp_id)

    wood_kw = [k.strip() for k in args.wood_kw.split(",") if k.strip()]
    rooms, polys, clips, labels = {}, {}, {}, {}
    for gid, g in ext.get("groups", {}).items():
        key = "g" + str(gid)
        label = "+".join(g.get("names") or [str(gid)])
        pg = _poly(g.get("poly"))
        if pg is None or pg.is_empty:
            continue
        cp = _poly(g.get("clip")) if g.get("clip") else pg
        if cp is None or cp.is_empty:
            cp = pg
        polys[key] = pg
        clips[key] = cp
        labels[key] = label
        r = {"label": label, "ext": g["poly"]["ext"], "holes": g["poly"].get("holes") or []}
        if g.get("clip"):
            r["clip"] = g["clip"]
        st = g.get("start")
        if st and st.get("xy"):
            x, y = st["xy"]
            tpx, tpy = st.get("tile") or [800.0, 800.0]
            r["start"] = [round(x, 1), round(y, 1), tpx, tpy]
            kind = "yang" if st.get("kind") == "yang" else "yin"
            r["start_kind"] = kind
            cbuf = cp.buffer(10.0)
            arrows = [nm for nm, (dx, dy) in DIRS
                      if cbuf.contains(Point(x + dx * 80.0, y + dy * 80.0))]
            if not arrows:
                arrows = ["right", "up", "down"] if kind == "yang" else ["right", "up"]
            r["start_arrows"] = arrows
        is_wood = any(k in label for k in wood_kw)
        if is_wood:
            r["fill"] = {"pattern": "DOLMIT", "scale": 15.0, "angle": 90.0, "style": 1}
        r["dims"] = bool(st) and not is_wood
        rooms[key] = r

    # ---- thresholds (doors near rooms, dedup) ----
    union_pg = unary_union(list(polys.values())) if polys else None
    doors = []
    seen = set()
    for d in ext.get("doors") or []:
        try:
            ori, a, b, c, e = d["ori"], float(d["a"]), float(d["b"]), float(d["c"]), float(d["e"])
        except Exception:
            continue
        if ori == "h":
            rect = box(c, min(a, b), e, max(a, b))
        else:
            rect = box(min(a, b), c, max(a, b), e)
        if union_pg is not None and not rect.centroid.within(union_pg.buffer(300.0)):
            continue
        k = (ori, round(a / 50), round(b / 50), round(c / 50), round(e / 50))
        if k in seen:
            continue
        seen.add(k)
        doors.append([f"门{len(doors) + 1}", ori, round(a, 1), round(b, 1), round(c, 1), round(e, 1)])

    # ---- slopes (drains inside / on rooms) ----
    slopes, skipped = [], []
    for d in ext.get("drains") or []:
        if d.get("cls") != "drain":
            continue
        pt = Point(d["xy"])
        best = None
        for key, cp in clips.items():
            dist = 0.0 if cp.contains(pt) else min(cp.distance(pt), polys[key].distance(pt))
            if dist <= 60.0 and (best is None or dist < best[1]):
                best = (key, dist)
        if best is None:
            skipped.append((d.get("xy"), d.get("name")))
            continue
        n = sum(1 for s in slopes if s["region"] == best[0]) + 1
        slopes.append({"name": f"{labels[best[0]]}-地漏{n}", "drain": [round(d["xy"][0], 1), round(d["xy"][1], 1)],
                       "kind": "auto", "region": best[0]})

    # ---- elevations (one ±0.000 per room) ----
    elevs = []
    for key, cp in clips.items():
        rp = cp.representative_point()
        elevs.append({"name": labels[key], "at": [round(rp.x, 1), round(rp.y, 1)],
                      "text": "±0.000", "region": key})

    out = {
        "source_dxf": os.path.abspath(args.dxf),
        "out_dxf": os.path.join(os.path.dirname(os.path.abspath(args.out)),
                                os.path.splitext(os.path.basename(args.dxf))[0] + "_ground.dxf"),
        "layout": args.layout,
        "vp_id": vp_id,
        "brush_dxf": os.path.join(SKILL, "references", "examples", "brush.dxf"),
        "brush_patterns": ["大理石1", "大理石2"],
        "title": {"keyword": args.title_kw, "old_scale": "1:60", "scale": f"1:{round(1.0 / p2m)}"},
        "freeze_vp_ids": freeze_ids,
        "rooms": rooms,
        "floors": [],
        "thresholds": {"doors": doors,
                       "fill": {"pattern": args.threshold_pattern,
                                "scale": args.threshold_scale, "angle": args.threshold_angle}},
        "dims": {"offs": DEFAULT_OFFS, "shower_specs": []},
        "materials": [],
        "slopes": slopes,
        "elevations": elevs,
    }
    json.dump(out, open(args.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("config", args.out)
    print("vp", vp_id, "freeze", freeze_ids, "p2m", round(p2m, 4))
    for k, r in rooms.items():
        print("room", k, r["label"], "start", r.get("start"), r.get("start_kind"),
              r.get("start_arrows"), "dims", r["dims"], "fill", (r.get("fill") or {}).get("pattern"))
    print("doors", len(doors), [d[1:] for d in doors])
    print("slopes", len(slopes), [(s["name"], s["drain"]) for s in slopes])
    print("skipped drains", skipped)
    print("elevations", len(elevs))
    print("NOTE: 自动识图为 best-effort，请复核 rooms 边界 / slopes / elevations / materials（空，需手填）")


if __name__ == "__main__":
    main()
