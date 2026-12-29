const BASE_URL = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000'
const INGEST_API_KEY = import.meta.env.VITE_INGEST_API_KEY

function authHeaders(extra = {}) {
  return {
    ...(INGEST_API_KEY ? { 'X-API-KEY': INGEST_API_KEY } : {}),
    ...extra,
  }
}

async function request(path, options = {}) {
  const res = await fetch(`${BASE_URL}${path}`, options)
  if (!res.ok) {
    const body = await res.text()
    throw new Error(`${options.method || 'GET'} ${path} -> ${res.status}: ${body}`)
  }
  return res.json()
}

export const api = {
  health: () => request('/health'),
  evalLatest: () => request('/eval/latest'),
  runs: () => request('/runs'),
  runsDiff: (baseRunId, compareRunId) => {
    const params = new URLSearchParams()
    if (baseRunId) params.set('base_run_id', baseRunId)
    if (compareRunId) params.set('compare_run_id', compareRunId)
    const qs = params.toString()
    return request(qs ? `/runs/diff?${qs}` : '/runs/diff')
  },
  ingest: (packData) =>
    request('/ingest', {
      method: 'POST',
      headers: authHeaders(packData ? { 'Content-Type': 'application/json' } : {}),
      body: packData ? JSON.stringify(packData) : undefined,
    }),
  eligibility: (runId) =>
    request(runId ? `/eligibility?run_id=${encodeURIComponent(runId)}` : '/eligibility'),
  rankings: (weights, runId) => {
    const params = new URLSearchParams({
      w_price: weights.price,
      w_lead_time: weights.lead_time_days,
      w_quality: weights.quality_score,
      w_sustainability: weights.sustainability_score,
      ...(runId ? { run_id: runId } : {}),
    })
    return request(`/rankings?${params}`)
  },
  sensitivity: (runId) =>
    request(runId ? `/rankings/sensitivity?run_id=${encodeURIComponent(runId)}` : '/rankings/sensitivity'),
  baseline: (runId) =>
    request(runId ? `/rankings/baseline?run_id=${encodeURIComponent(runId)}` : '/rankings/baseline'),
  explain: (supplierId, criterion, runId) => {
    const params = new URLSearchParams({
      criterion,
      ...(runId ? { run_id: runId } : {}),
    })
    return request(`/suppliers/${supplierId}/explain?${params}`)
  },

  // Stage 1: RFQs
  listRfqs: () => request('/rfqs'),
  createRfq: (payload) =>
    request('/rfqs', {
      method: 'POST',
      headers: authHeaders({ 'Content-Type': 'application/json' }),
      body: JSON.stringify(payload),
    }),

  // Stage 2: Quotes & Document Ingest
  submitQuote: (rfqId, payload) =>
    request(`/rfqs/${encodeURIComponent(rfqId)}/quotes`, {
      method: 'POST',
      headers: authHeaders({ 'Content-Type': 'application/json' }),
      body: JSON.stringify(payload),
    }),
  ingestDocument: (file, productId = 'prod-001') => {
    const form = new FormData()
    form.append('file', file)
    return request(`/ingest/document?product_id=${encodeURIComponent(productId)}`, {
      method: 'POST',
      headers: authHeaders(),
      body: form,
    })
  },

  // Stage 4: Overrides & Decisions
  overrideField: (supplierId, payload) =>
    request(`/suppliers/${encodeURIComponent(supplierId)}/override`, {
      method: 'POST',
      headers: authHeaders({ 'Content-Type': 'application/json' }),
      body: JSON.stringify(payload),
    }),
  listDecisions: (runId) =>
    request(runId ? `/decisions?run_id=${encodeURIComponent(runId)}` : '/decisions'),
  recordDecision: (payload) =>
    request('/decisions', {
      method: 'POST',
      headers: authHeaders({ 'Content-Type': 'application/json' }),
      body: JSON.stringify(payload),
    }),

  // Stage 5: Draft Messages & Purchase Orders
  draftMessage: (supplierId, payload) =>
    request(`/suppliers/${encodeURIComponent(supplierId)}/draft-message`, {
      method: 'POST',
      headers: authHeaders({ 'Content-Type': 'application/json' }),
      body: JSON.stringify(payload),
    }),
  createPo: (payload) =>
    request('/purchase-orders', {
      method: 'POST',
      headers: authHeaders({ 'Content-Type': 'application/json' }),
      body: JSON.stringify(payload),
    }),
  getPoCsvUrl: (poNumber) => `${BASE_URL}/purchase-orders/${encodeURIComponent(poNumber)}?format=csv`,
}
