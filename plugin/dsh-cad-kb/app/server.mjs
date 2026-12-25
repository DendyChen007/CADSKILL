// dsh-cad-kb local search app server (zero dependencies, Node 18+).
// Serves the static UI and a small JSON API over loopback only.
// Data sources:
//   - plugin runtime data: <dataDir>/collections.json + collections/<id>/{pages.json,pNNN.webp}
//   - skill text standards: <skill>/references/standards/分类索引 (read-only, live)
import http from 'node:http'
import {
  appendFileSync,
  createReadStream,
  existsSync,
  mkdirSync,
  readFileSync,
  readdirSync,
  statSync,
} from 'node:fs'
import { dirname, extname, join, resolve, sep } from 'node:path'
import { homedir } from 'node:os'
import { fileURLToPath } from 'node:url'

const APP_DIR = dirname(fileURLToPath(import.meta.url))
const APP_ID = 'dsh-cad-kb-search'
const APP_VERSION = (() => {
  try {
    const pkg = JSON.parse(readFileSync(join(dirname(APP_DIR), 'package.json'), 'utf8').replace(/^\uFEFF/, ''))
    if (pkg && typeof pkg.version === 'string' && pkg.version.trim()) return pkg.version.trim()
  } catch {
    // standalone fallback
  }
  return '0.6.1'
})()
const TIER_LABELS = { 5: '条文号', 4: '规范名/编号', 3: '条文首行', 2: '条文正文', 1: '页图文字层' }
const SYNONYM_GROUPS = [
  ['卫生间', '厕所', '公厕', '盥洗室', '浴室', '洗手间'],
  ['前室', '合用前室', '防烟前室', '扩大前室', '三合一前室'],
  ['栏杆', '护栏', '栏板', '扶手'],
  ['走道', '走廊', '过道', '通道'],
  ['吊顶', '天花', '顶棚'],
  ['疏散门', '安全出口', '防火门', '户门', '单元门'],
  ['无障碍', '轮椅', '坡道', '盲道', '抓杆'],
  ['楼梯', '楼梯间', '梯段', '踏步', '休息平台', '剪刀梯'],
  ['地面', '楼地面', '防滑', '地砖', '石材', '自流平'],
  ['隔墙', '隔断', '轻质隔墙', '石膏板'],
  ['防水', '泛水', '止水坎', '上翻', '地漏'],
  ['门厅', '大堂', '玄关'],
  ['管井', '水井', '电井', '强电井', '弱电井', '水暖井'],
  ['消火栓', '消防箱', '灭火器', '喷淋'],
  ['照明', '灯具', '照度', '应急照明'],
  ['窗台', '凸窗', '飘窗', '落地窗', '安全玻璃'],
  ['净宽', '净高', '净距', '通行净宽'],
  ['厨房', '燃气', '烟道', '排烟'],
  ['隔声', '隔音', '噪声', '撞击声'],
  ['燃烧性能', '防火等级', '不燃', '难燃'],
]

function expandSynonyms(terms) {
  const expanded = new Set()
  for (const raw of terms) {
    const t = String(raw || '').toLowerCase().trim()
    if (!t || t.length < 2) continue
    for (const grp of SYNONYM_GROUPS) {
      if (grp.some((w) => w.toLowerCase() === t || t.includes(w.toLowerCase()))) {
        for (const w of grp) {
          const wl = w.toLowerCase()
          if (wl !== t && !terms.includes(wl)) expanded.add(wl)
        }
      }
    }
  }
  return [...expanded]
}

function parseCsv(text) {
  const rows = []
  let row = []
  let field = ''
  let inQuotes = false
  const s = String(text || '').replace(/^\uFEFF/, '')
  for (let i = 0; i < s.length; i++) {
    const ch = s[i]
    if (inQuotes) {
      if (ch === '"') {
        if (s[i + 1] === '"') {
          field += '"'
          i++
        } else {
          inQuotes = false
        }
      } else {
        field += ch
      }
    } else if (ch === '"') {
      inQuotes = true
    } else if (ch === ',') {
      row.push(field.trim())
      field = ''
    } else if (ch === '\r') {
      if (s[i + 1] === '\n') i++
      row.push(field.trim())
      if (row.some(Boolean)) rows.push(row)
      row = []
      field = ''
    } else if (ch === '\n') {
      row.push(field.trim())
      if (row.some(Boolean)) rows.push(row)
      row = []
      field = ''
    } else {
      field += ch
    }
  }
  row.push(field.trim())
  if (row.some(Boolean)) rows.push(row)
  if (!rows.length) return []
  const header = rows[0]
  return rows.slice(1).map((r) => {
    const obj = {}
    for (let i = 0; i < header.length; i++) obj[header[i]] = r[i] ?? ''
    return obj
  })
}

function loadChecklists(standardsDir, standards) {
  const out = []
  const bases = []
  if (standardsDir) bases.push(standardsDir)
  bases.push(join(STATE_DIR, 'data', 'standards'), join(DATA_DIR, 'standards'))

  const findCsv = (rel) => {
    for (const b of bases) {
      const p = join(b, rel)
      if (existsSync(p)) return p
    }
    return ''
  }

  const LOCAL_ALIASES = [
    { test: /山东.*消防.*指引/, match: ['山东', '消防', '指引'] },
    { test: /江苏.*消防.*难点/, match: ['江苏', '消防', '难点'] },
    { test: /浙江.*消防.*难点/, match: ['浙江', '消防', '难点'] },
    { test: /山东.*装饰装修.*办法/, match: ['山东', '装饰装修', '办法'] },
    { test: /山东.*无障碍.*导则/, match: ['山东', '无障碍', '导则'] },
  ]
  const linkClause = (specName, clauseRaw) => {
    const specStr = String(specName || '')
    const specAlnum = normAlnum(specStr)
    const firstClause = String(clauseRaw || '').split(/[\/、,，;；～~\s]+/)[0].trim().toLowerCase()
    if (!specAlnum) return { stdId: '', cid: '' }
    const specCode = (specStr.match(/(?:GB|JGJ|CJJ|DGJ|DB|JD)(?:\/T)?\s*[-—–]?\s*\d{2,5}(?:\s*[-—–]\s*\d{2,4})?/i) || [''])[0]
    const codeAlnum = normAlnum(specCode)
    let matchedStd = null
    for (const s of standards) {
      if (codeAlnum && s.codeAlnum && s.codeAlnum === codeAlnum) { matchedStd = s; break }
      if (codeAlnum && s.nameAlnum.includes(codeAlnum)) { matchedStd = s; break }
      if (s.nameAlnum.length >= 6 && specAlnum.includes(s.nameAlnum)) { matchedStd = s; break }
    }
    if (!matchedStd) {
      for (const rule of LOCAL_ALIASES) {
        if (rule.test.test(specStr)) {
          matchedStd = standards.find((s) => rule.match.every((kw) => s.name.includes(kw))) || null
          if (matchedStd) break
        }
      }
    }
    if (!matchedStd) {
      const strippedSpec = specAlnum.replace(/年版/g, '版').replace(/建设工程/g, '')
      if (strippedSpec.length >= 8) {
        matchedStd = standards.find((s) => {
          const sn = s.nameAlnum.replace(/年版/g, '版').replace(/建设工程/g, '')
          return sn.length >= 8 && (strippedSpec.includes(sn) || sn.includes(strippedSpec))
        }) || null
      }
    }
    if (!matchedStd) return { stdId: '', cid: '' }
    let cid = ''
    if (firstClause) {
      const cl = matchedStd.clauses.find((c) => c.numNorm === firstClause)
      if (cl) cid = cl.cid
    }
    return { stdId: matchedStd.id, cid }
  }

  const natPath = findCsv(join('national', '06-国标检查项速查表.csv'))
  if (natPath) {
    try {
      for (const r of parseCsv(readFileSync(natPath, 'utf8'))) {
        if (!r['编号'] && !r['检查项']) continue
        const linked = linkClause(r['依据规范'] || '', r['条文号'] || '')
        out.push({
          id: r['编号'] || '',
          scope: 'national',
          region: '国标',
          building: r['建筑类型'] || '',
          drawing: r['图纸类型'] || '',
          item: r['检查项'] || '',
          rule: r['判定标准'] || '',
          standard: r['依据规范'] || '',
          clause: r['条文号'] || '',
          level: r['强制属性'] || '',
          status: r['数据状态'] || '',
          note: r['备注'] || '',
          stdId: linked.stdId,
          cid: linked.cid,
        })
      }
    } catch (e) {
      log('national checklist read failed: ' + e.message)
    }
  }

  const locPath = findCsv(join('local', '00-地方检查项速查表.csv'))
  if (locPath) {
    try {
      for (const r of parseCsv(readFileSync(locPath, 'utf8'))) {
        if (!r['编号'] && !r['检查项']) continue
        const linked = linkClause(r['依据规范'] || '', r['条文号'] || '')
        out.push({
          id: r['编号'] || '',
          scope: 'local',
          region: r['适用地区'] || '地方',
          building: r['建筑类型'] || '',
          drawing: r['图纸类型'] || '',
          item: r['检查项'] || '',
          rule: r['判定标准'] || '',
          standard: r['依据规范'] || '',
          clause: r['条文号'] || '',
          level: r['强制属性'] || '',
          status: r['数据状态'] || '',
          note: r['备注'] || '',
          stdId: linked.stdId,
          cid: linked.cid,
        })
      }
    } catch (e) {
      log('local checklist read failed: ' + e.message)
    }
  }

  return out.map((x) => ({
    ...x,
    hay: `${x.id} ${x.region} ${x.building} ${x.drawing} ${x.item} ${x.rule} ${x.standard} ${x.clause} ${x.level} ${x.note}`.toLowerCase(),
  }))
}
const HIT_CAP = 500
const PAGE_HIT_CAP = 200

function parseArgs(argv) {
  const out = {}
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i]
    if (a === '--port') out.port = Number(argv[++i]) || 51234
    else if (a === '--state') out.state = argv[++i]
    else if (a === '--data') out.data = argv[++i]
  }
  return out
}

const args = parseArgs(process.argv.slice(2))
const STATE_DIR = resolve(
  args.state || join(process.env.LOCALAPPDATA || process.env.USERPROFILE || homedir(), 'dsh-cad-kb'),
)
let DATA_DIR = args.data ? resolve(args.data) : ''
try {
  const cfg = JSON.parse(readFileSync(join(STATE_DIR, 'config.json'), 'utf8'))
  if (!DATA_DIR && cfg.dataDir) DATA_DIR = resolve(cfg.dataDir)
} catch {
  // config.json may be absent when run standalone; fall back to defaults
}
if (!DATA_DIR) DATA_DIR = join(STATE_DIR, 'data')
const PORT = args.port || 51234

function log(msg) {
  try {
    mkdirSync(STATE_DIR, { recursive: true })
    appendFileSync(join(STATE_DIR, 'app.log'), `${new Date().toISOString()} ${msg}\n`)
  } catch {
    // logging must never crash the server
  }
}

// ---------------------------------------------------------------------------
// text helpers
// ---------------------------------------------------------------------------

function normAlnum(s) {
  return String(s ?? '')
    .toLowerCase()
    .replace(/[^a-z0-9\u4e00-\u9fff]/g, '')
}

const SUPERSCRIPT_MAP = {
  '0': '⁰', '1': '¹', '2': '²', '3': '³', '4': '⁴', '5': '⁵', '6': '⁶', '7': '⁷', '8': '⁸', '9': '⁹',
  '+': '⁺', '-': '⁻', '−': '⁻', '=': '⁼', '(': '⁽', ')': '⁾', 'n': 'ⁿ', 'i': 'ⁱ',
}
const SUBSCRIPT_MAP = {
  '0': '₀', '1': '₁', '2': '₂', '3': '₃', '4': '₄', '5': '₅', '6': '₆', '7': '₇', '8': '₈', '9': '₉',
  '+': '₊', '-': '₋', '−': '₋', '=': '₌', '(': '₍', ')': '₎',
  'a': 'ₐ', 'e': 'ₑ', 'h': 'ₕ', 'i': 'ᵢ', 'j': 'ⱼ', 'k': 'ₖ', 'l': 'ₗ', 'm': 'ₘ', 'n': 'ₙ', 'o': 'ₒ',
  'p': 'ₚ', 'r': 'ᵣ', 's': 'ₛ', 't': 'ₜ', 'u': 'ᵤ', 'v': 'ᵥ', 'x': 'ₓ',
}

function mapScript(chars, table, marker) {
  let out = ''
  for (const ch of chars) out += table[ch] ?? marker + ch
  return out
}

function replaceLatexScripts(s) {
  let out = s
  for (let i = 0; i < 3; i++) {
    out = out.replace(/\^\{([^{}]{1,12})\}/g, (_, g) => mapScript(g, SUPERSCRIPT_MAP, '^'))
    out = out.replace(/_\{([^{}]{1,12})\}/g, (_, g) => mapScript(g, SUBSCRIPT_MAP, '_'))
  }
  out = out.replace(/\^([0-9+\-−=ni])/g, (_, g) => mapScript(g, SUPERSCRIPT_MAP, '^'))
  out = out.replace(/_([0-9+\-−=a-z])/g, (_, g) => mapScript(g, SUBSCRIPT_MAP, '_'))
  return out
}

function latexToText(input) {
  let out = String(input ?? '')
    .replace(/\\(?:left|right|displaystyle|textstyle)\b/g, '')
    .replace(/\\(?:text|mathrm|mathbf|mathit|operatorname|textbf)\s*\{([^{}]*)\}/g, '$1')
    .replace(/\\frac\s*\{([^{}]*)\}\s*\{([^{}]*)\}/g, '$1/$2')
    .replace(/\\sqrt\s*\{([^{}]*)\}/g, '√($1)')
    .replace(/\\ldots\b|\\dots\b|\\cdots\b/g, '…')
    .replace(/\\times\b/g, '×')
    .replace(/\\div\b/g, '÷')
    .replace(/\\leq?\b/g, '≤')
    .replace(/\\geq?\b/g, '≥')
    .replace(/\\neq?\b/g, '≠')
    .replace(/\\approx\b/g, '≈')
    .replace(/\\sim\b/g, '～')
    .replace(/\\pm\b/g, '±')
    .replace(/\\cdot\b/g, '·')
    .replace(/\\circ\b/g, '°')
    .replace(/\\degree\b/g, '°')
    .replace(/\\bigstar\b/g, '★')
    .replace(/\\star\b/g, '★')
    .replace(/\\phi\b/g, 'φ')
    .replace(/\\Phi\b/g, 'Φ')
    .replace(/\\delta\b/g, 'δ')
    .replace(/\\Delta\b/g, 'Δ')
    .replace(/\\alpha\b/g, 'α')
    .replace(/\\beta\b/g, 'β')
    .replace(/\\gamma\b/g, 'γ')
    .replace(/\\lambda\b/g, 'λ')
    .replace(/\\mu\b/g, 'μ')
    .replace(/\\pi\b/g, 'π')
    .replace(/\\rho\b/g, 'ρ')
    .replace(/\\sigma\b/g, 'σ')
    .replace(/\\theta\b/g, 'θ')
    .replace(/\\omega\b/g, 'ω')
    .replace(/\\Omega\b/g, 'Ω')
    .replace(/\\%/g, '%')
    .replace(/\\([{}|_$&#])/g, '$1')
    .replace(/\\(?:quad|qquad|,|;|:|!)\s*/g, ' ')
    .replace(/\\\\/g, ' ')
    .replace(/[{}]/g, '')
  out = replaceLatexScripts(out)
  return out.replace(/\s+/g, ' ').trim()
}

/** Turn the LaTeX fragments left by PDF/markdown extraction into plain readable text. */
function normalizeMathText(input) {
  let s = String(input ?? '')
  s = s.replace(/\$\$([\s\S]{1,240}?)\$\$/g, (_, inner) => latexToText(inner))
  s = s.replace(/\$([^$\n]{1,120}?)\$/g, (_, inner) => latexToText(inner))
  s = s.replace(/\$\$/g, '')
  s = s.replace(/\\ldots\b|\\dots\b|\\cdots\b/g, '…')
  return s
}

const NOISE_FIG_RE = /扫码|中国计划出版社|bigstar|公众号|二维码|关注我们|版权所有/i
const FIG_REF_RE = /(?:图|表)\s*\d+(?:\.\d+){0,4}(?:-\d+)?/g

function decodeHtmlEntities(s) {
  return String(s ?? '')
    .replace(/&nbsp;/gi, ' ')
    .replace(/&lt;/gi, '<')
    .replace(/&gt;/gi, '>')
    .replace(/&quot;/gi, '"')
    .replace(/&#39;/gi, "'")
    .replace(/&amp;/gi, '&')
}

function parseHtmlTable(html) {
  const rows = []
  const trRe = /<tr\b[^>]*>([\s\S]*?)<\/tr>/gi
  let trM
  while ((trM = trRe.exec(html)) !== null) {
    const cells = []
    const cellRe = /<(th|td)\b([^>]*)>([\s\S]*?)<\/\1>/gi
    let cM
    while ((cM = cellRe.exec(trM[1])) !== null) {
      const tag = cM[1].toLowerCase()
      const attrs = cM[2] || ''
      const rsM = attrs.match(/rowspan\s*=\s*["']?(\d+)/i)
      const csM = attrs.match(/colspan\s*=\s*["']?(\d+)/i)
      const rowspan = rsM ? Math.min(20, Math.max(1, Number(rsM[1]) || 1)) : 1
      const colspan = csM ? Math.min(20, Math.max(1, Number(csM[1]) || 1)) : 1
      const text = decodeHtmlEntities(cM[3].replace(/<br\s*\/?>/gi, '\n').replace(/<[^>]+>/g, ''))
        .replace(/\r\n?/g, '\n')
        .replace(/[ \t]+/g, ' ')
        .trim()
      cells.push({ tag, text, rowspan, colspan })
    }
    if (cells.length) rows.push(cells)
  }
  return rows.length ? { rows } : null
}

function tableToSummaryText(tbl) {
  if (!tbl || !Array.isArray(tbl.rows)) return ''
  const parts = []
  for (const row of tbl.rows) {
    const vals = row.map((c) => c.text.replace(/\s+/g, ' ').trim()).filter(Boolean)
    if (vals.length) parts.push(vals.join(' | '))
  }
  return parts.join('；')
}

function extractAltHints(alt) {
  const cleaned = String(alt || '')
    .replace(/\\n/g, ' ')
    .replace(/<[^>]+>/g, ' ')
    .replace(/\uFFFD+/g, ' ')
  const hints = []
  const refs = cleaned.match(FIG_REF_RE) || []
  for (const r of refs) hints.push(r.replace(/\s+/g, ''))
  const words = cleaned.match(/[\u4e00-\u9fff]{2,8}/g) || []
  for (const w of words) {
    if (!hints.includes(w)) hints.push(w)
    if (hints.length >= 12) break
  }
  return hints
}

function extractMediaFromLine(rawLine) {
  const line = String(rawLine ?? '')
  if (!line.includes('![')) return { text: line, webUrls: [], tables: [], hasLocalFig: 0, altHints: [] }
  const webUrls = []
  const tables = []
  let hasLocalFig = 0
  const altHints = []
  const out = line.replace(/!\[([\s\S]*?)\]\(([^)]*)\)/g, (_, alt, url) => {
    const u = String(url || '').trim()
    const a = String(alt || '')
    if (/^https?:\/\//i.test(u)) {
      if (!webUrls.includes(u)) webUrls.push(u)
      return ' 【附图/表】 '
    }
    if (/<table\b/i.test(a)) {
      const tbl = parseHtmlTable(a)
      if (tbl) {
        tables.push(tbl)
        const summary = tableToSummaryText(tbl)
        return summary ? ` 【表】${summary} ` : ' 【表】 '
      }
    }
    if (NOISE_FIG_RE.test(a)) return ''
    hasLocalFig++
    for (const h of extractAltHints(a)) {
      if (!altHints.includes(h)) altHints.push(h)
    }
    return ' 【附图/表】 '
  })
  return { text: out, webUrls, tables, hasLocalFig, altHints }
}

function extractFigRefs(text) {
  const s = String(text || '')
  const out = []
  const matches = s.match(FIG_REF_RE) || []
  for (const m of matches) {
    const norm = m.replace(/\s+/g, '')
    if (!out.includes(norm)) out.push(norm)
    if (out.length >= 16) break
  }
  return out
}

function cleanMdLine(line) {
  const cleaned = line
    .replace(/!\[[^\]]*\]\([^)]*\)/g, '')
    .replace(/!\[[^\]]*$/g, '')
    .replace(/\|/g, ' ')
    .replace(/<[^>]+>/g, '')
    .replace(/\u00a0/g, ' ')
    .replace(/[ \t]+$/g, '')
  return normalizeMathText(cleaned)
}

function firstLineOf(text) {
  const line = (text.split('\n').find((x) => x.trim()) || '').trim()
  return line.length > 64 ? line.slice(0, 64) + '…' : line
}

function makeClause(num, text, extraHeading, media) {
  const cleaned = String(text || '')
    .replace(/\r\n?/g, '\n')
    .replace(/\n{3,}/g, '\n\n')
    .trim()
  if (!cleaned) return null
  const first = firstLineOf(cleaned)
  const heading = ((extraHeading ? extraHeading + ' ' : '') + first).trim().slice(0, 80) || '（无标题）'
  const webUrls = media?.webUrls || []
  const tables = media?.tables || []
  const hasLocalFig = media?.hasLocalFig || 0
  const altHints = media?.altHints || []
  const figRefs = extractFigRefs(cleaned)
  return {
    num: num || '',
    heading,
    text: cleaned,
    webUrls,
    tables,
    hasLocalFig,
    altHints,
    figRefs,
    hasFigures: webUrls.length > 0 || hasLocalFig > 0 || tables.length > 0,
  }
}

function splitLongText(text, limit = 1100) {
  const out = []
  let rest = text
  while (rest.length > limit) {
    let cut = -1
    const window = rest.slice(0, limit)
    for (const ch of ['\n', '。', '；', ';', '.']) {
      const i = window.lastIndexOf(ch)
      if (i > cut) cut = i
    }
    if (cut < limit * 0.45) cut = limit
    else cut += 1
    out.push(rest.slice(0, cut).trim())
    rest = rest.slice(cut).trim()
  }
  if (rest.trim()) out.push(rest.trim())
  return out
}

// ---------------------------------------------------------------------------
// markdown standards parsing
// ---------------------------------------------------------------------------

function listMdFiles(indexDir) {
  const out = []
  if (!indexDir || !existsSync(indexDir)) return out
  let cats = []
  try {
    cats = readdirSync(indexDir, { withFileTypes: true })
      .filter((d) => d.isDirectory() && !/^[._]/.test(d.name))
      .map((d) => d.name)
      .sort((a, b) => a.localeCompare(b, 'zh', { numeric: true }))
  } catch {
    return out
  }
  const walk = (dir, cat, rel) => {
    let entries = []
    try {
      entries = readdirSync(dir, { withFileTypes: true }).sort((a, b) =>
        a.name.localeCompare(b.name, 'zh', { numeric: true }),
      )
    } catch {
      return
    }
    for (const e of entries) {
      const full = join(dir, e.name)
      const r = rel ? rel + '/' + e.name : e.name
      if (e.isDirectory()) {
        if (/^[._]/.test(e.name) || /^examples?$/i.test(e.name) || /模板|scripts/i.test(e.name)) continue
        walk(full, cat, r)
      } else if (e.isFile() && /\.md$/i.test(e.name)) {
        if (/^00-/.test(e.name) || /^_/.test(e.name) || /^readme/i.test(e.name)) continue
        out.push({ full, cat, rel: r, name: e.name })
      }
    }
  }
  for (const cat of cats) walk(join(indexDir, cat), cat, cat)
  return out
}

function detectMdMode(text) {
  if (/^[ \t]*[-*]\s*\*\*\s*\d+(?:\.\d+){1,5}[A-Za-z]?/m.test(text)) return 'bold'
  if (/^[ \t]*\d+(?:\.\d+){1,5}[A-Za-z]?[\s\u3000]+\S/m.test(text)) return 'num'
  if (/^[ \t]*第[一二三四五六七八九十百零\d]+条[\s\u3000]+\S/m.test(text)) return 'cn'
  return 'para'
}

function newMediaBag() {
  return { webUrls: [], tables: [], hasLocalFig: 0, altHints: [] }
}

function mergeMedia(bag, m) {
  if (!bag || !m) return
  for (const u of m.webUrls) if (!bag.webUrls.includes(u)) bag.webUrls.push(u)
  for (const t of m.tables) bag.tables.push(t)
  bag.hasLocalFig += m.hasLocalFig || 0
  for (const h of m.altHints) {
    if (!bag.altHints.includes(h) && bag.altHints.length < 20) bag.altHints.push(h)
  }
}

function parseStructured(text, mode) {
  const lines = text.replace(/\r\n?/g, '\n').split('\n')
  const out = []
  let cur = null
  const flush = () => {
    if (!cur) return
    const c = makeClause(cur.num, cur.lines.join('\n'), cur.title, cur.media)
    if (c) out.push(c)
    cur = null
  }
  const numRe = /^(\d+(?:\.\d+){1,5}[A-Za-z]?)[\s\u3000]+(.*)$/
  const cnRe = /^(第[一二三四五六七八九十百零\d]+条)[\s\u3000]+(.*)$/
  for (const raw of lines) {
    const media = extractMediaFromLine(raw)
    const line = cleanMdLine(media.text).trim()
    if (!line) {
      if (cur) cur.lines.push('')
      continue
    }
    if (/^#{1,6}\s/.test(line)) {
      flush()
      continue
    }
    if (/^[-*_]{3,}$/.test(line)) continue
    if (mode === 'bold') {
      const b = line.match(/^[-*]\s*\*\*([^*]{1,80})\*\*\s*(.*)$/)
      if (b) {
        const label = b[1].trim()
        const nm = label.match(/(\d+(?:\.\d+){1,5}[A-Za-z]?)/)
        if (nm) {
          flush()
          const title = label.replace(nm[0], '').replace(/[条．.、:：\s]/g, '').trim()
          cur = { num: nm[1], title, lines: b[2] ? [b[2].trim()] : [], media: newMediaBag() }
          mergeMedia(cur.media, media)
          continue
        }
      }
      if (cur) {
        cur.lines.push(line.replace(/^>\s?/, ''))
        mergeMedia(cur.media, media)
      }
      continue
    }
    if (mode === 'cn') {
      const cm = line.match(cnRe)
      if (cm && !/\.{4,}|…{2,}|·{4,}/.test(line)) {
        flush()
        cur = { num: cm[1], title: '', lines: cm[2].trim() ? [cm[2].trim()] : [], media: newMediaBag() }
        mergeMedia(cur.media, media)
        continue
      }
      if (cur) {
        cur.lines.push(line.replace(/^>\s?/, ''))
        mergeMedia(cur.media, media)
      }
      continue
    }
    const nm = line.match(numRe)
    if (nm && !/\.{4,}|…{2,}|·{4,}/.test(line)) {
      flush()
      cur = { num: nm[1], title: '', lines: nm[2].trim() ? [nm[2].trim()] : [], media: newMediaBag() }
      mergeMedia(cur.media, media)
      continue
    }
    if (cur) {
      cur.lines.push(line.replace(/^>\s?/, ''))
      mergeMedia(cur.media, media)
    }
  }
  flush()
  return out
}

function parseParagraphs(text) {
  const out = []
  let buf = []
  let mediaBag = newMediaBag()
  const flush = () => {
    const t = buf.join('\n').trim()
    const m = mediaBag
    buf = []
    mediaBag = newMediaBag()
    if (!t) return
    const chunks = splitLongText(t)
    chunks.forEach((chunk, idx) => {
      const c = makeClause('', chunk, '', idx === chunks.length - 1 ? m : newMediaBag())
      if (c) out.push(c)
    })
  }
  for (const raw of text.replace(/\r\n?/g, '\n').split('\n')) {
    const media = extractMediaFromLine(raw)
    const line = cleanMdLine(media.text).trim()
    if (!line || /^#{1,6}\s/.test(line) || /^[-*_]{3,}$/.test(line)) {
      flush()
      continue
    }
    buf.push(line)
    mergeMedia(mediaBag, media)
  }
  flush()
  return out
}

function sanitizeMdText(text) {
  return String(text ?? '')
    .replace(/\r\n?/g, '\n')
    .split('\n')
    .map((line) => {
      if (!line.includes('\uFFFD')) return line
      const bad = (line.match(/\uFFFD/g) || []).length
      const cjk = (line.match(/[\u4e00-\u9fff]/g) || []).length
      // Drop pure OCR garbage lines; keep readable Chinese lines and mark missing glyphs.
      if (cjk >= 6 && cjk >= bad) return line.replace(/\uFFFD+/g, '□')
      return ''
    })
    .join('\n')
}

function parseMdClauses(text) {
  const cleanText = sanitizeMdText(text)
  const mode = detectMdMode(cleanText)
  let clauses = []
  if (mode === 'bold' || mode === 'num' || mode === 'cn') clauses = parseStructured(cleanText, mode)
  if (!clauses.length) clauses = parseParagraphs(cleanText)
  return clauses.map((c, i) => ({
    ...c,
    i,
    cid: 'c' + (i + 1),
    label: c.num || '段落',
    numNorm: c.num.replace(/\s+/g, '').toLowerCase(),
    lowText: c.text.toLowerCase(),
    lowHeading: c.heading.toLowerCase(),
  }))
}

function guessCode(base) {
  const letterRe =
    /[A-Za-z]{2,6}[A-Za-z0-9]*(?:\s*\/\s*[A-Za-z0-9]+)?\s*[-—–:]?\s*\d{2,5}[A-Za-z0-9]*(?:\s*[-—–:]\s*\d{2,4})?/
  const numRe = /\d{2}[A-Z]{2,}\d*(?:\s*[-—–:]\s*\d+)?/
  const m1 = base.match(letterRe)
  const m2 = base.match(numRe)
  if (m1 && m2) return (m2.index < m1.index ? m2[0] : m1[0]).trim()
  return (m1?.[0] || m2?.[0] || '').trim()
}

// ---------------------------------------------------------------------------
// data sources
// ---------------------------------------------------------------------------

function resolveStandardIndex() {
  const cands = []
  if (process.env.CADKB_STANDARD_DIR) cands.push(process.env.CADKB_STANDARD_DIR)
  if (process.env.CADKB_SKILL_STANDARDS) cands.push(process.env.CADKB_SKILL_STANDARDS)
  for (const base of [join(homedir(), '.dsh', 'skills'), join(homedir(), '.agents', 'skills')]) {
    cands.push(join(base, 'cad-interior-drawing', 'references', 'standards'))
  }
  // Self-contained fallback shipped inside the plugin package: works on a
  // machine that does not have the cad-interior-drawing skill installed.
  cands.push(join(STATE_DIR, 'data', 'standards'))
  cands.push(join(DATA_DIR, 'standards'))
  for (const c of cands) {
    if (!c || !existsSync(c)) continue
    const idx = join(c, '分类索引')
    if (existsSync(idx) && statSync(idx).isDirectory()) return { standardsDir: c, indexDir: idx }
    try {
      if (readdirSync(c, { withFileTypes: true }).some((e) => e.isDirectory() && /^\d+_/.test(e.name))) {
        return { standardsDir: dirname(c), indexDir: c }
      }
    } catch {
      // ignore unreadable candidate
    }
  }
  return { standardsDir: '', indexDir: '' }
}

function readJson(path) {
  return JSON.parse(readFileSync(path, 'utf8').replace(/^\uFEFF/, ''))
}

function loadCollections(dataDir) {
  const f = join(dataDir, 'collections.json')
  if (!existsSync(f)) return []
  try {
    const j = readJson(f)
    const arr = Array.isArray(j) ? j : j.collections || []
    return arr
      .filter((c) => c && c.id)
      .map((c) => ({
        id: String(c.id),
        title: String(c.title || c.id),
        type: String(c.type || 'standard'),
        count: Number(c.count) || 0,
      }))
  } catch (e) {
    log('collections.json read failed: ' + e.message)
    return []
  }
}

function loadPages(dataDir, c) {
  const f = join(dataDir, 'collections', c.id, 'pages.json')
  if (!existsSync(f)) return { pages: [], pageCount: Math.max(0, c.count) }
  try {
    const j = readJson(f)
    const arr = Array.isArray(j) ? j : j.pages || []
    const pages = arr
      .map((p) => ({
        page: Number(p.page),
        text: normalizeMathText(String(p.text || '')),
        url: typeof p.url === 'string' ? p.url.trim() : '',
        clause: typeof p.clause === 'string' ? p.clause.trim() : '',
        refs: Array.isArray(p.refs) ? p.refs.map((r) => String(r).replace(/\s+/g, '')) : [],
      }))
      .filter((p) => Number.isFinite(p.page) && (p.text.trim() || p.url))
      .sort((a, b) => a.page - b.page)
      .map((p) => ({ ...p, lowText: p.text.toLowerCase(), compactText: p.text.replace(/\s+/g, '') }))
    let maxPage = c.count || 0
    for (const p of pages) if (p.page > maxPage) maxPage = p.page
    for (const p of arr) {
      const n = Number(p.page)
      if (Number.isFinite(n) && n > maxPage) maxPage = n
    }
    return { pages, pageCount: maxPage }
  } catch (e) {
    log(`pages.json read failed for ${c.id}: ${e.message}`)
    return { pages: [], pageCount: Math.max(0, c.count) }
  }
}

function categoryLabel(key) {
  const m = key.match(/^\d+_(.*)$/)
  return m ? m[1] : key
}

function coreTitle(t) {
  return String(t ?? '')
    .replace(/《|》/g, '')
    .replace(/（[^）]*(?:消防规范网|补库|原件扫描页)[^）]*）/g, '')
    .replace(/\([^)]*(?:消防规范网|补库|原件扫描页)[^)]*\)/g, '')
}

function classifyCollection(c, catKeys) {
  const hay = `${c.id} ${coreTitle(c.title || '')}`
  const rules = [
    [/厕所|公厕/, '04'],
    [/消防|防火|火灾|疏散|扑救/, '01'],
    [/无障碍/, '09'],
    [/污染|环境|空气|噪声|节能|绿色建筑/, '11'],
    [/防滑|装修|装饰|吊顶|隔墙|幕墙|地面|墙面/, '06'],
    [/防水/, '10'],
    [/制图/, '13'],
    [/车库|地库|汽车库|停车场/, '14'],
    [/机电|电气|给水|排水|暖通|通风|燃气|照明|智能|弱电|强电/, '07'],
    [/住宅|居住|宿舍|公寓/, '03'],
    [/医院|办公|商店|幼儿园|托儿所|老年人|旅馆|学校|体育|党政/, '04'],
  ]
  for (const [re, pref] of rules) {
    if (re.test(hay)) {
      let k = catKeys.find((x) => x.startsWith(pref + '_'))
      if (!k && pref === '04' && /厕所|公厕/.test(hay)) {
        k = catKeys.find((x) => x.startsWith('02_'))
      }
      if (k) return k
    }
  }
  if (c.type === 'atlas') {
    const k = catKeys.find((x) => x.startsWith('15_')) || catKeys.find((x) => /图集/.test(x))
    if (k) return k
  }
  return '__other__'
}

function statSig(p) {
  try {
    const s = statSync(p)
    return `${s.size}:${Math.round(s.mtimeMs)}`
  } catch {
    return 'x'
  }
}

function currentSignature(indexDir, dataDir) {
  const parts = [indexDir || '-', statSig(join(dataDir, 'collections.json'))]
  for (const f of listMdFiles(indexDir)) parts.push(f.rel + '|' + statSig(f.full))
  try {
    const dir = join(dataDir, 'collections')
    const names = readdirSync(dir, { withFileTypes: true })
      .filter((d) => d.isDirectory())
      .map((d) => d.name)
      .sort()
    for (const n of names) parts.push(n + '|' + statSig(join(dir, n, 'pages.json')))
  } catch {
    parts.push('no-collections-dir')
  }
  return parts.join('\n')
}

function buildIndex() {
  const t0 = Date.now()
  const warnings = []
  const { indexDir } = resolveStandardIndex()
  const collections = loadCollections(DATA_DIR)
  const colById = new Map(collections.map((c) => [c.id, c]))
  const pagesByCollection = new Map()
  const pageByUrl = new Map()
  for (const c of collections) {
    const data = loadPages(DATA_DIR, c)
    pagesByCollection.set(c.id, data)
    for (const p of data.pages) {
      if (p.url && !pageByUrl.has(p.url)) {
        pageByUrl.set(p.url, { collectionId: c.id, page: p.page, text: p.text, clause: p.clause, refs: p.refs })
      }
    }
  }

  // categories skeleton from the skill's 分类索引 folder names
  const catOrder = []
  const catMap = new Map()
  if (indexDir) {
    try {
      for (const d of readdirSync(indexDir, { withFileTypes: true })) {
        if (!d.isDirectory() || /^[._]/.test(d.name)) continue
        catMap.set(d.name, { key: d.name, label: categoryLabel(d.name), stds: [] })
        catOrder.push(d.name)
      }
    } catch (e) {
      warnings.push(`无法读取文字库目录：${indexDir}（${e.message}）`)
    }
  } else {
    warnings.push('未找到 cad-interior-drawing 的规范文字库（分类索引）')
  }
  catOrder.sort((a, b) => a.localeCompare(b, 'zh', { numeric: true }))
  const catKeys = [...catOrder]

  const mdFiles = listMdFiles(indexDir)
  const mdMeta = mdFiles.map((f) => {
    const base = f.name.replace(/\.md$/i, '')
    let rawText = ''
    let headCodes = []
    try {
      rawText = readFileSync(f.full, 'utf8')
      const head = rawText.split(/\r?\n/).slice(0, 40).join('\n')
      const gc = guessCode(head)
      if (gc) headCodes.push(gc)
      const allCodes = head.match(/(?:GB|JGJ|CJJ|DGJ|DB|T\/CECS|TCECS|JC\/T|JCGT)\s*(?:\/\s*[A-Z0-9]+)?\s*[-—–]?\s*\d{2,5}(?:\s*[-—–]\s*\d{2,4})?/gi) || []
      for (const c of allCodes) headCodes.push(c)
    } catch {
      // handled during parse pass
    }
    return {
      ...f,
      base,
      rawText,
      headCodes: [...new Set(headCodes)],
      norm: normAlnum(base),
      pref: /理解|教材|宣贯|释义|解读|应用|指南|学习|培训|讲座/.test(base) ? 1 : 0,
      clauses: null,
      cols: [],
    }
  })

  // assign each plugin collection to at most one md file (prefer the real standard
  // over companion/teaching materials when both names contain its id)
  const codeVariants = (s) => {
    const n = normAlnum(String(s ?? '').replace(/公共厕所/g, '公厕'))
    const out = [n]
    const stripped = n.replace(/([a-z]{2,6})t(?=\d)/g, '$1')
    if (stripped !== n) out.push(stripped)
    return out
  }
  const colMeta = collections.map((c) => ({
    c,
    idNorm: normAlnum(c.id),
    vars: codeVariants(c.id),
    titleNorm: codeVariants(coreTitle(c.title)),
  }))
  colMeta.forEach((x) => {
    x.titleNorm = x.titleNorm.filter((n) => n.length >= 8)
  })
  const colToMd = new Map()
  const assignOrder = [...mdMeta].sort((a, b) => a.pref - b.pref || a.base.length - b.base.length)
  // Pass 1: match by filename (m.base) code or normalized title first so companions/atlases never steal a standard's own collection
  for (const m of assignOrder) {
    const mVars = codeVariants(m.base)
    const mTitleNorm = normAlnum(m.base.replace(/公共厕所/g, '公厕'))
    for (const { c, idNorm, vars, titleNorm } of colMeta) {
      if (colToMd.has(c.id)) continue
      const byId =
        idNorm.length >= 5 &&
        /[a-z]/.test(idNorm) &&
        /\d/.test(idNorm) &&
        mVars.some((mv) => vars.some((v) => mv.includes(v)))
      const byTitle = titleNorm.some(
        (tn) => mTitleNorm.includes(tn) || (tn.includes(mTitleNorm) && mTitleNorm.length >= 8),
      )
      if (byId || byTitle) colToMd.set(c.id, m.rel)
    }
  }
  // Pass 2: fallback to standard code extracted from the first 40 lines (e.g. CJJ 14-2016 inside 《城市公厕设计标准》.md),
  // excluding teaching materials and illustrated atlases so they don't steal referenced base standards.
  for (const m of assignOrder) {
    if (m.pref > 0 || m.cat === '15_图集类' || /图示|解读|图解/.test(m.base)) continue
    const hVars = m.headCodes.flatMap(codeVariants)
    if (!hVars.length) continue
    for (const { c, idNorm, vars } of colMeta) {
      if (colToMd.has(c.id)) continue
      const byHeadId =
        idNorm.length >= 5 &&
        /[a-z]/.test(idNorm) &&
        /\d/.test(idNorm) &&
        hVars.some((mv) => vars.some((v) => mv.includes(v)))
      if (byHeadId) colToMd.set(c.id, m.rel)
    }
  }
  for (const m of mdMeta) m.cols = [...colToMd.entries()].filter(([, rel]) => rel === m.rel).map(([id]) => id)

  const standards = []
  const pushStd = (catKey, std) => {
    let cat = catMap.get(catKey)
    if (!cat) {
      if (!catMap.has('__other__')) {
        catMap.set('__other__', { key: '__other__', label: '其他', stds: [] })
      }
      cat = catMap.get('__other__')
    }
    std.category = cat.key
    std.categoryLabel = cat.label
    cat.stds.push(std)
    standards.push(std)
  }

  const makeStd = (id, code, name, clauses, cols) => {
    let pageCount = 0
    for (const cid of cols) pageCount += pagesByCollection.get(cid)?.pageCount || colById.get(cid)?.count || 0
    const cleanCode = normalizeMathText(code || '')
    const cleanName = normalizeMathText(name)
    return {
      id,
      code: cleanCode,
      name: cleanName,
      clauses,
      collections: cols,
      pageCount,
      hasText: clauses.length > 0,
      hasPages: cols.length > 0 && pageCount > 0,
      category: '',
      categoryLabel: '',
      order: 0,
      lowName: cleanName.toLowerCase(),
      nameAlnum: normAlnum(cleanName),
      codeAlnum: normAlnum(cleanCode),
    }
  }

  for (const m of mdMeta) {
    let clauses = []
    try {
      const content = m.rawText || readFileSync(m.full, 'utf8')
      clauses = parseMdClauses(content)
      m.rawText = ''
    } catch (e) {
      warnings.push(`读取失败：${m.rel}（${e.message}）`)
    }
    const code = m.cols[0] || guessCode(m.base) || m.headCodes[0] || ''
    const std = makeStd('md:' + m.rel, code, m.base, clauses, m.cols)
    std.mdRel = m.rel
    pushStd(m.cat, std)
  }

  for (const c of collections) {
    if (colToMd.has(c.id)) continue
    const catKey = classifyCollection(c, catKeys)
    const std = makeStd('col:' + c.id, c.id, c.title, [], [c.id])
    pushStd(catKey, std)
  }

  // sort standards inside each category and assign a stable display order
  let order = 0
  const categories = []
  const numericCat = (k) => {
    const n = parseInt(k, 10)
    return Number.isFinite(n) ? n : 9999
  }
  for (const key of [...catMap.keys()].sort((a, b) => numericCat(a) - numericCat(b))) {
    const cat = catMap.get(key)
    cat.stds.sort((a, b) => a.name.localeCompare(b.name, 'zh', { numeric: true }))
    for (const std of cat.stds) {
      std.order = order++
      if (!std.hasText && !std.hasPages) warnings.push(`规范暂无正文与页图：${std.name}`)
    }
    if (cat.stds.length) categories.push({ key: cat.key, label: cat.label, count: cat.stds.length, stds: cat.stds })
  }

  const byId = new Map(standards.map((s) => [s.id, s]))
  const { standardsDir } = resolveStandardIndex()
  const checklists = loadChecklists(standardsDir, standards)
  const stats = {
    standards: standards.length,
    categories: categories.length,
    withText: standards.filter((s) => s.hasText).length,
    withPages: standards.filter((s) => s.hasPages).length,
    clauses: standards.reduce((sum, s) => sum + s.clauses.length, 0),
    collections: collections.length,
    pages: collections.reduce((sum, c) => sum + (pagesByCollection.get(c.id)?.pageCount || 0), 0),
    checklists: checklists.length,
  }

  const signature = currentSignature(indexDir, DATA_DIR)
  return {
    standards,
    byId,
    categories,
    collections,
    pagesByCollection,
    pageByUrl,
    checklists,
    stats,
    warnings,
    signature,
    builtAt: new Date().toISOString(),
    buildMs: Date.now() - t0,
    skillDir: indexDir,
  }
}

let index = null
let lastCheck = 0
let lastError = ''

function ensureIndex(force = false) {
  const now = Date.now()
  if (!force && index && now - lastCheck < 1200) return false
  lastCheck = now
  try {
    const sig = currentSignature(resolveStandardIndex().indexDir, DATA_DIR)
    if (!force && index && sig === index.signature) return false
    const next = buildIndex()
    index = next
    lastError = ''
    log(`index built: ${JSON.stringify(next.stats)} in ${next.buildMs}ms`)
    return true
  } catch (e) {
    lastError = String(e?.message || e)
    log('index build failed: ' + lastError)
    if (!index) {
      // make the API still answer with an empty index
      index = {
        standards: [],
        byId: new Map(),
        categories: [],
        collections: [],
        pagesByCollection: new Map(),
        pageByUrl: new Map(),
        checklists: [],
        stats: { standards: 0, categories: 0, withText: 0, withPages: 0, clauses: 0, collections: 0, pages: 0, checklists: 0 },
        warnings: ['索引构建失败：' + lastError],
        signature: '',
        builtAt: new Date().toISOString(),
        buildMs: 0,
        skillDir: '',
      }
    }
    return false
  }
}

// ---------------------------------------------------------------------------
// search
// ---------------------------------------------------------------------------

function prepQuery(raw) {
  const rawText = String(raw ?? '').trim()
  const q = rawText.toLowerCase().replace(/\s+/g, ' ')
  const terms = [...new Set(q.split(' ').filter(Boolean))]
  const synTerms = expandSynonyms(terms)
  return {
    raw: rawText,
    q,
    terms,
    synTerms,
    qCompact: q.replace(/\s+/g, ''),
    qAlnum: normAlnum(q),
  }
}

function matchClauseLevel(c, q) {
  if (q.qCompact && c.numNorm && c.numNorm === q.qCompact) return 5
  if (c.lowHeading.includes(q.q)) return 3
  if (c.lowText.includes(q.q)) return 2
  if (q.terms.length > 1 && q.terms.every((t) => c.lowText.includes(t) || c.lowHeading.includes(t))) return 2
  if (q.synTerms && q.synTerms.length) {
    if (q.synTerms.some((t) => c.lowHeading.includes(t) || c.lowText.includes(t))) return 1
  }
  return 0
}

function matchPageLevel(p, q) {
  if (p.lowText.includes(q.q)) return 1
  if (q.terms.length > 1 && q.terms.every((t) => p.lowText.includes(t))) return 1
  return 0
}

function matchName(std, q) {
  if (!q.qAlnum || !/[a-z\u4e00-\u9fff]/.test(q.qAlnum)) return false
  if (std.nameAlnum.includes(q.qAlnum) || (std.codeAlnum && std.codeAlnum.includes(q.qAlnum))) return true
  if (q.terms.length > 1) {
    const alnums = q.terms.map(normAlnum).filter((t) => t && /[a-z\u4e00-\u9fff]/.test(t))
    if (alnums.length > 1 && alnums.every((t) => std.nameAlnum.includes(t) || std.codeAlnum.includes(t))) {
      return true
    }
  }
  return false
}

function makeSnippet(text, q, maxLen = 100) {
  const flat = String(text || '').replace(/\s+/g, ' ').trim()
  if (flat.length <= maxLen) return flat
  const low = flat.toLowerCase()
  let idx = -1
  if (q.q) idx = low.indexOf(q.q)
  if (idx < 0) {
    for (const t of q.terms) {
      const i = low.indexOf(t)
      if (i >= 0 && (idx < 0 || i < idx)) idx = i
    }
  }
  if (idx < 0 && q.synTerms) {
    for (const t of q.synTerms) {
      const i = low.indexOf(t)
      if (i >= 0 && (idx < 0 || i < idx)) idx = i
    }
  }
  if (idx < 0) return flat.slice(0, maxLen).trimEnd() + '…'
  let start = Math.max(0, idx - Math.floor(maxLen * 0.38))
  let end = Math.min(flat.length, start + maxLen)
  if (end - start < maxLen) start = Math.max(0, end - maxLen)
  return (start > 0 ? '…' : '') + flat.slice(start, end).trim() + (end < flat.length ? '…' : '')
}

function collectStdHits(std, q, opts = {}) {
  const clauseCap = opts.clauseCap ?? HIT_CAP
  const pageCap = opts.pageCap ?? PAGE_HIT_CAP
  const name = matchName(std, q)
  let totalClauseHits = 0
  let maxClauseLevel = 0
  let weight = 0
  const clauseHits = []
  for (const c of std.clauses) {
    const lv = matchClauseLevel(c, q)
    if (!lv) continue
    totalClauseHits++
    weight += lv
    if (lv > maxClauseLevel) maxClauseLevel = lv
    if (clauseHits.length < clauseCap) {
      clauseHits.push({
        cid: c.cid,
        num: c.num,
        label: c.num || '段落',
        heading: c.heading,
        tier: lv,
        tierLabel: TIER_LABELS[lv],
        snippet: makeSnippet(c.text, q, opts.snippetLen ?? 100),
        hasFigures: Boolean(c.hasFigures),
        _i: c.i,
      })
    }
  }
  clauseHits.sort((a, b) => b.tier - a.tier || a._i - b._i)
  const pageHits = []
  let totalPageHits = 0
  for (const colId of std.collections) {
    const data = index.pagesByCollection.get(colId)
    if (!data) continue
    for (const p of data.pages) {
      const lv = matchPageLevel(p, q)
      if (!lv) continue
      totalPageHits++
      weight += lv
      if (pageHits.length < pageCap) {
        pageHits.push({
          collectionId: colId,
          page: p.page,
          tier: lv,
          tierLabel: TIER_LABELS[lv],
          snippet: makeSnippet(p.text, q, opts.snippetLen ?? 100),
        })
      }
    }
  }
  pageHits.sort((a, b) => a.page - b.page)
  const tier = Math.max(name ? 4 : 0, maxClauseLevel, totalPageHits > 0 ? 1 : 0)
  return {
    nameHit: name,
    tier,
    tierLabel: TIER_LABELS[tier] || '',
    totalClauseHits,
    totalPageHits,
    weight: weight + (name ? 4 : 0),
    clauseHits,
    pageHits,
  }
}

function stripInternalHit(h) {
  return {
    cid: h.cid,
    num: h.num,
    label: h.label,
    heading: h.heading,
    tier: h.tier,
    tierLabel: h.tierLabel,
    snippet: h.snippet,
    hasFigures: Boolean(h.hasFigures),
  }
}

function doSearch(raw, limit, offset) {
  const t0 = Date.now()
  const q = prepQuery(raw)
  if (!q.q) return { app: APP_ID, q: '', total: 0, totalClauseHits: 0, totalPageHits: 0, groups: [], tookMs: 0 }
  const groups = []
  for (const std of index.standards) {
    const h = collectStdHits(std, q, { clauseCap: 3, pageCap: 3, snippetLen: 100 })
    if (!h.nameHit && h.totalClauseHits === 0 && h.totalPageHits === 0) continue
    groups.push({
      id: std.id,
      code: std.code,
      name: std.name,
      category: std.category,
      categoryLabel: std.categoryLabel,
      hasText: std.hasText,
      hasPages: std.hasPages,
      pageCount: std.pageCount,
      tier: h.tier,
      tierLabel: h.tierLabel,
      nameHit: h.nameHit,
      totalClauseHits: h.totalClauseHits,
      totalPageHits: h.totalPageHits,
      weight: h.weight,
      order: std.order,
      previewClauses: h.clauseHits.map(stripInternalHit),
      previewPages: h.pageHits.map((p) => ({
        collectionId: p.collectionId,
        page: p.page,
        tier: p.tier,
        tierLabel: p.tierLabel,
        snippet: p.snippet,
      })),
    })
  }
  groups.sort(
    (a, b) =>
      b.tier - a.tier ||
      b.weight - a.weight ||
      b.totalClauseHits + b.totalPageHits - (a.totalClauseHits + a.totalPageHits) ||
      a.order - b.order,
  )
  const totalClauseHits = groups.reduce((s, g) => s + g.totalClauseHits, 0)
  const totalPageHits = groups.reduce((s, g) => s + g.totalPageHits, 0)
  const total = groups.length
  const sliced = groups.slice(offset, offset + limit).map(({ weight, order, ...g }) => g)
  return {
    app: APP_ID,
    q: q.raw,
    expandedTerms: q.synTerms || [],
    limit,
    offset,
    total,
    totalClauseHits,
    totalPageHits,
    tookMs: Date.now() - t0,
    groups: sliced,
  }
}

function stdMeta(std) {
  return {
    id: std.id,
    code: std.code,
    name: std.name,
    category: std.category,
    categoryLabel: std.categoryLabel,
    hasText: std.hasText,
    hasPages: std.hasPages,
    pageCount: std.pageCount,
    totalClauses: std.clauses.length,
    collections: std.collections.map((cid) => {
      const c = index.collections.find((x) => x.id === cid)
      const data = index.pagesByCollection.get(cid)
      return { id: cid, title: c?.title || cid, type: c?.type || '', pageCount: data?.pageCount || c?.count || 0 }
    }),
  }
}

function escapeRegExp(s) {
  return String(s).replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
}

function matchClauseFigures(std, clause, idx) {
  const results = new Map()
  const add = (colId, page, score, matchType, reason, text, queryHint) => {
    const key = `${colId}:${page}`
    const prev = results.get(key)
    if (prev && prev.score >= score) return
    results.set(key, {
      collectionId: colId,
      page,
      score,
      matchType,
      reason,
      imageUrl: `/api/page-image?c=${encodeURIComponent(colId)}&page=${page}`,
      snippet: makeSnippet(text || '', prepQuery(queryHint || clause.num || ''), 90),
    })
  }

  // Tier 1: exact source URL mapping (offline web figs)
  if (Array.isArray(clause.webUrls) && clause.webUrls.length && idx.pageByUrl) {
    for (const url of clause.webUrls) {
      const hit = idx.pageByUrl.get(url)
      if (hit) {
        add(hit.collectionId, hit.page, 100, 'exact', '原条文配图', hit.text, clause.num)
      }
    }
  }

  // Tier 2: clause / figRef / boundary / altHints matching inside this standard's collections
  const numRe = clause.num
    ? new RegExp(`(^|[^0-9.])${escapeRegExp(clause.num)}(?![0-9A-Za-z.])`, 'i')
    : null
  const figRefs = Array.isArray(clause.figRefs) ? clause.figRefs : []
  const altHints = Array.isArray(clause.altHints) ? clause.altHints : []
  const qHint = clause.num || figRefs[0] || ''

  for (const colId of std.collections || []) {
    const data = idx.pagesByCollection.get(colId)
    if (!data) continue
    for (const p of data.pages) {
      let score = 0
      const reasons = []
      if (clause.num && p.clause && p.clause === clause.num) {
        score += 35
        reasons.push(`条文 ${clause.num} 配图`)
      }
      if (figRefs.length) {
        for (const ref of figRefs) {
          if ((p.refs && p.refs.includes(ref)) || (p.compactText && p.compactText.includes(ref))) {
            score += 24
            if (!reasons.includes(`匹配 ${ref}`)) reasons.push(`匹配 ${ref}`)
            break
          }
        }
      }
      if (numRe && score < 35 && numRe.test(p.text)) {
        score += 12
        reasons.push(`含条文号 ${clause.num}`)
      }
      if (score === 0 && altHints.length >= 2) {
        let hitHints = 0
        for (const h of altHints) {
          if (p.text.includes(h)) hitHints++
        }
        if (hitHints >= 2) {
          score += hitHints * 4
          reasons.push('图注内容匹配')
        }
      }
      if (score > 0) {
        add(colId, p.page, score, score >= 24 ? 'ref' : 'context', reasons[0] || '相关页图', p.text, qHint)
      }
    }
  }

  return [...results.values()]
    .sort((a, b) => b.score - a.score || a.page - b.page)
    .slice(0, 12)
    .map(({ score, ...rest }) => rest)
}

function pageImageFile(colId, pageNo) {
  const colsRoot = resolve(DATA_DIR, 'collections')
  const colDir = resolve(colsRoot, String(colId || ''))
  const prefixRoot = colsRoot.endsWith(sep) ? colsRoot : colsRoot + sep
  if (!colDir.toLowerCase().startsWith(prefixRoot.toLowerCase())) return null
  const base = pageNo < 1000 ? String(pageNo).padStart(3, '0') : String(pageNo)
  for (const prefix of ['p' + base, 'p' + pageNo]) {
    for (const ext of ['.webp', '.jpg', '.jpeg', '.png']) {
      const f = resolve(colDir, prefix + ext)
      if (f.toLowerCase().startsWith(prefixRoot.toLowerCase()) && existsSync(f)) return f
    }
  }
  return null
}

function isAllowedHost(req) {
  const host = String(req?.headers?.host || '').trim()
  if (!host) return true
  return /^(?:127\.0\.0\.1|localhost|\[::1\])(?::\d+)?$/i.test(host)
}

// ---------------------------------------------------------------------------
// HTTP
// ---------------------------------------------------------------------------

function sendJson(res, status, data) {
  const body = JSON.stringify(data)
  res.writeHead(status, {
    'Content-Type': 'application/json; charset=utf-8',
    'Cache-Control': 'no-store',
    'Content-Length': Buffer.byteLength(body),
  })
  res.end(body)
}

function sendError(res, status, message) {
  sendJson(res, status, { app: APP_ID, ok: false, error: message })
}

function sendStatic(res, name) {
  const allowed = {
    '/': 'index.html',
    '/index.html': 'index.html',
    '/app.js': 'app.js',
    '/style.css': 'style.css',
    '/favicon.ico': 'favicon.ico',
    '/favicon-32.png': 'favicon-32.png',
    '/favicon-16.png': 'favicon-16.png',
    '/apple-touch-icon.png': 'apple-touch-icon.png',
    '/app-icon.png': 'app-icon.png',
  }
  const file = allowed[name]
  if (!file) return sendError(res, 404, 'not found')
  const full = join(APP_DIR, file)
  if (!existsSync(full)) return sendError(res, 404, 'not found')
  const type =
    {
      '.html': 'text/html; charset=utf-8',
      '.js': 'text/javascript; charset=utf-8',
      '.css': 'text/css; charset=utf-8',
      '.png': 'image/png',
      '.ico': 'image/x-icon',
    }[extname(file)] || 'application/octet-stream'
  const body = readFileSync(full)
  res.writeHead(200, { 'Content-Type': type, 'Cache-Control': 'no-store', 'Content-Length': body.length })
  res.end(body)
}

const server = http.createServer((req, res) => {
  if (!isAllowedHost(req)) {
    sendError(res, 403, 'forbidden host')
    return
  }
  const url = new URL(req.url || '/', `http://127.0.0.1:${PORT}`)
  const pathname = url.pathname
  try {
    if (req.method === 'GET' && pathname.startsWith('/api/')) {
      if (pathname === '/api/status') {
        ensureIndex()
        sendJson(res, 200, {
          app: APP_ID,
          ok: true,
          version: APP_VERSION,
          port: PORT,
          stateDir: STATE_DIR,
          dataDir: DATA_DIR,
          skillDir: index.skillDir,
          builtAt: index.builtAt,
          buildMs: index.buildMs,
          stats: index.stats,
          warnings: index.warnings,
          lastError,
        })
        return
      }
      if (pathname === '/api/tree') {
        ensureIndex()
        sendJson(res, 200, {
          app: APP_ID,
          ok: true,
          stats: index.stats,
          categories: index.categories.map((c) => ({
            key: c.key,
            label: c.label,
            count: c.count,
            stds: c.stds.map((s) => ({
              id: s.id,
              code: s.code,
              name: s.name,
              hasText: s.hasText,
              hasPages: s.hasPages,
              pageCount: s.pageCount,
            })),
          })),
          warnings: index.warnings,
        })
        return
      }
      if (pathname === '/api/search') {
        ensureIndex()
        const q = url.searchParams.get('q') || ''
        const limit = Math.min(200, Math.max(1, Number(url.searchParams.get('limit')) || 30))
        const offset = Math.max(0, Number(url.searchParams.get('offset')) || 0)
        const result = doSearch(q, limit, offset)
        result.ok = true
        sendJson(res, 200, result)
        return
      }
      if (pathname === '/api/checklists') {
        ensureIndex()
        const rawQ = (url.searchParams.get('q') || '').trim()
        const scope = (url.searchParams.get('scope') || '').trim().toLowerCase()
        const region = (url.searchParams.get('region') || '').trim()
        const building = (url.searchParams.get('building') || '').trim()
        const drawing = (url.searchParams.get('drawing') || '').trim()
        const all = index.checklists || []
        const q = prepQuery(rawQ)
        const regions = [...new Set(all.map((x) => x.region).filter(Boolean))].sort((a, b) => a.localeCompare(b, 'zh'))
        const buildings = [...new Set(all.map((x) => x.building).filter(Boolean))].sort((a, b) => a.localeCompare(b, 'zh'))
        const drawings = [...new Set(all.map((x) => x.drawing).filter(Boolean))].sort((a, b) => a.localeCompare(b, 'zh'))
        const filtered = all.filter((x) => {
          if (scope === 'national' && x.scope !== 'national') return false
          if (scope === 'local' && x.scope !== 'local') return false
          if (region && x.region !== region) return false
          if (building && !x.building.includes(building)) return false
          if (drawing && !x.drawing.includes(drawing)) return false
          if (q.q) {
            const exactOk = x.hay.includes(q.q) || (q.terms.length > 1 && q.terms.every((t) => x.hay.includes(t)))
            const synOk = q.synTerms && q.synTerms.some((t) => x.hay.includes(t))
            if (!exactOk && !synOk) return false
          }
          return true
        }).map(({ hay, ...rest }) => rest)
        sendJson(res, 200, {
          app: APP_ID,
          ok: true,
          q: rawQ,
          expandedTerms: q.synTerms || [],
          total: filtered.length,
          facets: { regions, buildings, drawings },
          items: filtered,
        })
        return
      }
      if (pathname === '/api/standard') {
        ensureIndex()
        const id = url.searchParams.get('id') || ''
        const std = index.byId.get(id)
        if (!std) return sendError(res, 404, '未找到该规范（索引可能已更新，请重新搜索）')
        const q = prepQuery(url.searchParams.get('q') || '')
        const wantAll = url.searchParams.get('all') === '1'
        const wantFull = url.searchParams.get('full') === '1'
        const clauseView = (c) => ({
          cid: c.cid,
          num: c.num,
          label: c.label,
          heading: c.heading,
          snippet: makeSnippet(c.text, q, 110),
          hasFigures: Boolean(c.hasFigures),
          ...(wantFull ? { text: c.text } : {}),
        })
        const meta = stdMeta(std)
        if (!q.q || wantAll) {
          sendJson(res, 200, {
            app: APP_ID,
            ok: true,
            q: q.raw,
            mode: 'all',
            fallback: false,
            nameHit: false,
            std: meta,
            totalClauseHits: 0,
            totalPageHits: 0,
            hitsTruncated: false,
            clauses: std.clauses.map(clauseView),
            pageHits: [],
          })
          return
        }
        const h = collectStdHits(std, q, { clauseCap: HIT_CAP, pageCap: PAGE_HIT_CAP, snippetLen: 110 })
        let mode = 'hits'
        let fallback = false
        let clauses = []
        if (h.totalClauseHits === 0 && h.totalPageHits === 0 && h.nameHit) {
          mode = 'all'
          fallback = true
          clauses = std.clauses.map(clauseView)
        }
        sendJson(res, 200, {
          app: APP_ID,
          ok: true,
          q: q.raw,
          mode,
          fallback,
          nameHit: h.nameHit,
          std: meta,
          totalClauseHits: h.totalClauseHits,
          totalPageHits: h.totalPageHits,
          hitsTruncated: h.totalClauseHits > h.clauseHits.length,
          hits: h.clauseHits.map(stripInternalHit),
          clauses,
          pageHits: h.pageHits.map((p) => ({
            collectionId: p.collectionId,
            page: p.page,
            tier: p.tier,
            tierLabel: p.tierLabel,
            snippet: p.snippet,
          })),
        })
        return
      }
      if (pathname === '/api/clause') {
        ensureIndex()
        const id = url.searchParams.get('id') || ''
        const cid = url.searchParams.get('cid') || ''
        const rawQ = url.searchParams.get('q') || ''
        const std = index.byId.get(id)
        if (!std) return sendError(res, 404, '未找到该规范')
        let clause = std.clauses.find((c) => c.cid === cid)
        if (!clause && /^c\d+$/.test(cid)) clause = std.clauses[Number(cid.slice(1)) - 1]
        if (!clause) return sendError(res, 404, '未找到该条文')
        const figures = matchClauseFigures(std, clause, index)
        const possiblePages = figures.slice(0, 8).map((f) => ({
          collectionId: f.collectionId,
          page: f.page,
          snippet: f.snippet,
        }))
        sendJson(res, 200, {
          app: APP_ID,
          ok: true,
          q: rawQ,
          std: { id: std.id, code: std.code, name: std.name, categoryLabel: std.categoryLabel },
          clause: {
            cid: clause.cid,
            num: clause.num,
            label: clause.label,
            heading: clause.heading,
            text: clause.text,
            hasFigures: Boolean(clause.hasFigures || figures.length > 0),
            figures,
            tables: clause.tables || [],
            possiblePages,
          },
        })
        return
      }
      if (pathname === '/api/page') {
        ensureIndex()
        const colId = url.searchParams.get('c') || ''
        const pageNo = Number(url.searchParams.get('page'))
        if (!Number.isFinite(pageNo) || pageNo < 1) return sendError(res, 400, '页码无效')
        const data = index.pagesByCollection.get(colId)
        if (!data) return sendError(res, 404, '未找到该集合')
        const entry = data.pages.find((p) => p.page === pageNo)
        if (!entry) return sendError(res, 404, '该页没有文字层')
        sendJson(res, 200, {
          app: APP_ID,
          ok: true,
          collectionId: colId,
          page: pageNo,
          pageCount: data.pageCount,
          text: entry.text,
        })
        return
      }
      if (pathname === '/api/page-image') {
        ensureIndex()
        const colId = url.searchParams.get('c') || ''
        const pageNo = Number(url.searchParams.get('page'))
        if (!Number.isFinite(pageNo) || pageNo < 1) return sendError(res, 400, '页码无效')
        if (!index.collections.some((c) => c.id === colId)) return sendError(res, 404, '未找到该集合')
        const file = pageImageFile(colId, pageNo)
        if (!file) return sendError(res, 404, '该页图片不存在')
        const type =
          { '.webp': 'image/webp', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.png': 'image/png' }[
            extname(file).toLowerCase()
          ] || 'application/octet-stream'
        res.writeHead(200, { 'Content-Type': type, 'Cache-Control': 'public, max-age=3600' })
        const stream = createReadStream(file)
        stream.on('error', (err) => {
          log(`image stream error ${file}: ${err?.message || err}`)
          if (!res.headersSent) sendError(res, 500, '读取图片失败')
          else res.destroy()
        })
        stream.pipe(res)
        return
      }
      return sendError(res, 404, 'not found')
    }

    if (req.method === 'POST' && pathname === '/api/reindex') {
      req.resume()
      if (String(req.headers['x-dsh-cad-kb'] || '') !== '1') {
        sendError(res, 403, 'forbidden')
        return
      }
      const rebuilt = ensureIndex(true)
      sendJson(res, 200, {
        app: APP_ID,
        ok: true,
        rebuilt,
        builtAt: index.builtAt,
        buildMs: index.buildMs,
        stats: index.stats,
        warnings: index.warnings,
        lastError,
      })
      return
    }
    if (req.method === 'POST' && pathname === '/api/quit') {
      req.resume()
      if (String(req.headers['x-dsh-cad-kb'] || '') !== '1') {
        sendError(res, 403, 'forbidden')
        return
      }
      sendJson(res, 200, { app: APP_ID, ok: true, message: '服务即将退出' })
      setTimeout(() => process.exit(0), 120)
      return
    }
    if (req.method === 'GET' && !pathname.startsWith('/api/')) {
      return sendStatic(res, pathname)
    }
    sendError(res, 405, 'method not allowed')
  } catch (e) {
    log(`request error ${pathname}: ${e?.stack || e}`)
    try {
      sendError(res, 500, String(e?.message || e))
    } catch {
      res.destroy()
    }
  }
})

ensureIndex(true)
server.on('error', (e) => {
  log('server error: ' + (e?.message || e))
  if (e?.code === 'EADDRINUSE') process.exitCode = 3
  else process.exitCode = 1
})
server.listen(PORT, '127.0.0.1', () => {
  console.log(`cad-kb search app: http://127.0.0.1:${PORT}/  data=${DATA_DIR}`)
})
