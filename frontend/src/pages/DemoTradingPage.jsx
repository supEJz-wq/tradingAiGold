import { useCallback, useEffect, useState } from 'react'
import { Link, useOutletContext } from 'react-router-dom'
import { BrainCircuit, Newspaper, OctagonAlert, Play, Power, RefreshCw, RotateCcw, XCircle } from 'lucide-react'
import MetricCard from '../components/MetricCard'
import { EmptyState, ErrorBanner, LoadingState } from '../components/StatePanels'
import StatusBadge from '../components/StatusBadge'
import {
  closeDemoPosition,
  executeDemoSignal,
  getDemoOpenPositions,
  getDemoPerformanceReport,
  getDemoTrades,
  getDemoTradingStatus,
  getEmergencyStop,
  getLatestSignal,
  getRiskEvents,
  reconcileDemoPositions,
  resetEmergencyStop,
  setDemoAutoTrading,
  setDemoNewsMode,
  setDemoSecondBrain,
  triggerEmergencyStop,
} from '../services/api'

function execStatusVariant(st) {
  if (st === 'OPEN' || st === 'CLOSED') return 'ok'
  if (st === 'REJECTED_RISK') return 'warn'
  return 'danger'
}

export default function DemoTradingPage() {
  const { refreshTelemetry } = useOutletContext()
  const [stopState, setStopState] = useState(null)
  const [demoStatus, setDemoStatus] = useState(null)
  const [positions, setPositions] = useState([])
  const [trades, setTrades] = useState([])
  const [report, setReport] = useState(null)
  const [events, setEvents] = useState([])
  const [latestSignal, setLatestSignal] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)
  const [notice, setNotice] = useState(null)

  const [stopReason, setStopReason] = useState('')
  const [confirmReset, setConfirmReset] = useState(false)
  const [resetNote, setResetNote] = useState('Manual operator verification complete')
  const [confirmDemoOnly, setConfirmDemoOnly] = useState(false)
  const [busy, setBusy] = useState(false)

  const loadData = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const [st, dStatus, posList, tradeList, rep, ev, latestSig] = await Promise.all([
        getEmergencyStop(),
        getDemoTradingStatus(),
        getDemoOpenPositions(),
        getDemoTrades(100),
        getDemoPerformanceReport(),
        getRiskEvents({ limit: 50 }),
        getLatestSignal().catch(() => null),
      ])
      setStopState(st)
      setDemoStatus(dStatus)
      setPositions(posList)
      setTrades(tradeList)
      setReport(rep)
      setEvents(ev)
      setLatestSignal(latestSig)
    } catch (err) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    loadData()
  }, [loadData])

  const handleTriggerStop = async (e) => {
    e.preventDefault()
    if (!stopReason.trim()) return
    setBusy(true)
    setError(null)
    setNotice(null)
    try {
      const updated = await triggerEmergencyStop(stopReason.trim())
      setStopState(updated)
      setStopReason('')
      setNotice('Emergency Stop activated. Automatic demo trading has been disabled.')
      await Promise.all([loadData(), refreshTelemetry()])
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const handleResetStop = async (e) => {
    e.preventDefault()
    setBusy(true)
    setError(null)
    setNotice(null)
    try {
      const updated = await resetEmergencyStop({
        confirmManualReactivation: confirmReset,
        note: resetNote,
      })
      setStopState(updated)
      setConfirmReset(false)
      setNotice('Emergency Stop cleared. Automatic demo trading remains disabled.')
      await Promise.all([loadData(), refreshTelemetry()])
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const handleToggleAutoTrading = async () => {
    setBusy(true)
    setError(null)
    setNotice(null)
    try {
      const targetEnabled = !demoStatus?.auto_trading_enabled
      const updated = await setDemoAutoTrading({
        enabled: targetEnabled,
        confirmDemoOnly,
      })
      setDemoStatus(updated)
      setConfirmDemoOnly(false)
      setNotice(
        updated.auto_trading_enabled
          ? 'Automatic DEMO trading enabled.'
          : 'Automatic demo trading disabled.',
      )
      await Promise.all([loadData(), refreshTelemetry()])
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const handleReconcile = async () => {
    setBusy(true)
    setError(null)
    setNotice(null)
    try {
      const res = await reconcileDemoPositions()
      setNotice(
        `Reconciled ${res.checked_trades} trades (${res.reconciled_open} open, ${res.reconciled_closed} closed, ${res.mismatches} mismatches).`,
      )
      await loadData()
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const handleClosePosition = async (ticket) => {
    setBusy(true)
    setError(null)
    setNotice(null)
    try {
      await closeDemoPosition(ticket, {
        confirmClose: true,
        reason: 'Manual operator close from Demo Trading console',
      })
      setNotice(`Closed demo position #${ticket}.`)
      await loadData()
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const handleExecuteLatestSignal = async () => {
    if (!latestSignal?.signal_id) return
    setBusy(true)
    setError(null)
    setNotice(null)
    try {
      const trade = await executeDemoSignal({ signal_id: latestSignal.signal_id })
      setNotice(
        `Demo execution for signal #${latestSignal.signal_id}: ${trade.execution_status}` +
        (trade.mt5_position_ticket ? ` (position #${trade.mt5_position_ticket})` : ''),
      )
      await loadData()
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const handleToggleSecondBrain = async () => {
    setBusy(true)
    setError(null)
    setNotice(null)
    try {
      const targetEnabled = !demoStatus?.second_brain_learning_enabled
      const updated = await setDemoSecondBrain(targetEnabled)
      setDemoStatus(updated)
      setNotice(
        updated.second_brain_learning_enabled
          ? 'Second Brain memory ON — closed winning demo trades will automatically be saved as experience.'
          : 'Second Brain memory OFF — demo trades will no longer auto-sync to the Second Brain.',
      )
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const handleChangeNewsMode = async (e) => {
    const nextMode = e.target.value
    setBusy(true)
    setError(null)
    setNotice(null)
    try {
      const updated = await setDemoNewsMode(nextMode)
      setDemoStatus(updated)
      setNotice(`News trading gate set to ${updated.news_trading_mode}.`)
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const isStopActive = Boolean(stopState?.active)
  const autoEnabled = Boolean(demoStatus?.auto_trading_enabled)
  const secondBrainEnabled = Boolean(demoStatus?.second_brain_learning_enabled)
  const newsMode = demoStatus?.news_trading_mode || 'OFF'

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-lg font-semibold text-neutral-100">Demo Trading & Risk Control</h1>
          <p className="text-xs text-neutral-400">
            Demo-account-only MT5 execution, RiskEngine gating, reconciliation, and Emergency Stop
          </p>
        </div>
        <div className="flex items-center gap-2">
          <StatusBadge
            variant={demoStatus?.mt5_connected && demoStatus?.is_demo ? 'ok' : 'warn'}
            label={
              demoStatus?.mt5_connected && demoStatus?.is_demo
                ? `MT5 Demo #${demoStatus.account_login}`
                : 'MT5 Demo Offline'
            }
          />
          <StatusBadge
            variant={isStopActive ? 'danger' : 'ok'}
            label={isStopActive ? 'EMERGENCY STOP ACTIVE' : 'Risk Guard Armed'}
          />
        </div>
      </div>

      <ErrorBanner title="Demo Trading / Risk Error" message={error} />
      {notice && (
        <div className="rounded-lg border border-amber-500/40 bg-amber-500/10 px-4 py-2.5 text-xs text-amber-200">
          {notice}
        </div>
      )}

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <MetricCard
          label="Demo Equity / Balance"
          value={
            demoStatus?.equity != null ? `$${Number(demoStatus.equity).toFixed(2)}` : 'Offline'
          }
          subtitle={
            demoStatus?.balance != null
              ? `Balance $${Number(demoStatus.balance).toFixed(2)}`
              : demoStatus?.detail || 'Connect MT5 demo terminal'
          }
          tone="gold"
        />
        <MetricCard
          label="Open Demo Positions"
          value={positions.length}
          subtitle={`Tracked open records: ${report?.open_count ?? 0}`}
        />
        <MetricCard
          label="Realized Demo PnL"
          value={`$${Number(report?.realized_pnl_total ?? 0).toFixed(2)}`}
          subtitle={`Closed: ${report?.closed_count ?? 0} · Win rate ${(Number(report?.win_rate ?? 0) * 100).toFixed(1)}%`}
          tone={Number(report?.realized_pnl_total ?? 0) >= 0 ? 'ok' : 'danger'}
        />
        <MetricCard
          label="Blocked / Errors"
          value={`${report?.rejected_risk_count ?? 0} / ${report?.failed_execution_count ?? 0}`}
          subtitle="Risk rejections / execution failures"
          tone={Number(report?.failed_execution_count ?? 0) > 0 ? 'warn' : 'default'}
        />
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        <div className="rounded-lg border border-neutral-800/90 bg-[#111318] p-4">
          <div className="mb-3 flex items-center justify-between">
            <h2 className="text-xs font-semibold uppercase tracking-wider text-neutral-300">
              Emergency Stop Control
            </h2>
            <StatusBadge
              variant={isStopActive ? 'danger' : 'neutral'}
              label={isStopActive ? 'STOPPED' : 'STANDBY'}
            />
          </div>

          {!isStopActive ? (
            <form onSubmit={handleTriggerStop} className="space-y-3">
              <p className="text-xs text-neutral-400">
                Engaging Emergency Stop blocks new orders immediately, disables automatic demo
                trading, and logs a CRITICAL RiskEvents audit record. Closing existing positions is
                a separate explicit action below.
              </p>
              <label className="block text-xs">
                <span className="mb-1 block text-neutral-400">Stop Reason (Required)</span>
                <input
                  type="text"
                  required
                  minLength={3}
                  placeholder="e.g., Unusual spread spike or manual operator halt"
                  value={stopReason}
                  onChange={(e) => setStopReason(e.target.value)}
                  className="w-full rounded border border-neutral-700 bg-neutral-900 px-3 py-1.5 text-neutral-100"
                />
              </label>
              <button
                type="submit"
                disabled={busy}
                className="inline-flex items-center gap-1.5 rounded border border-red-700 bg-red-900/60 px-3.5 py-2 text-xs font-semibold text-red-100 hover:bg-red-800/80 disabled:opacity-50"
              >
                <OctagonAlert className="h-4 w-4" />
                Activate Emergency Stop
              </button>
            </form>
          ) : (
            <form onSubmit={handleResetStop} className="space-y-3">
              <div className="rounded border border-red-900/70 bg-red-950/40 p-3 text-xs text-red-200">
                <div>
                  <strong>Active Reason:</strong> {stopState.reason}
                </div>
                <div className="mt-1 text-red-300/80">
                  Manual reactivation keeps automatic demo trading disabled.
                </div>
              </div>
              <label className="flex items-center gap-2 text-xs text-neutral-300">
                <input
                  type="checkbox"
                  checked={confirmReset}
                  onChange={(e) => setConfirmReset(e.target.checked)}
                  className="rounded border-neutral-700 bg-neutral-900"
                />
                I confirm manual reactivation of risk guard
              </label>
              <label className="block text-xs">
                <span className="mb-1 block text-neutral-400">Reactivation Note</span>
                <input
                  type="text"
                  value={resetNote}
                  onChange={(e) => setResetNote(e.target.value)}
                  className="w-full rounded border border-neutral-700 bg-neutral-900 px-3 py-1.5 text-neutral-100"
                />
              </label>
              <button
                type="submit"
                disabled={busy}
                className="inline-flex items-center gap-1.5 rounded border border-amber-500/40 bg-amber-500/15 px-3.5 py-1.5 text-xs font-medium text-amber-300 hover:bg-amber-500/25 disabled:opacity-50"
              >
                <RotateCcw className="h-3.5 w-3.5" />
                Reset Emergency Stop
              </button>
            </form>
          )}
        </div>

        <div className="space-y-4 rounded-lg border border-neutral-800/90 bg-[#111318] p-4">
          <div className="flex items-center justify-between">
            <h2 className="text-xs font-semibold uppercase tracking-wider text-neutral-300">
              Manual Auto-Trading Activation (Demo Only)
            </h2>
            <StatusBadge
              variant={autoEnabled ? 'ok' : 'neutral'}
              label={autoEnabled ? 'AUTO ENABLED' : 'MANUAL / OFF'}
            />
          </div>

          <p className="text-xs text-neutral-400">
            Live-account trading is permanently disabled. Enabling automatic demo execution requires
            explicit confirmation and is blocked while Emergency Stop is active.
          </p>

          {!autoEnabled && (
            <label className="flex items-center gap-2 text-xs text-neutral-300">
              <input
                type="checkbox"
                checked={confirmDemoOnly}
                onChange={(e) => setConfirmDemoOnly(e.target.checked)}
                className="rounded border-neutral-700 bg-neutral-900"
              />
              I confirm Demo-Account-Only execution with RiskEngine guardrails
            </label>
          )}

          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              disabled={busy || (!autoEnabled && isStopActive)}
              onClick={handleToggleAutoTrading}
              className={`inline-flex items-center gap-1.5 rounded border px-3.5 py-2 text-xs font-medium disabled:cursor-not-allowed disabled:opacity-50 ${autoEnabled
                  ? 'border-amber-600/60 bg-amber-950/50 text-amber-200 hover:bg-amber-900/60'
                  : 'border-emerald-700/70 bg-emerald-950/50 text-emerald-200 hover:bg-emerald-900/60'
                }`}
            >
              <Power className="h-3.5 w-3.5" />
              {autoEnabled ? 'Disable Auto Demo Trading' : 'Enable Auto Demo Trading'}
            </button>

            <button
              type="button"
              disabled={busy}
              onClick={handleReconcile}
              className="inline-flex items-center gap-1.5 rounded border border-neutral-700 bg-neutral-900 px-3 py-2 text-xs font-medium text-neutral-200 hover:border-amber-500/50 disabled:opacity-50"
            >
              <RefreshCw className="h-3.5 w-3.5" />
              Reconcile MT5
            </button>

            <button
              type="button"
              disabled={busy || isStopActive || !latestSignal?.risk_eligible}
              onClick={handleExecuteLatestSignal}
              className="inline-flex items-center gap-1.5 rounded border border-amber-500/40 bg-amber-500/15 px-3 py-2 text-xs font-medium text-amber-200 hover:bg-amber-500/25 disabled:cursor-not-allowed disabled:opacity-50"
            >
              <Play className="h-3.5 w-3.5" />
              Execute Latest Eligible Signal (Demo)
            </button>
          </div>

          {latestSignal && (
            <div className="rounded border border-neutral-800 bg-neutral-950/70 px-3 py-2 text-[11px] text-neutral-400">
              Latest signal: <span className="font-medium text-neutral-200">#{latestSignal.signal_id}</span> ·{' '}
              <span className="font-semibold text-amber-300">{latestSignal.final_signal}</span> ·{' '}
              {latestSignal.risk_eligible ? 'Risk Eligible' : latestSignal.eligibility_note || 'Ineligible'}
            </div>
          )}

          <div className="rounded-lg border border-indigo-500/30 bg-indigo-950/20 p-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <BrainCircuit className="h-4 w-4 text-indigo-400" />
                <span className="text-xs font-medium text-neutral-100">
                  Use Second Brain Memory
                </span>
                <StatusBadge
                  variant={secondBrainEnabled ? 'ok' : 'neutral'}
                  label={secondBrainEnabled ? 'RECORDING ON' : 'OFF'}
                />
              </div>
              <Link
                to="/second-brain"
                className="text-[11px] text-indigo-300 hover:text-indigo-200 hover:underline"
              >
                Open Second Brain →
              </Link>
            </div>
            <p className="mt-1.5 text-[11px] leading-relaxed text-neutral-400">
              Automatically records closed demo trades into the Second Brain graph so winning trades
              build memory and models earn real forward win-rate evidence (WIN at ≥30 trades,
              expectancy &gt; 0R, PF ≥ 1.0).
            </p>
            <div className="mt-2.5 flex items-center justify-between gap-2">
              <label className="flex cursor-pointer items-center gap-2 text-xs text-neutral-200">
                <input
                  type="checkbox"
                  checked={secondBrainEnabled}
                  disabled={busy}
                  onChange={handleToggleSecondBrain}
                  className="rounded border-neutral-700 bg-neutral-900 accent-indigo-500"
                />
                Use Second Brain for auto trading experience
              </label>
            </div>
          </div>

          <div className="rounded-lg border border-amber-500/25 bg-amber-950/10 p-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <Newspaper className="h-4 w-4 text-amber-400" />
                <span className="text-xs font-medium text-neutral-100">
                  News Trading Gate
                </span>
                <StatusBadge
                  variant={newsMode === 'OFF' ? 'neutral' : 'gold'}
                  label={newsMode}
                />
              </div>
              <Link
                to="/news"
                className="text-[11px] text-amber-300 hover:text-amber-200 hover:underline"
              >
                Open News Bias →
              </Link>
            </div>
            <p className="mt-1.5 text-[11px] leading-relaxed text-neutral-400">
              Controls how XAU/USD news bias gates automatic demo execution. Off by default (shadow
              logging only).
            </p>
            <div className="mt-2">
              <select
                aria-label="News Trading Gate mode"
                value={newsMode}
                disabled={busy}
                onChange={handleChangeNewsMode}
                className="w-full rounded border border-neutral-800 bg-[#0B0E14] px-2.5 py-1.5 text-xs text-neutral-200 outline-none focus:border-amber-500/60"
              >
                <option value="OFF">OFF — Log news only (no blocking)</option>
                <option value="BLACKOUT_ONLY">BLACKOUT_ONLY — Skip ±30m around HIGH events</option>
                <option value="CONFLUENCE_ONLY">CONFLUENCE_ONLY — Skip signals conflicting with news bias</option>
                <option value="BIAS_STRICT">BIAS_STRICT — Execute only when news bias matches signal</option>
              </select>
            </div>
          </div>
        </div>
      </div>

      <div className="rounded-lg border border-neutral-800/90 bg-[#111318] p-4">
        <h2 className="mb-3 text-xs font-semibold uppercase tracking-wider text-neutral-300">
          Open Demo Positions ({positions.length})
        </h2>
        {loading ? (
          <LoadingState message="Checking open demo positions..." />
        ) : positions.length === 0 ? (
          <EmptyState
            title="No Open Demo Positions"
            description="Open positions on the connected MT5 demo account appear here with explicit close controls."
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-neutral-800 text-neutral-400">
                <tr>
                  <th className="py-2 pr-3">Ticket</th>
                  <th className="py-2 pr-3">Dir</th>
                  <th className="py-2 pr-3">Lots</th>
                  <th className="py-2 pr-3">Open / Current</th>
                  <th className="py-2 pr-3">SL / TP</th>
                  <th className="py-2 pr-3">Profit</th>
                  <th className="py-2 text-right">Explicit Close</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-neutral-800/60 tabular-nums">
                {positions.map((p) => (
                  <tr key={p.position_ticket}>
                    <td className="py-2 pr-3 font-medium text-neutral-200">
                      #{p.position_ticket}
                    </td>
                    <td className="py-2 pr-3">{p.direction}</td>
                    <td className="py-2 pr-3">{Number(p.volume ?? 0).toFixed(2)}</td>
                    <td className="py-2 pr-3">
                      {Number(p.open_price ?? 0).toFixed(2)} → {Number(p.current_price ?? 0).toFixed(2)}
                    </td>
                    <td className="py-2 pr-3">
                      {Number(p.sl ?? 0).toFixed(2)} / {Number(p.tp ?? 0).toFixed(2)}
                    </td>
                    <td
                      className={`py-2 pr-3 font-medium ${Number(p.profit ?? 0) >= 0 ? 'text-emerald-400' : 'text-red-400'
                        }`}
                    >
                      ${Number(p.profit ?? 0).toFixed(2)}
                    </td>
                    <td className="py-2 text-right">
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => handleClosePosition(p.position_ticket)}
                        className="inline-flex items-center gap-1 rounded border border-red-800/70 bg-red-950/50 px-2.5 py-1 text-[11px] font-medium text-red-200 hover:bg-red-900/60"
                      >
                        <XCircle className="h-3 w-3" />
                        Close Position
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        <div className="rounded-lg border border-neutral-800/90 bg-[#111318] p-4">
          <h2 className="mb-3 text-xs font-semibold uppercase tracking-wider text-neutral-300">
            Demo Execution & Trade History ({trades.length})
          </h2>
          {trades.length === 0 ? (
            <EmptyState
              title="No Demo Trades Recorded"
              description="Executed, risk-rejected, and disconnected demo trade attempts appear here."
            />
          ) : (
            <div className="max-h-72 overflow-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-neutral-800 text-neutral-400">
                  <tr>
                    <th className="py-2 pr-3">Dir</th>
                    <th className="py-2 pr-3">Lots</th>
                    <th className="py-2 pr-3">Status</th>
                    <th className="py-2 pr-3">Reconcile</th>
                    <th className="py-2">Detail / PnL</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-neutral-800/60 tabular-nums">
                  {trades.map((t) => (
                    <tr key={t.demo_trade_id}>
                      <td className="py-2 pr-3 font-medium text-neutral-200">{t.direction}</td>
                      <td className="py-2 pr-3">
                        {Number(t.filled_lot_size ?? t.requested_lot_size ?? 0).toFixed(2)}
                      </td>
                      <td className="py-2 pr-3">
                        <StatusBadge
                          variant={execStatusVariant(t.execution_status)}
                          label={t.execution_status}
                        />
                      </td>
                      <td className="py-2 pr-3 text-neutral-300">{t.reconciliation_status}</td>
                      <td className="py-2 text-neutral-400">
                        {t.realized_pnl != null
                          ? `$${Number(t.realized_pnl).toFixed(2)}`
                          : t.broker_message || '—'}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>

        <div className="rounded-lg border border-neutral-800/90 bg-[#111318] p-4">
          <h2 className="mb-3 text-xs font-semibold uppercase tracking-wider text-neutral-300">
            Risk Audit Log (RiskEvents · {events.length})
          </h2>
          {events.length === 0 ? (
            <EmptyState
              title="No Risk Events Recorded"
              description="Rejected trade validations, auto-trading toggles, and Emergency Stop events appear here."
            />
          ) : (
            <div className="max-h-72 overflow-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-neutral-800 text-neutral-400">
                  <tr>
                    <th className="py-2 pr-3">Event Type</th>
                    <th className="py-2 pr-3">Rule</th>
                    <th className="py-2 pr-3">Severity</th>
                    <th className="py-2">Timestamp (UTC)</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-neutral-800/60 tabular-nums">
                  {events.map((ev) => (
                    <tr key={ev.event_id}>
                      <td className="py-2 pr-3 font-medium text-neutral-200">{ev.event_type}</td>
                      <td className="py-2 pr-3 text-neutral-300">{ev.rule_code}</td>
                      <td className="py-2 pr-3">
                        <StatusBadge
                          variant={
                            ev.severity === 'CRITICAL'
                              ? 'danger'
                              : ev.severity === 'WARNING'
                                ? 'warn'
                                : 'neutral'
                          }
                          label={ev.severity}
                        />
                      </td>
                      <td className="py-2 text-neutral-400">
                        {String(ev.created_at_utc).slice(0, 19).replace('T', ' ')}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
