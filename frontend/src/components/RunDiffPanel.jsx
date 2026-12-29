import { useEffect, useState } from 'react'
import { api } from '../api'

export default function RunDiffPanel({ open, onClose }) {
  const [runs, setRuns] = useState([])
  const [baseRunId, setBaseRunId] = useState('')
  const [compareRunId, setCompareRunId] = useState('')
  const [diff, setDiff] = useState(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState(null)

  useEffect(() => {
    if (!open) return
    setLoading(true)
    setError(null)
    api
      .runs()
      .then((list) => {
        setRuns(list)
        if (list.length >= 2) {
          setCompareRunId(list[0].run_id)
          setBaseRunId(list[1].run_id)
        } else if (list.length === 1) {
          setCompareRunId(list[0].run_id)
          setBaseRunId(list[0].run_id)
        }
      })
      .catch((err) => setError(err.message))
      .finally(() => setLoading(false))
  }, [open])

  useEffect(() => {
    if (!open || !baseRunId || !compareRunId) return
    setLoading(true)
    setError(null)
    api
      .runsDiff(baseRunId, compareRunId)
      .then((data) => setDiff(data))
      .catch((err) => setError(err.message))
      .finally(() => setLoading(false))
  }, [open, baseRunId, compareRunId])

  if (!open) return null

  return (
    <div className="border border-ink bg-paper p-4 space-y-3">
      <div className="flex items-center justify-between border-b border-ink pb-2">
        <div>
          <p className="font-mono text-[10px] tracking-widest uppercase text-ink-soft">
            Snapshot Reproducibility
          </p>
          <h3 className="font-semibold text-sm">Compare Ingestion Runs</h3>
        </div>
        <button
          onClick={onClose}
          className="font-mono text-xs border border-ink px-2 py-0.5 hover:bg-ink hover:text-paper"
        >
          ✕
        </button>
      </div>

      {runs.length > 0 && (
        <div className="grid sm:grid-cols-2 gap-3 font-mono text-xs">
          <label className="block">
            <span className="text-[10px] uppercase text-ink-soft block mb-1">Base Snapshot</span>
            <select
              value={baseRunId}
              onChange={(e) => setBaseRunId(e.target.value)}
              className="w-full border border-ink bg-paper px-2 py-1.5 text-xs"
            >
              {runs.map((r) => (
                <option key={r.run_id} value={r.run_id}>
                  {r.run_id} ({r.source_label || 'pack'})
                </option>
              ))}
            </select>
          </label>
          <label className="block">
            <span className="text-[10px] uppercase text-ink-soft block mb-1">Compare Snapshot</span>
            <select
              value={compareRunId}
              onChange={(e) => setCompareRunId(e.target.value)}
              className="w-full border border-ink bg-paper px-2 py-1.5 text-xs"
            >
              {runs.map((r) => (
                <option key={r.run_id} value={r.run_id}>
                  {r.run_id} ({r.source_label || 'pack'})
                </option>
              ))}
            </select>
          </label>
        </div>
      )}

      {loading && <p className="font-mono text-xs text-ink-soft">Computing snapshot diff…</p>}
      {error && <p className="font-mono text-xs text-stamp-fail">{error}</p>}

      {diff && !loading && (
        <div className="space-y-3 text-xs font-mono">
          <div className="overflow-x-auto">
            <table className="w-full border-collapse">
              <thead>
                <tr className="text-[10px] uppercase text-ink-soft border-b border-paper-line">
                  <th className="text-left py-1.5 pr-2">Supplier</th>
                  <th className="text-right px-2 py-1.5">Rank Δ</th>
                  <th className="text-right px-2 py-1.5">Price Δ</th>
                  <th className="text-right pl-2 py-1.5">Lead Δ</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-paper-line">
                {diff.metric_deltas.map((m) => {
                  const rc = diff.rank_changes.find((r) => r.supplier_id === m.supplier_id)
                  return (
                    <tr key={m.supplier_id}>
                      <td className="py-1.5 pr-2 font-sans font-medium capitalize">{m.supplier_id}</td>
                      <td className="text-right px-2 py-1.5 tabular-nums">
                        {rc ? `${rc.base_rank ?? '—'} → ${rc.compare_rank ?? '—'}` : '—'}
                      </td>
                      <td className="text-right px-2 py-1.5 tabular-nums">
                        {m.price_delta !== null ? (m.price_delta >= 0 ? `+$${m.price_delta}` : `-$${Math.abs(m.price_delta)}`) : '—'}
                      </td>
                      <td className="text-right pl-2 py-1.5 tabular-nums">
                        {m.lead_time_days_delta !== null ? `${m.lead_time_days_delta >= 0 ? '+' : ''}${m.lead_time_days_delta}d` : '—'}
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>

          <div className="flex flex-wrap gap-3 text-[11px]">
            <span>
              Conflicts added: <strong>{diff.conflicts_added.length}</strong>
            </span>
            <span>
              Conflicts resolved: <strong>{diff.conflicts_resolved.length}</strong>
            </span>
          </div>
        </div>
      )}
    </div>
  )
}
