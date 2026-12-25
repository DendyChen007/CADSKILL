window.__ModuleLoader__.load({
  id: 'dsh-cad-kb',
  factory: (require) => {
    const module = { exports: {} }
    const exports = module.exports
    const React = require('react')
    const h = React.createElement

    const colors = {
      text: 'var(--dsw-alias-label-secondary, #5b6068)',
      primary: 'var(--dsw-alias-label-primary, #1f2328)',
      bg: 'var(--dsw-specific-menu, #ffffff)',
      border: 'var(--dsw-alias-border-l1, rgba(0,0,0,0.10))',
      accent: 'var(--dsw-alias-state-business-primary, #4d6bfe)',
      danger: 'var(--dsw-alias-label-danger, #c9353f)',
    }

    function pillButton(primary) {
      return {
        border: primary ? 'none' : '1px solid ' + colors.border,
        background: primary ? colors.accent : 'transparent',
        color: primary ? '#fff' : colors.primary,
        borderRadius: '999px',
        padding: '3px 12px',
        fontSize: '12px',
        lineHeight: '18px',
        cursor: 'pointer',
        flex: 'none',
      }
    }

    // One small card above the conversation composer. It asks once whether to
    // install the desktop app, then reports the result once for this version.
    function InstallCard() {
      const [state, setState] = React.useState(null)
      const [busy, setBusy] = React.useState(false)
      const [error, setError] = React.useState('')
      const [dismissed, setDismissed] = React.useState(false)

      React.useEffect(() => {
        let alive = true
        fetch('/dsh-cad-kb/install-state', { cache: 'no-store' })
          .then((res) => res.json())
          .then((data) => {
            if (alive) setState(data)
          })
          .catch((err) => {
            if (alive) setError(String((err && err.message) || err))
          })
        return () => {
          alive = false
        }
      }, [])

      const storageKey = state && state.ok ? 'dsh-cad-kb-install-notice:' + state.version + ':' + String(state.choice) : ''

      React.useEffect(() => {
        if (!storageKey || state.choice === null) return
        try {
          if (window.localStorage.getItem(storageKey) === '1') setDismissed(true)
        } catch {}
      }, [storageKey])

      if (!state || !state.ok || dismissed) return null

      async function choose(app) {
        setBusy(true)
        setError('')
        try {
          const res = await fetch('/dsh-cad-kb/choose', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', 'X-DSH-CAD-KB': '1' },
            body: JSON.stringify({ app }),
          })
          const data = await res.json()
          if (!data.ok) {
            setError(data.error || '安装失败，请稍后重试。')
            if (typeof data.version === 'string') setState(data)
            return
          }
          setState(data)
        } catch (err) {
          setError(String((err && err.message) || err))
        } finally {
          setBusy(false)
        }
      }

      function dismiss() {
        try {
          if (storageKey) window.localStorage.setItem(storageKey, '1')
        } catch {}
        setDismissed(true)
      }

      let message = ''
      let actions = []

      if (state.choice === null) {
        message = '是否安装桌面规范图集快捷搜索应用？'
        actions = [
          h('button', { key: 'yes', style: pillButton(true), disabled: busy, onClick: () => choose(true) }, busy ? '安装中…' : '是，安装'),
          h('button', { key: 'no', style: pillButton(false), disabled: busy, onClick: () => choose(false) }, '否，只装插件'),
        ]
      } else if (state.choice === true && state.appInstalled && state.shortcutExists) {
        message = '规范图集搜索程序已安装并生成桌面快捷方式'
        actions = [h('button', { key: 'ok', style: pillButton(false), onClick: dismiss }, '知道了')]
      } else if (state.choice === true) {
        message = '桌面规范图集搜索应用尚未安装完成'
        actions = [
          h('button', { key: 'retry', style: pillButton(true), disabled: busy, onClick: () => choose(true) }, busy ? '安装中…' : '重新安装'),
          h('button', { key: 'skip', style: pillButton(false), disabled: busy, onClick: () => choose(false) }, '暂不安装'),
          h('button', { key: 'close', style: pillButton(false), disabled: busy, onClick: dismiss }, '关闭提示'),
        ]
      } else {
        message = '已仅安装规范图集插件（未安装桌面应用）'
        actions = [h('button', { key: 'ok', style: pillButton(false), onClick: dismiss }, '知道了')]
      }

      return h(
        'div',
        {
          style: {
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            flexWrap: 'wrap',
            gap: '8px',
            maxWidth: '100%',
            boxSizing: 'border-box',
            padding: '6px 12px',
            borderRadius: '12px',
            border: '1px solid ' + colors.border,
            background: colors.bg,
            color: colors.text,
            fontSize: '13px',
            lineHeight: '20px',
          },
        },
        h('span', { style: { color: colors.primary, fontWeight: 500 } }, message),
        h('span', { style: { display: 'inline-flex', alignItems: 'center', gap: '8px' } }, actions),
        error
          ? h('span', { style: { flexBasis: '100%', color: colors.danger, fontSize: '12px', textAlign: 'center' } }, error)
          : null,
      )
    }

    const inject = ['slots']
    function apply(ctx) {
      ctx.slots.inject('conversation.composer.dock', () =>
        ctx.slots.register(
          { name: 'conversation.composer.dock', id: 'dsh-cad-kb-install', order: 90 },
          InstallCard,
        ),
      )
    }

    exports.apply = apply
    exports.inject = inject
    return module.exports
  },
})
