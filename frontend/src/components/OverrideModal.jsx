import { useState } from 'react'
import { api } from '../api'

export default function OverrideModal({ open, onClose, eligibility, runId, onUpdated }) {
  const [supplierId, setSupplierId] = useState(eligibility?.[0]?.supplier_id || '')
  const [fieldName, setFieldName] = useState('capacity_units_per_month')
  const [selectedValue, setSelectedValue] = useState('6500')
  const [reviewerName, setReviewerName] = useState('Procurement Lead')
  const [reason, setReason] = useState('Verified directly with vendor RFQ response')

  const [decisionStatus, setDecisionStatus] = useState('APPROVED')
  const [justification, setJustification] = useState('Passed engineering & commercial review')
  const [submitting, setSubmitting] = useState(false)
  const [message, setMessage] = useState(null)
  const [error, setError] = useState(null)

  if (!open) return null

  const activeSupplierId = supplierId || eligibility?.[0]?.supplier_id || ''

  const handleOverride = async (e) => {
    e.preventDefault()
    setSubmitting(true)
    setError(null)
    setMessage(null)
    try {
      const parsedVal = Number.isNaN(Number(selectedValue)) ? selectedValue : Number(selectedValue)
      const res = await api.overrideField(activeSupplierId, {
        run_id: runId || undefined,
        field_name: fieldName,
        selected_value: parsedVal,
        reviewer_name: reviewerName,
        reason,
      })
      setMessage(`Override recorded: ${res.status}`)
      onUpdated?.()
    } catch (err) {
      setError(err.message)
    } finally {
      setSubmitting(false)
    }
  }

  const handleDecision = async (e) => {
    e.preventDefault()
    setSubmitting(true)
    setError(null)
    setMessage(null)
    try {
      const res = await api.recordDecision({
        run_id: runId || undefined,
        supplier_id: activeSupplierId,
        status: decisionStatus,
        reviewer_name: reviewerName,
        justification,
      })
      setMessage(`Decision logged: ${res.status} (${res.decision_id})`)
      onUpdated?.()
    } catch (err) {
      setError(err.message)
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div
      className="fixed inset-0 bg-ink/50 flex items-center justify-center p-4 z-50"
      role="dialog"
      aria-modal="true"
      aria-label="Stage 4: Review and Approval"
      onClick={onClose}
    >
      <div className="border-2 border-ink bg-paper p-6 max-w-lg w-full space-y-4 shadow-xl max-h-[90vh] overflow-y-auto" onClick={(e) => e.stopPropagation()}>
        <div className="flex justify-between items-center border-b border-ink pb-2">
          <h3 className="font-mono text-sm uppercase font-semibold">Stage 4 — Override &amp; Board Approval</h3>
          <button onClick={onClose} className="font-mono text-xs border border-ink px-2 py-0.5 hover:bg-ink hover:text-paper">✕</button>
        </div>

        <div className="font-mono text-xs space-y-2">
          <label className="block">
            <span className="text-[10px] uppercase text-ink-soft">Supplier</span>
            <select value={activeSupplierId} onChange={(e) => setSupplierId(e.target.value)} className="w-full border border-ink bg-paper px-2 py-1 mt-0.5">
              {(eligibility || []).map((s) => (
                <option key={s.supplier_id} value={s.supplier_id}>
                  {s.supplier_name} ({s.eligible ? 'ELIGIBLE' : 'HELD'})
                </option>
              ))}
            </select>
          </label>
          <label className="block">
            <span className="text-[10px] uppercase text-ink-soft">Reviewer Name</span>
            <input value={reviewerName} onChange={(e) => setReviewerName(e.target.value)} required className="w-full border border-ink bg-paper px-2 py-1 mt-0.5" />
          </label>
        </div>

        <form onSubmit={handleOverride} className="border border-paper-line p-3 space-y-2 font-mono text-xs">
          <p className="text-[10px] uppercase tracking-widest text-steel">Resolve Conflict / Missing-Data Hold</p>
          <div className="grid grid-cols-2 gap-2">
            <label className="block">
              <span className="text-[10px] uppercase text-ink-soft">Field</span>
              <input value={fieldName} onChange={(e) => setFieldName(e.target.value)} required className="w-full border border-ink bg-paper px-2 py-1 mt-0.5" />
            </label>
            <label className="block">
              <span className="text-[10px] uppercase text-ink-soft">Selected Value</span>
              <input value={selectedValue} onChange={(e) => setSelectedValue(e.target.value)} required className="w-full border border-ink bg-paper px-2 py-1 mt-0.5" />
            </label>
          </div>
          <label className="block">
            <span className="text-[10px] uppercase text-ink-soft">Override Reason</span>
            <input value={reason} onChange={(e) => setReason(e.target.value)} required className="w-full border border-ink bg-paper px-2 py-1 mt-0.5" />
          </label>
          <button type="submit" disabled={submitting} className="w-full uppercase border border-ink px-3 py-1.5 hover:bg-ink hover:text-paper transition-colors">
            Apply Override (PASS – OVERRIDDEN)
          </button>
        </form>

        <form onSubmit={handleDecision} className="border border-paper-line p-3 space-y-2 font-mono text-xs">
          <p className="text-[10px] uppercase tracking-widest text-steel">Record Board Decision</p>
          <div className="grid grid-cols-3 gap-2">
            {['SHORTLISTED', 'APPROVED', 'REJECTED'].map((st) => (
              <button
                key={st}
                type="button"
                onClick={() => setDecisionStatus(st)}
                className={`py-1 border border-ink text-[10px] uppercase ${decisionStatus === st ? 'bg-ink text-paper' : 'bg-paper text-ink'}`}
              >
                {st}
              </button>
            ))}
          </div>
          <label className="block">
            <span className="text-[10px] uppercase text-ink-soft">Justification</span>
            <input value={justification} onChange={(e) => setJustification(e.target.value)} required className="w-full border border-ink bg-paper px-2 py-1 mt-0.5" />
          </label>
          <button type="submit" disabled={submitting} className="w-full uppercase border border-ink bg-ink text-paper px-3 py-1.5 hover:bg-paper hover:text-ink transition-colors">
            Log {decisionStatus} Decision
          </button>
        </form>

        {message && <p className="font-mono text-xs text-ink bg-ink/10 p-2 border border-ink">{message}</p>}
        {error && <p className="font-mono text-xs text-stamp-fail break-words">{error}</p>}
      </div>
    </div>
  )
}
