import { useEffect, useState, useCallback } from 'react'
import { createRoot } from 'react-dom/client'
import './style.css'

const session = () => JSON.parse(sessionStorage.getItem('s') || 'null')
const go = p => { history.pushState({}, '', p); dispatchEvent(new Event('popstate')) }
const leave = () => { sessionStorage.removeItem('s'); go('/login') }

async function api(path, body, method = body ? 'POST' : 'GET') {
  const r = await fetch('/api' + path, { method, body: body && JSON.stringify(body),
    headers: { 'Content-Type': 'application/json', Authorization: 'Bearer ' + (session()?.token || '') } })
  const d = await r.json().catch(() => ({}))
  if (r.status === 401 && path !== '/login') leave()
  if (!r.ok) throw Error(typeof d.detail === 'string' ? d.detail : 'Request failed. Check your input.')
  return d
}

const NAV = { customer: ['Overview', 'Pay', 'Transactions'], merchant: ['Overview', 'Payments', 'Settlements'],
  admin: ['Overview', 'Transactions', 'Settlements', 'Ledger', 'Reconciliation', 'Accounts'] }

function Table({ rows, hide = [], actions, paginate = true }) {
  const [q, setQ] = useState(''), [st, setSt] = useState(''), [page, setPage] = useState(1)
  const keys = Object.keys(rows[0] || {}).filter(k => !['id', ...hide].includes(k))
  const shown = rows.filter(r => (!st || r.status === st) && JSON.stringify(r).toLowerCase().includes(q.toLowerCase()))
  const size = 10
  const pages = Math.max(1, Math.ceil(shown.length / size))
  const current = Math.min(page, pages)
  const visible = shown.slice((current - 1) * size, current * size)

  return <section>
    <div className="filters">
      <input aria-label="Search" placeholder="Search" value={q} onChange={e => { setQ(e.target.value); setPage(1) }} />
      {rows[0]?.ref && <select aria-label="Status" value={st} onChange={e => { setSt(e.target.value); setPage(1) }}>
        <option value="">All statuses</option>
        {['PROVIDER_PENDING', 'LEDGER_POSTED', 'FAILED'].map(s => <option key={s}>{s}</option>)}
      </select>}
    </div>
    {!shown.length ? <p className="empty">Nothing to show yet.</p> : <div className="scroll"><table>
      <thead><tr>{keys.map(k => <th key={k}>{k}</th>)}{actions && <th>action</th>}</tr></thead>
      <tbody>{visible.map((r, i) => <tr key={r.ref || r.id || r.entry || r.identifier || r.reference || i}>
        {keys.map(k => <td key={k}>
          {k === 'status' ? <b className={'tag ' + r[k]}>{r[k]}</b> : k === 'date' ? new Date(r[k]).toLocaleString() : r[k]}
        </td>)}
        {actions && <td>{actions(r)}</td>}
      </tr>)}</tbody>
    </table></div>}
        {paginate && shown.length > 0 && <div className="filters" style={{ justifyContent: 'flex-end', alignItems: 'center' }}>
      <span>{(current - 1) * size + 1} to {Math.min(current * size, shown.length)} of {shown.length} items</span>
      <button type="button" aria-label="Previous page" disabled={current === 1} onClick={() => setPage(current - 1)}>&lt;</button>
      <button type="button" aria-label="Next page" disabled={current === pages} onClick={() => setPage(current + 1)}>&gt;</button>
    </div>}
  </section>
}

function PayForm({ d, run, busy }) {
  const blank = () => ({ merchant_id: '', amount: '', category: '', request_id: crypto.randomUUID() })
  const [f, setF] = useState(blank)
  const set = k => e => setF({ ...f, [k]: e.target.value, request_id: crypto.randomUUID() })
  const submit = async e => { e.preventDefault()
    const name = d.merchants.find(m => m.id == f.merchant_id)?.name
    if (!confirm(`Pay ${f.amount} LRD to ${name} for ${f.category}?`)) return
    if (await run('/customer/payments', f, 'Payment submitted. Awaiting processing.')) setF(blank()) }
  return <form className="panel" onSubmit={submit}>
    <label>Merchant<select required value={f.merchant_id} onChange={set('merchant_id')}><option value="">Choose</option>{d.merchants.map(m => <option key={m.id} value={m.id}>{m.name}</option>)}</select></label>
    <label>Amount (LRD)<input required type="number" min="0.01" step="0.01" value={f.amount} onChange={set('amount')} /></label>
    <label>Category<select required value={f.category} onChange={set('category')}><option value="">Choose</option>{d.categories.map(c => <option key={c}>{c}</option>)}</select></label>
    <p>Method: Simulated payment</p><button disabled={busy}>{busy ? 'Sending…' : 'Review payment'}</button></form>
}

function Portal({ role }) {
  const [d, setD] = useState(), [tab, setTab] = useState('Overview'), [msg, setMsg] = useState(''), [busy, setBusy] = useState(false)
  const load = useCallback(() => api('/' + role).then(setD).catch(e => setMsg(e.message)), [role])
  useEffect(() => { load(); const t = setInterval(load, 5000); return () => clearInterval(t) }, [load])
  const run = async (path, body, ok) => { setBusy(true); setMsg('')
    try { const r = await api(path, body, 'POST'); setMsg(r.statuses ? 'Reconciliation: ' + r.statuses.join(', ') : ok); await load(); return true }
    catch (e) { setMsg(e.message) } finally { setBusy(false) } }
  const act = (t, a) => confirm(`Simulate ${a} for ${t.ref}?`) && run(`/admin/transactions/${t.id}/${a}`, null, `${t.ref} processed`)
  const actions = role === 'admin' ? t => t.status === 'PROVIDER_PENDING' && <span className="filters">
    <button disabled={busy} onClick={() => act(t, 'success')}>Success</button><button className="bad" disabled={busy} onClick={() => act(t, 'fail')}>Fail</button></span> : null
  if (!d) return <p className="empty">{msg || 'Loading…'}</p>
  const max = Math.max(1, d.cards.Transactions)
  return <div className={'shell ' + role}>
    <nav><strong>{role} portal</strong>{NAV[role].map(n => <button key={n} aria-current={tab === n} onClick={() => { setTab(n); setMsg('') }}>{n}</button>)}
      <button onClick={async () => { await api('/logout', null, 'POST').catch(() => {}); leave() }}>Log out</button></nav>
    <main><h1>{tab}</h1><p>{d.name}, {d.account}{d.wallet_id && `, ${d.wallet_id}`}{d.pos && `, POS ${d.pos}`}</p>
      {msg && <p role="status" className="note">{msg}</p>}
      {tab === 'Overview' && <>
        <div className="cards">{Object.entries(d.cards).map(([k, v]) => <div key={k}><span>{k}</span><b>{v}</b></div>)}</div>
        {role === 'admin' && ['Successful', 'Pending', 'Failed'].map(k => <label key={k}>{k}<meter max={max} value={d.cards[k]} /></label>)}
        {role === 'merchant' && <p>Payment categories: {d.categories.join(', ')}</p>}
        <h2>Recent transactions</h2><Table rows={d.transactions.slice(0, 5)} paginate={false} hide={role === 'customer' ? ['customer', 'settlement'] : []} /></>}      {tab === 'Pay' && <PayForm d={d} run={run} busy={busy} />}
      {['Transactions', 'Payments'].includes(tab) && <Table rows={d.transactions} actions={actions} hide={role === 'customer' ? ['customer', 'settlement'] : []} />}
      {tab === 'Settlements' && <>{role === 'admin' ? <button disabled={busy} onClick={() => confirm('Settle all eligible payments?') && run('/admin/settlements', null, 'Settlement batch created (simulated)')}>Create settlement batch</button>
        : <p>Payable: {d.cards['Payable (LRD)']} LRD</p>}<Table rows={d.settlements} /></>}
      {tab === 'Ledger' && <><p><b className={'tag ' + d.ledger_status}>{d.ledger_status}</b></p><Table rows={d.ledger.map(({ id, ...r }) => ({ entry: id, ...r }))} /></>}
      {tab === 'Reconciliation' && <><button disabled={busy} onClick={() => run('/admin/reconciliations')}>Run reconciliation</button><Table rows={d.reconciliations} /></>}
      {tab === 'Accounts' && <Table rows={d.people} />}
    </main></div>
}

function Login() {
  const [f, setF] = useState({ identifier: '', password: '' }), [err, setErr] = useState(''), [busy, setBusy] = useState(false)
  const submit = async e => { e.preventDefault(); setBusy(true)
    try { const s = await api('/login', f); sessionStorage.setItem('s', JSON.stringify(s)); go(`/${s.role}/dashboard`) }
    catch (x) { setErr(x.message) } finally { setBusy(false) } }
  return <form className="panel login" onSubmit={submit}><h1>Wallet Simulator</h1>
    <label>Mobile, merchant ID or username<input required value={f.identifier} onChange={e => setF({ ...f, identifier: e.target.value })} /></label>
    <label>PIN or password<input required type="password" value={f.password} onChange={e => setF({ ...f, password: e.target.value })} /></label>
    {err && <p role="alert" className="note">{err}</p>}<button disabled={busy}>{busy ? 'Logging in…' : 'Log in'}</button></form>
}

function App() {
  const [path, setPath] = useState(location.pathname)
  useEffect(() => { const f = () => setPath(location.pathname); addEventListener('popstate', f); return () => removeEventListener('popstate', f) }, [])
  const s = session(), role = path.split('/')[1]
  useEffect(() => { if (!s) { if (path !== '/login') go('/login') } else if (path !== `/${s.role}/dashboard` && !NAV[role]) go(`/${s.role}/dashboard`) })
  if (!s) return <Login />
  if (!NAV[role]) return null
  if (role !== s.role) return <p className="empty">Access denied. <a href={`/${s.role}/dashboard`}>Go to your dashboard</a></p>
  return <Portal key={role} role={role} />
}
createRoot(document.getElementById('root')).render(<App />)
