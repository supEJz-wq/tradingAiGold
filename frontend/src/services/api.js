const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL || 'http://127.0.0.1:8000/api/v1'

async function requestJson(path, options = {}) {
  const { method = 'GET', body } = options
  const headers = { Accept: 'application/json' }
  if (body !== undefined) {
    headers['Content-Type'] = 'application/json'
  }

  const response = await fetch(`${API_BASE_URL}${path}`, {
    method,
    headers,
    body: body !== undefined ? JSON.stringify(body) : undefined,
  })

  const payload = await response.json().catch(() => null)
  if (!response.ok) {
    const detail = payload?.detail
    const message =
      typeof detail === 'string'
        ? detail
        : Array.isArray(detail)
          ? detail.map((d) => d.msg || JSON.stringify(d)).join('; ')
          : `Request failed with status ${response.status}`
    throw new Error(message)
  }
  return payload
}

// Health (Phase 1)
export function getApiHealth() {
  return requestJson('/health')
}

export function getDatabaseHealth() {
  return requestJson('/health/db')
}

// Market Data (Phase 2)
export function getMt5Status() {
  return requestJson('/market-data/status')
}

export function getSymbols() {
  return requestJson('/market-data/symbols')
}

export function getCandles({ symbolId, timeframe = 'M15', limit = 300 }) {
  const params = new URLSearchParams({
    symbol_id: String(symbolId),
    timeframe,
    limit: String(limit),
  })
  return requestJson(`/market-data/candles?${params.toString()}`)
}

export function getMarketDataPatterns({ symbolId, timeframe = 'M15', limit = 600 }) {
  const params = new URLSearchParams({
    symbol_id: String(symbolId),
    timeframe,
    limit: String(limit),
  })
  return requestJson(`/market-data/patterns?${params.toString()}`)
}

export function getImports(limit = 30) {
  return requestJson(`/market-data/imports?limit=${limit}`)
}

export function getQualityIssues({ timeframe, severity, limit = 100 } = {}) {
  const params = new URLSearchParams({ limit: String(limit) })
  if (timeframe) params.set('timeframe', timeframe)
  if (severity) params.set('severity', severity)
  return requestJson(`/market-data/quality-issues?${params.toString()}`)
}

export function triggerMt5Sync({
  timeframes = ['M15', 'H1', 'H4', 'D1'],
  historyYears = 5,
  incremental = true,
} = {}) {
  return requestJson('/market-data/sync', {
    method: 'POST',
    body: {
      timeframes,
      history_years: historyYears,
      incremental,
    },
  })
}

// Live candle stream (WebSocket). Returns an unsubscribe function.
export function openMarketDataStream({
  timeframe = 'M15',
  intervalSeconds = 2,
  onCandle,
  onStatus,
  onError,
} = {}) {
  if (typeof WebSocket === 'undefined') return () => {}

  const wsBase = API_BASE_URL.replace(/^http/, 'ws')
  const params = new URLSearchParams({
    timeframe,
    interval_seconds: String(intervalSeconds),
  })
  const ws = new WebSocket(`${wsBase}/market-data/stream?${params.toString()}`)

  ws.onmessage = (event) => {
    try {
      const message = JSON.parse(event.data)
      if (message.type === 'candle') onCandle?.(message.candle)
      else if (message.type === 'status') onStatus?.(message)
      else if (message.type === 'error') onError?.(message.detail)
    } catch {
      // Ignore malformed frames.
    }
  }
  ws.onerror = () => onError?.('Live stream connection error')

  return () => ws.close()
}

// Multi-Timeframe Analysis (Phase 3)
export function getAnalysisSummary(symbolId) {
  return requestJson(`/analysis/summary?symbol_id=${symbolId}`)
}

export function getAnalysisFeatures(symbolId, limit = 100) {
  return requestJson(`/analysis/features?symbol_id=${symbolId}&limit=${limit}`)
}

// AI Training & Model Registry (Phase 4)
export function startTraining(payload) {
  return requestJson('/training/start', {
    method: 'POST',
    body: payload,
  })
}

export function getTrainingSessions(limit = 50) {
  return requestJson(`/training/sessions?limit=${limit}`)
}

export function getModels(limit = 50) {
  return requestJson(`/models?limit=${limit}`)
}

export function approveModel(modelId) {
  return requestJson(`/models/${modelId}/approve`, { method: 'POST' })
}

export function rejectModel(modelId) {
  return requestJson(`/models/${modelId}/reject`, { method: 'POST' })
}

// Backtesting (Phase 5)
export function runBacktest(payload) {
  return requestJson('/backtests/run', {
    method: 'POST',
    body: payload,
  })
}

export function getBacktests(limit = 50) {
  return requestJson(`/backtests?limit=${limit}`)
}

export function getBacktestDetail(runId) {
  return requestJson(`/backtests/${runId}`)
}

export function getBacktestTrades(runId, limit = 1000) {
  return requestJson(`/backtests/${runId}/trades?limit=${limit}`)
}

export function compareBacktests(runIds) {
  const params = new URLSearchParams()
  runIds.forEach((id) => params.append('run_ids', String(id)))
  return requestJson(`/backtests/compare?${params.toString()}`)
}

export function runCostSensitivity(payload) {
  return requestJson('/backtests/sensitivity', {
    method: 'POST',
    body: payload,
  })
}

// Risk Management (Phase 6)
export function getRiskConfig() {
  return requestJson('/risk/config')
}

export function updateRiskConfig(payload) {
  return requestJson('/risk/config', {
    method: 'PUT',
    body: payload,
  })
}

export function resetRiskConfig() {
  return requestJson('/risk/config/reset-defaults', {
    method: 'POST',
  })
}

export function getEmergencyStop() {
  return requestJson('/risk/emergency-stop')
}

export function triggerEmergencyStop(reason) {
  return requestJson('/risk/emergency-stop', {
    method: 'POST',
    body: { reason },
  })
}

export function resetEmergencyStop({ confirmManualReactivation, note }) {
  return requestJson('/risk/emergency-stop/reset', {
    method: 'POST',
    body: {
      confirm_manual_reactivation: confirmManualReactivation,
      note,
    },
  })
}

export function validateTrade(payload) {
  return requestJson('/risk/validate', {
    method: 'POST',
    body: payload,
  })
}

export function getRiskEvents({ eventType, limit = 100 } = {}) {
  const params = new URLSearchParams({ limit: String(limit) })
  if (eventType) params.set('event_type', eventType)
  return requestJson(`/risk/events?${params.toString()}`)
}

// Real-Time Signals (Phase 8 — Signal Only)
export function evaluateSignal(payload) {
  return requestJson('/signals/evaluate', {
    method: 'POST',
    body: payload,
  })
}

export function getLatestSignal(symbolId) {
  const query = symbolId ? `?symbol_id=${symbolId}` : ''
  return requestJson(`/signals/latest${query}`)
}

export function getSignals({ symbolId, limit = 100 } = {}) {
  const params = new URLSearchParams({ limit: String(limit) })
  if (symbolId) params.set('symbol_id', String(symbolId))
  return requestJson(`/signals?${params.toString()}`)
}

export function getSignalForwardReport(symbolId, maxCandleAgeMinutes = 30) {
  return requestJson(
    `/signals/forward-report?symbol_id=${symbolId}&max_candle_age_minutes=${maxCandleAgeMinutes}`,
  )
}

export function getSignalMonitorStatus() {
  return requestJson('/signals/monitor/status')
}

export function startSignalMonitor(payload) {
  return requestJson('/signals/monitor/start', {
    method: 'POST',
    body: payload,
  })
}

export function stopSignalMonitor() {
  return requestJson('/signals/monitor/stop', { method: 'POST' })
}

export function getSignalsEngineMode() {
  return requestJson('/signals/mode')
}

export function setSignalsEngineMode(mode) {
  return requestJson('/signals/mode', {
    method: 'POST',
    body: { mode },
  })
}

export function getSignalsSecondBrain() {
  return requestJson('/signals/second-brain')
}

export function setSignalsSecondBrain(enabled) {
  return requestJson('/signals/second-brain', {
    method: 'POST',
    body: { enabled },
  })
}

// MT5 Demo Auto Trading (Phase 9 — Demo Account Only)
export function getDemoTradingStatus() {
  return requestJson('/demo-trading/status')
}

export function setDemoAutoTrading({ enabled, confirmDemoOnly = false }) {
  return requestJson('/demo-trading/auto-trading', {
    method: 'POST',
    body: {
      enabled,
      confirm_demo_only: confirmDemoOnly,
    },
  })
}

export function setDemoSecondBrain(enabled) {
  return requestJson('/demo-trading/second-brain', {
    method: 'POST',
    body: {
      enabled,
    },
  })
}

export function setDemoNewsMode(mode) {
  return requestJson('/demo-trading/news-mode', {
    method: 'POST',
    body: {
      mode,
    },
  })
}

export function executeDemoSignal(payload) {
  return requestJson('/demo-trading/execute-signal', {
    method: 'POST',
    body: payload,
  })
}

export function getDemoOpenPositions() {
  return requestJson('/demo-trading/positions')
}

export function closeDemoPosition(positionTicket, { confirmClose, reason }) {
  return requestJson(`/demo-trading/positions/${positionTicket}/close`, {
    method: 'POST',
    body: {
      confirm_close: confirmClose,
      reason,
    },
  })
}

export function reconcileDemoPositions() {
  return requestJson('/demo-trading/reconcile', { method: 'POST' })
}

export function getDemoTrades(limit = 100) {
  return requestJson(`/demo-trading/trades?limit=${limit}`)
}

export function getDemoPerformanceReport() {
  return requestJson('/demo-trading/report')
}

// Second Brain — wins-only strategy knowledge graph (Phase 11)
export function getBrainGraph() {
  return requestJson('/brain/graph')
}

export function createBrainNode(payload) {
  return requestJson('/brain/nodes', { method: 'POST', body: payload })
}

export function updateBrainNode(nodeId, payload) {
  return requestJson(`/brain/nodes/${nodeId}`, { method: 'PUT', body: payload })
}

export function deleteBrainNode(nodeId) {
  return requestJson(`/brain/nodes/${nodeId}`, { method: 'DELETE' })
}

export function saveBrainNodePosition(nodeId, posX, posY) {
  return requestJson(`/brain/nodes/${nodeId}/position`, {
    method: 'PUT',
    body: { pos_x: posX, pos_y: posY },
  })
}

export function createBrainLink(payload) {
  return requestJson('/brain/links', { method: 'POST', body: payload })
}

export function deleteBrainLink(linkId) {
  return requestJson(`/brain/links/${linkId}`, { method: 'DELETE' })
}

export function harvestBrainWins() {
  return requestJson('/brain/harvest', { method: 'POST' })
}

// Phase 12: News trading & bias engine
export function getNewsBias(lookbackHours = 72) {
  return requestJson(`/news/bias?lookback_hours=${lookbackHours}`)
}

export function getNewsEvents({ upcomingOnly = false, impact = '', limit = 50 } = {}) {
  const params = new URLSearchParams({
    upcoming_only: String(upcomingOnly),
    limit: String(limit),
  })
  if (impact) params.set('impact', impact)
  return requestJson(`/news/events?${params.toString()}`)
}

export function getNewsHeadlines({ source = '', limit = 50 } = {}) {
  const params = new URLSearchParams({ limit: String(limit) })
  if (source) params.set('source', source)
  return requestJson(`/news/headlines?${params.toString()}`)
}

export function refreshNews(fetchRemote = true) {
  return requestJson(`/news/refresh?fetch_remote=${String(fetchRemote)}`, { method: 'POST' })
}

export function scoreNewsHeadlines(rescoreAll = false) {
  return requestJson(`/news/score?rescore_all=${String(rescoreAll)}`, { method: 'POST' })
}

export function getNewsEventStudy(seedBrain = false) {
  return requestJson(`/news/event-study?seed_brain=${String(seedBrain)}`)
}
