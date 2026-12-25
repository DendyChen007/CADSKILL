#!/usr/bin/env node
// dsh-cad-kb MCP server — 本地图片知识库与规范条文检索（图集页图 / 规范表格截图 / 规范全文 md + 条文自动配图）
// 协议：MCP stdio（newline-delimited JSON-RPC 2.0）。
// 数据：<dataDir>/collections.json + <dataDir>/collections/<id>/{pages.json,pNNN.webp|jpg|jpeg|png}
//       以及规范文字库：<standardsDir>/分类索引/<类>/*.md
// 性能：页面文字层与规范条文首次检索时读入内存并缓存（按 mtime/size 失效）；
//       kb_list / kb_status 只读 collections.json（含 count 字段）。
import { existsSync, readFileSync, readdirSync, statSync } from 'node:fs'
import { homedir } from 'node:os'
import { dirname, join, resolve, sep } from 'node:path'
import { fileURLToPath } from 'node:url'

const __dirname = dirname(fileURLToPath(import.meta.url))
const PKG_DIR = dirname(__dirname)
const STATE_DIR = join(process.env.LOCALAPPDATA || process.env.USERPROFILE || process.env.HOME || '.', 'dsh-cad-kb')
const VERSION = (() => {
  for (const cand of [join(PKG_DIR, 'package.json'), join(STATE_DIR, 'config.json')]) {
    try {
      if (existsSync(cand)) {
        const j = JSON.parse(readFileSync(cand, 'utf8').replace(/^\uFEFF/, ''))
        if (j && typeof j.version === 'string' && j.version.trim()) return j.version.trim()
      }
    } catch { /* ignore */ }
  }
  return '0.6.1'
})()

const NOISE_FIG_RE = /扫码|中国计划出版社|bigstar|公众号|二维码|关注我们|版权所有/i
const FIG_REF_RE = /(?:图|表)\s*\d+(?:\.\d+){0,4}(?:-\d+)?/g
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
  const out = new Set()
  for (const raw of terms) {
    const t = String(raw || '').toLowerCase().trim()
    if (!t || t.length < 2) continue
    for (const grp of SYNONYM_GROUPS) {
      if (grp.some(w => w.toLowerCase() === t || t.includes(w.toLowerCase()))) {
        for (const w of grp) {
          const wl = w.toLowerCase()
          if (wl !== t && !terms.includes(wl)) out.add(wl)
        }
      }
    }
  }
  return [...out]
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
        if (s[i + 1] === '"') { field += '"'; i++ }
        else inQuotes = false
      } else field += ch
    } else if (ch === '"') {
      inQuotes = true
    } else if (ch === ',') {
      row.push(field.trim()); field = ''
    } else if (ch === '\r') {
      if (s[i + 1] === '\n') i++
      row.push(field.trim())
      if (row.some(Boolean)) rows.push(row)
      row = []; field = ''
    } else if (ch === '\n') {
      row.push(field.trim())
      if (row.some(Boolean)) rows.push(row)
      row = []; field = ''
    } else {
      field += ch
    }
  }
  row.push(field.trim())
  if (row.some(Boolean)) rows.push(row)
  if (!rows.length) return []
  const header = rows[0]
  return rows.slice(1).map(r => {
    const o = {}
    for (let i = 0; i < header.length; i++) o[header[i]] = r[i] ?? ''
    return o
  })
}

function loadChecklists(dataDir) {
  const cands = []
  if (process.env.CADKB_STANDARD_DIR) cands.push(process.env.CADKB_STANDARD_DIR)
  if (process.env.CADKB_SKILL_STANDARDS) cands.push(process.env.CADKB_SKILL_STANDARDS)
  for (const base of [join(homedir(), '.dsh', 'skills'), join(homedir(), '.agents', 'skills')]) {
    cands.push(join(base, 'cad-interior-drawing', 'references', 'standards'))
  }
  cands.push(join(STATE_DIR, 'data', 'standards'), join(dataDir, 'standards'))
  const findCsv = (rel) => {
    for (const b of cands) {
      const p = join(b, rel)
      if (existsSync(p)) return p
    }
    return ''
  }
  const out = []
  const nat = findCsv(join('national', '06-国标检查项速查表.csv'))
  if (nat) {
    try {
      for (const r of parseCsv(readFileSync(nat, 'utf8'))) {
        if (!r['编号'] && !r['检查项']) continue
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
          note: r['备注'] || '',
        })
      }
    } catch { /* ignore */ }
  }
  const loc = findCsv(join('local', '00-地方检查项速查表.csv'))
  if (loc) {
    try {
      for (const r of parseCsv(readFileSync(loc, 'utf8'))) {
        if (!r['编号'] && !r['检查项']) continue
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
          note: r['备注'] || '',
        })
      }
    } catch { /* ignore */ }
  }
  return out.map(x => ({
    ...x,
    hay: `${x.id} ${x.region} ${x.building} ${x.drawing} ${x.item} ${x.rule} ${x.standard} ${x.clause} ${x.level} ${x.note}`.toLowerCase(),
  }))
}

function getDataDir() {
  for (const cand of [join(STATE_DIR, 'config.json'), join(PKG_DIR, 'config.json')]) {
    try {
      if (existsSync(cand)) {
        const cfg = JSON.parse(readFileSync(cand, 'utf8').replace(/^\uFEFF/, ''))
        if (cfg.dataDir && existsSync(cfg.dataDir)) return cfg.dataDir
      }
    } catch { /* ignore */ }
  }
  return join(PKG_DIR, 'data')
}

function readCatalog(dataDir) {
  const f = join(dataDir, 'collections.json')
  try {
    const j = JSON.parse(readFileSync(f, 'utf8').replace(/^\uFEFF/, ''))
    return Array.isArray(j) ? j : (j.collections || [])
  } catch { return [] }
}

function resolveCollection(cat, id) {
  const want = String(id || '').trim()
  if (!want) return null
  const exact = cat.find(c => c && c.id === want)
  if (exact) return exact
  const low = want.toLowerCase()
  return cat.find(c => c && String(c.id || '').toLowerCase() === low) || null
}

function collDir(dataDir, id) { return join(dataDir, 'collections', id) }

function isInsideDir(targetPath, baseDir) {
  const resolvedBase = resolve(baseDir)
  const resolvedTarget = resolve(targetPath)
  const prefix = resolvedBase.endsWith(sep) ? resolvedBase : resolvedBase + sep
  return resolvedTarget.toLowerCase().startsWith(prefix.toLowerCase())
}

function readPages(dataDir, id) {
  const base = join(dataDir, 'collections')
  const f = join(collDir(dataDir, id), 'pages.json')
  if (!isInsideDir(f, base)) return null
  try { return JSON.parse(readFileSync(f, 'utf8').replace(/^\uFEFF/, '')) } catch { return null }
}

function imgPath(dataDir, id, page) {
  const colsRoot = join(dataDir, 'collections')
  const dir = collDir(dataDir, id)
  if (!isInsideDir(dir, colsRoot)) return ''
  const pNo = Number(page)
  const prefixes = ['p' + String(pNo).padStart(3, '0'), 'p' + String(pNo)]
  const exts = ['.webp', '.jpg', '.jpeg', '.png']
  for (const prefix of prefixes) {
    for (const ext of exts) {
      const cand = join(dir, prefix + ext)
      if (isInsideDir(cand, colsRoot) && existsSync(cand)) return cand
    }
  }
  const fallback = join(dir, prefixes[0] + '.webp')
  return isInsideDir(fallback, colsRoot) ? fallback : ''
}

function snippet(text, term, radius = 50) {
  const t = String(text || '').replace(/\s+/g, ' ').trim()
  if (!term) return t.slice(0, radius * 2)
  const i = t.toLowerCase().indexOf(term.toLowerCase())
  if (i < 0) return t.slice(0, radius * 2)
  const a = Math.max(0, i - radius), b = Math.min(t.length, i + term.length + radius)
  return (a > 0 ? '…' : '') + t.slice(a, b) + (b < t.length ? '…' : '')
}

function escapeRegExp(s) {
  return String(s).replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
}

function tokenize(q) {
  const s = String(q || '').toLowerCase().trim()
  if (!s) return []
  const parts = s.split(/[\s,，、;；。/\\()（）【】[\]{}<>《》"'“”‘’|]+/).filter(Boolean)
  const terms = new Set()
  for (const part of parts) {
    terms.add(part)
    const cjkRuns = part.match(/[\u4e00-\u9fff]{2,}/g) || []
    for (const run of cjkRuns) {
      for (let i = 0; i + 2 <= run.length; i++) {
        terms.add(run.slice(i, i + 2))
      }
    }
  }
  return [...terms]
}

// ---- 图片知识库搜索缓存（按 pages.json 的 mtime/size 失效）----
let CACHE = { key: '', cat: null, pages: null, zeroTextCols: null, pagesByCol: null, pageByUrl: null }

function cacheKey(dataDir, cat) {
  let key = ''
  try {
    const s = statSync(join(dataDir, 'collections.json'))
    key += s.mtimeMs + ':' + s.size + ';'
  } catch { return '' }
  for (const c of cat) {
    try {
      const ps = statSync(join(collDir(dataDir, c.id), 'pages.json'))
      key += ps.mtimeMs + ':' + ps.size + ';'
    } catch { key += 'x;' }
  }
  return key
}

function loadIndex(dataDir) {
  const cat = readCatalog(dataDir)
  const key = cacheKey(dataDir, cat)
  if (key && CACHE.key === key && CACHE.pages) {
    return {
      cat,
      pages: CACHE.pages,
      zeroTextCols: CACHE.zeroTextCols,
      pagesByCol: CACHE.pagesByCol,
      pageByUrl: CACHE.pageByUrl,
    }
  }
  const pages = []
  const zeroTextCols = []
  const pagesByCol = new Map()
  const pageByUrl = new Map()
  for (const c of cat) {
    const pg = readPages(dataDir, c.id)
    const arr = (pg && Array.isArray(pg.pages)) ? pg.pages : []
    const colPages = []
    let hasText = false
    for (const p of arr) {
      const raw = String(p.text || '')
      if (raw.trim()) hasText = true
      const item = {
        id: c.id,
        idLow: String(c.id || '').toLowerCase(),
        title: String(c.title || ''),
        titleLow: String(c.title || '').toLowerCase(),
        type: c.type || '',
        page: Number(p.page),
        url: typeof p.url === 'string' ? p.url.trim() : '',
        clause: typeof p.clause === 'string' ? p.clause.trim() : '',
        refs: Array.isArray(p.refs) ? p.refs.map(r => String(r).replace(/\s+/g, '')) : [],
        raw,
        compact: raw.replace(/\s+/g, ''),
        low: raw.toLowerCase(),
      }
      pages.push(item)
      colPages.push(item)
      if (item.url && !pageByUrl.has(item.url)) pageByUrl.set(item.url, item)
    }
    pagesByCol.set(c.id, colPages)
    if (!hasText) {
      zeroTextCols.push({
        id: c.id,
        idLow: String(c.id || '').toLowerCase(),
        title: String(c.title || ''),
        titleLow: String(c.title || '').toLowerCase(),
        type: c.type || '',
        count: Number(c.count) || arr.length || 0,
      })
    }
  }
  CACHE = { key, cat, pages, zeroTextCols, pagesByCol, pageByUrl }
  return { cat, pages, zeroTextCols, pagesByCol, pageByUrl }
}

function searchHits(dataDir, query, collectionId, limit) {
  const q = String(query || '').trim()
  const { cat, pages, zeroTextCols } = loadIndex(dataDir)
  const targetCol = collectionId ? resolveCollection(cat, collectionId) : null
  if (collectionId && !targetCol) return { total: 0, hits: [], missingCollection: collectionId }
  const filterId = targetCol ? targetCol.id : null
  const terms = tokenize(q)
  const synTerms = expandSynonyms(q.toLowerCase().split(/\s+/).filter(Boolean))
  const whole = q.toLowerCase()
  const hits = []
  const matchedColIds = new Set()

  for (const p of pages) {
    if (filterId && p.id !== filterId) continue
    if (!p.raw.trim()) continue
    let score = 0
    let firstTerm = ''
    for (const term of terms) {
      if (!term) continue
      let idx = -1, cnt = 0
      while ((idx = p.low.indexOf(term, idx + 1)) >= 0) { cnt++; if (cnt > 30) break }
      if (cnt > 0) {
        score += cnt * 2
        if (!firstTerm) firstTerm = term
      }
      if (p.titleLow.includes(term) || p.idLow.includes(term)) {
        score += term.length >= 2 ? 4 : 1
      }
    }
    if (whole && p.low.includes(whole)) score += 16
    if (whole && (p.titleLow.includes(whole) || p.idLow.includes(whole))) score += 10
    if (score === 0 && synTerms.length) {
      for (const st of synTerms) {
        if (p.low.includes(st) || p.titleLow.includes(st)) {
          score += 1
          if (!firstTerm) firstTerm = st
        }
      }
    }
    if (score > 0) {
      matchedColIds.add(p.id)
      hits.push({
        id: p.id, title: p.title, type: p.type, page: p.page, score,
        snippet: snippet(p.raw, firstTerm || q),
        image: imgPath(dataDir, p.id, p.page),
        scanOnly: false,
      })
    }
  }

  for (const c of zeroTextCols) {
    if (filterId && c.id !== filterId) continue
    if (matchedColIds.has(c.id)) continue
    let score = 0
    if (whole && (c.titleLow.includes(whole) || c.idLow.includes(whole))) score += 12
    for (const term of terms) {
      if (term && (c.titleLow.includes(term) || c.idLow.includes(term))) {
        score += term.length >= 2 ? 3 : 1
      }
    }
    if (score > 0) {
      hits.push({
        id: c.id, title: c.title, type: c.type, page: 1, score,
        snippet: `该集合为扫描件无文字层（共 ${c.count} 页），可按页码用 kb_page 查看`,
        image: imgPath(dataDir, c.id, 1),
        scanOnly: true,
      })
    }
  }

  hits.sort((a, b) => b.score - a.score || a.page - b.page)
  return { total: hits.length, hits: hits.slice(0, limit) }
}

// ---- 规范文字库检索与自动带图（kb_std_search / kb_std_clause）----
function resolveStandardsIndexDir(dataDir) {
  const cands = []
  if (process.env.CADKB_STANDARD_DIR) cands.push(process.env.CADKB_STANDARD_DIR)
  if (process.env.CADKB_SKILL_STANDARDS) cands.push(process.env.CADKB_SKILL_STANDARDS)
  for (const base of [join(homedir(), '.dsh', 'skills'), join(homedir(), '.agents', 'skills')]) {
    cands.push(join(base, 'cad-interior-drawing', 'references', 'standards'))
  }
  cands.push(join(STATE_DIR, 'data', 'standards'))
  cands.push(join(dataDir, 'standards'))
  for (const c of cands) {
    if (!c || !existsSync(c)) continue
    const idx = join(c, '分类索引')
    if (existsSync(idx) && statSync(idx).isDirectory()) return idx
    try {
      if (readdirSync(c, { withFileTypes: true }).some(e => e.isDirectory() && /^\d+_/.test(e.name))) {
        return c
      }
    } catch { /* ignore */ }
  }
  return ''
}

function normClause(s) {
  return String(s || '')
    .trim()
    .replace(/\s+/g, '')
    .replace(/[．·]/g, '.')
    .toLowerCase()
}

function normAlnum(s) {
  return String(s || '')
    .toLowerCase()
    .replace(/[^a-z0-9\u4e00-\u9fff]/g, '')
}

function coreTitle(t) {
  return String(t ?? '')
    .replace(/《|》/g, '')
    .replace(/（[^）]*(?:消防规范网|补库|原件扫描页)[^）]*）/g, '')
    .replace(/\([^)]*(?:消防规范网|补库|原件扫描页)[^)]*\)/g, '')
}

function codeVariants(s) {
  const n = normAlnum(String(s ?? '').replace(/公共厕所/g, '公厕'))
  const out = [n]
  const stripped = n.replace(/([a-z]{2,6})t(?=\d)/g, '$1')
  if (stripped !== n) out.push(stripped)
  return out
}

function listStdMdFiles(indexDir) {
  const out = []
  if (!indexDir || !existsSync(indexDir)) return out
  let cats = []
  try {
    cats = readdirSync(indexDir, { withFileTypes: true })
      .filter(d => d.isDirectory() && !/^[._]/.test(d.name))
      .map(d => d.name)
      .sort((a, b) => a.localeCompare(b, 'zh', { numeric: true }))
  } catch { return out }
  for (const cat of cats) {
    const dir = join(indexDir, cat)
    let entries = []
    try {
      entries = readdirSync(dir, { withFileTypes: true })
        .sort((a, b) => a.name.localeCompare(b.name, 'zh', { numeric: true }))
    } catch { continue }
    for (const e of entries) {
      if (!e.isFile() || !/\.md$/i.test(e.name)) continue
      if (/^00-/.test(e.name) || /^_/.test(e.name) || /^readme/i.test(e.name)) continue
      out.push({ full: join(dir, e.name), cat, name: e.name.replace(/\.md$/i, ''), rel: cat + '/' + e.name })
    }
  }
  return out
}

function extractHeadCodes(base, text) {
  const re = /(?:GB|JGJ|CJJ|DGJ|DB|RFJ|T\/CECS|TCECS|JC\/T|JCGT)(?:\s*\/\s*[A-Z0-9]+)?\s*[-—–:]?\s*\d{2,5}[A-Za-z0-9.]*(?:\s*[-—–:]\s*\d{2,4})?/gi
  const head = text.split(/\r?\n/).slice(0, 40).join('\n')
  const fromBase = (base.match(re) || []).map(x => x.trim())
  const fromHead = (head.match(re) || []).map(x => x.trim())
  return { primary: fromBase[0] || fromHead[0] || '', headCodes: [...new Set(fromHead)] }
}

function htmlTableToText(html) {
  const rows = []
  const trRe = /<tr\b[^>]*>([\s\S]*?)<\/tr>/gi
  let trM
  while ((trM = trRe.exec(html)) !== null) {
    const cells = []
    const cellRe = /<(?:th|td)\b[^>]*>([\s\S]*?)<\/(?:th|td)>/gi
    let cM
    while ((cM = cellRe.exec(trM[1])) !== null) {
      const txt = cM[1]
        .replace(/<br\s*\/?>/gi, ' ')
        .replace(/<[^>]+>/g, '')
        .replace(/&nbsp;/gi, ' ')
        .replace(/\s+/g, ' ')
        .trim()
      cells.push(txt)
    }
    if (cells.some(Boolean)) rows.push('| ' + cells.join(' | ') + ' |')
  }
  return rows.length ? '\n' + rows.join('\n') + '\n' : ''
}

function extractMediaFromLine(rawLine) {
  const line = String(rawLine ?? '')
  if (!line.includes('![')) return { text: line, webUrls: [], hasLocalFig: 0 }
  const webUrls = []
  let hasLocalFig = 0
  const out = line.replace(/!\[([\s\S]*?)\]\(([^)]*)\)/g, (_, alt, url) => {
    const u = String(url || '').trim()
    const a = String(alt || '')
    if (/^https?:\/\//i.test(u)) {
      if (!webUrls.includes(u)) webUrls.push(u)
      return ' 【附图/表】 '
    }
    if (/<table\b/i.test(a)) {
      const t = htmlTableToText(a)
      return t ? ` 【表】${t} ` : ' 【表】 '
    }
    if (NOISE_FIG_RE.test(a)) return ''
    hasLocalFig++
    return ' 【附图/表】 '
  })
  return { text: out, webUrls, hasLocalFig }
}

function extractFigRefs(text) {
  const matches = String(text || '').match(FIG_REF_RE) || []
  const out = []
  for (const m of matches) {
    const n = m.replace(/\s+/g, '')
    if (!out.includes(n)) out.push(n)
    if (out.length >= 16) break
  }
  return out
}

function parseStdClauses(text) {
  const lines = String(text || '').replace(/^\uFEFF/, '').replace(/\r\n?/g, '\n').split('\n')
  const boldRe = /^[-*]\s*\*\*([^*]{1,24})\*\*\s*(.*)$/
  const numRe = /^(\d+(?:\.\d+){1,5}[A-Za-z]?)[\s\u3000]+(.*)$/
  const cnRe = /^(第[一二三四五六七八九十百零\d]+条)[\s\u3000]+(.*)$/
  const isToc = (s) => /\.{4,}|…{2,}|·{4,}/.test(s)
  const clauses = []
  let cur = null
  const flush = () => {
    if (!cur) return
    const body = cur.lines.join('\n').replace(/\n{3,}/g, '\n\n').trim()
    if (body) {
      const figRefs = extractFigRefs(body)
      clauses.push({
        num: cur.num,
        numNorm: normClause(cur.num),
        text: body,
        low: body.toLowerCase(),
        webUrls: cur.webUrls,
        hasLocalFig: cur.hasLocalFig,
        figRefs,
        hasFigures: cur.webUrls.length > 0 || cur.hasLocalFig > 0,
      })
    }
    cur = null
  }
  for (const raw of lines) {
    const media = extractMediaFromLine(raw)
    const line = media.text.trim()
    if (!line) {
      if (cur) cur.lines.push('')
      continue
    }
    if (/^#{1,6}\s/.test(line)) {
      flush()
      continue
    }
    if (/^[-*_]{3,}$/.test(line)) continue
    const mb = line.match(boldRe)
    if (mb) {
      const label = mb[1].trim()
      const nm = label.match(/(\d+(?:\.\d+){1,5}[A-Za-z]?|第[一二三四五六七八九十百零\d]+条)/)
      if (nm) {
        flush()
        cur = {
          num: nm[1],
          lines: mb[2] ? [mb[2].trim()] : [],
          webUrls: [...media.webUrls],
          hasLocalFig: media.hasLocalFig,
        }
        continue
      }
    }
    const mn = line.match(numRe)
    if (mn && !isToc(line)) {
      flush()
      cur = {
        num: mn[1],
        lines: mn[2] ? [mn[2].trim()] : [],
        webUrls: [...media.webUrls],
        hasLocalFig: media.hasLocalFig,
      }
      continue
    }
    const mc = line.match(cnRe)
    if (mc && !isToc(line)) {
      flush()
      cur = {
        num: mc[1],
        lines: mc[2] ? [mc[2].trim()] : [],
        webUrls: [...media.webUrls],
        hasLocalFig: media.hasLocalFig,
      }
      continue
    }
    if (cur) {
      cur.lines.push(line)
      for (const u of media.webUrls) if (!cur.webUrls.includes(u)) cur.webUrls.push(u)
      cur.hasLocalFig += media.hasLocalFig
    }
  }
  flush()
  return clauses
}

let STD_CACHE = { key: '', indexDir: '', docs: null }

function assignCollectionsToDocs(docs, cat) {
  const colMeta = cat.map(c => ({
    c,
    idNorm: normAlnum(c.id),
    vars: codeVariants(c.id),
    titleNorm: codeVariants(coreTitle(c.title)).filter(n => n.length >= 8),
  }))
  const colToRel = new Map()
  const ordered = [...docs].sort((a, b) => a.pref - b.pref || a.name.length - b.name.length)
  // Pass 1: filename match
  for (const d of ordered) {
    const dVars = codeVariants(d.name)
    const dTitleNorm = normAlnum(d.name.replace(/公共厕所/g, '公厕'))
    for (const { c, idNorm, vars, titleNorm } of colMeta) {
      if (colToRel.has(c.id)) continue
      const byId = idNorm.length >= 5 && /[a-z]/.test(idNorm) && /\d/.test(idNorm) &&
        dVars.some(mv => vars.some(v => mv.includes(v)))
      const byTitle = titleNorm.some(tn => dTitleNorm.includes(tn) || (tn.includes(dTitleNorm) && dTitleNorm.length >= 8))
      if (byId || byTitle) colToRel.set(c.id, d.rel)
    }
  }
  // Pass 2: header code fallback (excluding teaching materials and illustrated atlases)
  for (const d of ordered) {
    if (d.pref > 0 || d.cat === '15_图集类' || /图示|解读|图解/.test(d.name)) continue
    const hVars = d.headCodes.flatMap(codeVariants)
    if (!hVars.length) continue
    for (const { c, idNorm, vars } of colMeta) {
      if (colToRel.has(c.id)) continue
      const byHeadId = idNorm.length >= 5 && /[a-z]/.test(idNorm) && /\d/.test(idNorm) &&
        hVars.some(mv => vars.some(v => mv.includes(v)))
      if (byHeadId) colToRel.set(c.id, d.rel)
    }
  }
  for (const d of docs) {
    d.collections = [...colToRel.entries()].filter(([, rel]) => rel === d.rel).map(([id]) => id)
  }
}

function loadStdIndex(dataDir) {
  const indexDir = resolveStandardsIndexDir(dataDir)
  if (!indexDir) return { indexDir: '', docs: [] }
  const { cat } = loadIndex(dataDir)
  const files = listStdMdFiles(indexDir)
  const parts = [indexDir, `cols:${cat.length}`]
  for (const f of files) {
    try {
      const s = statSync(f.full)
      parts.push(f.rel + '|' + s.size + ':' + Math.round(s.mtimeMs))
    } catch { parts.push(f.rel + '|x') }
  }
  const key = parts.join('\n')
  if (STD_CACHE.key === key && STD_CACHE.docs) return { indexDir, docs: STD_CACHE.docs }
  const docs = []
  for (const f of files) {
    let raw = ''
    try { raw = readFileSync(f.full, 'utf8') } catch { continue }
    const { primary, headCodes } = extractHeadCodes(f.name, raw)
    const clauses = parseStdClauses(raw)
    docs.push({
      cat: f.cat,
      name: f.name,
      nameLow: f.name.toLowerCase(),
      nameAlnum: normAlnum(f.name),
      code: primary,
      codeLow: primary.toLowerCase(),
      codeAlnum: normAlnum(primary),
      headCodes,
      pref: /理解|教材|宣贯|释义|解读|应用|指南|学习|培训|讲座/.test(f.name) ? 1 : 0,
      collections: [],
      rel: f.rel,
      clauses,
    })
  }
  assignCollectionsToDocs(docs, cat)
  STD_CACHE = { key, indexDir, docs }
  return { indexDir, docs }
}

function matchClauseFigures(dataDir, doc, clause, limit = 6) {
  const { pagesByCol, pageByUrl } = loadIndex(dataDir)
  const map = new Map()
  const add = (colId, page, score, reason, text) => {
    const k = `${colId}:${page}`
    const prev = map.get(k)
    if (prev && prev.score >= score) return
    const img = imgPath(dataDir, colId, page)
    if (!img || !existsSync(img)) return
    map.set(k, { colId, page, score, reason, image: img, snippet: snippet(text, clause.num || '', 50) })
  }

  // Tier 1: exact source URL
  for (const url of clause.webUrls || []) {
    const hit = pageByUrl.get(url)
    if (hit) add(hit.id, hit.page, 100, '原条文配图', hit.raw)
  }

  // Tier 2: clause / figRef / boundary match inside linked collections
  const numRe = clause.num ? new RegExp(`(^|[^0-9.])${escapeRegExp(clause.num)}(?![0-9A-Za-z.])`, 'i') : null
  for (const colId of doc.collections || []) {
    const colPages = pagesByCol.get(colId) || []
    for (const p of colPages) {
      let score = 0
      let reason = ''
      if (clause.num && p.clause && p.clause === clause.num) {
        score = 35
        reason = `条文 ${clause.num} 配图`
      }
      if (clause.figRefs && clause.figRefs.length) {
        for (const ref of clause.figRefs) {
          if ((p.refs && p.refs.includes(ref)) || (p.compact && p.compact.includes(ref))) {
            if (score < 24) {
              score = 24
              reason = `匹配 ${ref}`
            } else {
              score += 10
            }
            break
          }
        }
      }
      if (score === 0 && numRe && numRe.test(p.raw)) {
        score = 12
        reason = `含条文号 ${clause.num}`
      }
      if (score > 0) add(colId, p.page, score, reason, p.raw)
    }
  }
  return [...map.values()].sort((a, b) => b.score - a.score || a.page - b.page).slice(0, limit)
}

function searchStandards(dataDir, query, category, limit) {
  const q = String(query || '').trim()
  if (!q) return { total: 0, hits: [], indexDir: '' }
  const { indexDir, docs } = loadStdIndex(dataDir)
  if (!indexDir) return { total: 0, hits: [], indexDir: '' }
  const qLow = q.toLowerCase()
  const qClause = normClause(q)
  const isClauseQuery = /^\d+(?:\.\d+){1,5}[a-z]?$/.test(qClause) || /^第[一二三四五六七八九十百零\d]+条$/.test(qClause)
  const qAlnum = normAlnum(q)
  const terms = tokenize(q)
  const synTerms = expandSynonyms(qLow.split(/\s+/).filter(Boolean))
  const catFilter = String(category || '').trim().toLowerCase()
  const hits = []

  for (const d of docs) {
    if (catFilter && !d.cat.toLowerCase().includes(catFilter)) continue
    const nameMatch = (qAlnum && (d.nameAlnum.includes(qAlnum) || (d.codeAlnum && d.codeAlnum.includes(qAlnum)))) ||
      d.nameLow.includes(qLow)

    if (isClauseQuery) {
      for (const c of d.clauses) {
        if (c.numNorm === qClause) {
          hits.push({
            score: 100,
            cat: d.cat,
            name: d.name,
            code: d.code,
            clause: c.num,
            hasFigures: Boolean(c.hasFigures),
            snippet: snippet(c.text, '', 100),
          })
        }
      }
      continue
    }

    if (nameMatch) {
      hits.push({
        score: 50,
        cat: d.cat,
        name: d.name,
        code: d.code,
        clause: '',
        hasFigures: d.collections.length > 0,
        snippet: `匹配规范（共 ${d.clauses.length} 条可查条文${d.collections.length ? '，含本地页图/示意图' : ''}）`,
      })
    }

    let docHits = 0
    for (const c of d.clauses) {
      let score = 0
      let firstTerm = ''
      let viaSyn = false
      if (c.low.includes(qLow)) {
        score += 18
        firstTerm = qLow
      }
      for (const t of terms) {
        if (t && c.low.includes(t)) {
          score += t.length >= 2 ? 3 : 1
          if (!firstTerm) firstTerm = t
        }
      }
      const exactOk = c.low.includes(qLow) || (terms.length > 1 && terms.every(t => c.low.includes(t)))
      if (!exactOk && synTerms.length) {
        for (const st of synTerms) {
          if (c.low.includes(st)) {
            score = Math.max(score, 2)
            if (!firstTerm) firstTerm = st
            viaSyn = true
            break
          }
        }
      }
      if (score > 0 && (exactOk || viaSyn)) {
        hits.push({
          score,
          cat: d.cat,
          name: d.name,
          code: d.code,
          clause: c.num,
          hasFigures: Boolean(c.hasFigures),
          snippet: snippet(c.text, firstTerm || qLow, 80),
        })
        docHits++
        if (docHits >= 4) break
      }
    }
  }
  hits.sort((a, b) => b.score - a.score || a.name.localeCompare(b.name, 'zh'))
  return { total: hits.length, hits: hits.slice(0, limit), indexDir, expandedTerms: synTerms }
}

function getStandardClause(dataDir, standard, clauseQuery) {
  const stdQ = String(standard || '').trim()
  const clNorm = normClause(clauseQuery)
  if (!stdQ || !clNorm) return { error: '请同时提供 standard 与 clause 参数。' }
  const { indexDir, docs } = loadStdIndex(dataDir)
  if (!indexDir) return { error: '未找到本地规范文字库（分类索引）。' }
  const stdLow = stdQ.toLowerCase()
  const stdAlnum = normAlnum(stdQ)
  const matchedDocs = docs.filter(d =>
    d.nameLow.includes(stdLow) ||
    (stdAlnum && d.nameAlnum.includes(stdAlnum)) ||
    (stdAlnum && d.codeAlnum && d.codeAlnum.includes(stdAlnum)) ||
    (d.codeLow && d.codeLow.includes(stdLow)),
  )
  if (!matchedDocs.length) return { error: `没有找到匹配「${stdQ}」的规范。先用 kb_std_search 搜索确认规范名。` }
  const matches = []
  for (const d of matchedDocs) {
    for (const c of d.clauses) {
      if (c.numNorm === clNorm) {
        const figures = matchClauseFigures(dataDir, d, c, 6)
        matches.push({
          cat: d.cat,
          name: d.name,
          code: d.code,
          rel: d.rel,
          clause: c.num,
          text: c.text.slice(0, 6000),
          figures,
        })
      }
    }
  }
  if (!matches.length) {
    const names = matchedDocs.slice(0, 5).map(d => d.name).join('、')
    return { error: `在 ${names} 中未找到条文「${clauseQuery}」。请确认条文号格式，或用 kb_std_search 关键词检索。` }
  }
  return { matches }
}

const TOOLS = [
  {
    name: 'kb_list',
    description: '列出本地图片知识库（dsh-cad-kb）里已收录的集合：图集页图、规范表格截图等，含 id、标题、类型、页数。',
    inputSchema: { type: 'object', properties: {}, additionalProperties: false },
  },
  {
    name: 'kb_search',
    description: '在本地图片知识库里按文字检索页面（图集页文字层/表格标题说明等；集合标题命中时也兼容无文字层扫描件），返回命中的集合、页码、文字片段与对应图片路径。',
    inputSchema: {
      type: 'object',
      properties: {
        query: { type: 'string', description: '关键词，如「楼梯栏杆」「表 3.1.2」「淋浴间」' },
        collection: { type: 'string', description: '可选：只搜某个集合 id（如 12J304，不区分大小写）' },
        limit: { type: 'integer', description: '返回条数，默认 8，最多 30' },
      },
      required: ['query'],
    },
  },
  {
    name: 'kb_page',
    description: '取本地图片知识库中某一集合的某一页：返回该页文字与图片绝对路径（可用 read_image 查看，或在回复里用 ![](路径) 直接发图）。',
    inputSchema: {
      type: 'object',
      properties: {
        collection: { type: 'string', description: '集合 id，如 12J304（不区分大小写）' },
        page: { type: 'integer', description: '页码（从 1 开始）' },
        chars: { type: 'integer', description: '可选：返回文字字符数，默认 1200，最多 4000' },
      },
      required: ['collection', 'page'],
    },
  },
  {
    name: 'kb_status',
    description: '查看本地图片知识库的数据目录、规范文字库目录、集合数量与页数统计。',
    inputSchema: { type: 'object', properties: {}, additionalProperties: false },
  },
  {
    name: 'kb_std_search',
    description: '检索本地规范文字库（分类索引 md）：支持条文号精确匹配（如 5.5.2、第一条）、规范名/标准号匹配（如 GB50016）、关键词匹配，返回规范名、分类、条文号、片段及含图标记。',
    inputSchema: {
      type: 'object',
      properties: {
        query: { type: 'string', description: '条文号、规范名/编号或关键词，如「5.5.2」「GB50016」「疏散楼梯」' },
        category: { type: 'string', description: '可选：限定分类文件夹名或关键词，如「01_防火类」「住宅」' },
        limit: { type: 'integer', description: '返回条数，默认 10，最多 30' },
      },
      required: ['query'],
    },
  },
  {
    name: 'kb_std_clause',
    description: '按规范名/标准号 + 条文号提取规范完整条文正文，并自动附带匹配到的本地示意图/表图路径（可直接 read_image 查看或发图），满足精确引用要求。',
    inputSchema: {
      type: 'object',
      properties: {
        standard: { type: 'string', description: '规范名或标准号关键词，如「GB50016」「GB50352」「建筑防护栏杆」' },
        clause: { type: 'string', description: '条文号，如「5.5.2」「6.6.4」「第一条」' },
      },
      required: ['standard', 'clause'],
    },
  },
  {
    name: 'kb_checklist',
    description: '检索国标与地方审查检查项速查表（共 138 条：国标 103 条 + 地方 35 条），支持按地区、建筑类型、图纸类型、范围与关键词（含专业同义词扩展）筛选，适合开审前快速拉取检查清单。',
    inputSchema: {
      type: 'object',
      properties: {
        query: { type: 'string', description: '可选：关键词，如「前室」「栏杆」「卫生间」' },
        region: { type: 'string', description: '可选：适用地区，如「山东」「江苏」「国标」' },
        building_type: { type: 'string', description: '可选：建筑类型，如「住宅」「通用」「消防」' },
        drawing_type: { type: 'string', description: '可选：图纸类型，如「平面」「立面」「装修」' },
        scope: { type: 'string', description: '可选：national | local | all' },
        limit: { type: 'integer', description: '返回条数，默认 20，最多 100' },
      },
    },
  },
]

function text(s) { return { content: [{ type: 'text', text: s }] } }

function callTool(name, args) {
  const dataDir = getDataDir()
  if (name === 'kb_list') {
    const cat = readCatalog(dataDir)
    if (!cat.length) return text(`图片知识库为空（数据目录：${dataDir}）。用 tools/kb_pack.py 把 PDF / 图片打包进来。`)
    const lines = [`图片知识库（${dataDir}），共 ${cat.length} 个集合：`]
    for (const c of cat) {
      let n = Number.isInteger(c.count) ? c.count : -1
      if (n < 0) { const pg = readPages(dataDir, c.id); n = pg && pg.pages ? pg.pages.length : 0 }
      lines.push(`- ${c.id} | ${c.title} | ${c.type || ''} | ${n} 页${c.note ? ' | ' + c.note : ''}`)
    }
    return text(lines.join('\n'))
  }
  if (name === 'kb_search') {
    const limit = Math.min(Math.max(parseInt(args.limit || 8, 10) || 8, 1), 30)
    const r = searchHits(dataDir, args.query, args.collection, limit)
    if (r.missingCollection) return text(`没有集合 ${r.missingCollection}。先用 kb_list 看可用集合 id。`)
    if (!r.total) return text(`没有命中「${args.query}」。先用 kb_list 看有哪些集合；或换关键词再搜。`)
    const lines = [`命中 ${r.total} 页（显示前 ${r.hits.length} 条）：`]
    for (const h of r.hits) {
      lines.push(`- [${h.id}] ${h.title} 第 ${h.page} 页${h.scanOnly ? '（扫描件）' : ''} | 片段：${h.snippet}`)
      lines.push(`  图片：${h.image}`)
    }
    return text(lines.join('\n'))
  }
  if (name === 'kb_page') {
    const reqId = String(args.collection || '')
    const page = parseInt(args.page, 10)
    if (!Number.isFinite(page) || page < 1) return text(`页码无效：${args.page}（应为正整数）。`)
    const cat = resolveCollection(readCatalog(dataDir), reqId)
    if (!cat) return text(`没有集合 ${reqId}。先用 kb_list 看可用集合 id。`)
    const id = cat.id
    const pg = readPages(dataDir, id)
    const entry = (pg && pg.pages || []).find(p => p.page === page)
    const img = imgPath(dataDir, id, page)
    if (!entry && (!img || !existsSync(img))) return text(`集合 ${id} 没有第 ${page} 页（共 ${(pg && pg.pages || []).length} 页）。`)
    const chars = Math.min(Math.max(parseInt(args.chars || 1200, 10) || 1200, 100), 4000)
    const lines = [
      `[${id}] ${cat.title} 第 ${page} 页`,
      `图片：${img}${img && existsSync(img) ? '' : '（文件不存在）'}`,
      `直接发图：![](${img})`,
    ]
    if (entry && entry.text) lines.push(`文字：${String(entry.text).slice(0, chars)}`)
    return text(lines.join('\n'))
  }
  if (name === 'kb_status') {
    const cat = readCatalog(dataDir)
    let pages = 0
    for (const c of cat) {
      if (Number.isInteger(c.count)) { pages += c.count; continue }
      const pg = readPages(dataDir, c.id); pages += (pg && pg.pages || []).length
    }
    const stdDir = resolveStandardsIndexDir(dataDir)
    const chkCount = loadChecklists(dataDir).length
    return text(`dataDir=${dataDir}\nstandardsDir=${stdDir || '(none)'}\ncollections=${cat.length}\npages=${pages}\nchecklists=${chkCount}\nversion=${VERSION}`)
  }
  if (name === 'kb_checklist') {
    const all = loadChecklists(dataDir)
    if (!all.length) return text('未找到国标/地方检查项速查表 CSV。')
    const rawQ = String(args.query || '').trim().toLowerCase()
    const region = String(args.region || '').trim()
    const building = String(args.building_type || '').trim()
    const drawing = String(args.drawing_type || '').trim()
    const scope = String(args.scope || '').trim().toLowerCase()
    const limit = Math.min(Math.max(parseInt(args.limit || 20, 10) || 20, 1), 100)
    const terms = rawQ ? rawQ.split(/\s+/).filter(Boolean) : []
    const synTerms = terms.length ? expandSynonyms(terms) : []
    const matched = all.filter(x => {
      if (scope === 'national' && x.scope !== 'national') return false
      if (scope === 'local' && x.scope !== 'local') return false
      if (region && x.region !== region && !x.region.includes(region)) return false
      if (building && !x.building.includes(building)) return false
      if (drawing && !x.drawing.includes(drawing)) return false
      if (rawQ) {
        const exactOk = x.hay.includes(rawQ) || (terms.length > 1 && terms.every(t => x.hay.includes(t)))
        const synOk = synTerms.some(t => x.hay.includes(t))
        if (!exactOk && !synOk) return false
      }
      return true
    })
    if (!matched.length) return text(`未找到匹配的检查项（已筛选 ${all.length} 条）。`)
    const lines = [`检查项速查表命中 ${matched.length} 条（显示前 ${Math.min(matched.length, limit)} 条）：`]
    for (const x of matched.slice(0, limit)) {
      lines.push(`- [${x.id}][${x.region}${x.building ? '/' + x.building : ''}${x.drawing ? '/' + x.drawing : ''}] ${x.item}（${x.level}）`)
      lines.push(`  判定：${x.rule}`)
      lines.push(`  依据：${x.standard}${x.clause ? ' · ' + x.clause : ''}${x.note ? ' | 备注：' + x.note : ''}`)
    }
    return text(lines.join('\n'))
  }
  if (name === 'kb_std_search') {
    const limit = Math.min(Math.max(parseInt(args.limit || 10, 10) || 10, 1), 30)
    const r = searchStandards(dataDir, args.query, args.category, limit)
    if (!r.indexDir) return text('未找到本地规范文字库（分类索引）。请检查 cad-interior-drawing skill 或插件内置 data/standards。')
    if (!r.total) return text(`规范文字库没有命中「${args.query}」。请换更短关键词、条文号或规范号重试。`)
    const lines = [`规范文字库命中 ${r.total} 条（显示前 ${r.hits.length} 条）：`]
    for (const h of r.hits) {
      const codeStr = h.code ? ` | ${h.code}` : ''
      const clStr = h.clause ? ` | 条文 ${h.clause}` : ''
      const figStr = h.hasFigures ? ' [含图]' : ''
      lines.push(`- [${h.cat}] ${h.name}${codeStr}${clStr}${figStr}`)
      lines.push(`  片段：${h.snippet}`)
    }
    return text(lines.join('\n'))
  }
  if (name === 'kb_std_clause') {
    const r = getStandardClause(dataDir, args.standard, args.clause)
    if (r.error) return text(r.error)
    const lines = []
    for (const m of r.matches) {
      lines.push(`【${m.name}】${m.code ? '（' + m.code + '）' : ''} 条文 ${m.clause}  [${m.cat}]`)
      lines.push(m.text)
      if (m.figures && m.figures.length) {
        lines.push('')
        lines.push(`配套示意 / 表图（${m.figures.length} 张）：`)
        for (const f of m.figures) {
          lines.push(`- [${f.colId} 第 ${f.page} 页]（${f.reason}）`)
          lines.push(`  图片：${f.image}`)
          lines.push(`  直接发图：![](${f.image})`)
        }
      }
      lines.push('')
    }
    return text(lines.join('\n').trim())
  }
  return { content: [{ type: 'text', text: `未知工具：${name}` }], isError: true }
}

function handle(req) {
  const { method, params } = req || {}
  if (method === 'initialize') {
    return {
      protocolVersion: (params && params.protocolVersion) || '2024-11-05',
      capabilities: { tools: {} },
      serverInfo: { name: 'cad-kb', version: VERSION },
    }
  }
  if (method === 'tools/list') return { tools: TOOLS }
  if (method === 'tools/call') {
    try {
      return callTool(params && params.name, (params && params.arguments) || {})
    } catch (e) {
      return { content: [{ type: 'text', text: `kb tool error: ${e && e.message || e}` }], isError: true }
    }
  }
  if (method === 'ping') return {}
  if (method === 'resources/list') return { resources: [] }
  if (method === 'prompts/list') return { prompts: [] }
  const err = new Error(`Method not found: ${method}`)
  err.code = -32601
  throw err
}

let buf = ''
process.stdin.setEncoding('utf8')
process.stdin.on('data', chunk => {
  buf += chunk
  let nl
  while ((nl = buf.indexOf('\n')) >= 0) {
    const line = buf.slice(0, nl).trim()
    buf = buf.slice(nl + 1)
    if (!line) continue
    let req
    try { req = JSON.parse(line) } catch { continue }
    if (req.id === undefined || req.id === null) continue
    try {
      const result = handle(req)
      process.stdout.write(JSON.stringify({ jsonrpc: '2.0', id: req.id, result }) + '\n')
    } catch (e) {
      process.stdout.write(JSON.stringify({
        jsonrpc: '2.0', id: req.id,
        error: { code: e.code || -32603, message: e.message || String(e) },
      }) + '\n')
    }
  }
})
process.stdin.on('end', () => process.exit(0))
