import { useState } from 'react'
import { api } from '../api'

export default function DraftMessageModal({ open, onClose, eligibility, runId }) {
  const [supplierId, setSupplierId] = useState(eligibility?.[0]?.supplier_id || '')
  const [messageType, setMessageType] = useState('award')
  const [draft, setDraft] = useState('')
  const [loading, setLoading] = useState(false)
  const [copied, setCopied] = useState(false)
  const [error, setError] = useState(null)

  if (!open) return null

  const activeSupplierId = supplierId || eligibility?.[0]?.supplier_id || ''

  const handleGenerate = async () => {
    setLoading(true)
    setError(null)
    setCopied(false)
    try {
      const res = await api.draftMessage(activeSupplierId, {
        run_id: runId || null,
        message_type: messageType,
      })
      setDraft(res.draft)
    } catch (err) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }

  const handleCopy = () => {
    navigator.clipboard?.writeText(draft)
    setCopied(true)
  }

  return (
    <div
      className="fixed inset-0 bg-ink/50 flex items-center justify-center p-4 z-50"
      role="dialog"
      aria-modal="true"
      aria-label="Stage 5: Draft Supplier Message"
      onClick={onClose}
    >
      <div className="border-2 border-ink bg-paper p-6 max-w-lg w-full space-y-4 shadow-xl" onClick={(e) => e.stopPropagation()}>
        <div className="flex justify-between items-center border-b border-ink pb-2">
          <h3 className="font-mono text-sm uppercase font-semibold">Stage 5 — Grounded Email Draft (Never Auto-Sent)</h3>
          <button onClick={onClose} className="font-mono text-xs border border-ink px-2 py-0.5 hover:bg-ink hover:text-paper">✕</button>
        </div>

        <div className="grid grid-cols-2 gap-2 font-mono text-xs">
          <label className="block">
            <span className="text-[10px] uppercase text-ink-soft">Supplier</span>
            <select value={activeSupplierId} onChange={(e) => setSupplierId(e.target.value)} className="w-full border border-ink bg-paper px-2 py-1 mt-0.5">
              {(eligibility || []).map((s) => (
                <option key={s.supplier_id} value={s.supplier_id}>{s.supplier_name}</option>
              ))}
            </select>
          </label>
          <label className="block">
            <span className="text-[10px] uppercase text-ink-soft">Message Type</span>
            <select value={messageType} onChange={(e) => setMessageType(e.target.value)} className="w-full border border-ink bg-paper px-2 py-1 mt-0.5">
              <option value="award">Award Notice</option>
              <option value="clarification">Clarification</option>
              <option value="rejection">Rejection</option>
            </select>
          </label>
        </div>

        <button
          type="button"
          onClick={handleGenerate}
          disabled={loading}
          className="w-full font-mono text-xs uppercase border border-ink bg-ink text-paper py-2 hover:bg-paper hover:text-ink transition-colors"
        >
          {loading ? 'Generating Grounded Draft…' : 'Generate Draft'}
        </button>

        {error && <p className="font-mono text-xs text-stamp-fail">{error}</p>}

        {draft && (
          <div className="space-y-2">
            <textarea
              readOnly
              rows={8}
              value={draft}
              className="w-full border border-ink bg-paper p-2 font-mono text-xs leading-relaxed"
            />
            <button
              type="button"
              onClick={handleCopy}
              className="font-mono text-[10px] uppercase border border-ink px-3 py-1 hover:bg-ink hover:text-paper"
            >
              {copied ? 'Copied to Clipboard ✓' : 'Copy Draft'}
            </button>
          </div>
        )}
      </div>
    </div>
  )
}
