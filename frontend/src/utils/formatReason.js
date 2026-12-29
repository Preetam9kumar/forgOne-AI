/** Converts raw backend eligibility strings into plain-English audit copy. */
export function formatAuditReason(raw) {
  if (!raw || typeof raw !== 'string') return ''

  // Missing data: "No source data found for 'lead_time_days'."
  const missingMatch = raw.match(/^No source data found for '([^']+)'\.?$/i)
  if (missingMatch) {
    const field = missingMatch[1].replaceAll('_', ' ')
    return `Missing required data: ${field} (no source document provided)`
  }

  // Conflicting data: "Conflicting values for 'capacity_units_per_month': 4000 (a.pdf), 6500 (b.pdf)"
  const conflictMatch = raw.match(/^Conflicting values for '([^']+)':\s*(.+)$/i)
  if (conflictMatch) {
    const field = conflictMatch[1].replaceAll('_', ' ')
    return `Conflicting ${field} across sources: ${conflictMatch[2]}`
  }

  // Rule pass/fail: "certification=['ISO14001'] fails contains 'ISO9001' [source: DeltaForge_Profile.pdf / certifications]"
  const ruleMatch = raw.match(
    /^([a-zA-Z0-9_]+)=(.+?)\s+(satisfies|fails)\s+(>=|<=|==|in|contains)\s+(.+?)(?:\s+\[source:\s*(.+?)\])?$/
  )
  if (ruleMatch) {
    const [, fieldRaw, foundRaw, verb, op, reqRaw, source] = ruleMatch
    const field = fieldRaw.replaceAll('_', ' ')
    const found = foundRaw.replaceAll("'", '')
    const req = reqRaw.replaceAll("'", '')
    const srcSuffix = source ? ` (${source})` : ''

    if (verb === 'fails') {
      if (op === 'contains') {
        return `Missing required ${field}: ${req} (found: ${found})${srcSuffix}`
      }
      return `Failed ${field}: ${found} does not meet ${op} ${req}${srcSuffix}`
    }
    if (op === 'contains') {
      return `Verified ${field}: includes ${req}${srcSuffix}`
    }
    return `Verified ${field}: ${found} (${op} ${req})${srcSuffix}`
  }

  return raw
}
