export const columns = { id: 'ID', name: 'Name', email: 'Email', domain: 'Domain', source: 'Source' }
export const sources = { All: 'Total users', API: 'API only', Database: 'Database only', Both: 'Both sources' }
const collator = new Intl.Collator(undefined, { numeric: true, sensitivity: 'base' })

export function sourceAvailable(source, offline) {
  return !offline || source === 'All' || source === 'Database'
}

export function selectRows(rows, query, source, key, descending) {
  const term = query.trim().toLowerCase()
  return rows.filter(row =>
    (source === 'All' || row.source === source) &&
    ['id', 'name', 'email', 'domain'].some(field =>
      String(row[field] ?? '').toLowerCase().includes(term))
  ).sort((a, b) => (descending ? -1 : 1) *
    (collator.compare(a[key] ?? '', b[key] ?? '') || a.id - b.id))
}

function quote(value) {
  const text = String(value ?? '')
  const safe = /^\s*[=+@-]/.test(text) ? "'" + text : text
  return '"' + safe.replaceAll('"', '""') + '"'
}

export function exportCsv(rows) {
  const keys = Object.keys(columns)
  return '\uFEFF' + [keys.join(','), ...rows.map(row =>
    keys.map(key => quote(row[key])).join(','))
  ].join('\r\n')
}
