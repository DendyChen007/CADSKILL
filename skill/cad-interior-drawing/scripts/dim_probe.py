"""Count DIMENSION layer/style usage and TEXT layers in DXF files.

Usage:
  python dim_probe.py [--workdir DIR] [--out FILE] [FILE ...]

No FILE args -> workdir/05_plan.dxf, workdir/06_elev.dxf, workdir/07_node.dxf
(the ones that exist). Requires: ezdxf.
"""
import argparse
import collections
import io
import os
from pathlib import Path

import ezdxf

from _paths import default_workdir

DEFAULT_FILES = ["05_plan.dxf", "06_elev.dxf", "07_node.dxf"]


def main(argv=None):
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("files", nargs="*", help="DXF files")
    ap.add_argument("--workdir", default="", help="work folder (default: $CAD_WORK or <skill>/work)")
    ap.add_argument("--out", default="", help="output text file (default: <workdir>/dimlayers.txt)")
    args = ap.parse_args(argv)

    wd = Path(args.workdir).expanduser().resolve() if args.workdir else default_workdir()
    wd.mkdir(parents=True, exist_ok=True)
    if args.files:
        files = [Path(f).expanduser() for f in args.files]
    else:
        files = [wd / n for n in DEFAULT_FILES if (wd / n).exists()]
    if not files:
        ap.error("no DXF given and none of %s found in %s" % (", ".join(DEFAULT_FILES), wd))
    missing = [str(f) for f in files if not f.exists()]
    if missing:
        ap.error("DXF not found: " + ", ".join(missing))

    out_path = Path(args.out).expanduser() if args.out else (wd / "dimlayers.txt")
    out_path.parent.mkdir(parents=True, exist_ok=True)

    out = io.open(out_path, "w", encoding="utf-8")
    for p in files:
        d = ezdxf.readfile(str(p))
        c = collections.Counter(
            (e.dxf.layer, e.dxf.dimstyle) for e in d.modelspace().query("DIMENSION")
        )
        print("=" * 10, os.path.basename(str(p)), file=out)
        for (lay, sty), n in c.most_common(15):
            print(f"  {n:4d}  layer={lay}  style={sty}", file=out)
        t = collections.Counter(e.dxf.layer for e in d.modelspace().query("TEXT"))
        print("  TEXT layers:", t.most_common(8), file=out)
    out.close()
    print(f"ok -> {out_path}")


if __name__ == "__main__":
    main()
