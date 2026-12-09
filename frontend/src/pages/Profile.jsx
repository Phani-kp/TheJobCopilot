import { useEffect, useState } from 'react'
import { api } from '../api'
import { useToast } from '../App'
import { Field, PageHeader, YesNo } from '../components/ui'

const PREFER = 'I prefer not to answer'
const EEO = {
  eeo_gender: ['Gender', [PREFER, 'Male', 'Female', 'Non-binary']],
  eeo_race: ['Race / ethnicity', [PREFER, 'Hispanic or Latino', 'White', 'Black or African American', 'Asian', 'Native Hawaiian or Other Pacific Islander', 'American Indian or Alaska Native', 'Two or More Races']],
  eeo_veteran: ['Veteran status', [PREFER, 'I am not a protected veteran', 'I identify as one or more of the classifications of protected veteran']],
  eeo_disability: ['Disability', [PREFER, 'No, I do not have a disability', 'Yes, I have a disability (or previously had a disability)']],
}

function Section({ title, children, cols = 3 }) {
  return (
    <div className="card mb-5 p-5">
      <h2 className="mb-4 font-semibold">{title}</h2>
      <div className={`grid gap-4 ${{ 2: 'md:grid-cols-2', 3: 'md:grid-cols-3', 4: 'md:grid-cols-4' }[cols]}`}>{children}</div>
    </div>
  )
}

function QABank() {
  const notify = useToast()
  const [items, setItems] = useState([])
  const [draft, setDraft] = useState({ pattern: '', answer: '', match_type: 'contains' })
  const [editing, setEditing] = useState(null)
  const load = () => api.get('/api/qa').then(setItems)
  useEffect(() => { load() }, [])
  const save = async (item) => {
    try {
      if (item.id) await api.put(`/api/qa/${item.id}`, item)
      else await api.post('/api/qa', item)
      setDraft({ pattern: '', answer: '', match_type: 'contains' }); setEditing(null); load()
    } catch (e) { notify(e.message, 'error') }
  }
  const del = async (id) => { await api.del(`/api/qa/${id}`); load() }
  return (
    <div className="card p-5">
      <h2 className="font-semibold">Custom Q&A bank</h2>
      <p className="mb-4 text-sm text-slate-500">
        Question pattern → your answer. <b>contains</b>: the phrase appears in the question · <b>exact</b>: whole question matches ·
        <b> regex</b>: Python regular expression. Your answers win over profile values when both match.
      </p>
      <div className="mb-4 grid gap-2 md:grid-cols-[2fr_2fr_120px_auto]">
        <input className="input" placeholder="Question pattern, e.g. how did you hear about" value={draft.pattern} onChange={(e) => setDraft({ ...draft, pattern: e.target.value })} />
        <input className="input" placeholder="Your answer" value={draft.answer} onChange={(e) => setDraft({ ...draft, answer: e.target.value })} />
        <select className="input" value={draft.match_type} onChange={(e) => setDraft({ ...draft, match_type: e.target.value })}>
          <option>contains</option><option>exact</option><option>regex</option>
        </select>
        <button className="btn-primary" disabled={!draft.pattern || !draft.answer} onClick={() => save(draft)}>Add</button>
      </div>
      <table className="w-full">
        <thead><tr><th className="th">Pattern</th><th className="th">Answer</th><th className="th">Match</th><th className="th">Source</th><th className="th"></th></tr></thead>
        <tbody>
          {items.map((q) => editing?.id === q.id ? (
            <tr key={q.id} className="border-t border-slate-100">
              <td className="td"><input className="input" value={editing.pattern} onChange={(e) => setEditing({ ...editing, pattern: e.target.value })} /></td>
              <td className="td"><textarea className="input" rows={2} value={editing.answer} onChange={(e) => setEditing({ ...editing, answer: e.target.value })} /></td>
              <td className="td"><select className="input" value={editing.match_type} onChange={(e) => setEditing({ ...editing, match_type: e.target.value })}><option>contains</option><option>exact</option><option>regex</option></select></td>
              <td className="td"></td>
              <td className="td whitespace-nowrap"><button className="btn-primary" onClick={() => save(editing)}>Save</button> <button className="btn-secondary" onClick={() => setEditing(null)}>Cancel</button></td>
            </tr>
          ) : (
            <tr key={q.id} className="border-t border-slate-100">
              <td className="td">{q.pattern}</td>
              <td className="td">{q.answer}</td>
              <td className="td text-xs text-slate-500">{q.match_type}</td>
              <td className="td text-xs text-slate-400">{q.source}</td>
              <td className="td whitespace-nowrap text-right">
                <button className="text-xs text-indigo-600 hover:underline" onClick={() => setEditing(q)}>edit</button>{' · '}
                <button className="text-xs text-rose-600 hover:underline" onClick={() => del(q.id)}>delete</button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

export default function Profile() {
  const notify = useToast()
  const [p, setP] = useState(null)
  const [saving, setSaving] = useState(false)
  useEffect(() => { api.get('/api/profile').then(setP) }, [])
  if (!p) return null
  const set = (k) => (v) => setP({ ...p, [k]: typeof v === 'string' ? v : v.target.value })
  const txt = (k, label, props = {}) => (
    <Field label={label} hint={props.hint}><input className="input" value={p[k] || ''} onChange={set(k)} type={props.type || 'text'} placeholder={props.placeholder} /></Field>
  )
  const save = async () => {
    setSaving(true)
    try {
      const { resume_path, cover_letter_path, updated_at, ...body } = p
      setP(await api.put('/api/profile', body)); notify('Profile saved')
    } catch (e) { notify(e.message, 'error') }
    setSaving(false)
  }
  const upload = async (kind, file) => {
    if (!file) return
    try { setP(await api.upload(`/api/profile/${kind}`, file)); notify('Uploaded') } catch (e) { notify(e.message, 'error') }
  }
  const fileName = (path) => path ? path.split(/[\\/]/).pop() : 'none'

  return (
    <div>
      <PageHeader title="Profile" subtitle="The ONLY source JobPilot uses to fill applications. Empty fields are never guessed — they send the job to Needs Review.">
        <button className="btn-primary" disabled={saving} onClick={save}>Save profile</button>
      </PageHeader>

      <Section title="Contact">
        {txt('full_name', 'Full name')}{txt('email', 'Email', { type: 'email' })}{txt('phone', 'Phone')}
        {txt('street', 'Street address')}{txt('city', 'City')}{txt('state', 'State / province', { placeholder: 'NY' })}
        {txt('zip_code', 'ZIP / postal code')}{txt('country', 'Country', { placeholder: 'United States' })}
      </Section>

      <Section title="Links">
        {txt('linkedin_url', 'LinkedIn URL')}{txt('github_url', 'GitHub URL')}{txt('portfolio_url', 'Portfolio / website URL')}
      </Section>

      <Section title="Documents" cols={2}>
        <Field label={`Resume (PDF) — current: ${fileName(p.resume_path)}`}>
          <input type="file" accept="application/pdf" className="input" onChange={(e) => upload('resume', e.target.files[0])} />
        </Field>
        <Field label={`Cover letter (PDF, optional) — current: ${fileName(p.cover_letter_path)}`}>
          <input type="file" accept="application/pdf" className="input" onChange={(e) => upload('cover-letter', e.target.files[0])} />
        </Field>
        <Field label="Cover letter template (used for cover-letter text boxes)" hint="Placeholders: {company} and {job_title}" className="md:col-span-2">
          <textarea className="input" rows={6} value={p.cover_letter_template || ''} onChange={set('cover_letter_template')} placeholder="Dear {company} hiring team, I'm excited to apply for the {job_title} role…" />
        </Field>
      </Section>

      <Section title="Work authorization">
        <Field label="Authorized to work in the US?"><YesNo value={p.authorized_to_work_us} onChange={set('authorized_to_work_us')} /></Field>
        <Field label="Require visa sponsorship (now or future)?"><YesNo value={p.requires_sponsorship} onChange={set('requires_sponsorship')} /></Field>
        <Field label="Willing to relocate?"><YesNo value={p.willing_to_relocate} onChange={set('willing_to_relocate')} /></Field>
      </Section>

      <Section title="Experience & availability">
        {txt('years_experience', 'Years of experience', { type: 'number' })}{txt('current_title', 'Current / most recent title')}{txt('current_employer', 'Current employer')}
        {txt('desired_salary', 'Desired salary', { placeholder: '150000' })}{txt('earliest_start_date', 'Earliest start date', { type: 'date' })}{txt('notice_period', 'Notice period', { placeholder: '2 weeks' })}
      </Section>

      <Section title="Education">
        {txt('degree', 'Degree', { placeholder: "Bachelor's" })}{txt('school', 'School')}{txt('major', 'Major / field of study')}{txt('graduation_year', 'Graduation year')}
      </Section>

      <Section title="Voluntary self-identification (EEO)" cols={4}>
        {Object.entries(EEO).map(([k, [label, opts]]) => (
          <Field key={k} label={label}>
            <select className="input" value={p[k] || PREFER} onChange={set(k)}>{opts.map((o) => <option key={o}>{o}</option>)}</select>
          </Field>
        ))}
      </Section>

      <div className="mb-8 flex justify-end"><button className="btn-primary" disabled={saving} onClick={save}>Save profile</button></div>
      <QABank />
    </div>
  )
}
