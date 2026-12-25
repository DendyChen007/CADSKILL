"""Probe system DXF files: model layer usage, room-name texts, layouts, layer overlap.

Usage:
  python dxf_probe.py [--workdir DIR] [--rooms "玄关,客厅"] [--out FILE] [KEY=PATH ...]

No positional args -> workdir/05_plan.dxf, workdir/06_elev.dxf, workdir/07_node.dxf
(the ones that exist). Requires: ezdxf.
"""
import argparse
import collections
import io
import re
from itertools import combinations
from pathlib import Path

import ezdxf

from _paths import default_workdir

DEFAULT_FILES = {"05": "05_plan.dxf", "06": "06_elev.dxf", "07": "07_node.dxf"}


def _resolve_file_arg(it, wd):
    if "=" in it:
        k, v = it.split("=", 1)
    else:
        k, v = None, it
    p = Path(v).expanduser()
    if not p.is_absolute():
        p = (Path.cwd() / p) if (Path.cwd() / p).exists() else (wd / p)
    return k or p.stem, p


def _clean_text(t):
    return re.sub(r"\\[A-Za-z][^;]*;", "", t).replace("{", "").replace("}", "").strip()


def main(argv=None):
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("files", nargs="*", help="KEY=PATH pairs, e.g. 05=work/05_plan.dxf")
    ap.add_argument("--workdir", default="", help="work folder (default: $CAD_WORK or <skill>/work)")
    ap.add_argument("--rooms", default="", help="comma separated room names to report (optional)")
    ap.add_argument("--out", default="", help="output text file (default: <workdir>/relation_probe.txt)")
    args = ap.parse_args(argv)

    wd = Path(args.workdir).expanduser().resolve() if args.workdir else default_workdir()
    wd.mkdir(parents=True, exist_ok=True)

    files_path = {}
    if args.files:
        for it in args.files:
            k, p = _resolve_file_arg(it, wd)
            files_path[k] = p
    else:
        for k, name in DEFAULT_FILES.items():
            p = wd / name
            if p.exists():
                files_path[k] = p
    if not files_path:
        ap.error(
            "no DXF given and none of %s found in %s"
            % (", ".join(DEFAULT_FILES.values()), wd)
        )
    missing = [str(p) for p in files_path.values() if not p.exists()]
    if missing:
        ap.error("DXF not found: " + ", ".join(missing))

    out_path = Path(args.out).expanduser() if args.out else (wd / "relation_probe.txt")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    rooms = [r.strip() for r in args.rooms.split(",") if r.strip()]

    with io.open(out_path, "w", encoding="utf-8") as out:
        def P(*a):
            print(*a, file=out)

        files = {k: ezdxf.readfile(str(v)) for k, v in files_path.items()}
        for k, d in files.items():
            P("=" * 24, k, f"({files_path[k]})")
            use = collections.Counter()
            for e in d.modelspace():
                try:
                    use[e.dxf.layer] += 1
                except Exception:
                    pass
            P("MODEL top layers:")
            for lay, n in use.most_common(22):
                P(f"   {n:5d}  {lay}")
            if rooms:
                P("room-name texts (model):")
                for e in d.modelspace():
                    if e.dxftype() in ("TEXT", "MTEXT"):
                        t = _clean_text(e.dxf.text if e.dxftype() == "TEXT" else e.text)
                        for r in rooms:
                            if t == r or (r in t and len(t) <= 8):
                                P(f"   room={r!r} layer={e.dxf.layer} type={e.dxftype()} text={t!r}")
            P("layer defs:", len(d.layers))
            for lo in d.layouts:
                if lo.name.lower() == "model":
                    continue
                P(
                    "LAYOUT", lo.name, "ents", len(lo), "VIEWPORT", len(lo.query("VIEWPORT")),
                    "frame ins",
                    sum(1 for e in lo.query("INSERT") if "A2" in e.dxf.name or "图框" in e.dxf.name),
                )

        keys = list(files)
        P("=" * 24, "LAYER OVERLAP (defined)")
        ls = {k: {l.dxf.name for l in d.layers} for k, d in files.items()}
        if len(keys) >= 2:
            common = set.intersection(*(ls[k] for k in keys))
            P(f"common defined ({'+'.join(keys)}):", len(common))
            P("sample:", sorted(common)[:80])
        used = {}
        for k, d in files.items():
            u = set()
            for e in d.modelspace():
                try:
                    u.add(e.dxf.layer)
                except Exception:
                    pass
            for lo in d.layouts:
                for e in lo:
                    try:
                        u.add(e.dxf.layer)
                    except Exception:
                        pass
            used[k] = u
        for a, b in combinations(keys, 2):
            inter = used[a] & used[b]
            P(f"USED {a}&{b}:", len(inter), sorted(inter))
        P("USED counts:", {k: len(used[k]) for k in keys})
    print(f"ok -> {out_path}")


if __name__ == "__main__":
    main()
