import { useEffect, useState } from 'react'
import { api, message } from './api'
import { Brand, Orbit } from './Brand'

const local = seconds => new Date(seconds * 1000).toLocaleString()

export function Login({ enter }) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  async function login(event) {
    event.preventDefault()
    setBusy(true)
    try {
      const body = Object.fromEntries(new FormData(event.currentTarget))
      enter((await api.post('/login', body)).data)
    } catch (err) {
      setError(message(err))
    } finally {
      setBusy(false)
    }
  }
  return <main className="signin">
    <aside><Brand /><Orbit /><div className="posterText">One directory<span>.</span><br />Every source<span>.</span></div></aside>
    <form className="panel" onSubmit={login}>
      <Brand />
      <div><h1>Sign in<span>.</span></h1><p>Use your workspace account to continue.</p></div>
      <label>Username<input required name="username" placeholder="Your username" autoComplete="username" maxLength={40} /></label>
      <label>Password<input required name="password" placeholder="Your password" type="password" autoComplete="current-password" maxLength={256} /></label>
      {error && <div className="alert error" role="alert">{error}</div>}
      <button className="primary" disabled={busy}>{busy ? 'Signing in…' : 'Sign in'}</button>
    </form>
  </main>
}

function Role({ value = 'viewer' }) {
  return <select aria-label="Role" name="role" defaultValue={value}>
    <option value="viewer">Viewer</option>
    <option value="operator">Operator</option>
    <option value="admin">Admin</option>
  </select>
}

function Accounts({ users, username, save, busy }) {
  return <>
    <h3>Create an account</h3>
    <form onSubmit={e => save(e, '/accounts')}>
      <label>Username<input name="username" required pattern="[a-zA-Z0-9._\x2D]{3,40}" autoComplete="off" /></label>
      <label>Password · at least 15 characters<input name="password" type="password" minLength={15} maxLength={256} required autoComplete="new-password" /></label>
      <Role />
      <button disabled={busy} className="primary">Create account</button>
    </form>
    <h3>Team access</h3>
    <p>Viewers can read and export. Operators can also import and sync. Admins manage access, schedules and history.</p>
    {users.map(user => user.username === username ?
      <p key={username}>{username} · Admin (you)</p> :
      <form className="member" key={user.username} onSubmit={e => save(e, '/accounts/' + user.username)}>
        <b>{user.username}</b>
        <Role value={user.role} />
        <label><input type="checkbox" defaultChecked={user.enabled} name="enabled" />Enabled</label>
        <button disabled={busy}>Save access</button>
      </form>)}
  </>
}

export function Admin({ section, username }) {
  const endpoint = '/' + section
  const [data, setData] = useState(null)
  const [busy, setBusy] = useState(false)
  const [notice, setNotice] = useState('')
  const [error, setError] = useState('')
  useEffect(() => {
    const controller = new AbortController()
    api.get(endpoint, { signal: controller.signal }).then(res => setData(res.data))
      .catch(err => { if (!controller.signal.aborted) setError(message(err)) })
    return () => controller.abort()
  }, [endpoint])

  async function save(event, path) {
    event.preventDefault()
    const form = event.currentTarget
    const body = Object.fromEntries(new FormData(form))
    if (path.startsWith('/accounts/')) body.enabled = Boolean(body.enabled)
    if (path === '/schedule') body.minutes = Number(body.minutes)
    setBusy(true)
    setNotice('')
    setError('')
    try {
      const response = await api.post(path, body)
      if (path === '/accounts') form.reset()
      if (path === '/schedule') setData(response.data)
      else setData((await api.get('/accounts')).data)
      setNotice(path === '/schedule' ? 'Schedule saved.' : 'Account saved.')
    } catch (err) {
      setError(message(err))
    } finally {
      setBusy(false)
    }
  }

  async function older() {
    setBusy(true)
    setError('')
    try {
      const result = await api.get('/audit', { params: { before: data.events.at(-1).id } })
      setData({ events: [...data.events, ...result.data.events], more: result.data.more })
    } catch (err) {
      setError(message(err))
    } finally {
      setBusy(false)
    }
  }

  return <section className="admin">
    {error && <div className="alert error" role="alert">{error}</div>}
    {notice && <div className="alert success" role="status">{notice}</div>}
    {!data && !error && <p>Loading…</p>}
    {data && section === 'accounts' && <Accounts users={data} username={username} save={save} busy={busy} />}
    {data && section === 'schedule' && <>
      <p>{data.running ? 'A sync is running. ' : ''}
        {data.next_run ? 'Next run · ' + local(data.next_run) : 'Automatic sync is off.'}</p>
      <form onSubmit={e => save(e, endpoint)}>
        <label>Interval in minutes<input name="minutes" type="number" min="0" max="10080" required defaultValue={data.minutes} /></label>
        <small>Use 0 to disable or 1–10,080 minutes between runs. Saving restarts the timer. The backend must be running.</small>
        <button disabled={busy} className="primary">Save schedule</button>
      </form>
    </>}
    {data && section === 'audit' && <>
      {data.events.map(event => <div key={event.id} className="log">
        <small>{local(event.timestamp)} · {event.actor}</small>
        <strong>{event.action} · {event.outcome}</strong>
        {event.detail}
      </div>)}
      {data.more && <button disabled={busy} onClick={older}>Load older events</button>}
    </>}
  </section>
}
