import { useState, useEffect, useRef } from 'react'
import { api } from './api'
import { Admin, Login } from './Access'
import Directory from './Directory.jsx'
import Icon from './Icon'
import { Brand } from './Brand'


const empty = []
const date = value => new Date(value).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })

function Modal({ title, close, children, locked }) {
  const ref = useRef()
  useEffect(() => {
    const dialog = ref.current
    dialog.showModal()
    return () => dialog.close()
  }, [])
  return <dialog ref={ref} aria-labelledby="modalTitle" onCancel={e => {
    e.preventDefault()
    if (!locked) close()
  }}>
    <header><h2 id="modalTitle">{title}</h2>
      <button aria-label="Close" disabled={locked} onClick={close}><Icon name="close" /></button>
    </header>
    {children}
  </dialog>
}

function form(file) {
  const body = new FormData()
  body.append('file', file)
  return body
}

export default function App() {
  const [user, setUser] = useState(undefined)
  const [unavailable, setUnavailable] = useState(false)
  const signedOut = user === null
  useEffect(() => {
    if (signedOut) return
    let active = true
    let pending
    const id = api.interceptors.response.use(undefined, err => {
      if (active && err.response?.status === 401) {
        setUnavailable(false)
        setUser(null)
      }
      return Promise.reject(err)
    })
    async function check() {
      if (pending) return
      pending = new AbortController()
      try {
        const result = await api.get('/me', { signal: pending.signal, timeout: 10000 })
        if (active) {
          setUnavailable(false)
          setUser(result.data)
        }
      } catch (err) {
        if (active && err.response?.status !== 401) setUnavailable(true)
      } finally {
        pending = null
      }
    }
    check()
    const timer = setInterval(check, 60000)
    window.addEventListener('focus', check)
    return () => {
      active = false
      api.interceptors.response.eject(id)
      pending?.abort()
      clearInterval(timer)
      window.removeEventListener('focus', check)
    }
  }, [signedOut])
  if (unavailable) return <main className="empty" role="alert">
    Unable to verify your session. <button onClick={() => window.location.reload()}>Retry</button>
  </main>
  if (user === undefined) return <main className="empty">Checking session…</main>
  if (!user) return <Login enter={setUser} />
  return <Dashboard key={user.username + user.role} user={user} leave={() => setUser(null)} />
}

const titles = { profile: 'Your account', accounts: 'Team accounts', schedule: 'Sync schedule', audit: 'Audit history' }

function Dashboard({ user, leave }) {
  const [section, setSection] = useState('')
  const [logoutError, setLogoutError] = useState('')
  const admin = user.role === 'admin'
  const canWrite = admin || user.role === 'operator'
  const input = useRef()
  const [snapshot, setSnapshot] = useState(null)
  const [busy, setBusy] = useState('load')
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [preview, setPreview] = useState(null)
  const [logs, setLogs] = useState(null)
  const [stale, setStale] = useState(false)
  const [syncFailed, setSyncFailed] = useState(false)
  const locked = Boolean(busy)

  useEffect(() => {
    const controller = new AbortController()
    api.get('/get-merged-data', { signal: controller.signal })
      .then(res => { if (!controller.signal.aborted) setSnapshot(res.data) })
      .catch(() => { if (!controller.signal.aborted) setError('Unable to load users. Check your connection and refresh.') })
      .finally(() => { if (!controller.signal.aborted) setBusy('') })
    return () => controller.abort()
  }, [])

  useEffect(() => {
    if (!notice) return
    const timer = setTimeout(() => setNotice(''), 6000)
    return () => clearTimeout(timer)
  }, [notice])

  async function run(action, file) {
    setBusy(action)
    setNotice('')
    setError('')
    let refreshing = false
    try {
      if (action === 'logs') {
        setLogs((await api.get('/logs')).data.logs)
        return
      }
      if (action === 'preview') {
        if (file.size > 5 * 1024 * 1024) {
          setError('Choose a CSV file up to 5 MiB.')
          return
        }
        const result = await api.post('/preview-csv', form(file))
        setPreview({ ...result.data, file })
        return
      }
      if (action === 'sync' || action === 'import') {
        const result = action === 'sync' ? await api.post('/sync-data') :
          await api.post('/upload-csv', form(preview.file))
        setPreview(null)
        setNotice(result.data.message)
      }
      refreshing = true
      setBusy('refresh')
      setSnapshot((await api.get('/get-merged-data')).data)
      setStale(false)
      setSyncFailed(false)
    } catch (err) {
      if (refreshing) setStale(true)
      if (action === 'sync' && err.response?.status === 502) setSyncFailed(true)
      const detail = err.response?.data?.detail
      setError(typeof detail === 'string' ? detail : refreshing ?
        'Refresh failed. Displayed data may be out of date.' : 'Request failed. Check your connection and try again.')
    } finally {
      setBusy('')
    }
  }

  const offline = snapshot?.api_available === false
  const status = syncFailed ? 'Sync unavailable' : stale ? 'Refresh failed' : !snapshot ? (locked ? 'Connecting' : 'Disconnected') :
    offline ? 'Saved data only' : 'API connected'
  const alert = error && <div role="alert" className="alert error">{error}</div>
  const closePreview = () => { setPreview(null); setError('') }

  return <>
    <nav><div className="wrap">
      <Brand />
      <span className={'status ' + (offline || stale || syncFailed || !snapshot ? 'muted' : '')}>{status}</span>
      <button aria-label="Account" className="profile" onClick={() => setSection('profile')}><span>{user.username.slice(0, 2).toUpperCase()}</span><b>{user.username}</b><Icon name="down" size={14} /></button>
    </div></nav>
    <main className="wrap">
      <header>
        <div><h1>User directory<span aria-hidden="true">.</span></h1>
          <div className="stamp"><Icon name="clock" size={15} />
            {snapshot?.last_sync ? 'Last sync · ' + date(snapshot.last_sync) :
              snapshot ? 'No successful sync recorded' : 'Last sync unavailable'}
          </div>
        </div>
        <div className="actions">
          <button title="Refresh" aria-label="Refresh" disabled={locked} onClick={() => run('refresh')}>
            <Icon name="refresh" spin={busy === 'refresh'} /></button>
          {canWrite && <><input ref={input} type="file" hidden accept=".csv" onChange={event => {
            const file = event.target.files[0]
            event.target.value = ''
            if (file) run('preview', file)
          }} />
          <button disabled={locked} onClick={() => input.current.click()}>
            <Icon name="upload" />{busy === 'preview' ? 'Checking…' : 'Upload CSV'}</button>
          <button className="primary" disabled={locked} onClick={() => run('sync')}>
            <Icon name="sync" spin={busy === 'sync'} />{busy === 'sync' ? 'Syncing…' : 'Sync data'}</button></>}
        </div>
      </header>
      {notice && <div className="alert success" role="status">{notice}</div>}
      {snapshot?.warning && <div className="alert warning" role="status">{snapshot.warning}</div>}
      {!preview && alert}
      <Directory data={snapshot?.data ?? empty} loading={busy === 'load'} offline={offline} />
    </main>
    {preview && <Modal title="Preview CSV" locked={locked} close={closePreview}>
      <p>{preview.file.name} · Showing {preview.rows.length} of {preview.total} records</p>
      <div className="sample">{preview.rows.map(row =>
        <div key={row.id}><b>#{row.id} · {row.name}</b><span>{row.email}</span></div>)}</div>
      <p>{preview.inserted} new · {preview.updated} updates · {preview.unchanged} unchanged</p>
      {alert}
      <div className="actions">
        <button disabled={locked} onClick={closePreview}>Cancel</button>
        <button className="primary" disabled={locked} onClick={() => run('import')}>
          {locked ? 'Importing…' : 'Import CSV'}</button>
      </div>
    </Modal>}
    {section && <Modal title={titles[section]} close={() => setSection('')}>
      {section === 'profile' ? <div className="profileMenu">
        <p><b>{user.username}</b> · {user.role}</p>
        {admin && <>
          {['accounts', 'schedule', 'audit'].map(key =>
            <button key={key} onClick={() => setSection(key)}>{titles[key]}</button>)}
          <button disabled={locked} onClick={() => { setSection(''); run('logs') }}>System logs</button>
        </>}
        {logoutError && <div className="alert error" role="alert">{logoutError}</div>}
        <button className="primary" onClick={async () => {
          try {
            await api.post('/logout')
            leave()
          } catch {
            setLogoutError('Could not sign out. Check the connection and retry.')
          }
        }}>Sign out</button>
      </div> : <Admin key={section} username={user.username} section={section} />}
    </Modal>}
    {logs && <Modal title="System logs" close={() => setLogs(null)}>
      {!logs.length && <p>No recent activity.</p>}
      {logs.map((log, i) => <div className="log" key={i}>
        <small>{date(log.timestamp)} · {log.level}</small>{log.message}
      </div>)}
    </Modal>}
  </>
}
