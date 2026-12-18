import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { BrainCircuit, Play, Radio, Square } from 'lucide-react'
import MetricCard from '../components/MetricCard'
import { EmptyState, ErrorBanner, LoadingState } from '../components/StatePanels'
import StatusBadge from '../components/StatusBadge'
import {
  evaluateSignal,
  getModels,
  getSignalForwardReport,
  getSignalMonitorStatus,
  getSignals,
  getSignalsEngineMode,
  getSignalsSecondBrain,
  getSymbols,
  setSignalsEngineMode,
  startSignalMonitor,
  stopSignalMonitor,
} from '../services/api'

function signalBadgeVariant(sig) {
  if (sig === 'BUY') return 'ok'
  if (sig === 'SELL') return 'danger'
  return 'neutral'
}

function ProbBar({ label, value, colorClass }) {
  const pct = Math.max(0, Math.min(100, Number(value || 0) * 100))
  return (
    <div className="space-y-1 text-xs">
      <div className="flex justify-between tabular-nums">
        <span className="text-neutral-400">{label}</span>
        <span className="font-medium text-neutral-200">{pct.toFixed(1)}%</span>
      </div>
      <div className="h-2 w-full overflow-hidden rounded bg-neutral-800">
        <div className={`h-full ${colorClass}`} style={{ width: `${pct}%` }} />
      </div>
    </div>
  )
}

export default function SignalsPage() {
  const [loading, setLoading] = useState(true)
  const [evaluating, setEvaluating] = useState(false)
  const [error, setError] = useState(null)
  const [notice, setNotice] = useState(null)
  const [symbols, setSymbols] = useState([])
  const [selectedSymbolId, setSelectedSymbolId] = useState(1)
  const [activeModel, setActiveModel] = useState(null)
  const [signals, setSignals] = useState([])
  const [report, setReport] = useState(null)
  const [monitor, setMonitor] = useState({ running: false, cycles_completed: 0 })
  const [brainStatus, setBrainStatus] = useState({
    mode: 'AI_ONLY',
    enabled: false,
    win_strategy_count: 0,
    best_expectancy_r: null,
    matching_win_strategies: [],
  })

  const loadData = useCallback(async (symId) => {
    setLoading(true)
    setError(null)
    try {
      const [symList, models, monStatus, sbStatus] = await Promise.all([
        getSymbols(),
        getModels(50),
        getSignalMonitorStatus(),
        getSignalsEngineMode().catch(() => getSignalsSecondBrain().catch(() => null)),
      ])
      setSymbols(symList)
      setActiveModel(models.find((m) => m.is_active) || null)
      setMonitor(monStatus)
      if (sbStatus) setBrainStatus(sbStatus)

      const targetSymId = symId || symList[0]?.symbol_id || null
      if (targetSymId) {
        setSelectedSymbolId(targetSymId)
        const [sigList, fwdReport] = await Promise.all([
          getSignals({ symbolId: targetSymId, limit: 50 }),
          getSignalForwardReport(targetSymId),
        ])
        setSignals(sigList)
        setReport(fwdReport)
      } else {
        const sigList = await getSignals({ limit: 50 })
        setSignals(sigList)
        setReport(null)
      }
    } catch (err) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    loadData()
  }, [loadData])

  // Live ticking clock for the monitoring strip (ages/countdown), 1s.
  const [nowMs, setNowMs] = useState(() => Date.now())
  useEffect(() => {
    const id = setInterval(() => setNowMs(Date.now()), 1000)
    return () => clearInterval(id)
  }, [])

  // Silent refresh every 30s (no loading spinner) so monitor cycles,
  // new signals and possible-trade state stay current while watching.
  useEffect(() => {
    if (!selectedSymbolId) return undefined
    const id = setInterval(async () => {
      try {
        const [monStatus, sigList, fwdReport, sbStatus] = await Promise.all([
          getSignalMonitorStatus(),
          getSignals({ symbolId: selectedSymbolId, limit: 50 }),
          getSignalForwardReport(selectedSymbolId).catch(() => null),
          getSignalsEngineMode().catch(() => null),
        ])
        setMonitor(monStatus)
        setSignals(sigList)
        if (fwdReport) setReport(fwdReport)
        if (sbStatus) setBrainStatus(sbStatus)
      } catch {
        // Keep last known state; the strip will show staleness by age.
      }
    }, 30000)
    return () => clearInterval(id)
  }, [selectedSymbolId])

  const handleEvaluate = async () => {
    setEvaluating(true)
    setError(null)
    setNotice(null)
    try {
      const res = await evaluateSignal({
        symbol_id: Number(selectedSymbolId),
        buy_threshold: 0.4,
        sell_threshold: 0.4,
      })
      setNotice(
        res.created
          ? `Evaluated M15 candle: ${res.signal.final_signal} (${res.signal.model_version}).`
          : `Existing signal returned for candle ${String(res.signal.candle_open_time_utc).slice(0, 16)}.`,
      )
      await loadData(selectedSymbolId)
    } catch (err) {
      setError(err.message)
    } finally {
      setEvaluating(false)
    }
  }

  const handleToggleMonitor = async () => {
    setError(null)
    try {
      const updated = monitor.running
        ? await stopSignalMonitor()
        : await startSignalMonitor({
            symbol_id: Number(selectedSymbolId),
            poll_interval_seconds: 60,
            sync_from_mt5: true,
            buy_threshold: 0.4,
            sell_threshold: 0.4,
          })
      setMonitor(updated)
    } catch (err) {
      setError(err.message)
    }
  }

  const ENGINE_MODE_INFO = {
    AI_ONLY:
      'AI model decides alone (probabilities + thresholds). Second Brain does not gate signals or execution.',
    BRAIN_ONLY:
      'Second Brain memory alone decides direction (context recall of past wins, else past-win evidence edge). AI probabilities are recorded but do not vote.',
    BOTH:
      'AI decides; Second Brain WIN confirmation must also pass — at signal time and again at execution.',
  }

  const handleSetEngineMode = async (mode) => {
    setError(null)
    setNotice(null)
    try {
      const updated = await setSignalsEngineMode(mode)
      setBrainStatus(updated)
      setNotice(
        `Signal decider mode: ${updated.mode} — ${ENGINE_MODE_INFO[updated.mode] || ''} ` +
          `(${updated.win_strategy_count} proven WIN strategies, ${updated.recall_trade_count ?? 0} past winning trades in Second Brain memory).`,
      )
    } catch (err) {
      setError(err.message)
    }
  }

  const latest = signals[0] || null

  // --- Live monitoring strip derivations (health at a glance) ---
  const parseUtcMs = (value) => {
    if (!value) return null
    const text = String(value)
    const ms = Date.parse(text.endsWith('Z') ? text : `${text}Z`)
    return Number.isNaN(ms) ? null : ms
  }
  const fmtAge = (sec) => {
    if (sec == null || sec < 0 || Number.isNaN(sec)) return '—'
    if (sec < 60) return `${Math.floor(sec)}s ago`
    if (sec < 3600) return `${Math.floor(sec / 60)}m ${Math.floor(sec % 60)}s ago`
    return `${Math.floor(sec / 3600)}h ${Math.floor((sec % 3600) / 60)}m ago`
  }
  const fmtCountdown = (sec) => {
    if (sec == null || sec < 0) return '—'
    const m = Math.floor(sec / 60)
    const s = Math.floor(sec % 60)
    return `${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`
  }
  const lastRunMs = parseUtcMs(monitor.last_run_utc)
  const lastRunAgeSec = lastRunMs ? (nowMs - lastRunMs) / 1000 : null
  const nextCloseMs = (() => {
    const d = new Date(nowMs)
    const quarterStart = Date.UTC(
      d.getUTCFullYear(), d.getUTCMonth(), d.getUTCDate(), d.getUTCHours(),
      Math.floor(d.getUTCMinutes() / 15) * 15,
    )
    return quarterStart + 15 * 60 * 1000
  })()
  const nextSignalInSec = (nextCloseMs - nowMs) / 1000
  const latestPredMs = parseUtcMs(latest?.prediction_time_utc)
  const latestSignalAgeSec = latestPredMs ? (nowMs - latestPredMs) / 1000 : null
  const monitorRunning = Boolean(monitor.running)
  const monitorStale = monitorRunning && lastRunAgeSec != null && lastRunAgeSec > 150
  const health = !monitorRunning
    ? { label: 'MONITOR STOPPED', cls: 'border-red-500/40 bg-red-950/30', dot: 'bg-red-400', text: 'text-red-300' }
    : monitorStale
      ? { label: 'STALE — NO RECENT CYCLE', cls: 'border-amber-500/40 bg-amber-950/30', dot: 'bg-amber-400 animate-pulse', text: 'text-amber-300' }
      : { label: 'LIVE MONITORING', cls: 'border-emerald-500/30 bg-emerald-950/20', dot: 'bg-emerald-400 animate-pulse', text: 'text-emerald-300' }
  const possibleTradeText = !latest
    ? 'No signals yet — waiting for the first completed M15 candle.'
    : latest.risk_eligible
      ? `POSSIBLE TRADE ${latest.final_signal} — latest signal #${latest.signal_id} is eligible (auto-execution is attempted when a signal is created).`
      : `No trade right now — latest signal #${latest.signal_id} is ${latest.final_signal} (${(latest.eligibility_note || 'ineligible').slice(0, 110)}). Next signal at candle close.`

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-lg font-semibold text-neutral-100">Signals</h1>
          <p className="text-xs text-neutral-400">
            Signal-only real-time M15 AI inference · Order submission remains isolated to Phase 9
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {symbols.length > 0 && (
            <select
              value={selectedSymbolId}
              onChange={(e) => {
                const next = Number(e.target.value)
                setSelectedSymbolId(next)
                loadData(next)
              }}
              className="rounded border border-neutral-700 bg-neutral-900 px-2.5 py-1.5 text-xs text-neutral-100"
            >
              {symbols.map((s) => (
                <option key={s.symbol_id} value={s.symbol_id}>
                  {s.symbol_name}
                </option>
              ))}
            </select>
          )}

          <button
            type="button"
            onClick={handleEvaluate}
            disabled={evaluating}
            className="inline-flex items-center gap-1.5 rounded border border-amber-500/40 bg-amber-500/15 px-3 py-1.5 text-xs font-medium text-amber-300 hover:bg-amber-500/25 disabled:opacity-50"
          >
            <Radio className="h-3.5 w-3.5" />
            {evaluating ? 'Evaluating...' : 'Evaluate Latest M15'}
          </button>

          <button
            type="button"
            onClick={handleToggleMonitor}
            className="inline-flex items-center gap-1.5 rounded border border-neutral-700 bg-neutral-900 px-3 py-1.5 text-xs font-medium text-neutral-200 hover:border-amber-500/50"
          >
            {monitor.running ? (
              <>
                <Square className="h-3.5 w-3.5 text-red-400" />
                Stop Monitor
              </>
            ) : (
              <>
                <Play className="h-3.5 w-3.5 text-emerald-400" />
                Start Monitor
              </>
            )}
          </button>
        </div>
      </div>

      <ErrorBanner title="Signal Engine Error" message={error} />
      {notice && (
        <div className="rounded-lg border border-amber-500/40 bg-amber-500/10 px-4 py-2.5 text-xs text-amber-200">
          {notice}
        </div>
      )}

      {loading ? (
        <LoadingState message="Loading AI signal state..." />
      ) : (
        <div className="space-y-6">
          <div className={`rounded-lg border p-3.5 ${health.cls}`}>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap items-center gap-2">
                <span className={`h-2.5 w-2.5 rounded-full ${health.dot}`} />
                <span className={`text-xs font-semibold tracking-wide ${health.text}`}>
                  {health.label}
                </span>
                <span className="text-[11px] text-neutral-400">
                  Mode {brainStatus.mode || 'AI_ONLY'} ·{' '}
                  {monitor.sync_from_mt5 ? 'MT5 sync ON' : 'MT5 sync OFF'} · thresholds{' '}
                  {monitor.buy_threshold != null && monitor.sell_threshold != null
                    ? `${monitor.buy_threshold}/${monitor.sell_threshold}`
                    : 'bundle'}
                </span>
              </div>
              <span className="text-[11px] text-neutral-400">
                Cycles: {monitor.cycles_completed || 0}
                {monitor.last_error ? ` · Last error: ${String(monitor.last_error).slice(0, 60)}` : ''}
              </span>
            </div>
            <div className="mt-2.5 grid gap-2 text-xs sm:grid-cols-3">
              <div className="rounded border border-neutral-800 bg-neutral-950/60 px-2.5 py-1.5">
                <span className="text-neutral-500">Last cycle run: </span>
                <span className="font-medium text-neutral-200">{fmtAge(lastRunAgeSec)}</span>
              </div>
              <div className="rounded border border-neutral-800 bg-neutral-950/60 px-2.5 py-1.5">
                <span className="text-neutral-500">Next signal in: </span>
                <span className="font-medium text-neutral-200 tabular-nums">
                  {fmtCountdown(nextSignalInSec)}
                </span>
              </div>
              <div className="rounded border border-neutral-800 bg-neutral-950/60 px-2.5 py-1.5">
                <span className="text-neutral-500">Latest signal: </span>
                <span className="font-medium text-neutral-200">
                  {latest
                    ? `#${latest.signal_id} ${latest.final_signal} · ${fmtAge(latestSignalAgeSec)}`
                    : '—'}
                </span>
              </div>
            </div>
            <p className="mt-2 text-xs text-neutral-300">{possibleTradeText}</p>
          </div>

          <div className="rounded-lg border border-indigo-500/30 bg-indigo-950/20 p-3.5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <BrainCircuit className="h-4 w-4 text-indigo-400" />
                <span className="text-xs font-medium text-neutral-100">
                  Signal Decider Mode
                </span>
                <StatusBadge
                  variant={brainStatus.mode === 'AI_ONLY' ? 'neutral' : 'ok'}
                  label={brainStatus.mode || 'AI_ONLY'}
                />
                <span className="text-[11px] text-neutral-400">
                  {brainStatus.win_strategy_count} proven WIN strategies
                  {brainStatus.best_expectancy_r != null
                    ? ` · best ${Number(brainStatus.best_expectancy_r).toFixed(2)}R`
                    : ''}
                </span>
              </div>
              <Link
                to="/second-brain"
                className="text-[11px] text-indigo-300 hover:text-indigo-200 hover:underline"
              >
                Open Second Brain →
              </Link>
            </div>
            <p className="mt-1.5 text-[11px] text-neutral-400">
              {ENGINE_MODE_INFO[brainStatus.mode] || ENGINE_MODE_INFO.AI_ONLY} This one choice
              drives signal generation and the execution-time recheck.
            </p>
            <div className="mt-2 flex flex-wrap gap-2" role="radiogroup" aria-label="Signal decider mode">
              {[
                ['AI_ONLY', 'AI Only'],
                ['BRAIN_ONLY', 'Brain Only'],
                ['BOTH', 'AI + Brain (Both)'],
              ].map(([mode, label]) => (
                <button
                  key={mode}
                  type="button"
                  role="radio"
                  aria-checked={brainStatus.mode === mode}
                  onClick={() => handleSetEngineMode(mode)}
                  className={`rounded border px-3 py-1.5 text-xs font-medium ${
                    brainStatus.mode === mode
                      ? 'border-indigo-400 bg-indigo-500/20 text-indigo-200'
                      : 'border-neutral-700 bg-neutral-900 text-neutral-300 hover:border-neutral-500'
                  }`}
                >
                  {label}
                </button>
              ))}
            </div>
          </div>

          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <MetricCard
              label="Active Approved Model"
              value={activeModel ? activeModel.model_version : 'None Approved'}
              subtitle={
                activeModel
                  ? `${activeModel.model_type} · ${activeModel.feature_scope}${
                      brainStatus.mode === 'BRAIN_ONLY' ? ' · carrier only (brain decides)' : ''
                    }`
                  : 'Approve a trained model in AI Training Center'
              }
              tone={activeModel ? 'ok' : 'warn'}
              icon={BrainCircuit}
            />
            <MetricCard
              label="Signal Mode"
              value={brainStatus.mode || 'AI_ONLY'}
              subtitle="Decider for signals + execution recheck"
              tone="gold"
            />
            <MetricCard
              label="Forward Signals"
              value={report ? report.total_signals : signals.length}
              subtitle={
                report
                  ? `Eligible ${(report.eligibility_rate * 100).toFixed(0)}% · Errors ${report.recent_error_count}`
                  : 'Sync candles to compute forward report'
              }
            />
            <MetricCard
              label="Background Monitor"
              value={monitor.running ? 'Running' : 'Stopped'}
              subtitle={`Cycles completed: ${monitor.cycles_completed || 0}`}
              tone={monitor.running ? 'ok' : 'neutral'}
            />
          </div>

          <div className="rounded-lg border border-neutral-800/90 bg-[#111318] p-4">
            <div className="mb-3 flex items-center justify-between">
              <h2 className="text-xs font-semibold uppercase tracking-wider text-neutral-300">
                Latest M15 AI Prediction
              </h2>
              {latest && (
                <div className="flex items-center gap-2">
                  <StatusBadge
                    variant={signalBadgeVariant(latest.final_signal)}
                    label={latest.final_signal}
                  />
                  <StatusBadge
                    variant={latest.risk_eligible ? 'ok' : 'warn'}
                    label={latest.risk_eligible ? 'Risk Eligible' : 'Ineligible / Hold'}
                  />
                </div>
              )}
            </div>

            {latest ? (
              <div className="grid gap-6 md:grid-cols-2">
                <div className="space-y-3">
                  <ProbBar
                    label="BUY Probability"
                    value={latest.buy_probability}
                    colorClass="bg-emerald-500"
                  />
                  <ProbBar
                    label="SELL Probability"
                    value={latest.sell_probability}
                    colorClass="bg-red-500"
                  />
                  <ProbBar
                    label="HOLD Probability"
                    value={latest.hold_probability}
                    colorClass="bg-neutral-500"
                  />
                </div>
                <dl className="tabular-nums space-y-1.5 text-xs text-neutral-400">
                  <div className="flex justify-between">
                    <dt>Model Version</dt>
                    <dd className="text-neutral-200">{latest.model_version}</dd>
                  </div>
                  <div className="flex justify-between">
                    <dt>Candle Open (UTC)</dt>
                    <dd className="text-neutral-200">
                      {String(latest.candle_open_time_utc).slice(0, 19).replace('T', ' ')}
                    </dd>
                  </div>
                  <div className="flex justify-between">
                    <dt>Reference Price</dt>
                    <dd className="text-neutral-200">{latest.reference_price.toFixed(2)}</dd>
                  </div>
                  <div className="flex justify-between">
                    <dt>Spread (pts)</dt>
                    <dd className="text-neutral-200">{latest.spread_points}</dd>
                  </div>
                  <div className="flex justify-between">
                    <dt>Eligibility Note</dt>
                    <dd className="text-amber-300">{latest.eligibility_note || '—'}</dd>
                  </div>
                </dl>
              </div>
            ) : (
              <EmptyState
                title="No Signals Generated Yet"
                description="Ensure an AI model is approved and candles are synced, then click Evaluate Latest M15."
              />
            )}
          </div>

          <div className="rounded-lg border border-neutral-800/90 bg-[#111318] p-4">
            <h2 className="mb-3 text-xs font-semibold uppercase tracking-wider text-neutral-300">
              Historical Signals ({signals.length})
            </h2>
            {signals.length === 0 ? (
              <EmptyState
                title="Signal History Empty"
                description="Persisted M15 TradingSignals records will appear here."
              />
            ) : (
              <div className="max-h-72 overflow-auto">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-neutral-800 text-neutral-400">
                    <tr>
                      <th className="py-2 pr-3">Candle UTC</th>
                      <th className="py-2 pr-3">Signal</th>
                      <th className="py-2 pr-3">P(BUY)</th>
                      <th className="py-2 pr-3">P(SELL)</th>
                      <th className="py-2 pr-3">P(HOLD)</th>
                      <th className="py-2 pr-3">Eligible</th>
                      <th className="py-2">
                        {brainStatus.mode === 'BRAIN_ONLY' ? 'Carrier Model (record-only)' : 'Model'}
                      </th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-neutral-800/60 tabular-nums">
                    {signals.map((s) => (
                      <tr key={s.signal_id}>
                        <td className="py-2 pr-3 text-neutral-300">
                          {String(s.candle_open_time_utc).slice(0, 16).replace('T', ' ')}
                        </td>
                        <td className="py-2 pr-3">
                          <StatusBadge
                            variant={signalBadgeVariant(s.final_signal)}
                            label={s.final_signal}
                          />
                        </td>
                        <td className="py-2 pr-3">{(s.buy_probability * 100).toFixed(1)}%</td>
                        <td className="py-2 pr-3">{(s.sell_probability * 100).toFixed(1)}%</td>
                        <td className="py-2 pr-3">{(s.hold_probability * 100).toFixed(1)}%</td>
                        <td className="py-2 pr-3">
                          <StatusBadge
                            variant={s.risk_eligible ? 'ok' : 'neutral'}
                            label={s.risk_eligible ? 'Yes' : 'No'}
                          />
                        </td>
                        <td className="py-2 text-neutral-400">{s.model_version}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                {brainStatus.mode === 'BRAIN_ONLY' && (
                  <p className="mt-2 text-[11px] text-neutral-500">
                    BRAIN_ONLY: direction was decided by Second Brain recall/evidence. P(BUY/SELL/HOLD)
                    and the carrier model are recorded for transparency and scenario context — the AI
                    probabilities did not vote.
                  </p>
                )}
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  )
}
