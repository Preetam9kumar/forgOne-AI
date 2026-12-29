import { useEffect, useState } from 'react'
import { api } from '../api'

export default function AuditEvalModal({ open, onClose, health }) {
  const [report, setReport] = useState(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState(null)

  useEffect(() => {
    if (!open) return
    setLoading(true)
    setError(null)
    api
      .evalLatest()
      .then((data) => setReport(data))
      .catch((err) => setError(err.message))
      .finally(() => setLoading(false))
  }, [open])

  useEffect(() => {
    if (!open) return
    const onKeyDown = (e) => {
      if (e.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [open, onClose])

  if (!open) return null

  const metrics = report?.metrics || {}
  const activeRunId = health?.latest_run_id || report?.run_id || '—'
  const retrieverMode = health?.retriever_mode || report?.retriever_mode || '—'

  return (
    <div
      className="fixed inset-0 bg-ink/50 flex items-center justify-center p-4 z-50"
      role="dialog"
      aria-modal="true"
      aria-label="Audit and RAG Evaluation"
      onClick={onClose}
    >
      <div
        className="border-2 border-ink bg-paper p-6 max-w-lg w-full space-y-4 shadow-xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex justify-between items-center border-b border-ink pb-2">
          <h3 className="font-mono text-sm uppercase font-semibold tracking-wide">
            Audit &amp; RAG Evaluation
          </h3>
          <button
            onClick={onClose}
            aria-label="Close Audit and Evaluation modal"
            className="font-mono text-xs border border-ink px-2 py-0.5 hover:bg-ink hover:text-paper"
          >
            ✕
          </button>
        </div>

        <div className="flex flex-wrap gap-2 font-mono text-[10px] uppercase">
          <span className="border border-ink px-2 py-0.5 bg-paper text-ink">
            Retriever: <strong>{retrieverMode}</strong>
          </span>
          <span className="border border-ink px-2 py-0.5 bg-paper text-ink">
            Run ID: <strong>{activeRunId}</strong>
          </span>
          {health?.llm_mode && (
            <span className="border border-ink px-2 py-0.5 bg-paper text-ink">
              LLM: <strong>{health.llm_mode}</strong>
            </span>
          )}
        </div>

        {loading && (
          <p className="font-mono text-xs text-ink-soft">Loading latest evaluation report...</p>
        )}
        {error && (
          <p className="font-mono text-xs text-stamp-fail border border-stamp-fail p-2 bg-stamp-fail/10">
            {error}
          </p>
        )}

        {report && !loading && (
          <>
            <div className="grid grid-cols-2 gap-3 font-mono text-xs">
              <div className="border border-ink/40 p-3">
                <p className="text-[10px] uppercase text-ink-soft">Recall@{report.k || 5}</p>
                <p className="text-lg font-semibold mt-0.5">
                  {((metrics.recall_at_k ?? 0) * 100).toFixed(1)}%
                </p>
              </div>
              <div className="border border-ink/40 p-3">
                <p className="text-[10px] uppercase text-ink-soft">Citation Precision</p>
                <p className="text-lg font-semibold mt-0.5">
                  {((metrics.citation_precision ?? 0) * 100).toFixed(1)}%
                </p>
              </div>
              <div className="border border-ink/40 p-3">
                <p className="text-[10px] uppercase text-ink-soft">Refusal Accuracy</p>
                <p className="text-lg font-semibold mt-0.5">
                  {((metrics.refusal_accuracy ?? 0) * 100).toFixed(1)}%
                </p>
              </div>
              <div className="border border-ink/40 p-3">
                <p className="text-[10px] uppercase text-ink-soft">Latency p95</p>
                <p className="text-lg font-semibold mt-0.5">
                  {metrics.latency_p95_ms ?? 0} ms
                </p>
              </div>
            </div>
            <p className="font-mono text-[10px] text-ink-soft">
              Evaluated {report.total_cases} cases · Mode: {report.mode} · MRR:{' '}
              {metrics.mrr ?? '—'} · Faithfulness:{' '}
              {((metrics.faithfulness ?? 0) * 100).toFixed(1)}%
            </p>
          </>
        )}
      </div>
    </div>
  )
}
