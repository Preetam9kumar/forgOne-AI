import { useState } from 'react'

const LIFECYCLE_STAGES = [
  { id: 1, label: '1. RFQ & Specs', active: false },
  { id: 2, label: '2. Quote Collection', active: false },
  { id: 3, label: '3. Pre-Award Evaluation — ForgeOne AI', active: true },
  { id: 4, label: '4. Board Review', active: false },
  { id: 5, label: '5. PO & Award (ERP)', active: false },
]

/** Quiet, stenciled-plate notice + Source-to-Award Stage 3 lifecycle context. */
export default function BoundaryStrip({ onOpenAudit }) {
  const [showGuide, setShowGuide] = useState(false)

  return (
    <div className="border-y border-paper-line bg-paper px-6 py-2.5 space-y-2">
      <div className="flex items-center justify-between flex-wrap gap-2">
        <p className="font-mono text-[11px] tracking-wide text-ink-soft uppercase">
          Decision support only — no supplier is contacted, approved, or ordered from by this system.
        </p>
        <div className="flex items-center gap-2 no-print">
          <button
            type="button"
            onClick={() => setShowGuide((v) => !v)}
            aria-expanded={showGuide}
            className={`font-mono text-[10px] uppercase tracking-wider border border-ink px-2.5 py-0.5 transition-colors ${
              showGuide ? 'bg-ink text-paper' : 'hover:bg-ink hover:text-paper'
            }`}
          >
            ? How to Review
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
        </div>
      </div>

      {/* 5-Stage Source-to-Award Procurement Lifecycle Breadcrumb */}
      <nav aria-label="Source-to-Award Procurement Lifecycle" className="flex flex-wrap items-center gap-1.5 font-mono text-[10px]">
        <span className="uppercase tracking-widest text-ink-soft mr-1">Lifecycle:</span>
        {LIFECYCLE_STAGES.map((stage, idx) => (
          <span key={stage.id} className="inline-flex items-center gap-1.5">
            <span
              className={
                stage.active
                  ? 'border border-ink bg-ink text-paper px-2 py-0.5 font-semibold'
                  : 'text-ink-soft px-1.5 py-0.5 border border-paper-line'
              }
            >
              {stage.label}
            </span>
            {idx < LIFECYCLE_STAGES.length - 1 && (
              <span className="text-ink-soft" aria-hidden="true">→</span>
            )}
          </span>
        ))}
      </nav>

      {/* Collapsible Reviewer Quick Guide */}
      {showGuide && (
        <div className="border border-ink bg-paper/90 p-3 mt-1 font-mono text-xs space-y-1.5 no-print">
          <p className="text-[10px] uppercase tracking-widest text-ink-soft">
            Stage 3 Reviewer Quick Guide (Read-Only)
          </p>
          <ol className="grid sm:grid-cols-2 lg:grid-cols-4 gap-2 text-[11px] text-ink">
            <li className="border border-paper-line p-2">
              <strong className="block text-[10px] uppercase text-steel">1. Calibrate Weights</strong>
              Use <em>Balanced</em>, <em>Cost</em>, <em>Speed</em>, or drag sliders (<em>CUSTOM</em>) to re-rank eligible vendors.
            </li>
            <li className="border border-paper-line p-2">
              <strong className="block text-[10px] uppercase text-steel">2. Inspect Evidence</strong>
              Click any check row on a Routing Card to open grounded citations &amp; source snippets.
            </li>
            <li className="border border-paper-line p-2">
              <strong className="block text-[10px] uppercase text-steel">3. Compare Revisions</strong>
              Use <em>Compare Runs</em> to diff rank shifts, price/lead deltas, and resolved conflicts by <code>run_id</code>.
            </li>
            <li className="border border-paper-line p-2">
              <strong className="block text-[10px] uppercase text-steel">4. Export Audit Memo</strong>
              Download the Stage 4 Pre-Award Memo CSV for stakeholder sign-off before ERP PO award.
            </li>
          </ol>
        </div>
      )}
    </div>
  )
}
