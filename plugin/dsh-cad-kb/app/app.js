'use strict'

// ===========================================================================
// 规范图集搜索 — 前端（零依赖，原生 JS）
// 流程：搜索 → 规范列表（双击进入）→ 命中条文列表（双击查看全文）→ 条文全文
// 搜索框左侧「返回」按钮：条文全文 → 条文列表 → 搜索结果
// ===========================================================================

const PAGE_LIMIT = 30
const LIST_LIMIT = 200
// Non-search browse mode: how many characters of clause text go on one page.
const BROWSE_PAGE_CHARS = 600
const HISTORY_KEY = 'dsh-cad-kb:history'
const FAVORITES_KEY = 'dsh-cad-kb:favorites'
const HISTORY_MAX = 12
const MUST_KW_RE = /必须|严禁|不应|不得/g

const $ = (sel, root = document) => root.querySelector(sel)

function el(tag, attrs, ...children) {
  const node = document.createElement(tag)
  if (attrs) {
    for (const [k, v] of Object.entries(attrs)) {
      if (v === null || v === undefined || v === false) continue
      if (k === 'class') node.className = v
      else if (k === 'text') node.textContent = v
      else if (k === 'dataset') Object.assign(node.dataset, v)
      else if (k === 'html') node.innerHTML = v
      else if (k.startsWith('on') && typeof v === 'function') {
        node.addEventListener(k.slice(2).toLowerCase(), v)
      } else if (v === true) node.setAttribute(k, '')
      else node.setAttribute(k, v)
    }
  }
  const append = (c) => {
    if (c === null || c === undefined || c === false) return
    if (Array.isArray(c)) c.forEach(append)
    else if (c instanceof Node) node.appendChild(c)
    else node.appendChild(document.createTextNode(String(c)))
  }
  children.forEach(append)
  return node
}

const API = {
  async get(path) {
    const res = await fetch(path, { cache: 'no-store' })
    const text = await res.text()
    let data = null
    try { data = text ? JSON.parse(text) : null } catch (e) { data = null }
    if (!res.ok || !data || data.ok === false) {
      const msg = (data && data.error) || `请求失败（${res.status}）`
      throw new Error(msg)
    }
    return data
  },
  async post(path, body) {
    const res = await fetch(path, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-DSH-CAD-KB': '1' },
      body: JSON.stringify(body || {}),
    })
    const text = await res.text()
    let data = null
    try { data = text ? JSON.parse(text) : null } catch (e) { data = null }
    if (!res.ok || (data && data.ok === false)) {
      const msg = (data && data.error) || `请求失败（${res.status}）`
      throw new Error(msg)
    }
    return data || {}
  },
}

const state = {
  q: '',
  view: 'search', // search | standard | clause

  // search results
  lastSearchQ: '',
  lastSearchData: null,
  searchLoading: false,
  searchMoreLoading: false,
  searchError: '',
  searchSeq: 0,
  selectedGroupId: null,

  // standard view
  stdId: null,
  stdQuery: '',
  stdData: null,
  stdError: '',
  stdLoading: false,
  activeTab: null, // clauses | pages
  browsePage: 1,
  listLimit: LIST_LIMIT,
  selectedClauseCid: null,
  navSeq: 0,

  // page tab
  pageCol: null,
  pageNo: 1,
  pageText: null,
  pageTextError: '',
  pageTextSeq: 0,
  pageZoomed: false,

  // clause view
  clauseData: null,
  clauseError: null,

  // checklist view
  chkData: null,
  chkError: '',
  chkLoading: false,
  chkScope: '',
  chkRegion: '',
  chkBuilding: '',
  chkDrawing: '',
  chkQuery: '',

  // sidebar / status
  tree: null,
  treeError: '',
  openCats: new Set(),
  stdFilter: '',
  status: null,
  history: [],
  favorites: [],
}

const els = {
  q: $('#q'),
  qClear: $('#qClear'),
  backBtn: $('#backBtn'),
  view: $('#view'),
  main: $('#main'),
  crumbs: $('#crumbs'),
  treeEl: $('#tree'),
  stdFilter: $('#stdFilter'),
  stdFilterClear: $('#stdFilterClear'),
  toggleAllBtn: $('#toggleAllBtn'),
  favBtn: $('#favBtn'),
  checklistBtn: $('#checklistBtn'),
  reindexBtn: $('#reindexBtn'),
  quitBtn: $('#quitBtn'),
  modal: $('#modal'),
  modalTitle: $('#modalTitle'),
  modalText: $('#modalText'),
  modalActions: $('#modalActions'),
  statsBadge: $('#statsBadge'),
  statusLine: $('#statusLine'),
  toast: $('#toast'),
}

let searchTimer = null
let toastTimer = null

// ---------------------------------------------------------------------------
// small helpers
// ---------------------------------------------------------------------------

function clamp(n, lo, hi) {
  n = Number(n)
  if (!Number.isFinite(n)) n = lo
  return Math.max(lo, Math.min(hi, n))
}

function escapeRegExp(s) {
  return String(s).replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
}

function markText(text, q) {
  return renderHighlightedText(text, q, false)
}

function renderHighlightedText(text, q, highlightMust = false) {
  const frag = document.createDocumentFragment()
  const t = String(text ?? '')
  const raw = String(q ?? '').trim()
  const terms = raw
    ? [...new Set([raw, ...raw.split(/\s+/).filter(Boolean)])].filter(Boolean).sort((a, b) => b.length - a.length)
    : []
  if (!terms.length && !highlightMust) {
    frag.append(t)
    return frag
  }
  const hitRe = terms.length ? new RegExp(terms.map(escapeRegExp).join('|'), 'gi') : null
  const appendWithMust = (chunk) => {
    if (!chunk) return
    if (!highlightMust) { frag.append(chunk); return }
    let lastM = 0
    let mm
    const reM = new RegExp(MUST_KW_RE.source, 'g')
    while ((mm = reM.exec(chunk)) !== null) {
      if (mm.index > lastM) frag.append(chunk.slice(lastM, mm.index))
      frag.append(el('span', { class: 'must-kw', title: '强制性/禁止性用语' }, mm[0]))
      lastM = mm.index + mm[0].length
    }
    if (lastM < chunk.length) frag.append(chunk.slice(lastM))
  }
  if (!hitRe) {
    appendWithMust(t)
    if (!frag.childNodes.length) frag.append(t)
    return frag
  }
  let last = 0
  let m
  while ((m = hitRe.exec(t)) !== null) {
    if (!m[0]) { hitRe.lastIndex++; continue }
    if (m.index > last) appendWithMust(t.slice(last, m.index))
    frag.append(el('span', { class: 'hit' }, m[0]))
    last = m.index + m[0].length
  }
  if (last < t.length) appendWithMust(t.slice(last))
  if (!frag.childNodes.length) frag.append(t)
  return frag
}

function loadJsonStorage(key, fallback) {
  try {
    const raw = localStorage.getItem(key)
    if (!raw) return fallback
    const val = JSON.parse(raw)
    return Array.isArray(val) ? val : fallback
  } catch {
    return fallback
  }
}

function saveJsonStorage(key, val) {
  try {
    localStorage.setItem(key, JSON.stringify(val))
  } catch {
    // ignore storage quota/privacy errors
  }
}

function pushSearchHistory(q) {
  const s = String(q ?? '').trim()
  if (!s || s.length > 60) return
  state.history = [s, ...state.history.filter((x) => x !== s)].slice(0, HISTORY_MAX)
  saveJsonStorage(HISTORY_KEY, state.history)
}

function clearSearchHistory() {
  state.history = []
  saveJsonStorage(HISTORY_KEY, [])
  paint(true)
}

function isFavorited(stdId, cid) {
  return state.favorites.some((f) => f.stdId === stdId && f.cid === cid)
}

function updateFavBadge() {
  if (!els.favBtn) return
  const n = state.favorites.length
  els.favBtn.textContent = n > 0 ? `收藏夹 (${n})` : '收藏夹'
}

function toggleFavorite(entry) {
  const idx = state.favorites.findIndex((f) => f.stdId === entry.stdId && f.cid === entry.cid)
  let added = false
  if (idx >= 0) {
    state.favorites.splice(idx, 1)
  } else {
    state.favorites.unshift({ ...entry, savedAt: new Date().toISOString() })
    added = true
  }
  saveJsonStorage(FAVORITES_KEY, state.favorites)
  updateFavBadge()
  return added
}

function removeFavorite(stdId, cid) {
  state.favorites = state.favorites.filter((f) => !(f.stdId === stdId && f.cid === cid))
  saveJsonStorage(FAVORITES_KEY, state.favorites)
  updateFavBadge()
  paint(true)
}

function clearAllFavorites() {
  state.favorites = []
  saveJsonStorage(FAVORITES_KEY, [])
  updateFavBadge()
  paint(true)
}

function showToast(msg) {
  els.toast.textContent = msg
  els.toast.hidden = false
  if (toastTimer) clearTimeout(toastTimer)
  toastTimer = setTimeout(() => { els.toast.hidden = true }, 2600)
}

function openModal(title, text, actions) {
  els.modalTitle.textContent = title
  els.modalText.textContent = text
  els.modalActions.replaceChildren()
  for (const a of actions || []) {
    const btn = el('button', { class: a.cls || 'btn', type: 'button' }, a.label)
    btn.addEventListener('click', a.onClick)
    els.modalActions.appendChild(btn)
  }
  els.modal.hidden = false
}

function closeModal() {
  els.modal.hidden = true
}

function paint(preserveScroll = false) {
  const mainTop = els.main.scrollTop
  const treeTop = els.treeEl.scrollTop
  renderAll()
  els.main.scrollTop = preserveScroll ? mainTop : 0
  els.treeEl.scrollTop = Math.max(0, treeTop)
}

// ---------------------------------------------------------------------------
// boot
// ---------------------------------------------------------------------------

async function loadStatus() {
  try {
    const st = await API.get('/api/status')
    state.status = st
    const s = st.stats || {}
    els.statsBadge.textContent = `${s.standards ?? 0} 部 · ${s.clauses ?? 0} 条 · ${s.pages ?? 0} 页`
    els.statsBadge.title = `规范/图集 ${s.standards ?? 0} · 条文 ${s.clauses ?? 0} · 页图 ${s.pages ?? 0} · 集合 ${s.collections ?? 0}`
    let line = `本地检索 · ${s.withText ?? 0} 部条文 / ${s.withPages ?? 0} 部页图 · 索引 ${((st.buildMs || 0) / 1000).toFixed(2)}s`
    if (Array.isArray(st.warnings) && st.warnings.length) {
      line += ` · ${st.warnings.length} 条提示`
      els.statusLine.title = st.warnings.join('\n')
    }
    els.statusLine.textContent = line
  } catch (e) {
    els.statusLine.textContent = '无法连接本地服务：' + e.message
  }
}

async function loadTree() {
  try {
    state.tree = await API.get('/api/tree')
  } catch (e) {
    state.treeError = e.message
  }
}

async function init() {
  state.history = loadJsonStorage(HISTORY_KEY, [])
  state.favorites = loadJsonStorage(FAVORITES_KEY, [])
  updateFavBadge()
  bindEvents()
  await Promise.all([loadStatus(), loadTree()])
  if (state.treeError) showToast('分类读取失败：' + state.treeError)
  paint()
}

// ---------------------------------------------------------------------------
// events
// ---------------------------------------------------------------------------

function bindEvents() {
  els.q.addEventListener('input', () => onQueryInput(els.q.value))
  els.q.addEventListener('keydown', (e) => {
    if (e.key === 'Enter') {
      e.preventDefault()
      onQueryInput(els.q.value, true)
    } else if (e.key === 'Escape') {
      e.stopPropagation()
      els.q.value = ''
      onQueryInput('', true)
    }
  })
  els.qClear.addEventListener('click', () => {
    els.q.value = ''
    state.q = ''
    els.qClear.hidden = true
    els.q.focus()
    runSearch('')
  })
  els.backBtn.addEventListener('click', goBack)

  els.stdFilter.addEventListener('input', () => {
    state.stdFilter = els.stdFilter.value
    els.stdFilterClear.hidden = !els.stdFilter.value
    renderTree()
    els.treeEl.scrollTop = 0
  })
  els.stdFilterClear.addEventListener('click', () => {
    els.stdFilter.value = ''
    state.stdFilter = ''
    els.stdFilterClear.hidden = true
    renderTree()
    els.stdFilter.focus()
  })
  els.toggleAllBtn.addEventListener('click', toggleAllCategories)

  if (els.favBtn) els.favBtn.addEventListener('click', openFavorites)
  if (els.checklistBtn) els.checklistBtn.addEventListener('click', openChecklists)
  if (els.reindexBtn) els.reindexBtn.addEventListener('click', reindexNow)
  els.quitBtn.addEventListener('click', confirmQuit)
  els.modal.addEventListener('click', (e) => { if (e.target === els.modal) closeModal() })
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && !els.modal.hidden) {
      closeModal()
      return
    }
    const tag = (e.target && e.target.tagName) ? e.target.tagName.toLowerCase() : ''
    const editing = tag === 'input' || tag === 'textarea' || tag === 'select' || (e.target && e.target.isContentEditable)
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
      e.preventDefault()
      els.q.focus()
      els.q.select()
      return
    }
    if (!editing && e.key === '/') {
      e.preventDefault()
      els.q.focus()
      els.q.select()
      return
    }
    if (e.altKey && e.key === 'ArrowLeft' && (state.view === 'clause' || state.view === 'standard')) {
      e.preventDefault()
      goBack()
      return
    }
    if (!editing && state.view === 'standard' && state.activeTab === 'pages' && state.stdData) {
      const col = findCollection(state.pageCol)
      const total = col ? Math.max(1, col.pageCount || 1) : 1
      if (e.key === 'ArrowLeft' && state.pageNo > 1) {
        e.preventDefault()
        jumpToPage(state.pageCol, state.pageNo - 1)
      } else if (e.key === 'ArrowRight' && state.pageNo < total) {
        e.preventDefault()
        jumpToPage(state.pageCol, state.pageNo + 1)
      }
    }
  })
}

function onQueryInput(value, immediate = false) {
  state.q = value
  els.qClear.hidden = !value
  if (searchTimer) { clearTimeout(searchTimer); searchTimer = null }
  if (!value.trim()) { runSearch(''); return }
  if (immediate) { runSearch(value); return }
  searchTimer = setTimeout(() => {
    searchTimer = null
    runSearch(state.q)
  }, 220)
}

function setQueryAndSearch(text) {
  state.q = text
  els.q.value = text
  els.qClear.hidden = false
  if (searchTimer) { clearTimeout(searchTimer); searchTimer = null }
  els.q.focus()
  runSearch(text)
}

function toggleAllCategories() {
  if (!state.tree) return
  const all = state.tree.categories.map((c) => c.key)
  if (state.openCats.size >= all.length) state.openCats = new Set()
  else state.openCats = new Set(all)
  paint(true)
}

// ---------------------------------------------------------------------------
// search
// ---------------------------------------------------------------------------

async function runSearch(q, opts = {}) {
  q = String(q ?? '').trim()
  if (!q) {
    state.searchSeq++
    state.view = 'search'
    state.searchLoading = false
    state.searchMoreLoading = false
    state.searchError = ''
    state.lastSearchData = null
    state.lastSearchQ = ''
    state.selectedGroupId = null
    paint()
    return
  }
  const append = !!(opts.append && state.lastSearchData && state.lastSearchQ === q)
  const seq = ++state.searchSeq
  if (!append) {
    state.view = 'search'
    state.searchLoading = true
    state.searchError = ''
    state.searchMoreLoading = false
    state.lastSearchData = null
    state.lastSearchQ = ''
    state.selectedGroupId = null
    paint()
  } else {
    state.searchMoreLoading = true
    paint(true)
  }
  try {
    const offset = append ? state.lastSearchData.groups.length : 0
    const data = await API.get(
      '/api/search?q=' + encodeURIComponent(q) + '&limit=' + PAGE_LIMIT + '&offset=' + offset,
    )
    if (seq !== state.searchSeq) return
    if (append && state.lastSearchData) {
      state.lastSearchData.groups = state.lastSearchData.groups.concat(data.groups || [])
      state.lastSearchData.total = data.total
      state.lastSearchData.totalClauseHits = data.totalClauseHits
      state.lastSearchData.totalPageHits = data.totalPageHits
      state.lastSearchData.tookMs = Math.max(state.lastSearchData.tookMs || 0, data.tookMs || 0)
    } else {
      state.lastSearchData = data
      state.lastSearchQ = q
      pushSearchHistory(q)
    }
    state.searchLoading = false
    state.searchMoreLoading = false
    state.searchError = ''
    paint(append)
  } catch (e) {
    if (seq !== state.searchSeq) return
    state.searchLoading = false
    state.searchMoreLoading = false
    state.searchError = e.message
    paint(append)
  }
}

// ---------------------------------------------------------------------------
// standard / clause / page navigation
// ---------------------------------------------------------------------------

function findCollection(colId) {
  const cols = (state.stdData && state.stdData.std && state.stdData.std.collections) || []
  return cols.find((c) => c.id === colId) || null
}

function clampPageNo(pageNo) {
  const col = findCollection(state.pageCol)
  const count = col ? Math.max(1, col.pageCount || 1) : 1
  state.pageNo = clamp(pageNo ?? state.pageNo, 1, count)
  return state.pageNo
}

function chooseDefaultTab(data, q) {
  const std = data.std
  const cols = std.collections || []
  const clauseHits = data.totalClauseHits || 0
  const pageHits = data.totalPageHits || 0
  let tab
  if (q && clauseHits > 0 && std.hasText) tab = 'clauses'
  else if (cols.length && (!std.hasText || (pageHits > 0 && clauseHits === 0))) tab = 'pages'
  else tab = std.hasText ? 'clauses' : 'pages'
  state.activeTab = tab
  const hit = Array.isArray(data.pageHits) && data.pageHits.length ? data.pageHits[0] : null
  state.pageCol = (hit && hit.collectionId) || (cols[0] && cols[0].id) || null
  state.pageNo = (hit && hit.page) || 1
  clampPageNo()
}

async function openStandard(id, q = '') {
  q = String(q ?? '').trim()
  const seq = ++state.navSeq
  state.view = 'standard'
  state.stdId = id
  state.stdQuery = q
  state.stdData = null
  state.stdError = ''
  state.stdLoading = true
  state.activeTab = null
  state.browsePage = 1
  state.listLimit = LIST_LIMIT
  state.selectedClauseCid = null
  state.pageCol = null
  state.pageNo = 1
  state.pageText = null
  state.pageTextError = ''
  state.pageTextSeq++
  state.clauseData = null
  state.clauseError = null
  paint()
  try {
    const data = await API.get(
      '/api/standard?id=' + encodeURIComponent(id) + '&q=' + encodeURIComponent(q) +
      (q ? '' : '&full=1'),
    )
    if (seq !== state.navSeq) return
    state.stdData = data
    state.stdLoading = false
    chooseDefaultTab(data, q)
    const cat = state.tree && state.tree.categories.find((c) => c.stds.some((s) => s.id === id))
    if (cat) state.openCats.add(cat.key)
    paint()
  } catch (e) {
    if (seq !== state.navSeq) return
    state.stdLoading = false
    state.stdError = e.message
    paint()
  }
}

async function openClause(cid) {
  const id = state.stdId
  if (!id) return
  const seq = ++state.navSeq
  state.view = 'clause'
  state.selectedClauseCid = cid
  state.clauseData = null
  state.clauseError = null
  paint()
  try {
    const data = await API.get(
      '/api/clause?id=' + encodeURIComponent(id) +
      '&cid=' + encodeURIComponent(cid) +
      '&q=' + encodeURIComponent(state.stdQuery || ''),
    )
    if (seq !== state.navSeq) return
    state.clauseData = data
    paint()
  } catch (e) {
    if (seq !== state.navSeq) return
    state.clauseError = e.message
    paint()
  }
}

function jumpToPage(colId, pageNo) {
  if (!state.stdData) return
  if (colId) state.pageCol = colId
  if (!findCollection(state.pageCol)) {
    const cols = state.stdData.std.collections || []
    state.pageCol = (cols[0] && cols[0].id) || null
  }
  state.pageNo = pageNo
  clampPageNo()
  state.activeTab = 'pages'
  state.view = 'standard'
  state.clauseData = null
  state.clauseError = null
  state.pageText = null
  state.pageTextError = ''
  state.pageTextSeq++
  paint()
}

function goBack() {
  if (state.view === 'clause') {
    state.view = 'standard'
    state.clauseData = null
    state.clauseError = null
    paint()
    return
  }
  if (state.view === 'standard') {
    backToSearch()
  }
}

function backToSearch() {
  state.view = 'search'
  const q = String(state.q || '').trim()
  if (!q) {
    state.lastSearchQ = ''
    state.lastSearchData = null
    paint()
    return
  }
  if (state.lastSearchData && state.lastSearchQ === q) {
    paint()
  } else {
    runSearch(q)
  }
}

async function reindexNow() {
  if (!els.reindexBtn || els.reindexBtn.disabled) return
  const oldText = els.reindexBtn.textContent
  els.reindexBtn.disabled = true
  els.reindexBtn.textContent = '刷新中…'
  try {
    const r = await API.post('/api/reindex', {})
    await Promise.all([loadStatus(), loadTree()])
    const s = r.stats || {}
    showToast(`索引已刷新（${s.standards ?? 0} 部 · ${s.clauses ?? 0} 条 · ${s.pages ?? 0} 页，耗时 ${r.buildMs ?? 0} ms）`)
    paint(true)
  } catch (e) {
    showToast('刷新索引失败：' + e.message)
  } finally {
    els.reindexBtn.disabled = false
    els.reindexBtn.textContent = oldText
  }
}

async function confirmQuit() {
  openModal(
    '退出后台服务？',
    '退出后本地检索服务停止，需要重新双击桌面快捷方式才能再次使用。',
    [
      { label: '取消', cls: 'btn', onClick: closeModal },
      {
        label: '退出服务',
        cls: 'btn danger',
        onClick: async () => {
          try { await API.post('/api/quit', {}) } catch (e) { /* 服务可能直接断开 */ }
          openModal(
            '服务已停止',
            '后台检索服务已退出，可以直接关闭这个窗口。下次双击桌面快捷方式会重新启动。',
            [
              {
                label: '关闭本窗口',
                cls: 'btn primary',
                onClick: () => {
                  closeModal()
                  try { window.close() } catch (e) { /* 忽略 */ }
                },
              },
            ],
          )
        },
      },
    ],
  )
}

// ---------------------------------------------------------------------------
// rendering
// ---------------------------------------------------------------------------

function renderAll() {
  renderChrome()
  renderTree()
  renderMain()
}

function renderChrome() {
  const inDetail = state.view === 'standard' || state.view === 'clause'
  els.backBtn.hidden = !inDetail
  els.backBtn.title = state.view === 'clause' ? '返回条文列表' : '返回搜索结果'

  if (els.q.value !== (state.q ?? '')) els.q.value = state.q ?? ''
  els.qClear.hidden = !els.q.value

  if (state.tree) {
    const allOpen = state.openCats.size >= state.tree.categories.length
    els.toggleAllBtn.textContent = allOpen ? '收起全部' : '展开全部'
  }

  if (!inDetail) {
    els.crumbs.hidden = true
    els.crumbs.replaceChildren()
    return
  }
  const parts = []
  if (state.view === 'clause' && state.clauseData) {
    parts.push(state.clauseData.std.categoryLabel || '')
    parts.push(state.clauseData.std.name)
    const cl = state.clauseData.clause
    parts.push('条文 ' + (cl.label || cl.num || ''))
  } else if (state.stdData) {
    parts.push(state.stdData.std.categoryLabel || '')
    parts.push(state.stdData.std.name)
  } else {
    parts.push('加载中…')
  }
  const frag = document.createDocumentFragment()
  parts.filter(Boolean).forEach((p, i) => {
    if (i > 0) frag.append(el('span', { class: 'crumb-sep' }, '/'))
    frag.append(el('span', { class: i === parts.filter(Boolean).length - 1 ? 'crumb-cur' : '' }, p))
  })
  els.crumbs.replaceChildren(frag)
  els.crumbs.hidden = false
}

function renderTree() {
  const tree = state.tree
  els.treeEl.replaceChildren()
  if (state.treeError) {
    els.treeEl.append(el('div', { class: 'side-empty' }, '分类读取失败：' + state.treeError))
    return
  }
  if (!tree) {
    els.treeEl.append(el('div', { class: 'side-empty' }, '正在加载规范目录…'))
    return
  }
  const filter = String(state.stdFilter || '').trim().toLowerCase()
  if (filter) {
    const items = []
    for (const cat of tree.categories) {
      for (const s of cat.stds) {
        const hay = (s.name + ' ' + (s.code || '')).toLowerCase()
        if (hay.includes(filter)) items.push({ s, cat })
      }
    }
    els.treeEl.append(el('div', { class: 'side-count' }, `筛选到 ${items.length} 个规范/图集`))
    if (!items.length) {
      els.treeEl.append(el('div', { class: 'side-empty' }, '没有匹配的规范名，换个更短的关键词试试。'))
      return
    }
    const list = el('div', { class: 'tree-list' })
    for (const { s, cat } of items) list.append(treeItem(s, cat))
    els.treeEl.append(list)
    return
  }

  els.treeEl.append(
    el('div', { class: 'side-count' }, `共 ${tree.categories.length} 类 · ${tree.stats ? tree.stats.standards : ''} 部规范/图集`),
  )
  for (const cat of tree.categories) {
    const hasCurrent = cat.stds.some((s) => s.id === state.stdId)
    const details = el('details', { class: 'cat', open: state.openCats.has(cat.key) || hasCurrent })
    details.addEventListener('toggle', () => {
      if (details.open) state.openCats.add(cat.key)
      else state.openCats.delete(cat.key)
    })
    const list = el('div', { class: 'tree-list' })
    for (const s of cat.stds) list.append(treeItem(s, cat))
    details.append(
      el('summary', { class: 'cat-sum' },
        el('span', { class: 'cat-label' }, cat.label),
        el('span', { class: 'cat-count' }, String(cat.count)),
      ),
      list,
    )
    els.treeEl.append(details)
  }
}

function treeItem(s, cat) {
  const tags = el('span', { class: 'side-item-tags' })
  if (s.hasText) tags.append(el('span', { class: 'dot txt', title: '有文字条文' }, '文'))
  if (s.hasPages) tags.append(el('span', { class: 'dot img', title: '有页图' }, '图'))
  const btn = el(
    'button',
    {
      class: 'side-item' + (s.id === state.stdId ? ' current' : ''),
      type: 'button',
      title: `${s.name}${s.code ? ' · ' + s.code : ''}\n${cat.label}`,
      onclick: () => openStandard(s.id, ''),
    },
    el('span', { class: 'side-item-name' }, s.name),
    tags,
  )
  return btn
}

function renderMain() {
  els.view.replaceChildren()
  if (state.view === 'standard') renderStandardView()
  else if (state.view === 'clause') renderClauseView()
  else if (state.view === 'checklist') renderChecklistView()
  else if (state.view === 'favorites') renderFavoritesView()
  else renderSearchView()
}

function openFavorites() {
  state.view = 'favorites'
  paint()
}

function renderFavoritesView() {
  const head = el('div', { class: 'std-head' },
    el('h1', { class: 'std-title' }, '本地收藏夹'),
    el('div', { class: 'std-note' }, '收藏的常用条文保存在本机浏览器 localStorage 中，无需联网，重启窗口后依然保留。'),
  )
  els.view.append(head)
  const items = state.favorites || []
  const bar = el('div', { class: 'fav-toolbar' },
    el('span', { class: 'search-summary' }, '共收藏 ', el('b', {}, String(items.length)), ' 条常用条文'),
    items.length
      ? el('button', {
          class: 'btn ghost',
          type: 'button',
          onclick: () => openModal(
            '清空全部收藏？',
            `将移除本机保存的 ${items.length} 条收藏记录，不可恢复。`,
            [
              { label: '取消', cls: 'btn', onClick: closeModal },
              { label: '确认清空', cls: 'btn danger', onClick: () => { closeModal(); clearAllFavorites() } },
            ],
          ),
        }, '清空收藏夹')
      : null,
  )
  els.view.append(bar)
  if (!items.length) {
    els.view.append(el('div', { class: 'empty-panel' }, '暂无收藏条文。打开任意条文详情页后，点击右上角「☆ 收藏」即可加入此处。'))
    return
  }
  const list = el('div', { class: 'fav-list' })
  for (const f of items) {
    const savedText = f.savedAt ? f.savedAt.slice(0, 16).replace('T', ' ') : ''
    const card = el('article', { class: 'fav-card' },
      el('div', { class: 'fav-head' },
        el('div', { class: 'fav-meta' },
          el('span', { class: 'chip code' }, f.label || '段落'),
          el('span', { class: 'fav-std' }, f.stdName || f.stdId),
          savedText ? el('span', { class: 'fav-time' }, savedText) : null,
        ),
        el('div', { class: 'fav-actions' },
          el('button', {
            class: 'link-btn',
            type: 'button',
            onclick: async () => {
              await openStandard(f.stdId, '')
              if (f.cid) openClause(f.cid)
            },
          }, '查看条文 →'),
          el('button', {
            class: 'btn ghost',
            type: 'button',
            onclick: () => removeFavorite(f.stdId, f.cid),
          }, '移除'),
        ),
      ),
      f.snippet ? el('div', { class: 'fav-snippet' }, f.snippet) : null,
    )
    list.append(card)
  }
  els.view.append(list)
}

async function openChecklists() {
  state.view = 'checklist'
  state.chkLoading = true
  state.chkError = ''
  paint()
  await loadChecklists()
}

async function loadChecklists() {
  state.chkLoading = true
  state.chkError = ''
  const qs = new URLSearchParams()
  if (state.chkQuery) qs.set('q', state.chkQuery)
  if (state.chkScope) qs.set('scope', state.chkScope)
  if (state.chkRegion) qs.set('region', state.chkRegion)
  if (state.chkBuilding) qs.set('building', state.chkBuilding)
  if (state.chkDrawing) qs.set('drawing', state.chkDrawing)
  try {
    state.chkData = await API.get('/api/checklists?' + qs.toString())
    state.chkLoading = false
    paint(true)
  } catch (e) {
    state.chkLoading = false
    state.chkError = e.message
    paint(true)
  }
}

function renderChecklistView() {
  const head = el('div', { class: 'std-head' },
    el('h1', { class: 'std-title' }, '规范审查速查表（国标 + 地方）'),
    el('div', { class: 'std-note' }, '按范围 / 地区 / 建筑类型 / 图纸类型筛选；支持同义词检索，点击「查看条文原文与示意图」直接跳转。'),
  )
  els.view.append(head)

  const facets = (state.chkData && state.chkData.facets) || { regions: [], buildings: [], drawings: [] }
  const bar = el('div', { class: 'chk-filters' })

  const mkSelect = (label, val, opts, onChange) => {
    const sel = el('select', { class: 'page-select', 'aria-label': label },
      el('option', { value: '' }, label + '：全部'),
    )
    for (const o of opts) {
      const ov = typeof o === 'string' ? o : o.v
      const ol = typeof o === 'string' ? o : o.l
      sel.append(el('option', { value: ov, selected: ov === val }, ol))
    }
    sel.addEventListener('change', () => onChange(sel.value))
    return sel
  }

  bar.append(
    mkSelect('范围', state.chkScope, [{ v: 'national', l: '国标' }, { v: 'local', l: '地方' }], (v) => { state.chkScope = v; loadChecklists() }),
    mkSelect('地区', state.chkRegion, facets.regions || [], (v) => { state.chkRegion = v; loadChecklists() }),
    mkSelect('建筑', state.chkBuilding, facets.buildings || [], (v) => { state.chkBuilding = v; loadChecklists() }),
    mkSelect('图种', state.chkDrawing, facets.drawings || [], (v) => { state.chkDrawing = v; loadChecklists() }),
  )
  const inp = el('input', {
    class: 'chk-q',
    type: 'search',
    value: state.chkQuery,
    placeholder: '筛选检查项/判定标准/条文号…',
  })
  inp.addEventListener('keydown', (e) => {
    if (e.key === 'Enter') { state.chkQuery = inp.value.trim(); loadChecklists() }
  })
  const goBtn = el('button', { class: 'btn primary', type: 'button', onclick: () => { state.chkQuery = inp.value.trim(); loadChecklists() } }, '筛选')
  bar.append(inp, goBtn)
  els.view.append(bar)

  if (state.chkLoading) {
    els.view.append(el('div', { class: 'loading-panel' }, '正在加载审查速查表…'))
    return
  }
  if (state.chkError) {
    els.view.append(el('div', { class: 'error-panel' }, el('b', {}, '加载失败：'), state.chkError))
    return
  }
  const items = (state.chkData && state.chkData.items) || []
  const sum = el('div', { class: 'search-summary' },
    el('span', {}, '共匹配 ', el('b', {}, String(items.length)), ' 条检查项'),
  )
  if (state.chkData && Array.isArray(state.chkData.expandedTerms) && state.chkData.expandedTerms.length) {
    sum.append(el('span', { class: 'syn-note' }, '已扩展同义词：' + state.chkData.expandedTerms.slice(0, 6).join('、')))
  }
  els.view.append(sum)
  if (!items.length) {
    els.view.append(el('div', { class: 'empty-panel' }, '没有匹配的检查项，请放宽筛选条件。'))
    return
  }
  const list = el('div', { class: 'chk-list' })
  for (const it of items) {
    const isStrong = /全文强制|强条/.test(it.level || '')
    const isLocal = it.scope === 'local'
    const card = el('article', { class: 'chk-card' + (isStrong ? ' strong' : '') })
    const top = el('div', { class: 'chk-top' },
      el('div', { class: 'chk-meta' },
        el('span', { class: 'chip code' }, it.id),
        el('span', { class: 'chip ' + (isLocal ? 'warn' : 'cat') }, it.region),
        it.building ? el('span', { class: 'chip' }, it.building) : null,
        it.drawing ? el('span', { class: 'chip' }, it.drawing) : null,
        it.level ? el('span', { class: 'chk-lvl' + (isStrong ? ' strong' : '') }, it.level) : null,
      ),
      it.stdId
        ? el('button', {
            class: 'link-btn',
            type: 'button',
            onclick: async () => {
              await openStandard(it.stdId, it.clause || '')
              if (it.cid) openClause(it.cid)
            },
          }, '查看条文原文与示意图 →')
        : null,
    )
    card.append(
      top,
      el('div', { class: 'chk-title' }, it.item),
      el('div', { class: 'chk-rule' }, it.rule),
      el('div', { class: 'chk-src' }, `依据：${it.standard}${it.clause ? ' · 第 ' + it.clause + ' 条' : ''}${it.note ? ' · ' + it.note : ''}`),
    )
    list.append(card)
  }
  els.view.append(list)
}

// ---------------------------------------------------------------------------
// search view
// ---------------------------------------------------------------------------

function renderSearchView() {
  const q = state.lastSearchQ
  if (state.searchLoading) {
    els.view.append(el('div', { class: 'loading-panel' }, `正在检索…`))
    return
  }
  if (state.searchError) {
    const panel = el('div', { class: 'error-panel' },
      el('b', {}, '检索失败：'), state.searchError,
    )
    panel.append(el('div', {}, el('button', {
      class: 'btn retry-btn',
      type: 'button',
      onclick: () => runSearch(String(state.q || '').trim()),
    }, '重试')))
    els.view.append(panel)
    return
  }
  const data = state.lastSearchData
  if (!data) {
    renderHome()
    return
  }
  const sumBar = el('div', { class: 'search-summary' },
    el('span', {}, '“', el('span', { class: 'qmark' }, q), '”'),
    el('span', {}, '找到 ', el('b', {}, String(data.total)), ' 部规范'),
    el('span', {}, '条文命中 ', el('b', {}, String(data.totalClauseHits)), ' 条'),
    el('span', {}, '页图命中 ', el('b', {}, String(data.totalPageHits)), ' 页'),
    el('span', {}, `${data.tookMs ?? 0} ms`),
  )
  if (Array.isArray(data.expandedTerms) && data.expandedTerms.length) {
    sumBar.append(el('span', { class: 'syn-note' }, '已扩展同义词：' + data.expandedTerms.slice(0, 6).join('、')))
  }
  els.view.append(sumBar)
  if (!data.groups.length) {
    els.view.append(
      el('div', { class: 'empty-panel' },
        el('b', {}, '没有找到相关内容。'),
        el('br'),
        '试试更短的关键词，或只输入条文号（如 5.5.2）；规范名也可以直接搜（如 GB50016）。',
      ),
    )
    return
  }
  const qForOpen = q || String(state.q || '').trim()
  for (const g of data.groups) els.view.append(groupCard(g, qForOpen))
  if (data.groups.length < data.total) {
    const remain = data.total - data.groups.length
    els.view.append(
      el('div', { class: 'load-more' },
        state.searchMoreLoading
          ? '正在加载…'
          : el('button', {
              class: 'btn primary',
              type: 'button',
              onclick: () => runSearch(qForOpen, { append: true }),
            }, `显示更多（还有 ${remain} 部规范）`),
      ),
    )
  }
}

function renderHome() {
  const s = (state.status && state.status.stats) || {}
  const home = el('div', { class: 'home' },
    el('h2', {}, '搜条文、搜关键词、搜规范，一处搞定'),
    el('p', {}, '输入条文号（如 5.5.2）、关键词（如 栏杆、疏散楼梯）或规范名/编号（如 GB50016）。'),
    el('div', { class: 'examples' },
      el('button', { class: 'example-chip', type: 'button', onclick: () => setQueryAndSearch('5.5.2') }, '试试：5.5.2'),
      el('button', { class: 'example-chip', type: 'button', onclick: () => setQueryAndSearch('栏杆') }, '试试：栏杆'),
      el('button', { class: 'example-chip', type: 'button', onclick: () => setQueryAndSearch('疏散楼梯') }, '试试：疏散楼梯'),
      el('button', { class: 'example-chip', type: 'button', onclick: () => setQueryAndSearch('GB50016') }, '试试：GB50016'),
    ),
    state.history && state.history.length
      ? el('div', { class: 'history-bar' },
          el('span', { class: 'history-label' }, '最近搜索：'),
          ...state.history.map((h) => el('button', {
            class: 'history-chip',
            type: 'button',
            onclick: () => setQueryAndSearch(h),
          }, h)),
          el('button', {
            class: 'link-btn history-clear',
            type: 'button',
            onclick: clearSearchHistory,
          }, '清空'),
        )
      : null,
    el('div', { class: 'home-grid' },
      el('div', { class: 'home-card' },
        el('div', { class: 'k' }, '收录'),
        el('div', { class: 'v' }, `${s.standards ?? 0} 部规范/图集 · ${s.clauses ?? 0} 条条文 · ${s.pages ?? 0} 页页图`),
      ),
      el('div', { class: 'home-card' },
        el('div', { class: 'k' }, '怎么用'),
        el('div', { class: 'v' }, '先看规范列表，双击某部规范进入；再双击条文看全文。'),
      ),
      el('div', { class: 'home-card' },
        el('div', { class: 'k' }, '文字 vs 页图'),
        el('div', { class: 'v' }, '右侧默认看文字条文；有页图的规范可切到「页图」逐页翻看。'),
      ),
    ),
    el('div', { class: 'home-tips' },
      el('ul', {},
        el('li', {}, '左侧「规范名过滤」只筛规范目录；右侧搜索框才是全文检索。'),
        el('li', {}, '搜到多部规范时，先双击选规范，再双击选条文；搜索框左边的「返回」可以退回上一步。'),
        el('li', {}, '索引随文字库和插件页图自动更新，数据变了会在下次搜索时重建。'),
      ),
    ),
  )
  els.view.append(home)
}

function groupCard(g, q) {
  const card = el('article', {
    class: 'group-card' + (state.selectedGroupId === g.id ? ' selected' : ''),
    tabindex: '0',
    role: 'button',
    'data-gid': g.id,
    'aria-label': g.name,
    title: '双击进入该规范',
  })

  const nameLine = el('div', { class: 'group-name' })
  nameLine.append(el('span', { class: 'group-name-text' }, markText(g.name, q)))
  if (g.tier && g.tierLabel) {
    nameLine.append(el('span', { class: 'tier-chip tier-' + g.tier }, g.tierLabel))
  }
  if (g.nameHit) nameLine.append(el('span', { class: 'name-hit-chip' }, '规范名命中'))

  const meta = el('div', { class: 'group-meta' })
  if (g.categoryLabel) meta.append(el('span', { class: 'chip cat' }, g.categoryLabel))
  if (g.code) meta.append(el('span', { class: 'chip code' }, g.code))
  meta.append(el('span', {}, `条文命中 ${g.totalClauseHits ?? 0} 条`))
  meta.append(el('span', {}, `页图命中 ${g.totalPageHits ?? 0} 页`))
  if (g.pageCount) meta.append(el('span', {}, `页图共 ${g.pageCount} 页`))
  if (g.hasText && !g.totalClauseHits) meta.append(el('span', {}, '有文字条文'))
  if (g.hasPages && !g.totalPageHits) meta.append(el('span', {}, '有页图'))

  const enterBtn = el('button', {
    class: 'enter-btn',
    type: 'button',
    onclick: (e) => {
      e.stopPropagation()
      openStandard(g.id, q)
    },
  }, '进入 →')

  card.append(
    el('div', { class: 'group-top' },
      el('div', { class: 'group-main' }, nameLine, meta),
      enterBtn,
    ),
  )

  const previews = el('div', { class: 'group-previews' })
  const clauses = Array.isArray(g.previewClauses) ? g.previewClauses.slice(0, 2) : []
  for (const c of clauses) {
    const line = el('div', { class: 'prev-line' },
      el('span', { class: 'num' }, c.label || c.num || '段落'),
    )
    const txt = el('span', { class: 'txt' })
    txt.append(markText(c.snippet || c.heading || '', q))
    line.append(txt)
    previews.append(line)
  }
  const pages = Array.isArray(g.previewPages) ? g.previewPages.slice(0, 1) : []
  for (const p of pages) {
    const line = el('div', { class: 'prev-line' },
      el('span', { class: 'num' }, `第 ${p.page} 页`),
    )
    const txt = el('span', { class: 'txt' })
    txt.append(markText(p.snippet || '', q))
    line.append(txt)
    previews.append(line)
  }
  if (previews.childNodes.length) card.append(previews)

  card.append(
    el('div', { class: 'group-hint' },
      previews.childNodes.length ? '双击进入 · 查看该规范下的命中内容' : '双击进入 · 浏览该规范全部内容',
    ),
  )

  card.addEventListener('click', (e) => {
    if (e.target.closest('.enter-btn')) return
    selectGroupCard(card, g.id)
  })
  card.addEventListener('dblclick', (e) => {
    if (e.target.closest('.enter-btn')) return
    openStandard(g.id, q)
  })
  card.addEventListener('keydown', (e) => {
    if (e.target !== card) return
    if (e.key === 'Enter') {
      e.preventDefault()
      openStandard(g.id, q)
    }
  })

  return card
}

function selectGroupCard(card, id) {
  state.selectedGroupId = id
  for (const c of els.view.querySelectorAll('.group-card')) {
    c.classList.toggle('selected', c.dataset.gid === id)
  }
}

// ---------------------------------------------------------------------------
// standard view
// ---------------------------------------------------------------------------

function renderStandardView() {
  if (state.stdLoading) {
    els.view.append(el('div', { class: 'loading-panel' }, '正在读取规范内容…'))
    return
  }
  if (state.stdError) {
    const panel = el('div', { class: 'error-panel' },
      el('b', {}, '读取失败：'), state.stdError,
    )
    panel.append(el('div', {}, el('button', {
      class: 'btn retry-btn',
      type: 'button',
      onclick: () => openStandard(state.stdId, state.stdQuery || ''),
    }, '重试')))
    els.view.append(panel)
    return
  }
  const data = state.stdData
  if (!data) {
    els.view.append(el('div', { class: 'loading-panel' }, '正在读取规范内容…'))
    return
  }
  const std = data.std
  const q = state.stdQuery

  const meta = el('div', { class: 'std-meta' })
  if (std.categoryLabel) meta.append(el('span', { class: 'chip cat' }, std.categoryLabel))
  if (std.code) meta.append(el('span', { class: 'chip code' }, std.code))
  meta.append(el('span', {}, `条文 ${std.totalClauses ?? (data.clauses ? data.clauses.length : 0)} 条`))
  meta.append(el('span', {}, `页图 ${std.pageCount ?? 0} 页`))

  const head = el('div', { class: 'std-head' },
    el('h1', { class: 'std-title' }, std.name),
    meta,
  )
  if (q) {
    const note = el('div', { class: 'std-note' },
      '当前关键词「', el('b', {}, q), '」：条文命中 ',
      el('b', {}, String(data.totalClauseHits ?? 0)), ' 条，页图命中 ',
      el('b', {}, String(data.totalPageHits ?? 0)), ' 页。',
    )
    if (data.fallback) note.append('未命中条文，下方列出全部条文；也可切到「页图」看看。')
    head.append(note)
  }
  els.view.append(head)

  const tabs = el('div', { class: 'tabs' })
  const clauseCount = q ? (data.totalClauseHits ?? 0) : (std.totalClauses ?? (data.clauses ? data.clauses.length : 0))
  const clauseTab = el('button', {
    class: 'tab' + (state.activeTab === 'clauses' ? ' active' : ''),
    type: 'button',
    onclick: () => { state.activeTab = 'clauses'; paint() },
  }, '文字条文', el('span', { class: 'cnt' }, q ? `命中 ${clauseCount}` : String(clauseCount)))
  tabs.append(clauseTab)
  if (std.hasPages && std.collections && std.collections.length) {
    const pageTab = el('button', {
      class: 'tab' + (state.activeTab === 'pages' ? ' active' : ''),
      type: 'button',
      onclick: () => { state.activeTab = 'pages'; paint() },
    }, '页图', el('span', { class: 'cnt' }, q ? `命中 ${data.totalPageHits ?? 0} / 共 ${std.pageCount} 页` : `共 ${std.pageCount} 页`))
    tabs.append(pageTab)
  }
  els.view.append(tabs)

  if (state.activeTab === 'pages') renderPageTab(data)
  else renderClauseTab(data)
}

function renderClauseTab(data) {
  const std = data.std
  const q = state.stdQuery
  if (!std.hasText) {
    els.view.append(el('div', { class: 'empty-panel' },
      el('b', {}, '这部规范只有页图，没有文字条文。'),
      el('br'), '可以切到「页图」逐页查看。',
    ))
    if (std.hasPages) {
      els.view.append(el('div', { class: 'list-more' },
        el('button', { class: 'btn', type: 'button', onclick: () => { state.activeTab = 'pages'; paint() } }, '切换到页图'),
      ))
    }
    return
  }
  if (!q) {
    renderBrowseClauses(data)
    return
  }
  const hits = Array.isArray(data.hits) ? data.hits : []
  const useHits = data.mode === 'hits' && hits.length > 0
  const list = useHits ? hits : (Array.isArray(data.clauses) ? data.clauses : [])
  if (!list.length) {
    els.view.append(el('div', { class: 'empty-panel' }, '没有可显示的条文。'))
    return
  }
  if (q && data.fallback) {
    els.view.append(el('div', { class: 'empty-panel' },
      '没有在条文中找到「', el('b', {}, q), '」，下面列出这部规范的全部 ',
      el('b', {}, String(list.length)), ' 条条文，可继续双击查看全文。',
    ))
  }
  if (useHits && data.hitsTruncated) {
    els.view.append(el('div', { class: 'empty-panel' },
      '命中较多，这里只显示前 ', el('b', {}, String(hits.length)), ' 条；输入更精确的关键词可以缩小范围。',
    ))
  }

  const wrap = el('div', { class: 'clause-list' })
  const shown = list.slice(0, state.listLimit)
  for (const c of shown) wrap.append(clauseRow(c, useHits ? 'hits' : 'all', q))
  els.view.append(wrap)

  if (list.length > shown.length) {
    const remain = list.length - shown.length
    els.view.append(el('div', { class: 'list-more' },
      el('button', {
        class: 'btn',
        type: 'button',
        onclick: () => { state.listLimit += LIST_LIMIT; paint(true) },
      }, `显示更多（还有 ${remain} 条）`),
    ))
  }
  els.view.append(el('div', { class: 'list-note' },
    `共 ${list.length} 条 · 单击选中，双击（或选中后按回车）查看条文全文`,
  ))
}

function clauseFullText(c) {
  return String(c.text ?? c.heading ?? c.snippet ?? '').trim()
}

function buildBrowsePages(clauses) {
  const pages = []
  let cur = []
  let used = 0
  let chars = 0
  for (const c of clauses) {
    const text = clauseFullText(c)
    const len = text.length + String(c.label || c.num || '').length
    const cost = len + 6
    if (cur.length && used + cost > BROWSE_PAGE_CHARS) {
      pages.push({ clauses: cur, chars })
      cur = []
      used = 0
      chars = 0
    }
    cur.push(c)
    used += cost
    chars += len
  }
  if (cur.length) pages.push({ clauses: cur, chars })
  return pages
}

function makeBrowsePager(current, total, chars, onGo) {
  const select = el('select', { class: 'page-select', 'aria-label': '选择页码' })
  for (let i = 1; i <= total; i++) {
    select.append(el('option', { value: String(i), selected: i === current }, `第 ${i} 页 / 共 ${total} 页`))
  }
  select.addEventListener('change', () => onGo(Number(select.value)))
  const prev = el('button', {
    class: 'page-btn',
    type: 'button',
    disabled: current <= 1,
    title: '上一页',
    onclick: () => onGo(current - 1),
  }, '‹ 上一页')
  const next = el('button', {
    class: 'page-btn',
    type: 'button',
    disabled: current >= total,
    title: '下一页',
    onclick: () => onGo(current + 1),
  }, '下一页 ›')
  return el('div', { class: 'browse-pager' },
    prev,
    select,
    next,
    el('span', { class: 'browse-chars' }, `本页约 ${chars} 字`),
  )
}

// Non-search browsing: show the whole standard as readable full text, paginated by
// roughly BROWSE_PAGE_CHARS characters per page (a long single clause gets its own page).
function renderBrowseClauses(data) {
  const clauses = Array.isArray(data.clauses) ? data.clauses : []
  if (!clauses.length) {
    els.view.append(el('div', { class: 'empty-panel' }, '这部规范没有可显示的文字条文。'))
    return
  }
  if (!clauses.some((c) => typeof c.text === 'string' && c.text.trim())) {
    const panel = el('div', { class: 'error-panel' },
      el('b', {}, '全文读取失败：'), '服务没有返回条文全文。',
    )
    panel.append(el('div', {}, el('button', {
      class: 'btn retry-btn',
      type: 'button',
      onclick: () => openStandard(state.stdId, ''),
    }, '重试')))
    els.view.append(panel)
    return
  }
  const pages = buildBrowsePages(clauses)
  const total = pages.length
  state.browsePage = clamp(state.browsePage || 1, 1, total)
  const current = state.browsePage
  const page = pages[current - 1]
  const go = (p) => {
    const next = clamp(Number(p) || 1, 1, total)
    if (next === state.browsePage) return
    state.browsePage = next
    paint()
  }
  els.view.append(makeBrowsePager(current, total, page.chars, go))
  const paper = el('div', { class: 'clause-paper' })
  for (const c of page.clauses) {
    const item = el('div', { class: 'paper-clause' })
    item.append(el('div', { class: 'paper-num' }, c.label || c.num || '段落'))
    item.append(el('div', { class: 'paper-text' }, clauseFullText(c)))
    paper.append(item)
  }
  els.view.append(paper)
  els.view.append(makeBrowsePager(current, total, page.chars, go))
  els.view.append(el('div', { class: 'list-note' },
    `全文共 ${clauses.length} 条 · 按每页约 ${BROWSE_PAGE_CHARS} 字分页 · 第 ${current} / ${total} 页`,
  ))
}

function clauseRow(c, kind, q) {
  const row = el('div', {
    class: 'clause-row' + (state.selectedClauseCid === c.cid ? ' selected' : ''),
    tabindex: '0',
    role: 'button',
    'data-cid': c.cid,
    title: '双击查看条文全文',
  })
  const num = el('span', { class: 'clause-num' }, c.label || c.num || '段落')
  const body = el('div', { class: 'clause-body' })
  if (kind === 'hits' && c.tierLabel) body.append(el('span', { class: 'tier-tag' }, c.tierLabel))
  if (c.hasFigures) body.append(el('span', { class: 'fig-badge', title: '该条文含配套示意图或表格' }, '图'))
  const snip = el('div', { class: 'clause-snippet' })
  snip.append(markText(c.snippet || c.heading || c.text || '', q))
  body.append(snip)
  const hint = el('span', { class: 'row-hint' }, '双击查看全文')
  row.append(num, body, hint)

  row.addEventListener('click', () => selectClauseRow(row, c.cid))
  row.addEventListener('dblclick', () => openClause(c.cid))
  row.addEventListener('keydown', (e) => {
    if (e.target !== row) return
    if (e.key === 'Enter') {
      e.preventDefault()
      openClause(c.cid)
    }
  })
  return row
}

function selectClauseRow(row, cid) {
  state.selectedClauseCid = cid
  const parent = row.parentElement
  if (parent) {
    for (const r of parent.querySelectorAll('.clause-row')) {
      r.classList.toggle('selected', r === row)
    }
  }
}

function renderPageTab(data) {
  const std = data.std
  const q = state.stdQuery
  const cols = std.collections || []
  if (!cols.length || !std.hasPages) {
    els.view.append(el('div', { class: 'empty-panel' }, '这部规范没有页图数据。'))
    return
  }
  let col = cols.find((c) => c.id === state.pageCol)
  if (!col) { col = cols[0]; state.pageCol = col.id }
  state.pageNo = clamp(state.pageNo, 1, Math.max(1, col.pageCount || 1))

  if (q && Array.isArray(data.pageHits) && data.pageHits.length) {
    const hits = data.pageHits
    const box = el('div', { class: 'hit-pages' }, el('span', {}, `命中页（${hits.length} 页）：`))
    const maxChips = 40
    for (const h of hits.slice(0, maxChips)) {
      box.append(el('button', {
        class: 'hit-page-chip',
        type: 'button',
        title: (h.snippet || '').slice(0, 160),
        onclick: () => jumpToPage(h.collectionId || col.id, h.page),
      }, `第 ${h.page} 页`))
    }
    if (hits.length > maxChips) box.append(el('span', {}, `… 等 ${hits.length} 页`))
    els.view.append(box)
  }

  const controls = el('div', { class: 'page-controls' })
  if (cols.length > 1) {
    const sel = el('select', { class: 'page-col-select', title: '选择页图集合' })
    for (const c of cols) {
      const opt = el('option', { value: c.id, selected: c.id === col.id }, `${c.title || c.id}（${c.pageCount} 页）`)
      sel.append(opt)
    }
    sel.addEventListener('change', () => {
      state.pageCol = sel.value
      state.pageNo = 1
      state.pageText = null
      state.pageTextError = ''
      state.pageTextSeq++
      paint(true)
    })
    controls.append(sel)
  }
  const prevBtn = el('button', {
    class: 'page-btn',
    type: 'button',
    disabled: state.pageNo <= 1,
    title: '上一页',
    onclick: () => jumpToPage(col.id, state.pageNo - 1),
  }, '‹ 上一页')
  const pageInput = el('input', {
    class: 'page-input',
    type: 'number',
    min: '1',
    max: String(col.pageCount || 1),
    value: String(state.pageNo),
    'aria-label': '页码',
  })
  const commitInput = () => {
    const v = parseInt(pageInput.value, 10)
    if (!Number.isFinite(v)) { pageInput.value = String(state.pageNo); return }
    const next = clamp(v, 1, Math.max(1, col.pageCount || 1))
    if (next === state.pageNo) { pageInput.value = String(next); return }
    jumpToPage(col.id, next)
  }
  pageInput.addEventListener('keydown', (e) => {
    if (e.key === 'Enter') { e.preventDefault(); commitInput() }
  })
  pageInput.addEventListener('change', commitInput)
  const nextBtn = el('button', {
    class: 'page-btn',
    type: 'button',
    disabled: state.pageNo >= (col.pageCount || 1),
    title: '下一页',
    onclick: () => jumpToPage(col.id, state.pageNo + 1),
  }, '下一页 ›')
  controls.append(
    prevBtn,
    pageInput,
    el('span', { class: 'page-total' }, `/ ${col.pageCount || 0} 页`),
    nextBtn,
  )
  els.view.append(controls)

  const stage = el('div', { class: 'page-stage' })
  const imgWrap = el('div', { class: 'page-img-wrap' + (state.pageZoomed ? ' zoomed' : '') })
  const imgStatus = el('div', { class: 'img-status' }, '图片加载中…')
  const img = el('img', {
    class: 'page-img' + (state.pageZoomed ? ' zoomed' : ''),
    alt: `${std.name} 第 ${state.pageNo} 页`,
    title: state.pageZoomed ? '点击适应窗口宽度' : '点击放大查看细节',
    src: '/api/page-image?c=' + encodeURIComponent(col.id) + '&page=' + state.pageNo,
    onclick: () => {
      state.pageZoomed = !state.pageZoomed
      img.classList.toggle('zoomed', state.pageZoomed)
      imgWrap.classList.toggle('zoomed', state.pageZoomed)
      img.title = state.pageZoomed ? '点击适应窗口宽度' : '点击放大查看细节'
    },
  })
  img.addEventListener('load', () => { imgStatus.hidden = true })
  img.addEventListener('error', () => {
    img.style.display = 'none'
    imgStatus.textContent = '这一页暂时没有图片文件'
    imgStatus.hidden = false
  })
  imgWrap.append(img, imgStatus)
  stage.append(imgWrap)
  stage.append(el('div', { class: 'page-caption' },
    el('span', {}, `第 ${state.pageNo} 页 / 共 ${col.pageCount || 0} 页`),
    el('span', {}, col.title || col.id),
  ))

  const details = el('details', { class: 'page-text' },
    el('summary', {}, '本页文字层'),
  )
  const pre = el('pre', {}, '加载中…')
  details.append(pre)
  stage.append(details)
  els.view.append(stage)

  loadPageText(state.pageTextSeq, col.id, state.pageNo, pre)
}

async function loadPageText(seq, colId, pageNo, preEl) {
  try {
    const r = await API.get('/api/page?c=' + encodeURIComponent(colId) + '&page=' + pageNo)
    if (seq !== state.pageTextSeq) return
    state.pageText = r.text || ''
    if (preEl && preEl.isConnected) {
      if (r.text) {
        if (state.stdQuery) preEl.replaceChildren(markText(r.text, state.stdQuery))
        else preEl.textContent = r.text
      } else {
        preEl.textContent = '（本页没有文字层）'
      }
    }
  } catch (e) {
    if (seq !== state.pageTextSeq) return
    state.pageTextError = e.message
    if (preEl && preEl.isConnected) preEl.textContent = '读取失败：' + e.message
  }
}

// ---------------------------------------------------------------------------
// clause view
// ---------------------------------------------------------------------------

function renderClauseView() {
  if (state.clauseError) {
    const panel = el('div', { class: 'error-panel' },
      el('b', {}, '读取失败：'), state.clauseError,
    )
    panel.append(el('div', {}, el('button', {
      class: 'btn retry-btn',
      type: 'button',
      onclick: () => openClause(state.selectedClauseCid),
    }, '重试')))
    els.view.append(panel)
    return
  }
  const data = state.clauseData
  if (!data) {
    els.view.append(el('div', { class: 'loading-panel' }, '正在读取条文…'))
    return
  }
  const cl = data.clause
  const std = data.std
  const copyBtn = el('button', { class: 'btn copy-btn', type: 'button' }, '复制全文')
  copyBtn.addEventListener('click', async () => {
    try {
      await navigator.clipboard.writeText(cl.text || '')
      copyBtn.textContent = '已复制'
      setTimeout(() => { copyBtn.textContent = '复制全文' }, 1500)
    } catch (e) {
      showToast('复制失败，可以手动选中文字复制。')
    }
  })

  const copyCiteBtn = el('button', { class: 'btn copy-btn', type: 'button', title: '按规范全称 + 条文号 + 全文格式复制' }, '复制规范引用')
  copyCiteBtn.addEventListener('click', async () => {
    const label = cl.num ? `第 ${cl.num} 条` : (cl.label || '段落')
    const stdTitle = String(std.name || '').startsWith('《') ? std.name : `《${std.name}》`
    const codePart = std.code && !stdTitle.includes(std.code) ? ` ${std.code}` : ''
    const cite = `${stdTitle}${codePart} ${label}：\n${cl.text || ''}`
    try {
      await navigator.clipboard.writeText(cite)
      copyCiteBtn.textContent = '已复制引用'
      setTimeout(() => { copyCiteBtn.textContent = '复制规范引用' }, 1500)
    } catch (e) {
      showToast('复制失败，可以手动选中文字复制。')
    }
  })

  const favNow = isFavorited(std.id, cl.cid)
  const favToggleBtn = el('button', {
    class: 'btn copy-btn' + (favNow ? ' fav-on' : ''),
    type: 'button',
    title: '收藏到本机收藏夹（localStorage）',
  }, favNow ? '★ 已收藏' : '☆ 收藏')
  favToggleBtn.addEventListener('click', () => {
    const added = toggleFavorite({
      stdId: std.id,
      stdName: std.name,
      cid: cl.cid,
      label: cl.label || cl.num || '段落',
      snippet: String(cl.text || '').replace(/\s+/g, ' ').trim().slice(0, 140),
    })
    favToggleBtn.classList.toggle('fav-on', added)
    favToggleBtn.textContent = added ? '★ 已收藏' : '☆ 收藏'
    showToast(added ? '已加入收藏夹' : '已取消收藏')
  })

  const btnGroup = el('div', { class: 'copy-actions' }, favToggleBtn, copyCiteBtn, copyBtn)

  const card = el('div', { class: 'clause-card' },
    el('div', { class: 'clause-card-head' },
      el('div', {},
        el('span', { class: 'clause-full-num' }, cl.label || cl.num || '段落'),
        el('div', { class: 'clause-full-std' }, std.name),
      ),
      btnGroup,
    ),
  )
  const textDiv = el('div', { class: 'clause-full-text' })
  textDiv.append(renderHighlightedText(cl.text || '', data.q || state.stdQuery || '', true))
  card.append(textDiv)

  const tables = Array.isArray(cl.tables) ? cl.tables : []
  if (tables.length) {
    const tblSec = el('div', { class: 'clause-tables' },
      el('div', { class: 'possible-title' }, `条文内嵌表格（${tables.length} 个，已从原始占位还原）`),
    )
    for (const tbl of tables) {
      const wrap = el('div', { class: 'clause-table-wrap' })
      const tableEl = el('table', { class: 'clause-table' })
      const tbody = el('tbody')
      for (const row of tbl.rows || []) {
        const tr = el('tr')
        for (const cell of row) {
          const td = document.createElement(cell.tag === 'th' ? 'th' : 'td')
          if (cell.rowspan > 1) td.setAttribute('rowspan', String(cell.rowspan))
          if (cell.colspan > 1) td.setAttribute('colspan', String(cell.colspan))
          td.textContent = cell.text || ''
          tr.appendChild(td)
        }
        tbody.appendChild(tr)
      }
      tableEl.appendChild(tbody)
      wrap.appendChild(tableEl)
      tblSec.appendChild(wrap)
    }
    card.append(tblSec)
  }

  const figures = Array.isArray(cl.figures) ? cl.figures : []
  if (figures.length) {
    const sec = el('div', { class: 'inline-figures' },
      el('div', { class: 'possible-title' }, `条文配套示意 / 表图（${figures.length} 张 · 点击图片可放大查看）`),
    )
    const grid = el('div', { class: 'inline-fig-list' })
    for (const fig of figures) {
      const figCard = el('div', { class: 'inline-fig-card' })
      const head = el('div', { class: 'inline-fig-head' },
        el('div', { class: 'inline-fig-meta' },
          el('span', { class: 'fig-match-chip ' + (fig.matchType || 'context') }, fig.reason || '相关页图'),
          el('span', { class: 'inline-fig-pg' }, `${fig.collectionId} · 第 ${fig.page} 页`),
        ),
        el('button', {
          class: 'link-btn',
          type: 'button',
          onclick: () => jumpToPage(fig.collectionId, fig.page),
        }, '在页图中查看 →'),
      )
      const imgWrap = el('div', { class: 'inline-fig-img-wrap' })
      const img = el('img', {
        class: 'inline-fig-img',
        loading: 'lazy',
        alt: `${std.name} 第 ${fig.page} 页示意图`,
        title: '点击放大 / 适应宽度',
        src: fig.imageUrl || ('/api/page-image?c=' + encodeURIComponent(fig.collectionId) + '&page=' + fig.page),
      })
      img.addEventListener('click', () => {
        const z = img.classList.toggle('zoomed')
        imgWrap.classList.toggle('zoomed', z)
      })
      img.addEventListener('error', () => {
        img.style.display = 'none'
        imgWrap.append(el('div', { class: 'inline-fig-err' }, '图片文件缺失或无法加载'))
      })
      imgWrap.append(img)
      figCard.append(head, imgWrap)
      if (fig.snippet) figCard.append(el('div', { class: 'inline-fig-caption' }, fig.snippet))
      grid.append(figCard)
    }
    sec.append(grid)
    card.append(sec)
  } else {
    const possible = Array.isArray(cl.possiblePages) ? cl.possiblePages : []
    if (possible.length) {
      const sec = el('div', { class: 'possible-pages' },
        el('div', { class: 'possible-title' }, '可能所在页（根据页图文字层反查，仅供参考）'),
      )
      const list = el('div', { class: 'possible-list' })
      for (const p of possible) {
        const chip = el('button', {
          class: 'possible-chip',
          type: 'button',
          title: '打开这一页的页图',
          onclick: () => jumpToPage(p.collectionId, p.page),
        }, el('span', { class: 'pg' }, `第 ${p.page} 页`))
        if (p.snippet) chip.append(el('span', { class: 'possible-snippet' }, p.snippet))
        list.append(chip)
      }
      sec.append(list)
      card.append(sec)
    } else if (data.std && state.stdData && state.stdData.std.hasPages) {
      card.append(el('div', { class: 'clause-related-note' },
        '页图文字层未反查到该条文号（OCR 可能有误差）；可以返回条文列表，切到「页图」逐页查看。',
      ))
    }
  }

  card.append(el('div', { class: 'clause-related-note' },
    '提示：返回条文列表后，可继续双击其他条文；搜索框左边「返回」可以退回上一步。',
  ))
  els.view.append(card)
}

// ---------------------------------------------------------------------------
// go
// ---------------------------------------------------------------------------

init()
