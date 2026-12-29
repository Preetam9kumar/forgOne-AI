import { useEffect, useState, useCallback, useRef } from 'react'
import { api } from './api'
import Header from './components/Header'
import BoundaryStrip from './components/BoundaryStrip'
import RoutingCard from './components/RoutingCard'
import ShortlistManifest from './components/ShortlistManifest'
import PriorityDials from './components/PriorityDials'
import ExplainDrawer from './components/ExplainDrawer'
import AuditEvalModal from './components/AuditEvalModal'
import SensitivityCard from './components/SensitivityCard'
import RunDiffPanel from './components/RunDiffPanel'
import CreateRfqModal from './components/CreateRfqModal'
import QuoteIntakeModal from './components/QuoteIntakeModal'
import OverrideModal from './components/OverrideModal'
import AwardPoModal from './components/AwardPoModal'
import DraftMessageModal from './components/DraftMessageModal'
import { SkeletonCard, SkeletonManifest } from './components/SkeletonLoader'
import { formatAuditReason } from './utils/formatReason'

const DEFAULT_WEIGHTS = {
  price: 0.35,
  lead_time_days: 0.25,
  quality_score: 0.25,
  sustainability_score: 0.15,
}

export default function App() {
  const [eligibility, setEligibility] = useState([])
  const [rankingData, setRankingData] = useState({ ranked: [], excluded: [] })
  const [sensitivityData, setSensitivityData] = useState(null)
  const [weights, setWeights] = useState(DEFAULT_WEIGHTS)
  const [inspection, setInspection] = useState(null)
  const [status, setStatus] = useState('loading') // loading | ready | needs-ingest | error
  const [errorMsg, setErrorMsg] = useState(null)
  const [showUploadModal, setShowUploadModal] = useState(false)
  const [showAuditModal, setShowAuditModal] = useState(false)
  const [showRunDiff, setShowRunDiff] = useState(false)
  const [activeStage, setActiveStage] = useState(3)
  const [showRfqModal, setShowRfqModal] = useState(false)
  const [showQuoteModal, setShowQuoteModal] = useState(false)
  const [showOverrideModal, setShowOverrideModal] = useState(false)
  const [showPoModal, setShowPoModal] = useState(false)
  const [showDraftModal, setShowDraftModal] = useState(false)
  const [rfqs, setRfqs] = useState([])
  const [healthInfo, setHealthInfo] = useState(null)
  const [wakingMsg, setWakingMsg] = useState(null)
  const fileInputRef = useRef(null)

  const loadAll = useCallback(async (currentWeights) => {
    try {
      const [elig, rank, sens, rfqList] = await Promise.all([
        api.eligibility(),
        api.rankings(currentWeights),
        api.sensitivity(),
        api.listRfqs().catch(() => []),
      ])
      setEligibility(elig)
      setRankingData(rank)
      setSensitivityData(sens)
      setRfqs(rfqList)
      setWakingMsg(null)
      setStatus('ready')
    } catch (err) {
      setStatus('needs-ingest')
      setErrorMsg(err.message)
    }
  }, [])

  useEffect(() => {
    let cancelled = false
    async function bootWithBackoff() {
      const delays = [0, 2000, 4000]
      for (let i = 0; i < delays.length; i++) {
        if (cancelled) return
        if (delays[i] > 0) {
          setWakingMsg('Waking up backend server (free-tier cold start)...')
          await new Promise((r) => setTimeout(r, delays[i]))
        }
        try {
          const h = await api.health()
          if (cancelled) return
          setHealthInfo(h)
          setWakingMsg(null)
          await loadAll(DEFAULT_WEIGHTS)
          return
        } catch {
          if (i === delays.length - 1 && !cancelled) {
            setWakingMsg(null)
            await loadAll(DEFAULT_WEIGHTS)
          }
        }
      }
    }
    bootWithBackoff()
    return () => {
      cancelled = true
    }
  }, [loadAll])

  const handleWeightsChange = (next) => {
    setWeights(next)
    loadAll(next)
  }

  const handleIngestDefault = async () => {
    setStatus('loading')
    setErrorMsg(null)
    try {
      await api.ingest()
      await loadAll(weights)
      setShowUploadModal(false)
    } catch (err) {
      setStatus('needs-ingest')
      setErrorMsg(err.message)
    }
  }

  const handleFileUpload = (e) => {
    const file = e.target.files?.[0]
    if (!file) return

    const reader = new FileReader()
    reader.onload = async (event) => {
      try {
        const json = JSON.parse(event.target?.result)
        setStatus('loading')
        setErrorMsg(null)
        await api.ingest(json)
        await loadAll(weights)
        setShowUploadModal(false)
      } catch (err) {
        setStatus('needs-ingest')
        setErrorMsg(`Failed to ingest custom pack: ${err.message}`)
      }
    }
    reader.readAsText(file)
  }

  const handleInspect = async (supplierId, field) => {
    setInspection({ supplierId, field, loading: true, result: null, error: null })
    try {
      const result = await api.explain(supplierId, field)
      setInspection({ supplierId, field, loading: false, result, error: null })
    } catch (err) {
      setInspection({ supplierId, field, loading: false, result: null, error: err.message })
    }
  }

  const handleExportMemo = async () => {
    const runId = rankingData.run_id || healthInfo?.latest_run_id || 'unknown'
    let checksum = 'unavailable'
    try {
      const runs = await api.runs()
      const active = runs.find((r) => r.run_id === runId) || runs[0]
      if (active?.checksum_sha256) checksum = active.checksum_sha256
    } catch {
      // keep fallback
    }
    const total =
      weights.price + weights.lead_time_days + weights.quality_score + weights.sustainability_score || 1
    const norm = {
      cost: Math.round((weights.price / total) * 100),
      speed: Math.round((weights.lead_time_days / total) * 100),
      quality: Math.round((weights.quality_score / total) * 100),
      sustainability: Math.round((weights.sustainability_score / total) * 100),
    }
    const rows = [
      ['ForgeOne AI — Stage 3 Pre-Award Decision Audit Memo'],
      ['Product', 'Precision Enclosure Assembly'],
      ['Run ID', runId],
      ['SHA-256 Checksum', checksum],
      ['Normalized Weights', `Cost ${norm.cost}% | Speed ${norm.speed}% | Quality ${norm.quality}% | Sustainability ${norm.sustainability}%`],
      ['Notice', 'Generated by ForgeOne AI — Pre-Award Decision Support Only. Final vendor selection and PO execution occur in your ERP.'],
      [],
      ['RANKED ELIGIBLE SHORTLIST'],
      ['Rank', 'Supplier', 'Price (USD)', 'Lead Time (Days)', 'Composite Score'],
      ...(rankingData.ranked || []).map((r) => [
        r.rank,
        r.supplier_id,
        r.price?.toFixed(2) ?? '',
        r.lead_time_days ?? '',
        `${Math.round((r.score ?? 0) * 100)}%`,
      ]),
      [],
      ['HELD / DISQUALIFIED SUPPLIERS'],
      ['Supplier ID', 'Supplier Name', 'Disqualification Reason'],
      ...(rankingData.excluded || []).map((s) => [
        s.supplier_id,
        s.supplier_name,
        formatAuditReason(s.reasons?.[0] || ''),
      ]),
    ]
    const csv = rows
      .map((line) => line.map((cell) => `"${String(cell).replaceAll('"', '""')}"`).join(','))
      .join('\n')
    const blob = new Blob([csv], { type: 'text/csv;charset=utf-8;' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `forgeone-audit-memo-${runId}.csv`
    a.click()
    URL.revokeObjectURL(url)
  }

  const handleSelectStage = (stageId) => {
    setActiveStage(stageId)
    if (stageId === 1) setShowRfqModal(true)
    if (stageId === 2) setShowQuoteModal(true)
    if (stageId === 4) setShowOverrideModal(true)
    if (stageId === 5) setShowPoModal(true)
  }

  const stats = {
    total: eligibility.length,
    eligible: eligibility.filter((s) => s.eligible).length,
  }

  if (status === 'needs-ingest' || status === 'error') {
    return (
      <div className="min-h-screen flex items-center justify-center px-6 py-12">
        <div className="border-2 border-ink bg-paper px-8 py-6 max-w-lg text-center space-y-4">
          <p className="font-mono text-[10px] tracking-widest uppercase text-ink-soft">
            Setup required
          </p>
          <h1 className="font-semibold text-xl">No Challenge Pack Loaded</h1>
          <p className="text-sm text-ink-soft">
            Load the default synthetic challenge pack or upload a custom challenge pack JSON file to evaluate suppliers.
          </p>

          <div className="flex flex-col sm:flex-row gap-3 justify-center pt-2">
            <button
              onClick={handleIngestDefault}
              className="font-mono text-xs uppercase tracking-wide border-2 border-ink px-4 py-2 hover:bg-ink hover:text-paper transition-colors"
            >
              Load Sample Data
            </button>

            <button
              onClick={() => fileInputRef.current?.click()}
              className="font-mono text-xs uppercase tracking-wide border-2 border-steel text-steel px-4 py-2 hover:bg-steel hover:text-paper transition-colors"
            >
              Upload Custom JSON
            </button>
            <input
              type="file"
              ref={fileInputRef}
              onChange={handleFileUpload}
              accept=".json"
              className="hidden"
            />
          </div>

          {errorMsg && (
            <p className="font-mono text-[11px] text-stamp-fail mt-3 break-words text-left bg-stamp-fail/10 p-2 border border-stamp-fail">
              {errorMsg}
            </p>
          )}
        </div>
      </div>
    )
  }

  return (
    <div className="min-h-screen">
      <Header productName="Precision Enclosure Assembly" stats={stats} />
      <BoundaryStrip
        activeStage={activeStage}
        onSelectStage={handleSelectStage}
        onOpenAudit={() => setShowAuditModal(true)}
        onExportMemo={handleExportMemo}
      />

      {wakingMsg && (
        <div className="bg-steel/10 border-b border-steel px-6 py-2 font-mono text-xs text-steel">
          {wakingMsg}
        </div>
      )}

      <AuditEvalModal
        open={showAuditModal}
        onClose={() => setShowAuditModal(false)}
        health={healthInfo}
      />
      <CreateRfqModal
        open={showRfqModal}
        onClose={() => {
          setShowRfqModal(false)
          setActiveStage(3)
        }}
        onCreated={() => loadAll(weights)}
      />
      <QuoteIntakeModal
        open={showQuoteModal}
        onClose={() => {
          setShowQuoteModal(false)
          setActiveStage(3)
        }}
        rfqs={rfqs}
        onSubmitted={() => loadAll(weights)}
      />
      <OverrideModal
        open={showOverrideModal}
        onClose={() => {
          setShowOverrideModal(false)
          setActiveStage(3)
        }}
        eligibility={eligibility}
        runId={rankingData.run_id || healthInfo?.latest_run_id}
        onUpdated={() => loadAll(weights)}
      />
      <AwardPoModal
        open={showPoModal}
        onClose={() => {
          setShowPoModal(false)
          setActiveStage(3)
        }}
        ranked={rankingData.ranked}
        rfqs={rfqs}
        runId={rankingData.run_id || healthInfo?.latest_run_id}
        onCreated={() => loadAll(weights)}
      />
      <DraftMessageModal
        open={showDraftModal}
        onClose={() => setShowDraftModal(false)}
        eligibility={eligibility}
        runId={rankingData.run_id || healthInfo?.latest_run_id}
      />

      <main className="px-6 py-6 max-w-6xl mx-auto space-y-6">
        <div className="flex flex-col md:flex-row md:items-start justify-between gap-4">
          <div className="flex-1 min-w-0">
            <PriorityDials weights={weights} onChange={handleWeightsChange} />
          </div>
          <div className="flex md:flex-col justify-end gap-2 shrink-0">
            <button
              onClick={() => setShowUploadModal(true)}
              className="font-mono text-[10px] uppercase tracking-wider border border-ink px-3 py-2 hover:bg-ink hover:text-paper transition-colors whitespace-nowrap"
            >
              + Change Data Pack
            </button>
            <button
              onClick={() => setShowRunDiff((v) => !v)}
              className={`font-mono text-[10px] uppercase tracking-wider border border-ink px-3 py-2 transition-colors whitespace-nowrap ${
                showRunDiff ? 'bg-ink text-paper' : 'hover:bg-ink hover:text-paper'
              }`}
            >
              Compare Runs
            </button>
            <button
              onClick={() => setShowDraftModal(true)}
              className="font-mono text-[10px] uppercase tracking-wider border border-steel text-steel px-3 py-2 hover:bg-steel hover:text-paper transition-colors whitespace-nowrap"
            >
              Draft Email
            </button>
          </div>
        </div>

        <RunDiffPanel open={showRunDiff} onClose={() => setShowRunDiff(false)} />

        {showUploadModal && (
          <div
            className="fixed inset-0 bg-ink/50 flex items-center justify-center p-4 z-50"
            role="dialog"
            aria-modal="true"
            aria-label="Ingest Challenge Pack"
            onClick={() => setShowUploadModal(false)}
          >
            <div
              className="border-2 border-ink bg-paper p-6 max-w-md w-full space-y-4 shadow-xl"
              onClick={(e) => e.stopPropagation()}
            >
              <div className="flex justify-between items-center border-b border-ink pb-2">
                <h3 className="font-semibold text-sm uppercase font-mono">Change / Ingest Data Pack</h3>
                <button
                  onClick={() => setShowUploadModal(false)}
                  aria-label="Close Data Pack modal"
                  className="font-mono text-xs border border-ink px-2 py-0.5 hover:bg-ink hover:text-paper"
                >
                  ✕
                </button>
              </div>
              <p className="text-xs text-ink-soft">
                Choose to reload the standard benchmark dataset or upload a new JSON pack payload.
              </p>
              <div className="flex flex-col gap-2 pt-2">
                <button
                  onClick={handleIngestDefault}
                  className="font-mono text-xs uppercase border border-ink p-2 text-center hover:bg-ink hover:text-paper"
                >
                  Reload Sample Data
                </button>
                <button
                  onClick={() => fileInputRef.current?.click()}
                  className="font-mono text-xs uppercase border border-steel text-steel p-2 text-center hover:bg-steel hover:text-paper"
                >
                  Upload JSON File
                </button>
                <input
                  type="file"
                  ref={fileInputRef}
                  onChange={(e) => {
                    handleFileUpload(e)
                    e.target.value = ''
                  }}
                  accept=".json"
                  className="hidden"
                />
              </div>
            </div>
          </div>
        )}

        <div className="grid md:grid-cols-2 gap-6 items-start">
          <div className="space-y-4">
            <p className="font-mono text-[10px] tracking-widest uppercase text-ink-soft">
              Eligibility screen — routing cards
            </p>
            <div className="space-y-4">
              {status === 'loading' ? (
                <>
                  <SkeletonCard />
                  <SkeletonCard />
                </>
              ) : (
                eligibility.map((s) => (
                  <RoutingCard key={s.supplier_id} supplier={s} onInspect={handleInspect} />
                ))
              )}
            </div>
          </div>

          <div className="space-y-4 md:sticky md:top-6">
            <p className="font-mono text-[10px] tracking-widest uppercase text-ink-soft">
              Ranking
            </p>
            {status === 'loading' ? (
              <SkeletonManifest />
            ) : (
              <>
                <ShortlistManifest
                  ranked={rankingData.ranked}
                  excluded={rankingData.excluded}
                  onExportMemo={handleExportMemo}
                />
                <SensitivityCard sensitivity={sensitivityData} />
              </>
            )}
            <ExplainDrawer inspection={inspection} onClose={() => setInspection(null)} />
          </div>
        </div>
      </main>
    </div>
  )
}

