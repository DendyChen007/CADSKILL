#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""dxf_audit.py -- 出图自动自检与可视化交互 SVG 高亮报告（对照 01-制图标准.md / 04-自检清单.md）。

检查项：
  1. 图纸基础：DXF 版本、$INSUNITS（应为 4=mm 或注明 unitless）、实体总数
  2. 标注尾数红线：模型空间 DIMENSION 量测值（mm 取整）尾数必须为 0 或 5
  3. 标注手工强改数值：检查 dxf.text 是否非空且不含 "<>"
  4. 标注样式与图层合规：是否使用 HBA_<比例> 样式族（可传 --scale 核对）、是否落在 DIM/尺寸 层
  5. 布局与视口检查：每个图纸布局的视口数量、是否含图框参照（A2/图框）、图签块存在情况
  6. 可视化交互 SVG 报告（--preview audit.html）：离线单文件，可缩放平移、按等级过滤、点图钉双向定位。

用法：
  python scripts/dxf_audit.py work/xx.dxf [--scale 50] [-o work/xx.audit.md] [--preview work/xx.audit.html] [--json] [--strict]
"""
from __future__ import annotations

import argparse
import html as html_lib
import json
import re
import sys
from collections import Counter
from pathlib import Path

# 控制台可能是 GBK（cp936）：打印 emoji 等无法编码的字符时用 ? 代替，不崩溃
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(errors="replace")
    except Exception:
        pass

NUM_UNITS = {0: "unitless", 1: "inch", 2: "foot", 4: "mm", 5: "cm", 6: "m"}
HBA_STYLE_RE = re.compile(r"^HBA_(\d+)$", re.I)
DIM_LAYER_RE = re.compile(r"dim|尺寸", re.I)
WALL_LAYER_RE = re.compile(r"WALL|墙|FINISHED|完成面|WINDOW|门窗", re.I)
FRAME_RE = re.compile(r"A[0-4]|图框|frame", re.I)
TITLE_RE = re.compile(r"titl|title|图签|hba-drawing", re.I)


def dim_anchor(e):
    for attr in ("text_midpoint", "defpoint", "defpoint2"):
        p = getattr(e.dxf, attr, None)
        if p is not None:
            try:
                return (round(float(p[0]), 0), round(float(p[1]), 0))
            except Exception:
                pass
    return None


def collect_preview_geometry(msp, max_segs=4000):
    segs = []
    labels = []
    for e in msp:
        t = e.dxftype()
        lay = getattr(e.dxf, "layer", "0")
        if t in ("LINE", "LWPOLYLINE", "POLYLINE") and len(segs) < max_segs:
            is_fin = bool(re.search(r"FINISHED|完成面", lay, re.I))
            is_wall = bool(WALL_LAYER_RE.search(lay))
            kind = "finished" if is_fin else ("wall" if is_wall else "other")
            pts = []
            try:
                if t == "LINE":
                    pts = [(float(e.dxf.start[0]), float(e.dxf.start[1])), (float(e.dxf.end[0]), float(e.dxf.end[1]))]
                elif t == "LWPOLYLINE":
                    pts = [(float(x), float(y)) for x, y in e.get_points("xy")]
                    if e.closed and len(pts) >= 3:
                        pts.append(pts[0])
                elif t == "POLYLINE":
                    pts = [(float(v.dxf.location.x), float(v.dxf.location.y)) for v in e.vertices]
                    if getattr(e, "is_closed", False) and len(pts) >= 3:
                        pts.append(pts[0])
            except Exception:
                pts = []
            for i in range(len(pts) - 1):
                if len(segs) >= max_segs:
                    break
                x1, y1 = pts[i]
                x2, y2 = pts[i + 1]
                if abs(x1 - x2) > 1 or abs(y1 - y2) > 1:
                    segs.append([round(x1, 0), round(y1, 0), round(x2, 0), round(y2, 0), kind])
        elif t in ("TEXT", "MTEXT") and len(labels) < 300:
            try:
                raw = e.dxf.text if t == "TEXT" else e.text
                txt = re.sub(r"\\[A-Za-z][^;]*;", "", str(raw or "")).replace("{", "").replace("}", "").strip()
                if txt and len(txt) <= 16 and not re.match(r"^[\d.,+\-±\s]+$", txt):
                    p = e.dxf.insert
                    labels.append([round(float(p[0]), 0), round(float(p[1]), 0), txt])
            except Exception:
                pass
    return segs, labels


def audit_dxf(path: Path, expected_scale: int | None = None, want_preview: bool = False) -> tuple[dict, dict | None]:
    import ezdxf

    doc = ezdxf.readfile(str(path))
    msp = doc.modelspace()
    insunits_raw = int(doc.header.get("$INSUNITS", 0) or 0)
    insunits = NUM_UNITS.get(insunits_raw, f"code:{insunits_raw}")

    dims_total = 0
    bad_tail = []
    manual_override = []
    non_hba_styles = Counter()
    wrong_scale_styles = Counter()
    non_dim_layers = Counter()
    style_layer_counts = Counter()

    for e in msp.query("DIMENSION"):
        dims_total += 1
        lay = getattr(e.dxf, "layer", "0")
        sty = getattr(e.dxf, "dimstyle", "") or ""
        style_layer_counts[f"{sty}|{lay}"] += 1
        pt = dim_anchor(e)
        txt = str(getattr(e.dxf, "text", "") or "").strip()

        if not DIM_LAYER_RE.search(lay):
            non_dim_layers[lay] += 1

        ms = HBA_STYLE_RE.match(sty)
        if not ms:
            non_hba_styles[sty or "(empty)"] += 1
        elif expected_scale is not None and int(ms.group(1)) != expected_scale:
            wrong_scale_styles[sty] += 1

        meas = None
        try:
            v = e.get_measurement()
            if isinstance(v, (int, float)):
                meas = float(v)
        except Exception:
            meas = None

        if meas is not None:
            rounded = int(round(meas))
            if abs(rounded) % 5 != 0:
                if len(bad_tail) < 50:
                    bad_tail.append({
                        "measured": round(meas, 2),
                        "rounded_mm": rounded,
                        "text_override": txt,
                        "layer": lay,
                        "style": sty,
                        "at": pt,
                    })
        if txt and "<>" not in txt:
            if len(manual_override) < 50:
                manual_override.append({
                    "measured": round(meas, 2) if meas is not None else None,
                    "text_override": txt,
                    "layer": lay,
                    "style": sty,
                    "at": pt,
                })

    layouts = []
    for lo in doc.layouts:
        if lo.name.lower() == "model":
            continue
        vps = len(lo.query("VIEWPORT"))
        frames = 0
        titles = 0
        for e in lo.query("INSERT"):
            bname = e.dxf.name
            if FRAME_RE.search(bname):
                frames += 1
            if TITLE_RE.search(bname):
                titles += 1
        layouts.append({
            "name": lo.name,
            "entities": len(lo),
            "viewports": vps,
            "frames": frames,
            "titleblocks": titles,
        })

    findings = []
    if insunits_raw == 4:
        findings.append({"level": "green", "check": "单位 ($INSUNITS)", "detail": "mm (4)"})
    elif insunits_raw == 0:
        findings.append({"level": "yellow", "check": "单位 ($INSUNITS)", "detail": "unitless (0)，建议设为 4 (mm) 并人工核对 1:1 比例"})
    else:
        findings.append({"level": "red", "check": "单位 ($INSUNITS)", "detail": f"当前为 {insunits} ({insunits_raw})，应为 4 (mm)"})

    if dims_total == 0:
        findings.append({"level": "yellow", "check": "标注尾数 (0/5)", "detail": "模型空间未发现 DIMENSION 实体"})
    elif bad_tail:
        findings.append({"level": "red", "check": "标注尾数 (0/5)", "detail": f"发现 {len(bad_tail)} 处（仅计前50）非 0/5 尾数标注"})
    else:
        findings.append({"level": "green", "check": "标注尾数 (0/5)", "detail": f"全部 {dims_total} 处标注尾数均为 0 或 5"})

    if manual_override:
        findings.append({"level": "yellow", "check": "标注文本覆写", "detail": f"发现 {len(manual_override)} 处（仅计前50）不含 '<>' 的手工覆写文本，需核对是否强改数值"})
    elif dims_total > 0:
        findings.append({"level": "green", "check": "标注文本覆写", "detail": "未发现不含 '<>' 的手工强改数值"})

    if non_hba_styles:
        top = ", ".join(f"{k}×{v}" for k, v in non_hba_styles.most_common(6))
        findings.append({"level": "yellow", "check": "标注样式族 (HBA_<比例>)", "detail": f"存在非 HBA_<比例> 样式：{top}"})
    elif dims_total > 0:
        findings.append({"level": "green", "check": "标注样式族 (HBA_<比例>)", "detail": "全部标注均为 HBA_<比例> 样式"})

    if expected_scale is not None and wrong_scale_styles:
        top = ", ".join(f"{k}×{v}" for k, v in wrong_scale_styles.most_common(6))
        findings.append({"level": "yellow", "check": f"预期比例 HBA_{expected_scale}", "detail": f"发现其他比例样式：{top}"})

    if non_dim_layers:
        top = ", ".join(f"{k}×{v}" for k, v in non_dim_layers.most_common(6))
        findings.append({"level": "yellow", "check": "标注图层", "detail": f"存在未落在 DIM/尺寸 图层的标注：{top}"})
    elif dims_total > 0:
        findings.append({"level": "green", "check": "标注图层", "detail": "全部标注均在 DIM/尺寸 相关图层"})

    if not layouts:
        findings.append({"level": "yellow", "check": "布局与视口", "detail": "未发现图纸布局（仅 Model 空间）"})
    else:
        no_frame = [l["name"] for l in layouts if l["frames"] == 0]
        if no_frame:
            findings.append({"level": "yellow", "check": "布局图框", "detail": f"以下布局未检测到 A2/图框 参照：{', '.join(no_frame[:8])}"})
        else:
            findings.append({"level": "green", "check": "布局图框", "detail": f"{len(layouts)} 个图纸布局均检测到图框参照"})

    res = {
        "file": str(path),
        "dxfversion": doc.dxfversion,
        "insunits": insunits,
        "insunits_code": insunits_raw,
        "model_entities": len(msp),
        "dims_total": dims_total,
        "red_count": sum(1 for f in findings if f["level"] == "red"),
        "yellow_count": sum(1 for f in findings if f["level"] == "yellow"),
        "findings": findings,
        "bad_tail_dims": bad_tail,
        "manual_override_dims": manual_override,
        "non_hba_styles": dict(non_hba_styles),
        "non_dim_layers": dict(non_dim_layers),
        "style_layer_counts": dict(style_layer_counts.most_common(40)),
        "layouts": layouts,
    }
    preview = None
    if want_preview:
        segs, labels = collect_preview_geometry(msp)
        preview = {"segs": segs, "labels": labels}
    return res, preview


def render_preview_html(res: dict, preview: dict) -> str:
    pins = []
    idx = 1
    for d in res["bad_tail_dims"]:
        if d.get("at"):
            pins.append({
                "id": f"p{idx}", "level": "red", "x": d["at"][0], "y": d["at"][1],
                "title": f"非0/5尾数：{d['rounded_mm']} mm",
                "detail": f"实测 {d['measured']} mm · 图层 {d['layer']} · 样式 {d['style']}",
            })
            idx += 1
    for d in res["manual_override_dims"]:
        if d.get("at"):
            pins.append({
                "id": f"p{idx}", "level": "yellow", "x": d["at"][0], "y": d["at"][1],
                "title": f"手工覆写：{d['text_override']}",
                "detail": f"实测 {d['measured']} mm · 图层 {d['layer']} · 样式 {d['style']}",
            })
            idx += 1
    payload = json.dumps({
        "file": Path(res["file"]).name,
        "summary": res["findings"],
        "segs": preview["segs"],
        "labels": preview["labels"],
        "pins": pins,
    }, ensure_ascii=False).replace("</", "<\\/")
    title = html_lib.escape(f"审图高亮报告 · {Path(res['file']).name}")
    return f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<title>{title}</title>
<style>
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; font-family: "Microsoft YaHei", system-ui, sans-serif; background: #f5f4f0; color: #1f2933; height: 100vh; display: flex; flex-direction: column; overflow: hidden; }}
  header {{ height: 52px; padding: 0 18px; background: #fff; border-bottom: 1px solid #e6e3dc; display: flex; align-items: center; justify-content: space-between; gap: 12px; }}
  header h1 {{ font-size: 15px; margin: 0; font-weight: 600; }}
  .toolbar {{ display: flex; gap: 6px; }}
  button {{ border: 1px solid #dcd8cf; background: #fff; border-radius: 7px; padding: 5px 10px; font-size: 12px; cursor: pointer; }}
  button.active {{ background: #33596a; color: #fff; border-color: #33596a; }}
  main {{ flex: 1; display: flex; min-height: 0; }}
  #canvasWrap {{ flex: 1; position: relative; background: #fcfbf9; overflow: hidden; cursor: grab; }}
  #canvasWrap:active {{ cursor: grabbing; }}
  svg {{ width: 100%; height: 100%; display: block; }}
  aside {{ width: 340px; background: #fff; border-left: 1px solid #e6e3dc; display: flex; flex-direction: column; min-height: 0; }}
  .filters {{ padding: 10px; border-bottom: 1px solid #efede8; display: flex; gap: 6px; flex-wrap: wrap; }}
  .list {{ flex: 1; overflow-y: auto; padding: 10px; display: flex; flex-direction: column; gap: 8px; }}
  .card {{ border: 1px solid #e6e3dc; border-left: 4px solid #33596a; border-radius: 9px; padding: 8px 10px; cursor: pointer; background: #fff; }}
  .card.red {{ border-left-color: #c9353f; }}
  .card.yellow {{ border-left: 4px solid #c9861c; }}
  .card.active {{ background: #eaf1f4; }}
  .card .t {{ font-size: 13px; font-weight: 600; }}
  .card .d {{ font-size: 11.5px; color: #6b7280; margin-top: 3px; }}
  .legend {{ position: absolute; left: 12px; bottom: 12px; background: rgba(255,255,255,.92); border: 1px solid #e6e3dc; border-radius: 8px; padding: 5px 10px; font-size: 11px; color: #52606d; }}
  @keyframes pulse {{ 0% {{ transform: scale(1); opacity: 1; }} 50% {{ transform: scale(1.6); opacity: 0.55; }} 100% {{ transform: scale(1); opacity: 1; }} }}
  .pin-active circle {{ animation: pulse 0.9s ease-in-out 2; transform-box: fill-box; transform-origin: center; }}
</style>
</head>
<body>
<header>
  <h1>{title}</h1>
  <div class="toolbar">
    <button id="fitBtn">复位视图</button>
    <span style="font-size:12px;color:#6b7280;padding-left:6px">滚轮缩放 · 拖拽平移 · 点击气泡定位</span>
  </div>
</header>
<main>
  <div id="canvasWrap">
    <svg id="svg" xmlns="http://www.w3.org/2000/svg"></svg>
    <div class="legend">青色=完成面 · 深灰=墙体 · 🔴非0/5尾数 · 🟡手工覆写</div>
  </div>
  <aside>
    <div class="filters">
      <button class="active" data-f="all">全部</button>
      <button data-f="red">🔴 违规</button>
      <button data-f="yellow">🟡 提示</button>
    </div>
    <div class="list" id="issueList"></div>
  </aside>
</main>
<script>
const DATA = {payload};
const svg = document.getElementById('svg');
const listEl = document.getElementById('issueList');
const ns = 'http://www.w3.org/2000/svg';
function el(tag, attrs) {{
  const n = document.createElementNS(ns, tag);
  for (const [k, v] of Object.entries(attrs || {{}})) n.setAttribute(k, v);
  return n;
}}
let minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity;
for (const s of DATA.segs) {{
  minX = Math.min(minX, s[0], s[2]); maxX = Math.max(maxX, s[0], s[2]);
  minY = Math.min(minY, s[1], s[3]); maxY = Math.max(maxY, s[1], s[3]);
}}
for (const p of DATA.pins) {{
  minX = Math.min(minX, p.x); maxX = Math.max(maxX, p.x);
  minY = Math.min(minY, p.y); maxY = Math.max(maxY, p.y);
}}
if (!Number.isFinite(minX)) {{ minX = 0; minY = 0; maxX = 1000; maxY = 1000; }}
const pad = Math.max(maxX - minX, maxY - minY, 500) * 0.08;
const baseBox = {{ x: minX - pad, y: -maxY - pad, w: (maxX - minX) + pad * 2, h: (maxY - minY) + pad * 2 }};
let vb = {{ ...baseBox }};
function applyVb() {{ svg.setAttribute('viewBox', `${{vb.x}} ${{vb.y}} ${{vb.w}} ${{vb.h}}`); }}
applyVb();

const sw = Math.max(baseBox.w, baseBox.h) * 0.0022;
const gLines = el('g');
for (const [x1, y1, x2, y2, kind] of DATA.segs) {{
  const stroke = kind === 'finished' ? '#1f7a8c' : (kind === 'wall' ? '#334e68' : '#cbd2d9');
  const w = kind === 'finished' ? sw * 1.4 : (kind === 'wall' ? sw : sw * 0.6);
  gLines.appendChild(el('line', {{ x1, y1: -y1, x2, y2: -y2, stroke, 'stroke-width': w }}));
}}
svg.appendChild(gLines);

const gLabels = el('g');
const fs = Math.max(baseBox.w, baseBox.h) * 0.015;
for (const [x, y, text] of DATA.labels) {{
  const t = el('text', {{ x, y: -y, fill: '#486581', 'font-size': fs, 'text-anchor': 'middle' }});
  t.textContent = text;
  gLabels.appendChild(t);
}}
svg.appendChild(gLabels);

const pinRadius = Math.max(baseBox.w, baseBox.h) * 0.014;
const gPins = el('g');
const pinNodes = new Map();
for (const p of DATA.pins) {{
  const g = el('g', {{ class: 'pin', cursor: 'pointer', 'data-id': p.id }});
  const col = p.level === 'red' ? '#c9353f' : '#c9861c';
  g.appendChild(el('circle', {{ cx: p.x, cy: -p.y, r: pinRadius, fill: col, 'fill-opacity': '0.88', stroke: '#fff', 'stroke-width': pinRadius * 0.18 }}));
  const txt = el('title'); txt.textContent = p.title + ' | ' + p.detail; g.appendChild(txt);
  g.addEventListener('click', (ev) => {{ ev.stopPropagation(); focusIssue(p.id, false); }});
  gPins.set(p.id, g);
  gPins.appendChild(g);
}}
svg.appendChild(gPins);

let curFilter = 'all';
function renderList(activeId) {{
  listEl.innerHTML = '';
  const items = DATA.pins.filter(p => curFilter === 'all' || p.level === curFilter);
  if (!items.length) {{
    const emp = document.createElement('div');
    emp.style.cssText = 'color:#6b7280;font-size:12.5px;padding:12px;';
    emp.textContent = DATA.pins.length ? '当前筛选无问题项' : '未检出带坐标的违规/提示标注，全部合规。';
    listEl.appendChild(emp);
    return;
  }}
  for (const p of items) {{
    const card = document.createElement('div');
    card.className = 'card ' + p.level + (p.id === activeId ? ' active' : '');
    card.dataset.id = p.id;
    const t = document.createElement('div'); t.className = 't'; t.textContent = (p.level === 'red' ? '🔴 ' : '🟡 ') + p.title;
    const d = document.createElement('div'); d.className = 'd'; d.textContent = p.detail + ` @ (${{p.x}}, ${{p.y}})`;
    card.appendChild(t); card.appendChild(d);
    card.addEventListener('click', () => focusIssue(p.id, true));
    listEl.appendChild(card);
  }}
}}
function focusIssue(id, zoomTo) {{
  const p = DATA.pins.find(x => x.id === id);
  if (!p) return;
  for (const [k, n] of pinNodes) n.classList.toggle('pin-active', k === id);
  renderList(id);
  const c = listEl.querySelector(`[data-id="${{id}}"]`);
  if (c) c.scrollIntoView({{ block: 'nearest' }});
  if (zoomTo) {{
    const zw = baseBox.w * 0.35, zh = baseBox.h * 0.35;
    vb = {{ x: p.x - zw / 2, y: -p.y - zh / 2, w: zw, h: zh }};
    applyVb();
  }}
}}
document.querySelectorAll('.filters button').forEach(btn => {{
  btn.addEventListener('click', () => {{
    document.querySelectorAll('.filters button').forEach(b => b.classList.remove('active'));
    btn.classList.add('active');
    curFilter = btn.dataset.f;
    renderList(null);
  }});
}});
document.getElementById('fitBtn').addEventListener('click', () => {{ vb = {{ ...baseBox }}; applyVb(); }});
const wrap = document.getElementById('canvasWrap');
let drag = null;
wrap.addEventListener('mousedown', e => {{ drag = {{ x: e.clientX, y: e.clientY, vx: vb.x, vy: vb.y }}; }});
window.addEventListener('mousemove', e => {{
  if (!drag) return;
  const r = wrap.getBoundingClientRect();
  vb.x = drag.vx - (e.clientX - drag.x) * (vb.w / r.width);
  vb.y = drag.vy - (e.clientY - drag.y) * (vb.h / r.height);
  applyVb();
}});
window.addEventListener('mouseup', () => {{ drag = null; }});
wrap.addEventListener('wheel', e => {{
  e.preventDefault();
  const factor = e.deltaY > 0 ? 1.15 : 0.87;
  const r = wrap.getBoundingClientRect();
  const mx = vb.x + ((e.clientX - r.left) / r.width) * vb.w;
  const my = vb.y + ((e.clientY - r.top) / r.height) * vb.h;
  vb.w *= factor; vb.h *= factor;
  vb.x = mx - ((e.clientX - r.left) / r.width) * vb.w;
  vb.y = my - ((e.clientY - r.top) / r.height) * vb.h;
  applyVb();
}}, {{ passive: false }});
renderList(null);
</script>
</body>
</html>"""


def render_md(res: dict) -> str:
    icon = {"red": "🔴", "yellow": "🟡", "green": "🟢"}
    L = [
        f"# DXF 出图自动自检报告：{Path(res['file']).name}",
        f"- 版本：`{res['dxfversion']}` | 单位：`{res['insunits']}` | 模型空间实体：`{res['model_entities']}` | 标注数：`{res['dims_total']}`",
        f"- 汇总：🔴 违规 `{res['red_count']}` 项 · 🟡 提示 `{res['yellow_count']}` 项",
        "",
        "## 一、检查总览",
        "| 状态 | 检查项 | 结果 |",
        "|---|---|---|",
    ]
    for f in res["findings"]:
        L.append(f"| {icon[f['level']]} | {f['check']} | {f['detail']} |")
    L.append("")

    if res["bad_tail_dims"]:
        L.append("## 二、非 0/5 尾数标注明细（最多 50 条）")
        L.append("| 量测值 (mm) | 取整 (mm) | 覆写文本 | 图层 | 样式 | 坐标 |")
        L.append("|---:|---:|---|---|---|---|")
        for d in res["bad_tail_dims"]:
            at = f"({d['at'][0]:.0f},{d['at'][1]:.0f})" if d["at"] else "-"
            L.append(f"| {d['measured']} | {d['rounded_mm']} | `{d['text_override']}` | `{d['layer']}` | `{d['style']}` | {at} |")
        L.append("")

    if res["manual_override_dims"]:
        L.append("## 三、手工覆写文本标注（不含 `<>`，最多 50 条）")
        L.append("| 量测值 (mm) | 覆写文本 | 图层 | 样式 | 坐标 |")
        L.append("|---:|---|---|---|---|")
        for d in res["manual_override_dims"]:
            at = f"({d['at'][0]:.0f},{d['at'][1]:.0f})" if d["at"] else "-"
            L.append(f"| {d['measured']} | `{d['text_override']}` | `{d['layer']}` | `{d['style']}` | {at} |")
        L.append("")

    if res["layouts"]:
        L.append("## 四、布局与视口检查")
        L.append("| 布局名 | 实体数 | 视口数 | 图框参照 | 图签块 |")
        L.append("|---|---:|---:|---:|---:|")
        for lo in res["layouts"]:
            L.append(f"| `{lo['name']}` | {lo['entities']} | {lo['viewports']} | {lo['frames']} | {lo['titleblocks']} |")
        L.append("")
    return "\n".join(L)


def main(argv=None):
    ap = argparse.ArgumentParser(description="DXF 出图自动自检与可视化交互 SVG 报告")
    ap.add_argument("dxf", help="要检查的 DXF 文件路径")
    ap.add_argument("--scale", type=int, default=None, help="预期比例分母，如 50（核对 HBA_50）")
    ap.add_argument("-o", "--out", default=None, help="可选：写入 Markdown 报告路径")
    ap.add_argument("--preview", default=None, help="可选：生成离线交互式 SVG 审图 HTML 报告路径")
    ap.add_argument("--json", action="store_true", help="输出 JSON 格式")
    ap.add_argument("--strict", action="store_true", help="存在严重（red）违规项时返回退出码 1")
    args = ap.parse_args(argv)

    src = Path(args.dxf)
    if not src.exists():
        sys.exit(f"DXF 不存在: {src}")

    res, preview = audit_dxf(src, args.scale, want_preview=bool(args.preview))
    if args.preview and preview is not None:
        html_p = Path(args.preview)
        html_p.parent.mkdir(parents=True, exist_ok=True)
        html_p.write_text(render_preview_html(res, preview), encoding="utf-8")

    text = json.dumps(res, ensure_ascii=False, indent=2) if args.json else render_md(res)
    if args.out:
        out_p = Path(args.out)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(text, encoding="utf-8")
    print(text)
    if args.strict and res["red_count"] > 0:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
