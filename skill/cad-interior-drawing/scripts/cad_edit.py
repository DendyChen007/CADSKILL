#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""cad_edit.py -- 安全改图原语（读取浩森模板 CSV 参数源，按需建层/建 HBA_<比例> 样式，自动备份与保存回读校验）。

子命令：
  stats         <dxf>                                    输出实体数、空层数、未用块数、尺寸样式清单
  init-template <dxf> --scale 50 [--layers L1,L2] [-o]   按需建标准层 + HBA_<scale> 标注样式
  move-layer    <dxf> --from <src> --to <dst> [--types]  批量归层（自动确保目标层存在）

安全机制：不指定 -o（原地修改）时强制先备份 <stem>.bak_YYYYMMDD_HHMMSS.dxf。
"""
from __future__ import annotations

import argparse
import csv
import datetime
import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _paths import skill_root

REF_DIR = skill_root() / "references"


def load_template_layers() -> dict[str, dict]:
    out = {}
    p = REF_DIR / "浩森模板_图层表.csv"
    if not p.exists():
        return out
    with open(p, encoding="utf-8-sig", newline="") as fp:
        for r in csv.DictReader(fp):
            name = (r.get("图层") or "").strip()
            if name:
                out[name] = {
                    "color": int(float(r.get("颜色") or 7)),
                    "linetype": (r.get("线型") or "Continuous").strip() or "Continuous",
                    "plot": int(float(r.get("打印") or 1)),
                }
    return out


def load_template_dimstyles() -> dict[str, dict]:
    out = {}
    p = REF_DIR / "浩森模板_标注样式.csv"
    if not p.exists():
        return out
    with open(p, encoding="utf-8-sig", newline="") as fp:
        for r in csv.DictReader(fp):
            name = (r.get("样式名") or "").strip()
            if name:
                out[name] = r
    return out


def ensure_layer(doc, name: str, tpl_layers: dict[str, dict] | None = None, default_color: int = 7) -> bool:
    if name in doc.layers:
        return False
    meta = (tpl_layers or {}).get(name, {})
    color = int(meta.get("color", default_color))
    lt = meta.get("linetype", "Continuous")
    if lt not in doc.linetypes:
        lt = "Continuous"
    doc.layers.new(name=name, dxfattribs={"color": color, "linetype": lt})
    return True


def ensure_hba_dimstyle(doc, scale: int, tpl_styles: dict[str, dict] | None = None) -> tuple[str, bool]:
    sty_name = f"HBA_{int(scale)}"
    if sty_name in doc.dimstyles:
        return sty_name, False
    tpl = (tpl_styles or {})
    src = tpl.get(sty_name) or tpl.get("HBA_50") or {}
    ds = doc.dimstyles.new(sty_name)
    dxf = ds.dxf
    dxf.dimscale = float(scale)
    dxf.dimtxt = float(src.get("字高dimtxt") or 2.5)
    dxf.dimasz = float(src.get("箭头dimasz") or 0.1)
    dxf.dimexo = float(src.get("界线偏移dimexo") or 2.5)
    dxf.dimexe = float(src.get("界线超出dimexe") or 2.0)
    dxf.dimgap = float(src.get("文字间隙dimgap") or 0.6)
    dxf.dimtad = int(float(src.get("文字位置dimtad") or 1))
    dxf.dimtih = int(float(src.get("dimtih") or 0))
    dxf.dimtoh = int(float(src.get("dimtoh") or 0))
    dxf.dimlfac = float(src.get("dimlfac") or 1.0)
    dxf.dimdec = int(float(src.get("精度dimdec") or 0))
    dxf.dimzin = int(float(src.get("消零dimzin") or 8))
    dxf.dimlunit = int(float(src.get("单位dimlunit") or 2))
    dxf.dimclrd = int(float(src.get("尺寸线色dimclrd") or 44))
    dxf.dimclre = int(float(src.get("界线色dimclre") or 44))
    dxf.dimclrt = int(float(src.get("文字色dimclrt") or 256))
    return sty_name, True


def safe_save(doc, src: Path, out: Path | None) -> tuple[Path, Path | None]:
    backup = None
    if out is None:
        stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        backup = src.with_name(f"{src.stem}.bak_{stamp}{src.suffix}")
        shutil.copy2(src, backup)
        target = src
    else:
        target = out
        target.parent.mkdir(parents=True, exist_ok=True)
    doc.saveas(str(target))
    return target, backup


def main(argv=None):
    import ezdxf

    ap = argparse.ArgumentParser(description="安全 CAD DXF 改图原语")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_st = sub.add_parser("stats", help="统计 DXF 实体、空层、未用块与标注样式")
    p_st.add_argument("dxf")
    p_st.add_argument("--json", action="store_true")

    p_in = sub.add_parser("init-template", help="按需建浩森模板标准层与 HBA_<比例> 样式")
    p_in.add_argument("dxf")
    p_in.add_argument("--scale", type=int, default=50)
    p_in.add_argument("--layers", default="FD-FINISHED-完成面,FD-DIM-尺寸,FF-TXT35-文字,SH-Notes-图签&文字")
    p_in.add_argument("-o", "--out", default=None)

    p_mv = sub.add_parser("move-layer", help="批量归层")
    p_mv.add_argument("dxf")
    p_mv.add_argument("--from", dest="src_layer", required=True)
    p_mv.add_argument("--to", dest="dst_layer", required=True)
    p_mv.add_argument("--types", default="")
    p_mv.add_argument("-o", "--out", default=None)

    args = ap.parse_args(argv)
    src = Path(args.dxf)
    if not src.exists():
        sys.exit(f"DXF 不存在: {src}")
    doc = ezdxf.readfile(str(src))
    msp = doc.modelspace()

    if args.cmd == "stats":
        used_layers = {getattr(e.dxf, "layer", "0") for e in msp}
        for lo in doc.layouts:
            if lo.name.lower() != "model":
                for e in lo:
                    used_layers.add(getattr(e.dxf, "layer", "0"))
        all_layers = {l.dxf.name for l in doc.layers}
        empty_layers = sorted(all_layers - used_layers)
        used_blocks = {e.dxf.name for e in msp.query("INSERT")}
        user_blocks = {b.name for b in doc.blocks if not b.name.startswith("*")}
        unused_blocks = sorted(user_blocks - used_blocks)
        info = {
            "file": str(src),
            "model_entities": len(msp),
            "layers_total": len(all_layers),
            "empty_layers_count": len(empty_layers),
            "user_blocks_total": len(user_blocks),
            "unused_blocks_count": len(unused_blocks),
            "dimstyles": [ds.dxf.name for ds in doc.dimstyles],
        }
        if args.json:
            print(json.dumps(info, ensure_ascii=False, indent=2))
        else:
            for k, v in info.items():
                print(f"{k}: {v}")
        return 0

    tpl_layers = load_template_layers()
    tpl_styles = load_template_dimstyles()
    out_p = Path(args.out) if args.out else None

    if args.cmd == "init-template":
        created_layers = []
        for lay in [x.strip() for x in args.layers.split(",") if x.strip()]:
            if ensure_layer(doc, lay, tpl_layers):
                created_layers.append(lay)
        sty_name, sty_created = ensure_hba_dimstyle(doc, args.scale, tpl_styles)
        target, backup = safe_save(doc, src, out_p)
        verify = ezdxf.readfile(str(target))
        print(json.dumps({
            "ok": True,
            "target": str(target),
            "backup": str(backup) if backup else None,
            "created_layers": created_layers,
            "dimstyle": sty_name,
            "dimstyle_created": sty_created,
            "entities_after": len(verify.modelspace()),
            "bytes": target.stat().st_size,
        }, ensure_ascii=False, indent=2))
        return 0

    if args.cmd == "move-layer":
        allow_types = {x.strip().upper() for x in args.types.split(",") if x.strip()}
        ensure_layer(doc, args.dst_layer, tpl_layers)
        moved = 0
        for e in msp:
            if getattr(e.dxf, "layer", "0") != args.src_layer:
                continue
            if allow_types and e.dxftype() not in allow_types:
                continue
            e.dxf.layer = args.dst_layer
            moved += 1
        target, backup = safe_save(doc, src, out_p)
        verify = ezdxf.readfile(str(target))
        print(json.dumps({
            "ok": True,
            "target": str(target),
            "backup": str(backup) if backup else None,
            "moved": moved,
            "from": args.src_layer,
            "to": args.dst_layer,
            "entities_after": len(verify.modelspace()),
            "bytes": target.stat().st_size,
        }, ensure_ascii=False, indent=2))
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
