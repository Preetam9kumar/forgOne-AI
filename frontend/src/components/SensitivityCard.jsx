const SCENARIO_LABELS = {
  balanced: 'Balanced',
  cost_priority: 'Cost',
  speed_priority: 'Speed',
  sustainability_priority: 'Green',
}

export default function SensitivityCard({ sensitivity }) {
  if (!sensitivity || !sensitivity.ranks || sensitivity.ranks.length === 0) return null

  const scenarios = sensitivity.scenarios || []
  const topByScenario = {}
  scenarios.forEach((sc) => {
    const winner = sensitivity.ranks.find((r) => r[sc] === 1)
    if (winner) topByScenario[sc] = winner.supplier_id
  })
  const uniqueWinners = new Set(Object.values(topByScenario))
  const holdsAcrossAll = uniqueWinners.size === 1

  return (
    <div className="border border-ink bg-paper/60">
      <div className="px-4 py-2 border-b border-ink flex items-center justify-between gap-2">
        <div>
          <p className="font-mono text-[10px] tracking-widest uppercase text-ink-soft">
            Sensitivity Matrix
          </p>
          <h3 className="font-semibold text-xs">Rank Stability Across Presets</h3>
        </div>
        <span
          className={`font-mono text-[10px] uppercase px-2 py-0.5 border ${
            holdsAcrossAll ? 'border-ink text-ink' : 'border-steel text-steel'
          }`}
        >
          {holdsAcrossAll ? '#1 Holds Across All' : 'Rank Shifts Under Presets'}
        </span>
      </div>

      <div className="overflow-x-auto">
        <table className="w-full text-xs font-mono">
          <thead>
            <tr className="text-[10px] uppercase text-ink-soft border-b border-paper-line">
              <th className="text-left px-3 py-1.5">Supplier</th>
              {scenarios.map((sc) => (
                <th key={sc} className="text-center px-2 py-1.5">
                  {SCENARIO_LABELS[sc] || sc}
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y divide-paper-line">
            {sensitivity.ranks.map((row) => (
              <tr key={row.supplier_id}>
                <td className="px-3 py-1.5 font-sans font-medium capitalize text-ink">
                  {row.supplier_id}
                </td>
                {scenarios.map((sc) => {
                  const r = row[sc]
                  return (
                    <td
                      key={sc}
                      className={`text-center px-2 py-1.5 tabular-nums ${
                        r === 1 ? 'font-semibold text-ink bg-ink/10' : 'text-ink-soft'
                      }`}
                    >
                      #{r}
                    </td>
                  )
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}
