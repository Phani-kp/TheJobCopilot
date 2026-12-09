import { useEffect, useState } from 'react'
import { STATUS } from '../api'

export function StatusBadge({ status }) {
  const s = STATUS[status] || { label: status, cls: 'bg-slate-100 text-slate-600' }
  return <span className={`inline-block whitespace-nowrap rounded-full px-2 py-0.5 text-xs font-medium ${s.cls}`}>{s.label}</span>
}

export function PageHeader({ title, subtitle, children }) {
  return (
    <div className="mb-6 flex flex-wrap items-end justify-between gap-3">
      <div>
        <h1 className="text-2xl font-semibold text-slate-900">{title}</h1>
        {subtitle && <p className="mt-1 text-sm text-slate-500">{subtitle}</p>}
      </div>
      <div className="flex flex-wrap gap-2">{children}</div>
    </div>
  )
}

export function Field({ label, hint, children, className = '' }) {
  return (
    <label className={`block ${className}`}>
      <span className="label">{label}</span>
      {children}
      {hint && <span className="mt-1 block text-xs text-slate-400">{hint}</span>}
    </label>
  )
}

export function YesNo({ value, onChange }) {
  return (
    <select className="input" value={value || ''} onChange={(e) => onChange(e.target.value)}>
      <option value="">Not set (never answered automatically)</option>
      <option value="yes">Yes</option>
      <option value="no">No</option>
    </select>
  )
}

/** Comma/newline separated list editor. */
export function ListInput({ value, onChange, placeholder, rows = 2 }) {
  const [text, setText] = useState((value || []).join(', '))
  useEffect(() => setText((value || []).join(', ')), [JSON.stringify(value)])
  return (
    <textarea
      className="input"
      rows={rows}
      placeholder={placeholder}
      value={text}
      onChange={(e) => setText(e.target.value)}
      onBlur={() => onChange(text.split(/[,\n]/).map((s) => s.trim()).filter(Boolean))}
    />
  )
}

export function Toast({ toast, onClose }) {
  useEffect(() => {
    if (!toast) return
    const t = setTimeout(onClose, 4500)
    return () => clearTimeout(t)
  }, [toast])
  if (!toast) return null
  const cls = toast.type === 'error' ? 'bg-rose-600' : 'bg-slate-900'
  return (
    <div className={`fixed bottom-5 right-5 z-50 max-w-md rounded-lg px-4 py-3 text-sm text-white shadow-lg ${cls}`}>
      {toast.msg}
    </div>
  )
}

export function Modal({ open, onClose, title, children, wide }) {
  if (!open) return null
  return (
    <div className="fixed inset-0 z-40 flex items-start justify-center overflow-y-auto bg-black/40 p-6" onClick={onClose}>
      <div className={`card w-full ${wide ? 'max-w-5xl' : 'max-w-2xl'} p-6`} onClick={(e) => e.stopPropagation()}>
        <div className="mb-4 flex items-start justify-between gap-4">
          <h2 className="text-lg font-semibold">{title}</h2>
          <button className="text-slate-400 hover:text-slate-700" onClick={onClose}>✕</button>
        </div>
        {children}
      </div>
    </div>
  )
}
