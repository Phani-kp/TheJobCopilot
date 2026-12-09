import { useEffect, useState } from 'react'
import { api } from '../api'
import { useToast } from '../App'
import { Field, PageHeader } from '../components/ui'

const TZS = ['America/New_York', 'America/Chicago', 'America/Denver', 'America/Phoenix', 'America/Los_Angeles', 'America/Anchorage',
  'Pacific/Honolulu', 'America/Toronto', 'Europe/London', 'Europe/Berlin', 'Asia/Kolkata', 'Asia/Singapore', 'Australia/Sydney', 'UTC']

export default function Settings() {
  const notify = useToast()
  const [s, setS] = useState(null)
  useEffect(() => { api.get('/api/settings').then(setS) }, [])
  if (!s) return null
  const set = (k, v) => setS({ ...s, [k]: v })
  const num = (k) => (e) => set(k, Number(e.target.value))

  const save = async () => {
    try { setS(await api.put('/api/settings', s)); notify('Settings saved') } catch (e) { notify(e.message, 'error') }
  }
  const toggleDry = (checked) => {
    if (!checked && !confirm('Switch to LIVE mode? JobPilot will click Submit on real applications.')) return
    set('dry_run', checked)
  }

  return (
    <div>
      <PageHeader title="Settings" subtitle="Changes apply from the next application.">
        <button className="btn-primary" onClick={save}>Save settings</button>
      </PageHeader>

      <div className={`card mb-5 border-2 p-5 ${s.dry_run ? 'border-teal-300' : 'border-rose-300'}`}>
        <label className="flex items-center gap-3">
          <input type="checkbox" className="h-5 w-5" checked={s.dry_run} onChange={(e) => toggleDry(e.target.checked)} />
          <span className="font-semibold">Dry run</span>
          <span className="text-sm text-slate-500">Fill every form and take a screenshot, but never click submit. Turn off to go live.</span>
        </label>
      </div>

      <div className="card mb-5 p-5">
        <h2 className="mb-4 font-semibold">Schedule</h2>
        <div className="grid gap-4 md:grid-cols-4">
          <Field label="Timezone">
            <select className="input" value={s.timezone} onChange={(e) => set('timezone', e.target.value)}>
              {[...new Set([s.timezone, ...TZS])].map((t) => <option key={t}>{t}</option>)}
            </select>
          </Field>
          <Field label="Window start"><input type="time" className="input" value={s.window_start} onChange={(e) => set('window_start', e.target.value)} /></Field>
          <Field label="Window end" hint="No new application starts at/after this time; one in progress finishes cleanly. Set equal to the start (e.g. 09:00–09:00) to run 24 hours."><input type="time" className="input" value={s.window_end} onChange={(e) => set('window_end', e.target.value)} /></Field>
          <Field label="Daily application cap"><input type="number" min="0" className="input" value={s.daily_cap} onChange={num('daily_cap')} /></Field>
          <Field label="Min delay between applications (minutes)"><input type="number" min="0" step="0.5" className="input" value={s.min_delay_seconds / 60} onChange={(e) => set('min_delay_seconds', Math.round(Number(e.target.value) * 60))} /></Field>
          <Field label="Max delay between applications (minutes)"><input type="number" min="0" step="0.5" className="input" value={s.max_delay_seconds / 60} onChange={(e) => set('max_delay_seconds', Math.round(Number(e.target.value) * 60))} /></Field>
          <Field label="Re-run discovery every (minutes)"><input type="number" min="15" className="input" value={s.discovery_interval_minutes} onChange={num('discovery_interval_minutes')} /></Field>
        </div>
      </div>

      <div className="card mb-5 p-5">
        <h2 className="mb-4 font-semibold">Browser & etiquette</h2>
        <div className="space-y-3 text-sm">
          <label className="flex items-center gap-2"><input type="checkbox" checked={!s.headless} onChange={(e) => set('headless', !e.target.checked)} /> Show the browser window (headed mode, for debugging)</label>
          <label className="flex items-center gap-2"><input type="checkbox" checked={s.respect_robots_txt} onChange={(e) => set('respect_robots_txt', e.target.checked)} /> Respect robots.txt (skip pages that disallow automated access)</label>
        </div>
      </div>

      <div className="card p-5">
        <h2 className="mb-3 font-semibold">Sources</h2>
        <div className="flex flex-wrap gap-5 text-sm">
          {Object.keys(s.sources_enabled).map((k) => (
            <label key={k} className="flex items-center gap-2 capitalize">
              <input type="checkbox" checked={!!s.sources_enabled[k]} onChange={(e) => set('sources_enabled', { ...s.sources_enabled, [k]: e.target.checked })} /> {k}
            </label>
          ))}
        </div>
        <p className="mt-2 text-xs text-slate-400">Company boards per source are configured on “Search & Queue”.</p>
      </div>
    </div>
  )
}
