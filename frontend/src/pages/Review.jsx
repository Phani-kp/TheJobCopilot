import { useEffect, useState } from 'react'
import { api, fmtDate } from '../api'
import { useToast } from '../App'
import { PageHeader } from '../components/ui'
import { JobDetail } from './Dashboard'

function ReviewCard({ job, onDone }) {
  const notify = useToast()
  const [answers, setAnswers] = useState({})
  const [busy, setBusy] = useState(false)
  const questions = job.unanswered || []
  const ready = questions.every((q) => q.field_type === 'file' || (answers[q.question] || '').trim())

  const submit = async () => {
    setBusy(true)
    try {
      const r = await api.post(`/api/jobs/${job.id}/answers`, {
        resubmit: true,
        answers: questions.filter((q) => q.field_type !== 'file').map((q) => ({ question: q.question, answer: answers[q.question] || '' })),
      })
      notify(`${r.saved} answer(s) saved to your Q&A bank. ${r.started ? 'Re-submitting now…' : r.message}`)
      onDone()
    } catch (e) { notify(e.message, 'error') }
    setBusy(false)
  }

  const shot = job.screenshots?.[job.screenshots.length - 1]
  return (
    <div className="card p-5">
      <div className="mb-4 flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="font-semibold">{job.company} — {job.title}</div>
          <div className="text-xs text-slate-500">{job.location} · {fmtDate(job.finished_at)} · <a className="text-indigo-600" href={job.url} target="_blank" rel="noreferrer">posting ↗</a></div>
        </div>
        {shot && <a href={`/screenshots/${shot.file}`} target="_blank" rel="noreferrer" className="text-sm text-indigo-600 hover:underline">Screenshot ↗</a>}
      </div>
      <div className="space-y-3">
        {questions.map((q) => (
          <div key={q.question}>
            <span className="label">{q.question} <span className="text-rose-500">*</span></span>
            {q.options?.length > 0 ? (
              <select className="input" value={answers[q.question] || ''} onChange={(e) => setAnswers({ ...answers, [q.question]: e.target.value })}>
                <option value="">Choose…</option>
                {q.options.map((o) => <option key={o} value={o}>{o}</option>)}
              </select>
            ) : q.field_type === 'textarea' ? (
              <textarea className="input" rows={3} value={answers[q.question] || ''} onChange={(e) => setAnswers({ ...answers, [q.question]: e.target.value })} />
            ) : q.field_type === 'checkbox' ? (
              <select className="input" value={answers[q.question] || ''} onChange={(e) => setAnswers({ ...answers, [q.question]: e.target.value })}>
                <option value="">Choose…</option><option value="Yes">Yes (check it)</option><option value="No">No (leave unchecked)</option>
              </select>
            ) : q.field_type === 'file' ? (
              <div className="text-sm text-amber-700">File upload — upload your resume / cover letter PDF on the Profile page, then re-submit.</div>
            ) : (
              <input className="input" value={answers[q.question] || ''} onChange={(e) => setAnswers({ ...answers, [q.question]: e.target.value })} />
            )}
          </div>
        ))}
      </div>
      <div className="mt-4 flex items-center gap-3">
        <button className="btn-primary" disabled={!ready || busy} onClick={submit}>Save answers & re-submit</button>
        <span className="text-xs text-slate-400">Answers are stored in your Q&A bank and reused for future applications.</span>
      </div>
    </div>
  )
}

export default function Review() {
  const [review, setReview] = useState([])
  const [manual, setManual] = useState([])
  const [detail, setDetail] = useState(null)
  const load = async () => {
    const [r, m] = await Promise.all([api.get('/api/jobs?status=needs_review&limit=200'), api.get('/api/jobs?status=manual_action_needed,failed&limit=200')])
    setReview(r.items); setManual(m.items)
  }
  useEffect(() => { load() }, [])
  return (
    <div>
      <PageHeader title="Needs Review" subtitle="Questions your profile couldn't answer. JobPilot never guesses — answer once and it remembers." />
      <div className="space-y-4">
        {review.map((j) => <ReviewCard key={j.id} job={j} onDone={load} />)}
        {review.length === 0 && <div className="card p-8 text-center text-slate-400">Nothing to review 🎉</div>}
      </div>

      <h2 className="mb-3 mt-10 text-lg font-semibold">Manual action needed & failed</h2>
      <p className="mb-3 text-sm text-slate-500">CAPTCHAs, login walls and unconfirmed submissions. Finish these yourself in your browser, then mark them done.</p>
      <div className="card divide-y divide-slate-100">
        {manual.map((j) => (
          <div key={j.id} className="flex cursor-pointer flex-wrap items-center justify-between gap-3 px-4 py-3 hover:bg-slate-50" onClick={() => setDetail(j.id)}>
            <div>
              <div className="text-sm font-medium">{j.company} — {j.title}</div>
              <div className="text-xs text-slate-500">{j.status_reason}</div>
            </div>
            <a className="btn-secondary" href={j.url} target="_blank" rel="noreferrer" onClick={(e) => e.stopPropagation()}>Open ↗</a>
          </div>
        ))}
        {manual.length === 0 && <div className="p-6 text-center text-sm text-slate-400">None</div>}
      </div>
      <JobDetail jobId={detail} onClose={() => setDetail(null)} onChanged={load} />
    </div>
  )
}
