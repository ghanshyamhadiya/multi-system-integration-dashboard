import test from 'node:test'
import assert from 'node:assert/strict'
import { exportCsv, selectRows, sourceAvailable } from './directory.js'

const users = [
  { id: 12, name: 'Zara', email: 'z@sample.org', domain: 'sample.org', source: 'Database' },
  { id: 2, name: 'Ada', email: 'a@example.com', domain: 'example.com', source: 'Both' },
  { id: 3, name: 'Lin', email: 'lin@example.com', domain: 'example.com', source: 'API' },
]
test('numeric sorting keeps the original array intact', () => {
  const sorted = selectRows(users, '', 'All', 'id', false)
  assert.deepEqual(sorted.map(row => row.id), [2, 3, 12])
  assert.equal(users[0].id, 12)
})
test('case-insensitive search combines with exact source and descending order', () => {
  assert.deepEqual(selectRows(users, ' EXAMPLE ', 'API', 'name', false), [users[2]])
  assert.deepEqual(selectRows(users, '2', 'All', 'id', true), [users[0], users[1]])
  assert.deepEqual(selectRows(users, 'ada', 'Database', 'id', false), [])
})
test('CSV quotes commas, newlines and double quotes and neutralizes formulas', () => {
  const csv = exportCsv([{ ...users[0], name: ' =SUM(1,2)\n"test"' }])
  assert.equal(csv, '\uFEFFid,name,email,domain,source\r\n"12","\' =SUM(1,2)\n""test""","z@sample.org","sample.org","Database"')
})

test('outages only offer source filters that can be evaluated locally', () => {
  for (const source of ['API', 'Both']) {
    assert.equal(sourceAvailable(source, true), false)
    assert.equal(sourceAvailable(source, false), true)
  }
  for (const source of ['All', 'Database']) assert.equal(sourceAvailable(source, true), true)
})
