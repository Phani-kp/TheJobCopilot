import { useEffect, useState } from 'react'
import { api, fmtDate } from '../api'
import { PageHeader } from '../components/ui'

export default function Logs() {
  const [rows, setRows] = useState([])
  const [action, setAction] = useState('')
  const load = () => api.get('/api/logs?limit=500').then(setRows)
  useEffect(() => {
    load()
    const t = setInterval(load, 10000)
    return () => clearInterval(t)
  }, [])
  const actions = [...new Set(rows.map((r) => r.action))].sort()
  const shown = action ? rows.filter((r) => r.action === action) : rows
  return (
    <div>
      <PageHeader title="Activity log" subtitle="Every action JobPilot takes (also written to backend/data/logs/jobpilot.log).">
        <select className="input" value={action} onChange={(e) => setAction(e.target.value)}>
          <option value="">All actions</option>
          {actions.map((a) => <option key={a}>{a}</option>)}
        </select>
      </PageHeader>
      <div className="card overflow-x-auto">
        <table className="w-full">
          <thead className="bg-slate-50"><tr><th className="th">Time</th><th className="th">Job</th><th className="th">Action</th><th className="th">Message</th><th className="th">Details</th></tr></thead>
          <tbody>
            {shown.map((r) => (
              <tr key={r.id} className={`border-t border-slate-100 ${r.level === 'WARNING' ? 'bg-amber-50' : r.level === 'ERROR' ? 'bg-rose-50' : ''}`}>
                <td className="td whitespace-nowrap text-xs text-slate-500">{fmtDate(r.ts)}</td>
                <td className="td text-xs">{r.job_id ?? ''}</td>
                <td className="td text-xs font-medium">{r.action}</td>
                <td className="td text-xs">{r.message}</td>
                <td className="td max-w-md truncate text-xs text-slate-400" title={JSON.stringify(r.details)}>{r.details && Object.keys(r.details).length ? JSON.stringify(r.details) : ''}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}
