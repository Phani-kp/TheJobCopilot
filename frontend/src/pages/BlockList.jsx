import { useEffect, useState } from 'react'
import { api } from '../api'
import { useToast } from '../App'
import { Field, ListInput, Modal, PageHeader } from '../components/ui'

const EMPTY = { name: '', aliases: [], domains: [], match_mode: 'word', enabled: true, notes: '' }

export default function BlockList() {
  const notify = useToast()
  const [rows, setRows] = useState([])
  const [edit, setEdit] = useState(null)
  const [test, setTest] = useState({ company: '', url: '' })
  const [testResult, setTestResult] = useState(null)
  const load = () => api.get('/api/blocklist').then(setRows)
  useEffect(() => { load() }, [])

  const save = async () => {
    try {
      if (edit.id) await api.put(`/api/blocklist/${edit.id}`, edit)
      else await api.post('/api/blocklist', edit)
      notify('Block list saved — queued jobs re-checked'); setEdit(null); load()
    } catch (e) { notify(e.message, 'error') }
  }
  const del = async (r) => {
    if (!confirm(`Remove ${r.name} from the block list? JobPilot may then apply to them.`)) return
    await api.del(`/api/blocklist/${r.id}`); load()
  }
  const runTest = async () => setTestResult(await api.post('/api/blocklist/test', test))

  return (
    <div>
      <PageHeader title="Block List" subtitle="JobPilot never applies to these companies. Checked when a job is found, before opening it, and again right before submit.">
        <button className="btn-primary" onClick={() => setEdit({ ...EMPTY })}>+ Add company</button>
      </PageHeader>

      <div className="card mb-6 p-5">
        <h2 className="mb-3 font-semibold">Test a company or URL</h2>
        <div className="grid gap-2 md:grid-cols-[1fr_1fr_auto]">
          <input className="input" placeholder="Company name, e.g. Amazon Web Services, Inc." value={test.company} onChange={(e) => setTest({ ...test, company: e.target.value })} />
          <input className="input" placeholder="Job URL (optional)" value={test.url} onChange={(e) => setTest({ ...test, url: e.target.value })} />
          <button className="btn-secondary" onClick={runTest}>Check</button>
        </div>
        {testResult && (
          <div className={`mt-3 text-sm ${testResult.blocked ? 'text-rose-700' : 'text-emerald-700'}`}>
            {testResult.blocked ? `⛔ Blocked — ${testResult.reason}` : '✓ Not blocked'}
          </div>
        )}
      </div>

      <div className="card overflow-x-auto">
        <table className="w-full">
          <thead className="bg-slate-50"><tr><th className="th">Company</th><th className="th">Aliases / brands</th><th className="th">Domains</th><th className="th">Mode</th><th className="th">On</th><th className="th"></th></tr></thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.id} className="border-t border-slate-100">
                <td className="td font-medium">{r.name}</td>
                <td className="td text-xs">{r.aliases.join(', ')}</td>
                <td className="td text-xs text-slate-500">{r.domains.join(', ')}</td>
                <td className="td text-xs">{r.match_mode}</td>
                <td className="td">{r.enabled ? '✓' : '—'}</td>
                <td className="td whitespace-nowrap text-right">
                  <button className="text-xs text-indigo-600 hover:underline" onClick={() => setEdit({ ...r })}>edit</button>{' · '}
                  <button className="text-xs text-rose-600 hover:underline" onClick={() => del(r)}>remove</button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div className="mt-4 text-xs text-slate-500">
        <b>Matching:</b> names are normalized (lowercase, punctuation and suffixes like Inc/LLC/Corp/Ltd removed).
        <b> exact</b> — company must equal the name or an alias. <b>word</b> — also blocks companies containing the primary name as whole words
        (“Google Cloud”), never partial words (“Amazonas Consulting” is allowed). Aliases are always exact. Domains match the domain and its subdomains;
        ATS board slugs (boards.greenhouse.io/<i>slug</i>) are checked too.
      </div>

      <Modal open={!!edit} onClose={() => setEdit(null)} title={edit?.id ? `Edit ${edit.name}` : 'Add blocked company'}>
        {edit && (
          <div className="space-y-4">
            <Field label="Company name"><input className="input" value={edit.name} onChange={(e) => setEdit({ ...edit, name: e.target.value })} /></Field>
            <Field label="Aliases, subsidiaries, brands (comma separated)"><ListInput value={edit.aliases} onChange={(v) => setEdit({ ...edit, aliases: v })} rows={3} /></Field>
            <Field label="Domains (comma separated)"><ListInput value={edit.domains} onChange={(v) => setEdit({ ...edit, domains: v })} rows={2} placeholder="example.com, careers.example.com" /></Field>
            <div className="flex gap-6">
              <Field label="Match mode">
                <select className="input" value={edit.match_mode} onChange={(e) => setEdit({ ...edit, match_mode: e.target.value })}>
                  <option value="word">word (name + divisions)</option><option value="exact">exact (names/aliases only)</option>
                </select>
              </Field>
              <label className="mt-6 flex items-center gap-2 text-sm"><input type="checkbox" checked={edit.enabled} onChange={(e) => setEdit({ ...edit, enabled: e.target.checked })} /> Enabled</label>
            </div>
            <div className="flex justify-end gap-2"><button className="btn-secondary" onClick={() => setEdit(null)}>Cancel</button><button className="btn-primary" disabled={!edit.name.trim()} onClick={save}>Save</button></div>
          </div>
        )}
      </Modal>
    </div>
  )
}
