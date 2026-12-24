import { useMemo, useState } from 'react'
import Icon from './Icon'
import { columns, sources, exportCsv, selectRows, sourceAvailable } from './directory.js'

function download(rows) {
  const url = URL.createObjectURL(new Blob([exportCsv(rows)], { type: 'text/csv;charset=utf-8' }))
  const link = document.createElement('a')
  link.href = url
  link.download = 'users-' + new Date().toISOString().slice(0, 10) + '.csv'
  link.click()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}

export default function Directory({ data, loading, offline }) {
  const [query, setQuery] = useState('')
  const [selection, setSource] = useState('All')
  const source = sourceAvailable(selection, offline) ? selection : 'All'
  const [sort, setSort] = useState('id')
  const [desc, setDesc] = useState(false)
  const [size, setSize] = useState(10)
  const [page, setPage] = useState(1)
  const counts = useMemo(() => {
    const result = { All: data.length, API: 0, Database: 0, Both: 0 }
    for (const user of data) result[user.source]++
    return result
  }, [data])
  const rows = useMemo(() => selectRows(data, query, source, sort, desc),
    [data, query, source, sort, desc])
  const pages = Math.max(1, Math.ceil(rows.length / size))
  const current = Math.min(pages, page)
  const start = (current - 1) * size
  const visible = rows.slice(start, start + size)

  function filter(value) {
    setSource(value)
    setPage(1)
  }

  function order(key) {
    setDesc(key === sort && !desc)
    setSort(key)
    setPage(1)
  }

  return <>
    <section className="metrics" aria-label="Filter by source">
      {Object.entries(sources).map(([key, label]) =>
        <button key={key} disabled={!sourceAvailable(key, offline)} className={'metric ' + key} aria-pressed={source === key}
          onClick={() => filter(source === key ? 'All' : key)}>
          <span className="tile"><Icon name={key} size={20} /></span>
          <span>{offline && key === 'Database' ? 'Saved users' : label}
            <strong key={counts[key]}>{loading || !sourceAvailable(key, offline) ? '—' : counts[key].toLocaleString()}</strong>
          </span>
          <svg className="ruler" viewBox="0 0 90 18" aria-hidden="true">{Array.from({ length: 18 }, (_, i) =>
            <path key={i} d={`M${i * 5 + 1} 18l4 -16`} strokeWidth="2" stroke={i < Math.round(18 * counts[key] / Math.max(data.length, 1)) ? "currentColor" : "var(--tick)"} />)}</svg>
        </button>)}
    </section>
    <section className="panel" aria-label="User records" aria-busy={loading}>
      <div className="tools">
        <label className="search"><Icon name="search" size={19} />
          <input type="search" aria-label="Search users" placeholder="Search name, email, domain or ID"
            value={query} onChange={e => { setQuery(e.target.value); setPage(1) }} />
        </label>
        <select aria-label="Filter source" value={source} onChange={e => filter(e.target.value)}>
          {Object.keys(sources).map(key => <option key={key} value={key} disabled={!sourceAvailable(key, offline)}>
            {key === 'All' ? 'All sources' : offline && key === 'Database' ? 'Saved users' : sources[key]}
          </option>)}
        </select>
        <button className="export" disabled={!rows.length} onClick={() => download(rows)}
          title="Export all matching users across pages"><Icon name="export" />Export CSV</button>
      </div>
      <div className="mobileOrder">
        <select aria-label="Sort by" value={sort} onChange={e => order(e.target.value)}>
          {Object.entries(columns).map(([key, label]) => <option key={key} value={key}>Sort by {label}</option>)}
        </select>
        <button onClick={() => order(sort)}><Icon name={desc ? 'down' : 'up'} />{desc ? 'Descending' : 'Ascending'}</button>
      </div>
      <table>
        <thead><tr>{Object.entries(columns).map(([key, label]) =>
          <th key={key} aria-sort={key === sort ? (desc ? 'descending' : 'ascending') : 'none'}>
            <button onClick={() => order(key)}>{label}<Icon size={15}
              name={key !== sort ? 'sort' : desc ? 'down' : 'up'} /></button>
          </th>)}</tr></thead>
        <tbody>{visible.map(user => <tr key={user.id}>
          <td className="id">{user.id}</td>
          <td className="person"><span className="avatar" aria-hidden="true">
            {(user.name || '?').split(/\s+/).slice(0, 2).map(word => word[0]).join('').toUpperCase()}
          </span>{user.name || 'Unnamed'}</td>
          <td className="email">{user.email}</td>
          <td className="domain">{user.domain || '—'}</td>
          <td className="origin"><span className={'badge ' + user.source}><Icon name={user.source} size={14} />{user.source}</span></td>
        </tr>)}</tbody>
      </table>
      {!rows.length && <div className="empty" role="status">
        {loading ? <><Icon name="refresh" spin /> Loading users…</> :
          query || source !== 'All' ? <>No matching users.
            <button onClick={() => { setQuery(''); filter('All') }}>Clear filters</button></> :
            'No records to display.'}
      </div>}
      <footer>
        <span aria-live="polite">{rows.length ? start + 1 : 0}–{start + visible.length} of {rows.length} users</span>
        <label>Rows <select value={size} onChange={e => { setSize(Number(e.target.value)); setPage(1) }}>
          {[10, 25, 50, 100].map(n => <option key={n}>{n}</option>)}
        </select></label>
        <div><button aria-label="Previous page" disabled={current === 1} onClick={() => setPage(current - 1)}><Icon name="prev" /></button>
          {current} / {pages}
          <button aria-label="Next page" disabled={current === pages} onClick={() => setPage(current + 1)}><Icon name="next" /></button>
        </div>
      </footer>
    </section>
  </>
}
