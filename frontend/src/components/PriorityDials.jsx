const DIALS = [
  { key: 'price', label: 'Cost' },
  { key: 'lead_time_days', label: 'Speed' },
  { key: 'quality_score', label: 'Quality' },
  { key: 'sustainability_score', label: 'Sustainability' },
]

const PRESETS = {
  balanced: { price: 0.35, lead_time_days: 0.25, quality_score: 0.25, sustainability_score: 0.15 },
  cost_priority: { price: 0.6, lead_time_days: 0.15, quality_score: 0.15, sustainability_score: 0.10 },
  speed_priority: { price: 0.15, lead_time_days: 0.6, quality_score: 0.15, sustainability_score: 0.10 },
}

function matchesPreset(weights, preset) {
  return DIALS.every((d) => Math.round((weights[d.key] ?? 0) * 100) === Math.round(preset[d.key] * 100))
}

export default function PriorityDials({ weights, onChange }) {
  const total = DIALS.reduce((sum, d) => sum + (weights[d.key] ?? 0), 0) || 1
  const isCustom = !Object.values(PRESETS).some((preset) => matchesPreset(weights, preset))

  return (
    <div className="border border-ink px-4 py-3 w-full">
      <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
        <p className="font-mono text-[10px] tracking-widest uppercase text-ink-soft">
          Priority calibration
          <span className="ml-2 text-ink/70">(normalized to 100%)</span>
        </p>
        <div className="flex flex-wrap items-center gap-1.5">
          {Object.keys(PRESETS).map((name) => {
            const active = matchesPreset(weights, PRESETS[name])
            return (
              <button
                key={name}
                onClick={() => onChange(PRESETS[name])}
                className={`font-mono text-[10px] uppercase tracking-wide border border-ink px-2 py-1 transition-colors ${
                  active
                    ? 'bg-ink text-paper'
                    : 'bg-paper text-ink hover:bg-ink hover:text-paper'
                }`}
              >
                {name.replace('_priority', '')}
              </button>
            )
          })}
          {isCustom && (
            <span className="font-mono text-[10px] uppercase tracking-wide border border-steel bg-steel text-paper px-2 py-1">
              Custom
            </span>
          )}
        </div>
      </div>

      <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
        {DIALS.map((dial) => {
          const rawPct = Math.round((weights[dial.key] ?? 0) * 100)
          const normPct = Math.round(((weights[dial.key] ?? 0) / total) * 100)
          return (
            <label key={dial.key} className="block">
              <div className="flex justify-between font-mono text-[11px] text-ink-soft mb-1">
                <span className="uppercase tracking-wide">{dial.label}</span>
                <span className="tabular-nums text-ink">{normPct}%</span>
              </div>
              <input
                type="range"
                min="0"
                max="100"
                value={rawPct}
                onChange={(e) => onChange({ ...weights, [dial.key]: Number(e.target.value) / 100 })}
                className="w-full accent-steel"
                aria-label={`${dial.label} weight`}
              />
            </label>
          )
        })}
      </div>
    </div>
  )
}
