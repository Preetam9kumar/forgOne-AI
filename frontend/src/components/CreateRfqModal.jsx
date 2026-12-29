import { useState } from 'react'
import { api } from '../api'

export default function CreateRfqModal({ open, onClose, onCreated }) {
  const [productId, setProductId] = useState('prod-001')
  const [productName, setProductName] = useState('Precision Enclosure Assembly')
  const [title, setTitle] = useState('Q1 Production Sourcing')
  const [targetQty, setTargetQty] = useState(1000)
  const [cert, setCert] = useState('ISO9001')
  const [minCap, setMinCap] = useState(5000)
  const [maxLead, setMaxLead] = useState(45)
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState(null)

  if (!open) return null

  const handleSubmit = async (e) => {
    e.preventDefault()
    setSubmitting(true)
    setError(null)
    try {
      const res = await api.createRfq({
        product_id: productId.trim(),
        product_name: productName.trim(),
        title: title.trim(),
        target_qty: Number(targetQty),
        requirements: [
          { field: 'certification', operator: 'contains', value: cert.trim(), mandatory: true },
          { field: 'capacity_units_per_month', operator: '>=', value: Number(minCap), mandatory: true },
          { field: 'lead_time_days', operator: '<=', value: Number(maxLead), mandatory: true },
        ],
      })
      onCreated?.(res)
      onClose()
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
      aria-label="Stage 1: Create RFQ"
      onClick={onClose}
    >
      <div className="border-2 border-ink bg-paper p-6 max-w-md w-full space-y-4 shadow-xl" onClick={(e) => e.stopPropagation()}>
        <div className="flex justify-between items-center border-b border-ink pb-2">
          <h3 className="font-mono text-sm uppercase font-semibold">Stage 1 — Create RFQ</h3>
          <button onClick={onClose} className="font-mono text-xs border border-ink px-2 py-0.5 hover:bg-ink hover:text-paper">✕</button>
        </div>

        <form onSubmit={handleSubmit} className="space-y-3 font-mono text-xs">
          <div className="grid grid-cols-2 gap-2">
            <label className="block">
              <span className="text-[10px] uppercase text-ink-soft">Product ID</span>
              <input value={productId} onChange={(e) => setProductId(e.target.value)} required className="w-full border border-ink bg-paper px-2 py-1 mt-0.5" />
            </label>
            <label className="block">
              <span className="text-[10px] uppercase text-ink-soft">Target Qty</span>
              <input type="number" min="1" value={targetQty} onChange={(e) => setTargetQty(e.target.value)} required className="w-full border border-ink bg-paper px-2 py-1 mt-0.5" />
            </label>
          </div>
          <label className="block">
            <span className="text-[10px] uppercase text-ink-soft">Product Name</span>
            <input value={productName} onChange={(e) => setProductName(e.target.value)} required className="w-full border border-ink bg-paper px-2 py-1 mt-0.5" />
          </label>
          <label className="block">
            <span className="text-[10px] uppercase text-ink-soft">RFQ Title</span>
            <input value={title} onChange={(e) => setTitle(e.target.value)} required className="w-full border border-ink bg-paper px-2 py-1 mt-0.5" />
          </label>
          <div className="grid grid-cols-3 gap-2">
            <label className="block">
              <span className="text-[10px] uppercase text-ink-soft">Req Cert</span>
              <input value={cert} onChange={(e) => setCert(e.target.value)} required className="w-full border border-ink bg-paper px-2 py-1 mt-0.5" />
            </label>
            <label className="block">
              <span className="text-[10px] uppercase text-ink-soft">Min Cap/Mo</span>
              <input type="number" min="1" value={minCap} onChange={(e) => setMinCap(e.target.value)} required className="w-full border border-ink bg-paper px-2 py-1 mt-0.5" />
            </label>
            <label className="block">
              <span className="text-[10px] uppercase text-ink-soft">Max Lead (d)</span>
              <input type="number" min="1" value={maxLead} onChange={(e) => setMaxLead(e.target.value)} required className="w-full border border-ink bg-paper px-2 py-1 mt-0.5" />
            </label>
          </div>

          {error && <p className="text-stamp-fail text-[11px] break-words">{error}</p>}
          <button
            type="submit"
            disabled={submitting}
            className="w-full font-mono text-xs uppercase border border-ink bg-ink text-paper py-2 hover:bg-paper hover:text-ink transition-colors"
          >
            {submitting ? 'Creating RFQ…' : 'Create RFQ'}
          </button>
        </form>
      </div>
    </div>
  )
}
