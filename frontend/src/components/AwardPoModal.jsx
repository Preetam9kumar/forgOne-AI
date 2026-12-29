import { useState } from 'react'
import { api } from '../api'

export default function AwardPoModal({ open, onClose, ranked, rfqs, runId, onCreated }) {
  const [supplierId, setSupplierId] = useState(ranked?.[0]?.supplier_id || '')
  const [rfqId, setRfqId] = useState(rfqs?.[0]?.rfq_id || '')
  const [quantity, setQuantity] = useState(1000)
  const [createdBy, setCreatedBy] = useState('Procurement Lead')
  const [po, setPo] = useState(null)
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState(null)

  if (!open) return null

  const activeSupplierId = supplierId || ranked?.[0]?.supplier_id || ''

  const handleGenerate = async (e) => {
    e.preventDefault()
    setSubmitting(true)
    setError(null)
    try {
      const res = await api.createPo({
        rfq_id: rfqId || null,
        run_id: runId || null,
        supplier_id: activeSupplierId,
        quantity: Number(quantity),
        created_by: createdBy,
      })
      setPo(res)
      onCreated?.(res)
    } catch (err) {
      setError(err.message)
    } finally {
      setSubmitting(false)
    }
  }

  const downloadJson = () => {
    if (!po) return
    const blob = new Blob([JSON.stringify(po, null, 2)], { type: 'application/json' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `${po.po_number}.json`
    a.click()
    URL.revokeObjectURL(url)
  }

  return (
    <div
      className="fixed inset-0 bg-ink/50 flex items-center justify-center p-4 z-50"
      role="dialog"
      aria-modal="true"
      aria-label="Stage 5: Award and Draft PO"
      onClick={onClose}
    >
      <div className="border-2 border-ink bg-paper p-6 max-w-md w-full space-y-4 shadow-xl" onClick={(e) => e.stopPropagation()}>
        <div className="flex justify-between items-center border-b border-ink pb-2">
          <h3 className="font-mono text-sm uppercase font-semibold">Stage 5 — Generate Draft PO</h3>
          <button onClick={onClose} className="font-mono text-xs border border-ink px-2 py-0.5 hover:bg-ink hover:text-paper">✕</button>
        </div>

        <form onSubmit={handleGenerate} className="space-y-3 font-mono text-xs">
          <label className="block">
            <span className="text-[10px] uppercase text-ink-soft">Approved Supplier</span>
            <select value={activeSupplierId} onChange={(e) => setSupplierId(e.target.value)} className="w-full border border-ink bg-paper px-2 py-1 mt-0.5">
              {(ranked || []).map((r) => (
                <option key={r.supplier_id} value={r.supplier_id}>
                  #{r.rank} {r.supplier_id} (${r.price?.toFixed(2)})
                </option>
              ))}
            </select>
          </label>
          {rfqs?.length > 0 && (
            <label className="block">
              <span className="text-[10px] uppercase text-ink-soft">Linked RFQ</span>
              <select value={rfqId} onChange={(e) => setRfqId(e.target.value)} className="w-full border border-ink bg-paper px-2 py-1 mt-0.5">
                <option value="">None</option>
                {rfqs.map((r) => (
                  <option key={r.rfq_id} value={r.rfq_id}>{r.rfq_id} — {r.title}</option>
                ))}
              </select>
            </label>
          )}
          <div className="grid grid-cols-2 gap-2">
            <label className="block">
              <span className="text-[10px] uppercase text-ink-soft">Order Qty</span>
              <input type="number" min="1" value={quantity} onChange={(e) => setQuantity(e.target.value)} required className="w-full border border-ink bg-paper px-2 py-1 mt-0.5" />
            </label>
            <label className="block">
              <span className="text-[10px] uppercase text-ink-soft">Buyer Name</span>
              <input value={createdBy} onChange={(e) => setCreatedBy(e.target.value)} required className="w-full border border-ink bg-paper px-2 py-1 mt-0.5" />
            </label>
          </div>
          {error && <p className="text-stamp-fail text-[11px] break-words">{error}</p>}
          <button type="submit" disabled={submitting} className="w-full uppercase border border-ink bg-ink text-paper py-2 hover:bg-paper hover:text-ink transition-colors">
            {submitting ? 'Generating PO…' : 'Create Draft PO'}
          </button>
        </form>

        {po && (
          <div className="border border-ink p-3 space-y-2 font-mono text-xs bg-paper/80">
            <div className="flex justify-between">
              <strong>{po.po_number}</strong>
              <span className="border border-ink px-1.5 py-0.5 text-[10px]">{po.status}</span>
            </div>
            <p className="text-[11px] text-ink-soft">
              {po.supplier_id} · {po.quantity} × ${po.unit_price.toFixed(2)} = <strong className="text-ink">${po.total_amount.toFixed(2)}</strong>
            </p>
            <div className="flex gap-2 pt-1">
              <button type="button" onClick={downloadJson} className="flex-1 border border-ink py-1 uppercase text-[10px] hover:bg-ink hover:text-paper">
                Export ERP JSON
              </button>
              <a href={api.getPoCsvUrl(po.po_number)} className="flex-1 border border-ink py-1 uppercase text-[10px] text-center hover:bg-ink hover:text-paper">
                Export ERP CSV
              </a>
            </div>
          </div>
        )}
      </div>
    </div>
  )
}
