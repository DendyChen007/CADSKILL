#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""skill 自检：语法编译、standards_check、search_std 全格式冒烟、门窗解码与 DXF 端到端测试。退出码 0 = 通过。"""
import glob
import json
import os
import re
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(HERE)
STD = os.path.join(SKILL, "references", "standards")
IDX = os.path.join(STD, "分类索引")
PY = sys.executable
problems = []

# 控制台可能是 GBK（cp936）：避免打印无法编码的字符时崩溃
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(errors="replace")
    except Exception:
        pass

# 子进程统一用 UTF-8，父进程才能按 utf-8 正确解码（默认 GBK 控制台下也不乱码）
CHILD_ENV = dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8")


def run(args):
    r = subprocess.run([PY] + args, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", env=CHILD_ENV)
    return r.returncode, (r.stdout or "") + (r.stderr or "")


# 1) 所有 .py 能编译
for f in sorted(glob.glob(os.path.join(HERE, "*.py"))):
    try:
        with open(f, encoding="utf-8-sig") as fp:
            src = fp.read()
        compile(src, f, "exec")
    except Exception as e:
        problems.append("COMPILE %s: %s" % (os.path.basename(f), e))

# 2) standards_check
rc, out = run([os.path.join(HERE, "standards_check.py")])
if rc != 0:
    problems.append("standards_check failed: " + out.strip()[-500:])

# 3) search_std 冒烟（含全格式与误匹配防护）
smoke_cases = [
    (["search_std.py", "--list"], "01_防火类", None),
    (["search_std.py", "5.5.2", "--max", "0"], "GB50016-2014", None),
    (["search_std.py", "3.1.1", "--max", "0"], "命中", "3.11  "),
    (["search_std.py", "第一条", "--cat", "04_公建类"], "党政机关建设标准", None),
    (["search_std.py", "--name", "栏杆"], "命中", None),
    (["search_std.py", "--kw", "前室", "--max", "3"], "命中", None),
    (["search_std.py", "--kw", "护栏", "--syn", "--max", "3"], "栏杆", None),
    (["search_std.py", "--check", "前室", "--region", "山东"], "S-001", None),
]
for args, want, forbid in smoke_cases:
    rc, out = run([os.path.join(HERE, args[0])] + args[1:])
    if rc != 0 or want not in out:
        problems.append("SEARCH smoke failed %s: rc=%s %s" % (args, rc, out.strip()[:200]))
    if forbid and forbid in out:
        problems.append("SEARCH false-positive %s contained %r" % (args, forbid))

# 4) 各分类 00-清单.md 与实际文件一致
total_std = 0
for d in sorted(os.listdir(IDX)):
    dp = os.path.join(IDX, d)
    if not os.path.isdir(dp):
        continue
    lst = os.path.join(dp, "00-清单.md")
    if not os.path.exists(lst):
        problems.append("NO LIST " + d)
        continue
    with open(lst, encoding="utf-8-sig") as fp:
        t = fp.read()
    mds = sorted(f for f in os.listdir(dp) if f.endswith(".md") and f != "00-清单.md")
    total_std += len(mds)
    listed = sorted(set(re.findall(r"\| `分类索引/[^/]+/([^`]+\.md)` \|", t)))
    for f in mds:
        if f not in listed:
            problems.append("UNLISTED %s/%s" % (d, f))
    for f in listed:
        if f not in mds:
            problems.append("LISTED-MISSING %s/%s" % (d, f))

# 5) 规范 md 计数下限检查（不写死精确数字，便于正常新增规范）
n_md = len(glob.glob(os.path.join(STD, "**", "*.md"), recursive=True))
if n_md < 140:
    problems.append("MD COUNT unexpectedly low: %d (<140)" % n_md)

# 6) plan_digest 门窗编号解码单元测试
try:
    sys.path.insert(0, HERE)
    import plan_digest
    got = {d["tag"]: (d["width_mm"], d["height_mm"], d["fire_grade"])
           for d in plan_digest.decode_door_window_tag("FM乙1124 DYM1825 C1825")}
    expect = {
        "FM乙1124": (1100, 2400, "乙"),
        "DYM1825": (1800, 2500, ""),
        "C1825": (1800, 2500, ""),
    }
    if got != expect:
        problems.append("DW decode mismatch: got=%s expect=%s" % (got, expect))
except Exception as e:
    problems.append("plan_digest unit test failed: %s" % e)

# 7) dxf_audit --help 冒烟 & 若装有 ezdxf 则跑合成 DXF 端到端测试
rc, out = run([os.path.join(HERE, "dxf_audit.py"), "--help"])
if rc != 0:
    problems.append("dxf_audit --help failed: " + out.strip()[:200])

try:
    import ezdxf
    has_ezdxf = True
except ImportError:
    has_ezdxf = False

if has_ezdxf:
    with tempfile.TemporaryDirectory() as td:
        dxf_p = os.path.join(td, "selftest.dxf")
        doc = ezdxf.new("R2018")
        doc.header["$INSUNITS"] = 4
        doc.dimstyles.new("HBA_50")
        msp = doc.modelspace()
        # 开放完成面墙（含 1040mm 门洞）+ 结构墙（含 1100mm 门洞）
        msp.add_line((0, 0), (500, 0), dxfattribs={"layer": "FD-FINISHED-完成面"})
        msp.add_line((1540, 0), (3000, 0), dxfattribs={"layer": "FD-FINISHED-完成面"})
        msp.add_line((3000, 0), (3000, 2000), dxfattribs={"layer": "FD-FINISHED-完成面"})
        msp.add_line((3000, 2000), (0, 2000), dxfattribs={"layer": "FD-FINISHED-完成面"})
        msp.add_line((0, 2000), (0, 0), dxfattribs={"layer": "FD-FINISHED-完成面"})
        # 一段非 0/5 尾数墙用于测试 plan_dim 跳过
        msp.add_line((0, 4000), (1203, 4000), dxfattribs={"layer": "FD-FINISHED-完成面"})
        msp.add_text("合用前室", dxfattribs={"layer": "FF-TXT35-文字", "insert": (1500, 1000)})
        msp.add_text("FM乙1124", dxfattribs={"layer": "FF-TXT35-文字", "insert": (1020, 100)})
        msp.add_text("FM乙1024", dxfattribs={"layer": "FF-TXT35-文字", "insert": (4200, 100)})
        msp.add_linear_dim(base=(0, -300), p1=(0, 0), p2=(1200, 0),
                           dimstyle="HBA_50", dxfattribs={"layer": "FD-DIM-尺寸"}).render()
        msp.add_linear_dim(base=(0, -600), p1=(0, 0), p2=(1203, 0),
                           dimstyle="HBA_50", dxfattribs={"layer": "FD-DIM-尺寸"}).render()
        doc.saveas(dxf_p)

        out_json = os.path.join(td, "selftest.digest.json")
        rc, out = run([os.path.join(HERE, "plan_digest.py"), dxf_p, "--json", out_json])
        if rc != 0 or not os.path.exists(out_json):
            problems.append("plan_digest e2e failed: " + out.strip()[:200])
        else:
            with open(out_json, encoding="utf-8") as fp:
                dj = json.load(fp)
            if not any(d["tag"] == "FM乙1124" for d in dj.get("door_window_decoded", [])):
                problems.append("plan_digest e2e missing decoded FM乙1124")
            if not any(s["label"] == "合用前室" for s in dj.get("space_tags", [])):
                problems.append("plan_digest e2e missing space_tag 合用前室")
            if not dj.get("room_measurements"):
                problems.append("plan_digest e2e missing open-wall room_measurements")
            tc = [x for x in dj.get("door_triple_check", []) if x["tag"] == "FM乙1124"]
            if not tc or tc[0].get("finished_gap_mm") != 1040 or tc[0].get("status") != "normal_finish_allowance":
                problems.append("plan_digest e2e door_triple_check unexpected: %s" % tc)
            if not dj.get("evac_door_distances"):
                problems.append("plan_digest e2e missing evac_door_distances")

        html_p = os.path.join(td, "selftest.audit.html")
        rc, out = run([os.path.join(HERE, "dxf_audit.py"), dxf_p, "--scale", "50", "--preview", html_p, "--json"])
        if rc != 0:
            problems.append("dxf_audit e2e failed: " + out.strip()[:200])
        else:
            aj = json.loads(out)
            if len(aj.get("bad_tail_dims", [])) != 1 or aj["bad_tail_dims"][0]["rounded_mm"] != 1203:
                problems.append("dxf_audit e2e did not catch 1203mm bad tail: %s" % aj.get("bad_tail_dims"))
            if not os.path.exists(html_p) or "<svg" not in open(html_p, encoding="utf-8").read():
                problems.append("dxf_audit --preview did not generate valid SVG HTML")

        edit_out = os.path.join(td, "selftest_edit.dxf")
        rc, out = run([os.path.join(HERE, "cad_edit.py"), "init-template", dxf_p, "--scale", "30", "-o", edit_out])
        if rc != 0 or not os.path.exists(edit_out):
            problems.append("cad_edit init-template failed: " + out.strip()[:200])

        dim_out = os.path.join(td, "selftest_dim.dxf")
        rc, out = run([os.path.join(HERE, "plan_dim.py"), dxf_p, "--scale", "50", "-o", dim_out])
        if rc != 0 or not os.path.exists(dim_out):
            problems.append("plan_dim failed: " + out.strip()[:200])
        else:
            pj = json.loads(out)
            if pj.get("added", 0) < 1 or not any(s["rounded_mm"] == 1203 for s in pj.get("skipped_non5", [])):
                problems.append("plan_dim unexpected result: %s" % pj)
else:
    print("NOTE: ezdxf not installed; skipped synthetic DXF e2e tests")

print("standards md files:", n_md, "| category full-text md:", total_std, "| ezdxf:", has_ezdxf)
if problems:
    print("PROBLEMS:")
    for p in problems:
        print("  -", p)
    sys.exit(1)
print("OK: skill selftest passed")
