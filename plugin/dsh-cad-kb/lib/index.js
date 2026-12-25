import { cpSync, existsSync, mkdirSync, appendFileSync, writeFileSync, readFileSync, statSync } from 'node:fs'
import { execFile, execFileSync } from 'node:child_process'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

/** Cordis plugin name used by loader diagnostics. */
export const name = 'cad-kb-setup'
export const inject = ['webServer']

const pkgDir = dirname(dirname(fileURLToPath(import.meta.url)))
const stateDir = join(process.env.LOCALAPPDATA ?? process.env.USERPROFILE ?? pkgDir, 'dsh-cad-kb')
const VERSION = (() => {
  try {
    const pkg = JSON.parse(readFileSync(join(pkgDir, 'package.json'), 'utf8').replace(/^\uFEFF/, ''))
    if (pkg && typeof pkg.version === 'string' && pkg.version.trim()) return pkg.version.trim()
  } catch {
    // fallback below
  }
  return '0.6.1'
})()
const CHOICE_FILE = 'install-choice.json'
const SHORTCUT_FILE = 'shortcut.txt'
const SHORTCUT_NAME = '规范图集搜索.lnk'
const CONTENT_COMPARE_FILES = new Set(['collections.json', 'standards-version.txt'])

function note(message) {
  try {
    mkdirSync(stateDir, { recursive: true })
    appendFileSync(join(stateDir, 'plugin.log'), `${new Date().toISOString()} ${message}\n`)
  } catch {
    // logging must never break plugin loading
  }
}

function sameFile(a, b, compareContent = false) {
  try {
    const sa = statSync(a)
    const sb = statSync(b)
    if (sa.size !== sb.size) return false
    if (compareContent) return readFileSync(a).equals(readFileSync(b))
    return true
  } catch {
    return false
  }
}

function readText(path) {
  try {
    return readFileSync(path, 'utf8').replace(/^\uFEFF/, '')
  } catch {
    return ''
  }
}

/** Stage launcher, MCP server, plugin code and the data seed (without the desktop app). */
function stageBase() {
  mkdirSync(stateDir, { recursive: true })
  cpSync(join(pkgDir, 'bin'), join(stateDir, 'bin'), { recursive: true, force: true })
  cpSync(join(pkgDir, 'lib'), join(stateDir, 'lib'), { recursive: true, force: true })
  writeFileSync(join(stateDir, 'package.json'), JSON.stringify({ type: 'module', private: true }), 'utf8')

  const seedDir = join(pkgDir, 'data')
  const dataDir = join(stateDir, 'data')
  mkdirSync(dataDir, { recursive: true })
  const seedCat = join(seedDir, 'collections.json')
  const dataCat = join(dataDir, 'collections.json')
  if (existsSync(seedCat)) {
    const stampName = 'standards-version.txt'
    const seedStamp = readText(join(seedDir, stampName))
    const dataStamp = readText(join(dataDir, stampName))
    const seedStandards = join(seedDir, 'standards')
    const dataStandards = join(dataDir, 'standards')
    let needSync = !existsSync(dataCat) || !sameFile(seedCat, dataCat, true)
    if (!needSync && seedStamp && seedStamp !== dataStamp) needSync = true
    if (!needSync && existsSync(seedStandards) && !existsSync(dataStandards)) needSync = true
    if (needSync) {
      cpSync(seedDir, dataDir, {
        recursive: true,
        force: true,
        errorOnExist: false,
        filter: (src) => {
          const rel = src.slice(seedDir.length).replace(/^[\\/]+/, '')
          if (!rel) return true
          const dst = join(dataDir, rel)
          if (!existsSync(dst)) return true
          try {
            const ss = statSync(src)
            const ds = statSync(dst)
            if (ss.isDirectory() && ds.isDirectory()) return true
            if (CONTENT_COMPARE_FILES.has(rel.replace(/\\/g, '/'))) {
              if (ss.size !== ds.size) return true
              return !readFileSync(src).equals(readFileSync(dst))
            }
            return ss.size !== ds.size || Math.floor(ss.mtimeMs) > Math.floor(ds.mtimeMs)
          } catch {
            return false
          }
        },
      })
    }
  }
}

function writeConfig() {
  let prevNodePath = ''
  try {
    const prev = JSON.parse(readText(join(stateDir, 'config.json')))
    if (typeof prev.nodePath === 'string') prevNodePath = prev.nodePath
  } catch {
    // no previous config
  }
  const isNodeExe = /node(\.exe)?$/i.test(process.execPath || '')
  const nodePath = isNodeExe
    ? process.execPath
    : (prevNodePath && existsSync(prevNodePath) ? prevNodePath : '')
  writeFileSync(
    join(stateDir, 'config.json'),
    JSON.stringify(
      {
        pkgDir,
        dataDir: join(stateDir, 'data'),
        appDir: join(stateDir, 'app'),
        nodePath,
        version: VERSION,
      },
      null,
      2,
    ),
    'utf8',
  )
}

function runCreateShortcut() {
  const psExe = join(
    process.env.SystemRoot || process.env.WINDIR || 'C:\\Windows',
    'System32',
    'WindowsPowerShell',
    'v1.0',
    'powershell.exe',
  )
  execFileSync(
    psExe,
    ['-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', join(stateDir, 'bin', 'create-shortcut.ps1')],
    { windowsHide: true, stdio: 'ignore', timeout: 20000, env: process.env },
  )
}

function runCreateShortcutAsync() {
  const psExe = join(
    process.env.SystemRoot || process.env.WINDIR || 'C:\\Windows',
    'System32',
    'WindowsPowerShell',
    'v1.0',
    'powershell.exe',
  )
  return new Promise((resolve, reject) => {
    execFile(
      psExe,
      ['-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', join(stateDir, 'bin', 'create-shortcut.ps1')],
      { windowsHide: true, timeout: 20000, env: process.env },
      (err) => {
        if (err) reject(err)
        else resolve()
      },
    )
  })
}

/** Copy the desktop search app, refresh its config, and create/refresh the shortcut. Throws on failure. */
function stageApp() {
  const appSrc = join(pkgDir, 'app')
  if (!existsSync(join(appSrc, 'server.mjs'))) throw new Error('search app files are missing from the plugin package')
  cpSync(appSrc, join(stateDir, 'app'), { recursive: true, force: true })
  writeConfig()
  runCreateShortcut()
}

/** Async variant used by HTTP routes so shortcut creation does not block the event loop. */
async function stageAppAsync() {
  const appSrc = join(pkgDir, 'app')
  if (!existsSync(join(appSrc, 'server.mjs'))) throw new Error('search app files are missing from the plugin package')
  cpSync(appSrc, join(stateDir, 'app'), { recursive: true, force: true })
  writeConfig()
  await runCreateShortcutAsync()
}

function readChoice() {
  try {
    const j = JSON.parse(readText(join(stateDir, CHOICE_FILE)))
    if (j && (j.app === true || j.app === false)) return j.app
  } catch {
    // no choice recorded yet
  }
  return null
}

function writeChoice(app, by = 'plugin') {
  mkdirSync(stateDir, { recursive: true })
  writeFileSync(
    join(stateDir, CHOICE_FILE),
    JSON.stringify({ app, version: VERSION, by, at: new Date().toISOString() }, null, 2),
    'utf8',
  )
}

function expectedShortcutPath() {
  const desktop = process.env.DSH_CAD_KB_DESKTOP || join(process.env.USERPROFILE || '', 'Desktop')
  return join(desktop, SHORTCUT_NAME)
}

function shortcutPath() {
  const recorded = readText(join(stateDir, SHORTCUT_FILE)).trim()
  return recorded || expectedShortcutPath()
}

function shortcutExists() {
  try {
    return existsSync(shortcutPath())
  } catch {
    return false
  }
}

function appInstalled() {
  return existsSync(join(stateDir, 'app', 'server.mjs'))
}

function installState() {
  return {
    app: 'dsh-cad-kb',
    ok: true,
    version: VERSION,
    choice: readChoice(),
    appInstalled: appInstalled(),
    shortcutExists: shortcutExists(),
    shortcutPath: shortcutPath(),
    stateDir,
  }
}

function validateLocalHost(req) {
  const host = String(req?.headers?.host || '').trim()
  if (!host) return true
  return /^(?:127\.0\.0\.1|localhost|\[::1\])(?::\d+)?$/i.test(host)
}

function sendJson(res, status, body) {
  res.statusCode = status
  res.setHeader('Content-Type', 'application/json; charset=utf-8')
  res.setHeader('Cache-Control', 'no-store')
  res.end(JSON.stringify(body))
}

function readJsonBody(req, limit = 4096) {
  return new Promise((resolve, reject) => {
    const chunks = []
    let size = 0
    req.on('data', (chunk) => {
      size += chunk.length
      if (size > limit) {
        reject(new Error('request body too large'))
        req.destroy()
        return
      }
      chunks.push(chunk)
    })
    req.on('end', () => {
      try {
        resolve(JSON.parse(Buffer.concat(chunks).toString('utf8') || '{}'))
      } catch {
        reject(new Error('invalid JSON body'))
      }
    })
    req.on('error', reject)
  })
}

function setupRoutes(ctx) {
  if (!ctx?.webServer?.register) return
  const register = () => {
    const disposeState = ctx.webServer.register({
      kind: 'exact',
      path: '/dsh-cad-kb/install-state',
      handler: (req, res) => {
        if (!validateLocalHost(req)) return sendJson(res, 403, { ok: false, error: 'forbidden host' })
        if (req.method !== 'GET') return sendJson(res, 405, { ok: false, error: 'method not allowed' })
        try {
          return sendJson(res, 200, installState())
        } catch (error) {
          return sendJson(res, 500, { ok: false, error: String(error?.message || error) })
        }
      },
    })
    const disposeChoose = ctx.webServer.register({
      kind: 'exact',
      path: '/dsh-cad-kb/choose',
      handler: async (req, res) => {
        if (!validateLocalHost(req)) return sendJson(res, 403, { ok: false, error: 'forbidden host' })
        if (req.method !== 'POST') return sendJson(res, 405, { ok: false, error: 'method not allowed' })
        if (String(req.headers['x-dsh-cad-kb'] || '') !== '1') {
          return sendJson(res, 403, { ok: false, error: 'forbidden' })
        }
        let body
        try {
          body = await readJsonBody(req)
          if (!body || typeof body.app !== 'boolean') throw new Error('body.app must be boolean')
        } catch (error) {
          return sendJson(res, 400, { ok: false, error: String(error?.message || error) })
        }
        try {
          mkdirSync(stateDir, { recursive: true })
          stageBase()
          if (body.app) {
            await stageAppAsync()
            writeChoice(true, 'client')
            note('app installed by client choice')
          } else {
            writeChoice(false, 'client')
            note('app skipped by client choice')
          }
          return sendJson(res, 200, {
            ok: true,
            message: body.app ? 'app-installed' : 'plugin-only',
            ...installState(),
            appInstalled: appInstalled(),
            shortcutExists: shortcutExists(),
          })
        } catch (error) {
          note(`install choice failed: ${error?.message || error}`)
          return sendJson(res, 500, {
            ok: false,
            error: String(error?.message || error),
            ...installState(),
          })
        }
      },
    })
    return () => {
      try {
        disposeState?.()
      } catch {}
      try {
        disposeChoose?.()
      } catch {}
    }
  }
  if (typeof ctx.effect === 'function') ctx.effect(register, 'dsh-cad-kb: install routes')
  else register()
}

/**
 * Stage the launcher and MCP server into a stable, user-level directory.
 * The MCP row in `cordis.patch.yml` starts
 * `%LOCALAPPDATA%\dsh-cad-kb\bin\run.ps1`, so it never depends on where
 * this package is installed.
 *
 * 应用安装由用户在 DSH 里的选择决定（install-choice.json）：
 * - true：连同桌面搜索应用一起安装并生成桌面快捷方式；
 * - false：只安装插件（MCP + 启动脚本 + 数据），不安装桌面应用；
 * - 没有记录：先不安装应用，由 DSH 对话框卡片询问；老的 v0.4.0 安装自动迁移为 true。
 *
 * 数据：包内 data/ 是分发种子（包含 55 个图集集合 + 分类索引文字规范副本）；
 * 运行时数据在 %LOCALAPPDATA%\dsh-cad-kb\data。
 */
export const apply = (ctx) => {
  note(`apply start pkgDir=${pkgDir}`)
  try {
    mkdirSync(stateDir, { recursive: true })
    stageBase()

    let choice = readChoice()
    if (choice === null && appInstalled()) {
      writeChoice(true, 'legacy')
      choice = true
      note('migrated legacy app install as choice=yes')
    }

    if (choice === true) {
      try {
        stageApp()
        note('desktop app staged and shortcut ensured')
      } catch (error) {
        note(`desktop app staging failed: ${error?.message || error}`)
      }
    } else {
      note(choice === false ? 'desktop app skipped (choice=no)' : 'awaiting desktop app install choice')
    }
  } catch (error) {
    note(`staging failed: ${error?.message || error}`)
    throw error
  }

  setupRoutes(ctx)
  note(`apply done dataDir=${join(stateDir, 'data')} appDir=${join(stateDir, 'app')} choice=${String(readChoice())}`)
}
