"""Probe a template DXF: header vars, layers, dimstyles, text styles, layouts, texts.

Usage:
  python template_probe.py [--workdir DIR] [--out FILE] [TEMPLATE_DXF]

Default template: workdir/template.dxf. Requires: ezdxf.
"""
import argparse
import collections
import io
from pathlib import Path

import ezdxf

from _paths import default_workdir


def main(argv=None):
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("template", nargs="?", help="template DXF (default: <workdir>/template.dxf)")
    ap.add_argument("--workdir", default="", help="work folder (default: $CAD_WORK or <skill>/work)")
    ap.add_argument("--out", default="", help="output text file (default: <workdir>/template_analysis.txt)")
    args = ap.parse_args(argv)

    wd = Path(args.workdir).expanduser().resolve() if args.workdir else default_workdir()
    wd.mkdir(parents=True, exist_ok=True)
    p = Path(args.template).expanduser() if args.template else (wd / "template.dxf")
    if not p.exists():
        ap.error(f"template DXF not found: {p}")
    out_path = Path(args.out).expanduser() if args.out else (wd / "template_analysis.txt")
    out_path.parent.mkdir(parents=True, exist_ok=True)

    out = io.open(out_path, "w", encoding="utf-8")

    def P(*a):
        print(*a, file=out)

    d = ezdxf.readfile(str(p))
    h = d.header

    def gv(k):
        try:
            return h[k]
        except Exception:
            return None

    P("dxfversion", d.dxfversion, "encoding", d.encoding)
    for k in [
        "$INSUNITS", "$MEASUREMENT", "$DIMSCALE", "$DIMTXT", "$DIMSTYLE", "$TEXTSTYLE",
        "$TEXTSIZE", "$CLAYER", "$LTSCALE", "$DIMLUNIT", "$DIMDEC", "$DIMZIN", "$DIMASSOC",
    ]:
        P(k, gv(k))
    m = d.modelspace()
    P("model ents", len(m), dict(collections.Counter(e.dxftype() for e in m).most_common(15)))
    P("layers:", len(d.layers))
    for l in d.layers:
        try:
            P(
                f"  LAYER|{l.dxf.name}|color={l.color}|lt={l.dxf.linetype}|lw={getattr(l.dxf, 'lineweight', None)}"
                f"|plot={getattr(l.dxf, 'plot', None)}|flags={l.dxf.flags}"
            )
        except Exception as e:
            P("layer err", e)
    P("dimstyles:", len(d.dimstyles))
    for ds in d.dimstyles:
        o = ds.dxf
        P(
            "  DIMSTYLE|%s|dimscale=%s|dimtxt=%s|dimasz=%s|dimexo=%s|dimexe=%s|dimgap=%s|dimtad=%s"
            "|dimtih=%s|dimtoh=%s|dimlfac=%s|dimdec=%s|dimzin=%s|dimlunit=%s|dimclrd=%s|dimclre=%s"
            "|dimclrt=%s|dimtxsty=%s|dimtmove=%s|dimjust=%s|dimdle=%s|dimdli=%s|dimcen=%s|dimblk=%s"
            "|dimlwd=%s|dimlwe=%s"
            % (
                o.name, o.dimscale, o.dimtxt, o.dimasz, getattr(o, "dimexo", None),
                getattr(o, "dimexe", None), getattr(o, "dimgap", None), getattr(o, "dimtad", None),
                getattr(o, "dimtih", None), getattr(o, "dimtoh", None), getattr(o, "dimlfac", None),
                getattr(o, "dimdec", None), getattr(o, "dimzin", None), getattr(o, "dimlunit", None),
                getattr(o, "dimclrd", None), getattr(o, "dimclre", None), getattr(o, "dimclrt", None),
                getattr(o, "dimtxsty", None), getattr(o, "dimtmove", None), getattr(o, "dimjust", None),
                getattr(o, "dimdle", None), getattr(o, "dimdli", None), getattr(o, "dimcen", None),
                getattr(o, "dimblk", None), getattr(o, "dimlwd", None), getattr(o, "dimlwe", None),
            )
        )
    P("text styles:", len(d.styles))
    for s in d.styles:
        try:
            P(
                "  STYLE|%s|font=%s|bigfont=%s|height=%s|width=%s|oblique=%s"
                % (
                    s.dxf.name, s.dxf.font, getattr(s.dxf, "bigfont", None),
                    getattr(s.dxf, "height", None), getattr(s.dxf, "width", None),
                    getattr(s.dxf, "oblique", None),
                )
            )
        except Exception as e:
            P("  style err", e)
    P("layouts:")
    for lo in d.layouts:
        try:
            P("  LAYOUT", lo.name, "ents", len(lo), dict(collections.Counter(e.dxftype() for e in lo).most_common(6)))
        except Exception as e:
            P("  layout err", e)
    P("layers used in model:")
    used = collections.defaultdict(collections.Counter)
    for e in m:
        try:
            used[e.dxf.layer][e.dxftype()] += 1
        except Exception:
            pass
    for lay, c in sorted(used.items(), key=lambda kv: -sum(kv[1].values())):
        P(f"  USE|{lay}|total={sum(c.values())}|{dict(c)}")
    dims = [e for e in m if e.dxftype() == "DIMENSION"]
    P("dims:", len(dims))
    for e in dims[:40]:
        try:
            P(
                "  DIM|", e.dxf.dimstyle, "|layer", e.dxf.layer, "|type", e.dimtype,
                "|text", getattr(e.dxf, "text", None), "|dl",
                round(e.get_measurement(), 1) if hasattr(e, "get_measurement") else "?",
            )
        except Exception as ex:
            P("  dim err", ex)
    P("block defs:", [b.name for b in d.blocks if not b.name.startswith("*")][:40])
    ins = collections.Counter(e.dxf.name for e in m.query("INSERT"))
    P("inserts:", ins.most_common(15))
    texts = []
    for e in m:
        if e.dxftype() == "TEXT":
            texts.append((e.dxf.layer, e.dxf.text.strip(), round(e.dxf.height, 1)))
        elif e.dxftype() == "MTEXT":
            texts.append((e.dxf.layer, e.text.replace("\n", " / ")[:80], round(e.dxf.char_height, 1)))
    P("texts sample:")
    seen = set()
    for t in texts:
        if t[1] in seen:
            continue
        seen.add(t[1])
        if len(seen) <= 60:
            P("  TXT|", t)
    out.close()
    print(f"ok -> {out_path}")


if __name__ == "__main__":
    main()
