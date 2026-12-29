import { useState } from 'react'

const STAGES = [
  { id: 1, label: '1. RFQ' },
  { id: 2, label: '2. Quotes' },
  { id: 3, label: '3. Evaluate' },
  { id: 4, label: '4. Approve' },
  { id: 5, label: '5. Award / PO' },
]

/** Blueprint-styled 5-Stage Source-to-Award Stepper + Audit & Export controls. */
export default function BoundaryStrip({ activeStage = 3, onSelectStage, onOpenAudit, onExportMemo }) {
  const [showGuide, setShowGuide] = useState(false)

  return (
    <div className="border-y border-paper-line bg-paper px-6 py-2.5 space-y-2">
      <div className="flex items-center justify-between flex-wrap gap-2">
        <nav aria-label="Source-to-Award Procurement Lifecycle" className="flex flex-wrap items-center gap-1.5 font-mono text-[10px]">
          {STAGES.map((stage, idx) => {
            const isActive = activeStage === stage.id
            return (
              <span key={stage.id} className="inline-flex items-center gap-1.5">
                <button
                  type="button"
                  onClick={() => onSelectStage?.(stage.id)}
                  className={`uppercase tracking-wide px-2 py-0.5 border transition-colors ${
                    isActive
                      ? 'border-ink bg-ink text-paper font-semibold'
                      : 'border-paper-line text-ink-soft hover:border-ink hover:text-ink'
                  }`}
                >
                  {stage.label}
                </button>
                {idx < STAGES.length - 1 && (
                  <span className="text-ink-soft" aria-hidden="true">→</span>
                )}
              </span>
            )
          })}
        </nav>

        <div className="flex items-center gap-2 no-print">
          <button
            type="button"
            onClick={() => setShowGuide((v) => !v)}
            aria-expanded={showGuide}
            className={`font-mono text-[10px] uppercase tracking-wider border border-ink px-2.5 py-0.5 transition-colors ${
              showGuide ? 'bg-ink text-paper' : 'hover:bg-ink hover:text-paper'
            }`}
          >
            ? Guide
          </button>
          {onOpenAudit && (
            <button
              type="button"
              onClick={onOpenAudit}
              className="font-mono text-[10px] uppercase tracking-wider border border-ink px-2.5 py-0.5 hover:bg-ink hover:text-paper transition-colors"
            >
              Audit &amp; Eval
            </button>
          )}
          {onExportMemo && (
            <button
              type="button"
              onClick={onExportMemo}
              className="font-mono text-[10px] uppercase tracking-wider border border-ink bg-ink text-paper px-2.5 py-0.5 hover:bg-paper hover:text-ink transition-colors"
            >
              Export Audit Memo
            </button>
          )}
        </div>
      </div>

      {showGuide && (
        <div className="border border-ink bg-paper/90 p-3 font-mono text-xs space-y-1.5 no-print">
          <p className="text-[10px] uppercase tracking-widest text-ink-soft">
            Source-to-Award (S2A) Quick Guide
          </p>
          <ol className="grid sm:grid-cols-2 lg:grid-cols-5 gap-2 text-[11px] text-ink">
            <li className="border border-paper-line p-2">
              <strong className="block text-[10px] uppercase text-steel">1. RFQ</strong>
              Define product, target qty, and mandatory hard-gate rules.
            </li>
            <li className="border border-paper-line p-2">
              <strong className="block text-[10px] uppercase text-steel">2. Quotes</strong>
              Submit vendor quotes or upload CSV/JSON into a new <code>run_id</code>.
            </li>
            <li className="border border-paper-line p-2">
              <strong className="block text-[10px] uppercase text-steel">3. Evaluate</strong>
              Calibrate weights, inspect RAG citations, and compare runs.
            </li>
            <li className="border border-paper-line p-2">
              <strong className="block text-[10px] uppercase text-steel">4. Approve</strong>
              Resolve conflicts (<em>PASS – OVERRIDDEN</em>) and record board sign-off.
            </li>
            <li className="border border-paper-line p-2">
              <strong className="block text-[10px] uppercase text-steel">5. Award / PO</strong>
              Draft grounded vendor emails and export ERP-ready Draft POs.
            </li>
          </ol>
        </div>
      )}
    </div>
  )
}
