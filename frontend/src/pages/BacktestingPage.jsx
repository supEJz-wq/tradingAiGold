import { useCallback, useEffect, useState } from 'react'
import { Play, SlidersHorizontal } from 'lucide-react'
import EquityCurveChart from '../components/EquityCurveChart'
import MetricCard from '../components/MetricCard'
import { EmptyState, ErrorBanner, LoadingState } from '../components/StatePanels'
import {
  getBacktestDetail,
  getBacktests,
  getBacktestTrades,
  getModels,
  getSymbols,
  runBacktest,
  runCostSensitivity,
} from '../services/api'

export default function BacktestingPage() {
  const [symbols, setSymbols] = useState([])
  const [models, setModels] = useState([])
  const [runs, setRuns] = useState([])
  const [selectedRun, setSelectedRun] = useState(null)
  const [trades, setTrades] = useState([])
  const [sensitivity, setSensitivity] = useState(null)
  const [loading, setLoading] = useState(true)
  const [running, setRunning] = useState(false)
  const [error, setError] = useState(null)

  const [form, setForm] = useState({
    symbol_id: 1,
    strategy_type: 'rule_based',
    model_id: '',
    initial_balance: 10000,
    risk_per_trade_pct: 0.0025,
    sl_atr_mult: 1.0,
    tp_atr_mult: 1.5,
    slippage_points: 5,
    commission_per_lot: 7,
  })

  const selectRunDetail = useCallback(async (runId) => {
    const [detail, tradeList] = await Promise.all([
      getBacktestDetail(runId),
      getBacktestTrades(runId, 500),
    ])
    setSelectedRun(detail)
    setTrades(tradeList)
  }, [])

  const loadAll = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const [symList, modelList, runList] = await Promise.all([
        getSymbols(),
        getModels(50),
        getBacktests(30),
      ])
      setSymbols(symList)
      setModels(modelList)
      setRuns(runList)

      if (symList.length > 0) {
        setForm((prev) => ({ ...prev, symbol_id: symList[0].symbol_id }))
      }
      if (runList.length > 0) {
        await selectRunDetail(runList[0].run_id)
      } else {
        setSelectedRun(null)
        setTrades([])
      }
    } catch (err) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }, [selectRunDetail])

  useEffect(() => {
    loadAll()
  }, [loadAll])

  const buildPayload = () => ({
    symbol_id: Number(form.symbol_id),
    strategy_type: form.strategy_type,
    model_id: form.strategy_type === 'model' && form.model_id ? Number(form.model_id) : null,
    initial_balance: Number(form.initial_balance),
    risk_per_trade_pct: Number(form.risk_per_trade_pct),
    sl_atr_mult: Number(form.sl_atr_mult),
    tp_atr_mult: Number(form.tp_atr_mult),
    slippage_points: Number(form.slippage_points),
    commission_per_lot: Number(form.commission_per_lot),
  })

  const handleRunBacktest = async (e) => {
    e.preventDefault()
    setRunning(true)
    setError(null)
    try {
      const detail = await runBacktest(buildPayload())
      setSelectedRun(detail)
      const [runList, tradeList] = await Promise.all([
        getBacktests(30),
        getBacktestTrades(detail.run_id, 500),
      ])
      setRuns(runList)
      setTrades(tradeList)
    } catch (err) {
      setError(err.message)
    } finally {
      setRunning(false)
    }
  }

  const handleRunSensitivity = async () => {
    setRunning(true)
    setError(null)
    try {
      const res = await runCostSensitivity({
        ...buildPayload(),
        multipliers: [1.0, 1.5, 2.0],
      })
      setSensitivity(res)
    } catch (err) {
      setError(err.message)
    } finally {
      setRunning(false)
    }
  }

  const m = selectedRun?.metrics || {}

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-lg font-semibold text-neutral-100">Backtesting</h1>
        <p className="text-xs text-neutral-400">
          Isolated event-driven M15 historical simulation with spread, slippage, and commission
        </p>
      </div>

      <div className="rounded-lg border border-amber-500/30 bg-amber-500/5 px-4 py-2.5 text-xs text-amber-200/90">
        <strong>Candle-Based Simulation Notice:</strong> Executes on{' '}
        <code>M15_CANDLE_OHLC</code> (next-bar open entry, conservative SL-first intrabar tie
        breaking, no historical tick replay).
      </div>

      <ErrorBanner title="Backtesting Error" message={error} />

      <form
        onSubmit={handleRunBacktest}
        className="rounded-lg border border-neutral-800/90 bg-[#111318] p-4"
      >
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
          <label className="block text-xs">
            <span className="mb-1 block text-neutral-400">Symbol</span>
            <select
              value={form.symbol_id}
              onChange={(e) => setForm({ ...form, symbol_id: Number(e.target.value) })}
              className="w-full rounded border border-neutral-700 bg-neutral-900 px-2.5 py-1.5 text-neutral-100"
            >
              {symbols.length === 0 ? (
                <option value={1}>Symbol #1</option>
              ) : (
                symbols.map((s) => (
                  <option key={s.symbol_id} value={s.symbol_id}>
                    {s.symbol_name}
                  </option>
                ))
              )}
            </select>
          </label>

          <label className="block text-xs">
            <span className="mb-1 block text-neutral-400">Strategy</span>
            <select
              value={form.strategy_type}
              onChange={(e) => setForm({ ...form, strategy_type: e.target.value })}
              className="w-full rounded border border-neutral-700 bg-neutral-900 px-2.5 py-1.5 text-neutral-100"
            >
              <option value="rule_based">Rule-Based EMA+RSI</option>
              <option value="model">Trained AI Model</option>
            </select>
          </label>

          {form.strategy_type === 'model' && (
            <label className="block text-xs">
              <span className="mb-1 block text-neutral-400">Model Version</span>
              <select
                value={form.model_id}
                onChange={(e) => setForm({ ...form, model_id: e.target.value })}
                className="w-full rounded border border-neutral-700 bg-neutral-900 px-2.5 py-1.5 text-neutral-100"
              >
                <option value="">Select Model...</option>
                {models.map((mod) => (
                  <option key={mod.model_id} value={mod.model_id}>
                    {mod.model_version}
                  </option>
                ))}
              </select>
            </label>
          )}

          <label className="block text-xs">
            <span className="mb-1 block text-neutral-400">Slippage (pts)</span>
            <input
              type="number"
              min={0}
              step="0.5"
              value={form.slippage_points}
              onChange={(e) => setForm({ ...form, slippage_points: Number(e.target.value) })}
              className="w-full rounded border border-neutral-700 bg-neutral-900 px-2.5 py-1.5 text-neutral-100"
            />
          </label>

          <label className="block text-xs">
            <span className="mb-1 block text-neutral-400">Commission ($/lot)</span>
            <input
              type="number"
              min={0}
              step="0.5"
              value={form.commission_per_lot}
              onChange={(e) => setForm({ ...form, commission_per_lot: Number(e.target.value) })}
              className="w-full rounded border border-neutral-700 bg-neutral-900 px-2.5 py-1.5 text-neutral-100"
            />
          </label>
        </div>

        <div className="mt-4 flex flex-wrap gap-2">
          <button
            type="submit"
            disabled={running}
            className="inline-flex items-center gap-1.5 rounded border border-amber-500/40 bg-amber-500/15 px-3.5 py-1.5 text-xs font-medium text-amber-300 hover:bg-amber-500/25 disabled:opacity-50"
          >
            <Play className="h-3.5 w-3.5" />
            {running ? 'Running...' : 'Run Backtest'}
          </button>

          <button
            type="button"
            disabled={running}
            onClick={handleRunSensitivity}
            className="inline-flex items-center gap-1.5 rounded border border-neutral-700 bg-neutral-900 px-3 py-1.5 text-xs font-medium text-neutral-200 hover:border-amber-500/50 disabled:opacity-50"
          >
            <SlidersHorizontal className="h-3.5 w-3.5" />
            Cost Sensitivity (1x / 1.5x / 2x)
          </button>
        </div>
      </form>

      {loading ? (
        <LoadingState message="Loading backtest runs..." />
      ) : selectedRun ? (
        <div className="space-y-6">
          {runs.length > 1 && (
            <div className="flex items-center gap-2 text-xs">
              <span className="text-neutral-400">Inspect Run:</span>
              <select
                value={selectedRun.run_id}
                onChange={(e) => selectRunDetail(Number(e.target.value))}
                className="rounded border border-neutral-700 bg-neutral-900 px-2.5 py-1 text-neutral-100"
              >
                {runs.map((r) => (
                  <option key={r.run_id} value={r.run_id}>
                    #{r.run_id} · {r.strategy_name} ({r.metrics?.net_return_pct ?? 0}%)
                  </option>
                ))}
              </select>
            </div>
          )}

          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
            <MetricCard
              label="Net Return"
              value={`${Number(m.net_return_pct || 0).toFixed(2)}%`}
              subtitle={`$${Number(m.net_pnl || 0).toFixed(2)} Net PnL`}
              tone={Number(m.net_pnl || 0) >= 0 ? 'ok' : 'danger'}
            />
            <MetricCard
              label="Profit Factor"
              value={Number(m.profit_factor || 0).toFixed(2)}
              subtitle={`${m.trade_count || 0} trades`}
              tone="gold"
            />
            <MetricCard
              label="Max Drawdown"
              value={`${Number(m.max_drawdown_pct || 0).toFixed(2)}%`}
              subtitle={`$${Number(m.max_drawdown_abs || 0).toFixed(2)}`}
              tone="warn"
            />
            <MetricCard
              label="Win Rate"
              value={`${(Number(m.win_rate || 0) * 100).toFixed(1)}%`}
              subtitle={`Exp $${Number(m.expectancy || 0).toFixed(2)}/trade`}
            />
            <MetricCard
              label="Total Costs"
              value={`$${Number(m.total_costs || 0).toFixed(2)}`}
              subtitle={`Spread + Slip + Comm`}
            />
          </div>

          <EquityCurveChart data={selectedRun.equity_curve} />

          {sensitivity && (
            <div className="rounded-lg border border-neutral-800/90 bg-[#111318] p-4">
              <h2 className="mb-3 text-xs font-semibold uppercase tracking-wider text-neutral-300">
                Cost Sensitivity Sweep ({sensitivity.strategy_name})
              </h2>
              <table className="w-full text-left text-xs">
                <thead className="border-b border-neutral-800 text-neutral-400">
                  <tr>
                    <th className="py-2 pr-3">Cost Mult</th>
                    <th className="py-2 pr-3">Trades</th>
                    <th className="py-2 pr-3">Total Costs</th>
                    <th className="py-2 pr-3">Net PnL</th>
                    <th className="py-2">Profit Factor</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-neutral-800/60 tabular-nums">
                  {sensitivity.scenarios.map((s) => (
                    <tr key={s.cost_multiplier}>
                      <td className="py-2 pr-3 font-medium text-amber-300">{s.cost_multiplier}x</td>
                      <td className="py-2 pr-3">{s.trade_count}</td>
                      <td className="py-2 pr-3">${s.total_costs.toFixed(2)}</td>
                      <td className="py-2 pr-3">${s.net_pnl.toFixed(2)}</td>
                      <td className="py-2">{s.profit_factor.toFixed(2)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          <div className="rounded-lg border border-neutral-800/90 bg-[#111318] p-4">
            <h2 className="mb-3 text-xs font-semibold uppercase tracking-wider text-neutral-300">
              Simulated Trade History ({trades.length})
            </h2>
            {trades.length === 0 ? (
              <EmptyState
                title="Zero Trades Triggered"
                description="No setups met the strategy or risk-sizing criteria in this dataset."
              />
            ) : (
              <div className="max-h-72 overflow-auto">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-neutral-800 text-neutral-400">
                    <tr>
                      <th className="py-2 pr-3">Dir</th>
                      <th className="py-2 pr-3">Entry Time</th>
                      <th className="py-2 pr-3">Entry</th>
                      <th className="py-2 pr-3">Exit</th>
                      <th className="py-2 pr-3">Lots</th>
                      <th className="py-2 pr-3">Net PnL</th>
                      <th className="py-2">Exit Reason</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-neutral-800/60 tabular-nums">
                    {trades.map((t) => (
                      <tr key={t.trade_id}>
                        <td className="py-2 pr-3 font-medium text-neutral-200">{t.direction}</td>
                        <td className="py-2 pr-3 text-neutral-400">
                          {String(t.entry_time_utc).slice(0, 16).replace('T', ' ')}
                        </td>
                        <td className="py-2 pr-3">{t.entry_price.toFixed(2)}</td>
                        <td className="py-2 pr-3">{t.exit_price.toFixed(2)}</td>
                        <td className="py-2 pr-3">{t.lot_size.toFixed(2)}</td>
                        <td
                          className={`py-2 pr-3 font-medium ${
                            t.net_pnl >= 0 ? 'text-emerald-400' : 'text-red-400'
                          }`}
                        >
                          ${t.net_pnl.toFixed(2)}
                        </td>
                        <td className="py-2 text-neutral-300">{t.exit_reason}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </div>
      ) : (
        <EmptyState
          title="No Backtest Runs Yet"
          description="Select a synced symbol and click Run Backtest to evaluate historical strategy performance."
        />
      )}
    </div>
  )
}

