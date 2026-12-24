import { useState, useEffect, useRef } from 'react'
import axios from 'axios'
import Directory from './Directory.jsx'
import Icon from './Icon'

const api = axios.create({ baseURL: import.meta.env.VITE_API_URL || 'http://localhost:8000' })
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
  const input = useRef()
  const [snapshot, setSnapshot] = useState(null)
  const [busy, setBusy] = useState('load')
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [preview, setPreview] = useState(null)
  const [logs, setLogs] = useState(null)
  const [stale, setStale] = useState(false)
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
    } catch (err) {
      if (refreshing) setStale(true)
      const detail = err.response?.data?.detail
      setError(typeof detail === 'string' ? detail : refreshing ?
        'Refresh failed. Displayed data may be out of date.' : 'Request failed. Check your connection and try again.')
    } finally {
      setBusy('')
    }
  }

  const offline = snapshot?.api_available === false
  const status = stale ? 'Refresh failed' : !snapshot ? (locked ? 'Connecting' : 'Disconnected') :
    offline ? 'Saved data only' : 'API connected'
  const alert = error && <div role="alert" className="alert error">{error}</div>
  const closePreview = () => { setPreview(null); setError('') }

  return <>
    <nav><div className="wrap">
      <span className="brand"><Icon name="layers" size={27} />Integration Hub</span>
      <span className={'status ' + (offline || stale || !snapshot ? 'muted' : '')}>{status}</span>
      <button disabled={locked} onClick={() => run('logs')}><Icon name="logs" />System logs</button>
    </div></nav>
    <main className="wrap">
      <header>
        <div><h1>User directory</h1>
          <div className="stamp"><Icon name="clock" size={15} />
            {snapshot?.last_sync ? 'Last sync · ' + date(snapshot.last_sync) :
              snapshot ? 'No successful sync recorded' : 'Last sync unavailable'}
          </div>
        </div>
        <div className="actions">
          <button title="Refresh" aria-label="Refresh" disabled={locked} onClick={() => run('refresh')}>
            <Icon name="refresh" spin={busy === 'refresh'} /></button>
          <input ref={input} type="file" hidden accept=".csv" onChange={event => {
            const file = event.target.files[0]
            event.target.value = ''
            if (file) run('preview', file)
          }} />
          <button disabled={locked} onClick={() => input.current.click()}>
            <Icon name="upload" />{busy === 'preview' ? 'Checking…' : 'Upload CSV'}</button>
          <button className="primary" disabled={locked} onClick={() => run('sync')}>
            <Icon name="sync" spin={busy === 'sync'} />{busy === 'sync' ? 'Syncing…' : 'Sync data'}</button>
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
    {logs && <Modal title="System logs" close={() => setLogs(null)}>
      {!logs.length && <p>No recent activity.</p>}
      {logs.map((log, i) => <div className="log" key={i}>
        <small>{date(log.timestamp)} · {log.level}</small>{log.message}
      </div>)}
    </Modal>}
  </>
}
