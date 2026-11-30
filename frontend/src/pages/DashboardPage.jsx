import { useCallback, useEffect, useState } from 'react'
import { useOutletContext } from 'react-router-dom'
import { BrainCircuit, CandlestickChart as ChartIcon, ShieldCheck, Wallet } from 'lucide-react'
import CandlestickChart from '../components/CandlestickChart'
import MetricCard from '../components/MetricCard'
import { EmptyState, ErrorBanner, LoadingState } from '../components/StatePanels'
import StatusBadge from '../components/StatusBadge'
import {
  getAnalysisSummary,
  getCandles,
  getLatestSignal,
  getModels,
  getRiskConfig,
  getSymbols,
} from '../services/api'

function trendLabel(dir) {
  if (dir === 1) return { label: 'Bullish', variant: 'ok' }
  if (dir === -1) return { label: 'Bearish', variant: 'danger' }
  return { label: 'Neutral', variant: 'neutral' }
}

export default function DashboardPage() {
  const { telemetry } = useOutletContext()
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)
  const [symbols, setSymbols] = useState([])
  const [candles, setCandles] = useState([])
  const [summary, setSummary] = useState(null)
  const [latestSignal, setLatestSignal] = useState(null)
  const [activeModel, setActiveModel] = useState(null)
  const [riskConfig, setRiskConfig] = useState(null)

  const loadDashboard = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const [symList, modelsList, cfg] = await Promise.all([
        getSymbols(),
        getModels(50),
        getRiskConfig(),
      ])
      setSymbols(symList)
      setActiveModel(modelsList.find((m) => m.is_active) || null)
      setRiskConfig(cfg)

      if (symList.length > 0) {
        const primaryId = symList[0].symbol_id
        const [candleList, mtfSummary, sig] = await Promise.all([
          getCandles({ symbolId: primaryId, timeframe: 'M15', limit: 200 }),
          getAnalysisSummary(primaryId),
          getLatestSignal(primaryId).catch(() => null),
        ])
        setCandles(candleList)
        setSummary(mtfSummary)
        setLatestSignal(sig)
      } else {
        setCandles([])
        setSummary(null)
        setLatestSignal(null)
      }
    } catch (err) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    loadDashboard()
  }, [loadDashboard])

  const primarySymbol = symbols[0]
  const latestCandle = candles.length > 0 ? candles[candles.length - 1] : null

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-lg font-semibold text-neutral-100">Dashboard Overview</h1>
          <p className="text-xs text-neutral-400">
            XAU/USD M15 scalping command center · Localhost demo environment
          </p>
        </div>
        <button
          type="button"
          onClick={loadDashboard}
          className="rounded border border-neutral-700 bg-neutral-900 px-3 py-1.5 text-xs font-medium text-neutral-200 hover:border-amber-500/50 hover:text-amber-300"
        >
          Reload Overview
        </button>
      </div>

      <ErrorBanner title="Dashboard Load Error" message={error} />

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <MetricCard
          label="Primary Pair"
          value={primarySymbol ? primarySymbol.symbol_name : 'XAU/USD'}
          subtitle={
            latestCandle
              ? `Last M15 Close: ${Number(latestCandle.close).toFixed(2)} · Spread ${latestCandle.spread_points} pts`
              : 'Awaiting Phase 2 MT5 candle sync'
          }
          tone="gold"
          icon={ChartIcon}
        />
        <MetricCard
          label="MT5 Demo Link"
          value={telemetry.mt5Connected && telemetry.mt5Demo ? 'Connected' : 'Disconnected'}
          subtitle="Demo-account-only enforcement"
          tone={telemetry.mt5Connected && telemetry.mt5Demo ? 'ok' : 'warn'}
          icon={Wallet}
        />
        <MetricCard
          label="Active AI Model"
          value={activeModel ? activeModel.model_version : 'None Approved'}
          subtitle={
            activeModel
              ? `${activeModel.model_type} · ${activeModel.feature_scope}`
              : 'Approve a model in AI Training Center'
          }
          icon={BrainCircuit}
        />
        <MetricCard
          label="Risk Limits"
          value={
            riskConfig
              ? `${(riskConfig.max_risk_per_trade_pct * 100).toFixed(2)}% / Trade`
              : '0.25% / Trade'
          }
          subtitle={
            telemetry.emergencyStop.active
              ? 'EMERGENCY STOP ACTIVE'
              : `Max ${riskConfig?.max_concurrent_positions ?? 1} pos · ${(riskConfig?.daily_loss_cutoff_pct ?? 0.01) * 100}% daily cutoff`
          }
          tone={telemetry.emergencyStop.active ? 'danger' : 'ok'}
          icon={ShieldCheck}
        />
      </div>

      {loading ? (
        <LoadingState message="Loading XAU/USD chart and multi-timeframe context..." />
      ) : (
        <div className="grid gap-6 lg:grid-cols-3">
          <div className="lg:col-span-2">
            <CandlestickChart
              candles={candles}
              height={360}
              title={`${primarySymbol?.symbol_name || 'XAU/USD'} · M15`}
            />
          </div>

          <div className="space-y-4">
            <div className="rounded-lg border border-neutral-800/90 bg-[#111318] p-4">
              <div className="mb-3 flex items-center justify-between">
                <h2 className="text-xs font-semibold uppercase tracking-wider text-neutral-300">
                  Multi-Timeframe Context
                </h2>
                {summary?.mtf_trend_alignment != null && (
                  <span className="tabular-nums text-xs text-amber-300">
                    Align: {summary.mtf_trend_alignment > 0 ? '+' : ''}
                    {summary.mtf_trend_alignment}
                  </span>
                )}
              </div>

              {summary?.timeframes?.length ? (
                <div className="space-y-2.5">
                  {summary.timeframes.map((tf) => {
                    const t = trendLabel(tf.trend_dir)
                    return (
                      <div
                        key={tf.timeframe}
                        className="flex items-center justify-between rounded border border-neutral-800 bg-[#0B0D12] px-3 py-2 text-xs"
                      >
                        <div>
                          <div className="font-semibold text-neutral-200">{tf.timeframe}</div>
                          <div className="tabular-nums text-[11px] text-neutral-400">
                            RSI {tf.rsi_14 != null ? tf.rsi_14.toFixed(1) : '—'} · ATR{' '}
                            {tf.atr_14 != null ? tf.atr_14.toFixed(2) : '—'}
                          </div>
                        </div>
                        <StatusBadge variant={t.variant} label={t.label} />
                      </div>
                    )
                  })}
                </div>
              ) : (
                <EmptyState
                  title="No Timeframe Analysis"
                  description="Sync M15, H1, H4, and D1 candles to populate multi-timeframe context."
                />
              )}
            </div>

            <div className="rounded-lg border border-neutral-800/90 bg-[#111318] p-4">
              <div className="mb-3 flex items-center justify-between">
                <h2 className="text-xs font-semibold uppercase tracking-wider text-neutral-300">
                  Latest AI Signal (M15)
                </h2>
                {latestSignal && (
                  <StatusBadge
                    variant={
                      latestSignal.final_signal === 'BUY'
                        ? 'ok'
                        : latestSignal.final_signal === 'SELL'
                          ? 'danger'
                          : 'neutral'
                    }
                    label={latestSignal.final_signal}
                  />
                )}
              </div>
              {latestSignal ? (
                <dl className="tabular-nums space-y-1.5 text-xs text-neutral-400">
                  <div className="flex justify-between">
                    <dt>BUY / SELL / HOLD</dt>
                    <dd className="text-neutral-200">
                      {(latestSignal.buy_probability * 100).toFixed(1)}% /{' '}
                      {(latestSignal.sell_probability * 100).toFixed(1)}% /{' '}
                      {(latestSignal.hold_probability * 100).toFixed(1)}%
                    </dd>
                  </div>
                  <div className="flex justify-between">
                    <dt>Model</dt>
                    <dd className="truncate text-neutral-300">{latestSignal.model_version}</dd>
                  </div>
                  <div className="flex justify-between">
                    <dt>Risk Eligible</dt>
                    <dd className="text-neutral-200">
                      {latestSignal.risk_eligible ? 'Eligible' : latestSignal.eligibility_note || 'No'}
                    </dd>
                  </div>
                </dl>
              ) : (
                <EmptyState
                  title="No Signal Evaluated Yet"
                  description="Open Signals and click Evaluate Latest M15 using an approved active model."
                />
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  )
}

