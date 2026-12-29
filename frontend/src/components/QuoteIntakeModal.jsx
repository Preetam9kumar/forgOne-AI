import { useState } from 'react'
import { api } from '../api'

export default function QuoteIntakeModal({ open, onClose, rfqs, onSubmitted }) {
  const [rfqId, setRfqId] = useState(rfqs?.[0]?.rfq_id || '')
  const [supplierId, setSupplierId] = useState('')
  const [supplierName, setSupplierName] = useState('')
  const [unitPrice, setUnitPrice] = useState('11.50')
  const [leadTime, setLeadTime] = useState('25')
  const [capacity, setCapacity] = useState('7000')
  const [certs, setCerts] = useState('ISO9001, ISO14001')
  const [sust, setSust] = useState('4.2')
  const [note, setNote] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState(null)

  if (!open) return null

  const activeRfqId = rfqId || rfqs?.[0]?.rfq_id || ''

  const handleSubmit = async (e) => {
    e.preventDefault()
    if (!activeRfqId) {
      setError('Create an RFQ in Stage 1 first, or upload a CSV/JSON document below.')
      return
    }
    setSubmitting(true)
    setError(null)
    try {
      await api.submitQuote(activeRfqId, {
        supplier_id: supplierId.trim().toLowerCase(),
        supplier_name: supplierName.trim(),
        unit_price: Number(unitPrice),
        lead_time_days: Number(leadTime),
        capacity_units_per_month: Number(capacity),
        certifications: certs.split(',').map((c) => c.trim()).filter(Boolean),
        sustainability_score: Number(sust),
        evidence_note: note.trim() || undefined,
      })
      onSubmitted?.()
      onClose()
    } catch (err) {
      setError(err.message)
    } finally {
      setSubmitting(false)
    }
  }

  const handleCsvUpload = async (e) => {
    const file = e.target.files?.[0]
    if (!file) return
    setSubmitting(true)
    setError(null)
    try {
      await api.ingestDocument(file)
      onSubmitted?.()
      onClose()
    } catch (err) {
      setError(err.message)
    } finally {
      setSubmitting(false)
      e.target.value = ''
    }
  }

  return (
    <div
      className="fixed inset-0 bg-ink/50 flex items-center justify-center p-4 z-50"
      role="dialog"
      aria-modal="true"
      aria-label="Stage 2: Quote Intake"
      onClick={onClose}
    >
      <div className="border-2 border-ink bg-paper p-6 max-w-md w-full space-y-4 shadow-xl" onClick={(e) => e.stopPropagation()}>
        <div className="flex justify-between items-center border-b border-ink pb-2">
          <h3 className="font-mono text-sm uppercase font-semibold">Stage 2 — Submit Quote</h3>
          <button onClick={onClose} className="font-mono text-xs border border-ink px-2 py-0.5 hover:bg-ink hover:text-paper">✕</button>
        </div>

        <form onSubmit={handleSubmit} className="space-y-2.5 font-mono text-xs">
          {rfqs?.length > 0 && (
            <label className="block">
              <span className="text-[10px] uppercase text-ink-soft">Target RFQ</span>
              <select value={activeRfqId} onChange={(e) => setRfqId(e.target.value)} className="w-full border border-ink bg-paper px-2 py-1 mt-0.5">
                {rfqs.map((r) => (
                  <option key={r.rfq_id} value={r.rfq_id}>{r.rfq_id} — {r.title}</option>
                ))}
              </select>
            </label>
          )}
          <div className="grid grid-cols-2 gap-2">
            <label className="block">
              <span className="text-[10px] uppercase text-ink-soft">Supplier ID</span>
              <input placeholder="nova" value={supplierId} onChange={(e) => setSupplierId(e.target.value)} required className="w-full border border-ink bg-paper px-2 py-1 mt-0.5" />
            </label>
            <label className="block">
              <span className="text-[10px] uppercase text-ink-soft">Supplier Name</span>
              <input placeholder="Nova Forging" value={supplierName} onChange={(e) => setSupplierName(e.target.value)} required className="w-full border border-ink bg-paper px-2 py-1 mt-0.5" />
            </label>
          </div>
          <div className="grid grid-cols-2 gap-2">
            <label className="block">
              <span className="text-[10px] uppercase text-ink-soft">Unit Price ($)</span>
              <input type="number" step="0.01" value={unitPrice} onChange={(e) => setUnitPrice(e.target.value)} required className="w-full border border-ink bg-paper px-2 py-1 mt-0.5" />
            </label>
            <label className="block">
              <span className="text-[10px] uppercase text-ink-soft">Lead Time (d)</span>
              <input type="number" value={leadTime} onChange={(e) => setLeadTime(e.target.value)} required className="w-full border border-ink bg-paper px-2 py-1 mt-0.5" />
            </label>
          </div>
          <div className="grid grid-cols-2 gap-2">
            <label className="block">
              <span className="text-[10px] uppercase text-ink-soft">Capacity / Mo</span>
              <input type="number" value={capacity} onChange={(e) => setCapacity(e.target.value)} required className="w-full border border-ink bg-paper px-2 py-1 mt-0.5" />
            </label>
            <label className="block">
              <span className="text-[10px] uppercase text-ink-soft">Sust. Score (0-5)</span>
              <input type="number" step="0.1" min="0" max="5" value={sust} onChange={(e) => setSust(e.target.value)} required className="w-full border border-ink bg-paper px-2 py-1 mt-0.5" />
            </label>
          </div>
          <label className="block">
            <span className="text-[10px] uppercase text-ink-soft">Certifications (comma-separated)</span>
            <input value={certs} onChange={(e) => setCerts(e.target.value)} className="w-full border border-ink bg-paper px-2 py-1 mt-0.5" />
          </label>
          <label className="block">
            <span className="text-[10px] uppercase text-ink-soft">Evidence Note</span>
            <input placeholder="ISO9001 audited by TUV..." value={note} onChange={(e) => setNote(e.target.value)} className="w-full border border-ink bg-paper px-2 py-1 mt-0.5" />
          </label>

          {error && <p className="text-stamp-fail text-[11px] break-words">{error}</p>}
          <button type="submit" disabled={submitting} className="w-full uppercase border border-ink bg-ink text-paper py-2 hover:bg-paper hover:text-ink transition-colors">
            {submitting ? 'Submitting…' : 'Submit Quote Snapshot'}
          </button>
        </form>

        <div className="border-t border-paper-line pt-3 flex items-center justify-between font-mono text-[11px]">
          <span className="text-ink-soft">Or import CSV / JSON:</span>
          <label className="cursor-pointer border border-steel text-steel px-2.5 py-1 uppercase hover:bg-steel hover:text-paper transition-colors">
            Upload CSV / JSON
            <input type="file" accept=".csv,.json" onChange={handleCsvUpload} className="hidden" />
          </label>
        </div>
      </div>
    </div>
  )
}
