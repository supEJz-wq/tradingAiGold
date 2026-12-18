import { useCallback, useEffect, useState } from 'react'
import { RefreshCw } from 'lucide-react'
import CandlestickChart from '../components/CandlestickChart'
import { EmptyState, ErrorBanner, LoadingState } from '../components/StatePanels'
import StatusBadge from '../components/StatusBadge'
import {
  getAnalysisSummary,
  getCandles,
  getMarketDataPatterns,
  getImports,
  getQualityIssues,
  getSymbols,
  openMarketDataStream,
  triggerMt5Sync,
} from '../services/api'

const TIMEFRAMES = ['M15', 'H1', 'H4', 'D1']

export default function MarketAnalysisPage() {
  const [symbols, setSymbols] = useState([])
  const [selectedSymbolId, setSelectedSymbolId] = useState(null)
  const [timeframe, setTimeframe] = useState('M15')
  const [candles, setCandles] = useState([])
  const [summary, setSummary] = useState(null)
  const [issues, setIssues] = useState([])
  const [imports, setImports] = useState([])
  const [loading, setLoading] = useState(true)
  const [syncing, setSyncing] = useState(false)
  const [error, setError] = useState(null)
  const [syncMessage, setSyncMessage] = useState(null)
  const [liveCandle, setLiveCandle] = useState(null)
  const [streamState, setStreamState] = useState('connecting')
  const [patterns, setPatterns] = useState(null)

  const loadData = useCallback(async (symId, tf) => {
    setLoading(true)
    setError(null)
    try {
      const [symList, issueList, importList] = await Promise.all([
        getSymbols(),
        getQualityIssues({ limit: 50 }),
        getImports(20),
      ])
      setSymbols(symList)
      setIssues(issueList)
      setImports(importList)

      const activeId = symId || symList[0]?.symbol_id || null
      setSelectedSymbolId(activeId)

      if (activeId) {
        const [candleList, mtfSummary, patternData] = await Promise.all([
          getCandles({ symbolId: activeId, timeframe: tf, limit: 300 }),
          getAnalysisSummary(activeId),
          getMarketDataPatterns({ symbolId: activeId, timeframe: tf }).catch(() => null),
        ])
        setCandles(candleList)
        setSummary(mtfSummary)
        setPatterns(patternData)
      } else {
        setCandles([])
        setSummary(null)
        setPatterns(null)
      }
    } catch (err) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    loadData(selectedSymbolId, timeframe)
  }, [loadData, selectedSymbolId, timeframe])

  // Refresh detected chart patterns (order blocks, FVGs, sweeps…) quietly.
  useEffect(() => {
    if (!selectedSymbolId) return undefined
    const id = setInterval(async () => {
      try {
        const patternData = await getMarketDataPatterns({
          symbolId: selectedSymbolId,
          timeframe,
        })
        setPatterns(patternData)
      } catch {
        // Keep last known patterns; overlay ages are visible on the chart.
      }
    }, 30000)
    return () => clearInterval(id)
  }, [selectedSymbolId, timeframe])

  // Live MT5 candle stream for the selected timeframe.
  useEffect(() => {
    setLiveCandle(null)
    setStreamState('connecting')
    const unsubscribe = openMarketDataStream({
      timeframe,
      onCandle: (candle) => {
        setLiveCandle(candle)
        setStreamState('live')
      },
      onStatus: () => setStreamState('live'),
      onError: () => setStreamState('offline'),
    })
    return unsubscribe
  }, [timeframe])

  const handleSync = async () => {
    setSyncing(true)
    setError(null)
    setSyncMessage(null)
    try {
      const jobs = await triggerMt5Sync({ timeframes: TIMEFRAMES, incremental: true })
      const inserted = jobs.reduce((acc, j) => acc + (j.rows_inserted || 0), 0)
      setSyncMessage(`MT5 sync completed (${jobs.length} timeframes, ${inserted} new candles inserted).`)
      await loadData(selectedSymbolId, timeframe)
    } catch (err) {
      setError(err.message)
    } finally {
      setSyncing(false)
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-lg font-semibold text-neutral-100">Market Analysis</h1>
          <p className="text-xs text-neutral-400">
            Multi-timeframe OHLCV charts, causal indicators, swing structure, and data quality
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {symbols.length > 0 && (
            <select
              value={selectedSymbolId || ''}
              onChange={(e) => setSelectedSymbolId(Number(e.target.value))}
              className="rounded border border-neutral-700 bg-neutral-900 px-2.5 py-1.5 text-xs text-neutral-200"
            >
              {symbols.map((s) => (
                <option key={s.symbol_id} value={s.symbol_id}>
                  {s.symbol_name}
                </option>
              ))}
            </select>
          )}

          <div className="flex rounded border border-neutral-800 bg-[#111318] p-0.5">
            {TIMEFRAMES.map((tf) => (
              <button
                key={tf}
                type="button"
                onClick={() => setTimeframe(tf)}
                className={`rounded px-2.5 py-1 text-xs font-medium transition ${
                  timeframe === tf
                    ? 'bg-amber-500/20 text-amber-300'
                    : 'text-neutral-400 hover:text-neutral-200'
                }`}
              >
                {tf}
              </button>
            ))}
          </div>

          <button
            type="button"
            onClick={handleSync}
            disabled={syncing}
            className="inline-flex items-center gap-1.5 rounded border border-amber-500/40 bg-amber-500/10 px-3 py-1.5 text-xs font-medium text-amber-300 hover:bg-amber-500/20 disabled:opacity-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${syncing ? 'animate-spin' : ''}`} />
            {syncing ? 'Syncing MT5...' : 'Sync MT5 Demo'}
          </button>
        </div>
      </div>

      <ErrorBanner title="Market Data Error" message={error} />
      {syncMessage && (
        <div className="rounded-lg border border-emerald-800/60 bg-emerald-950/40 px-4 py-2.5 text-xs text-emerald-300">
          {syncMessage}
        </div>
      )}

      {loading ? (
        <LoadingState message="Loading multi-timeframe market analysis..." />
      ) : (
        <>
          <div className="flex flex-wrap items-center gap-3 text-xs text-neutral-400">
            <span className="inline-flex items-center gap-1.5">
              <span
                className={`h-2 w-2 rounded-full ${
                  streamState === 'live'
                    ? 'animate-pulse bg-emerald-400'
                    : streamState === 'offline'
                      ? 'bg-red-500'
                      : 'bg-amber-400'
                }`}
              />
              <span className="font-medium text-neutral-200">
                {streamState === 'live'
                  ? 'LIVE'
                  : streamState === 'offline'
                    ? 'LIVE FEED OFFLINE'
                    : 'CONNECTING'}
              </span>
            </span>
            {liveCandle && (
              <span className="tabular-nums">
                {timeframe} forming bar · {liveCandle.open_time_utc} · O{' '}
                {liveCandle.open.toFixed(2)} H {liveCandle.high.toFixed(2)} L{' '}
                {liveCandle.low.toFixed(2)} C{' '}
                <span
                  className={
                    liveCandle.close >= liveCandle.open ? 'text-emerald-400' : 'text-red-400'
                  }
                >
                  {liveCandle.close.toFixed(2)}
                </span>
              </span>
            )}
          </div>

          <CandlestickChart
            candles={candles}
            liveCandle={liveCandle}
            patterns={patterns}
            height={380}
            title={`XAU/USD · ${timeframe}`}
          />

          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {(summary?.timeframes || []).map((tf) => (
              <div
                key={tf.timeframe}
                className="rounded-lg border border-neutral-800/90 bg-[#111318] p-4"
              >
                <div className="mb-2 flex items-center justify-between">
                  <span className="text-sm font-semibold text-neutral-100">{tf.timeframe}</span>
                  <StatusBadge
                    variant={
                      tf.trend_dir === 1 ? 'ok' : tf.trend_dir === -1 ? 'danger' : 'neutral'
                    }
                    label={
                      tf.trend_dir === 1 ? 'Bullish' : tf.trend_dir === -1 ? 'Bearish' : 'Neutral'
                    }
                  />
                </div>
                <dl className="tabular-nums space-y-1 text-xs text-neutral-400">
                  <div className="flex justify-between">
                    <dt>Candles</dt>
                    <dd className="text-neutral-200">{tf.candle_count}</dd>
                  </div>
                  <div className="flex justify-between">
                    <dt>EMA 9 / 21</dt>
                    <dd className="text-neutral-200">
                      {tf.ema_9 != null ? tf.ema_9.toFixed(2) : '—'} /{' '}
                      {tf.ema_21 != null ? tf.ema_21.toFixed(2) : '—'}
                    </dd>
                  </div>
                  <div className="flex justify-between">
                    <dt>RSI 14 / ATR 14</dt>
                    <dd className="text-neutral-200">
                      {tf.rsi_14 != null ? tf.rsi_14.toFixed(1) : '—'} /{' '}
                      {tf.atr_14 != null ? tf.atr_14.toFixed(2) : '—'}
                    </dd>
                  </div>
                  <div className="flex justify-between">
                    <dt>Swing H / L</dt>
                    <dd className="text-neutral-200">
                      {tf.last_swing_high != null ? tf.last_swing_high.toFixed(2) : '—'} /{' '}
                      {tf.last_swing_low != null ? tf.last_swing_low.toFixed(2) : '—'}
                    </dd>
                  </div>
                </dl>
              </div>
            ))}
          </div>

          <div className="grid gap-6 lg:grid-cols-2">
            <div className="rounded-lg border border-neutral-800/90 bg-[#111318] p-4">
              <h2 className="mb-3 text-xs font-semibold uppercase tracking-wider text-neutral-300">
                Data Quality Issues ({issues.length})
              </h2>
              {issues.length === 0 ? (
                <EmptyState
                  title="No Data Quality Issues Recorded"
                  description="Candle validation issues (gaps, invalid OHLC, suspicious spreads) appear here."
                />
              ) : (
                <div className="max-h-64 overflow-auto">
                  <table className="w-full text-left text-xs">
                    <thead className="border-b border-neutral-800 text-neutral-400">
                      <tr>
                        <th className="py-2 pr-3">TF</th>
                        <th className="py-2 pr-3">Type</th>
                        <th className="py-2 pr-3">Severity</th>
                        <th className="py-2">Description</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-neutral-800/60">
                      {issues.map((issue) => (
                        <tr key={issue.issue_id}>
                          <td className="py-2 pr-3 font-medium text-neutral-200">
                            {issue.timeframe}
                          </td>
                          <td className="py-2 pr-3 text-neutral-300">{issue.issue_type}</td>
                          <td className="py-2 pr-3">
                            <StatusBadge
                              variant={issue.severity === 'ERROR' ? 'danger' : 'warn'}
                              label={issue.severity}
                            />
                          </td>
                          <td className="py-2 text-neutral-400">{issue.description}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>

            <div className="rounded-lg border border-neutral-800/90 bg-[#111318] p-4">
              <h2 className="mb-3 text-xs font-semibold uppercase tracking-wider text-neutral-300">
                Recent Import Jobs ({imports.length})
              </h2>
              {imports.length === 0 ? (
                <EmptyState
                  title="No Import Jobs Yet"
                  description="Historical and incremental MT5 import logs will appear here after syncing."
                />
              ) : (
                <div className="max-h-64 overflow-auto">
                  <table className="w-full text-left text-xs">
                    <thead className="border-b border-neutral-800 text-neutral-400">
                      <tr>
                        <th className="py-2 pr-3">TF</th>
                        <th className="py-2 pr-3">Status</th>
                        <th className="py-2 pr-3">Fetched</th>
                        <th className="py-2">Inserted</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-neutral-800/60 tabular-nums">
                      {imports.map((imp) => (
                        <tr key={imp.import_id}>
                          <td className="py-2 pr-3 font-medium text-neutral-200">
                            {imp.timeframe}
                          </td>
                          <td className="py-2 pr-3">
                            <StatusBadge
                              variant={imp.status === 'COMPLETED' ? 'ok' : 'danger'}
                              label={imp.status}
                            />
                          </td>
                          <td className="py-2 pr-3 text-neutral-300">{imp.rows_fetched}</td>
                          <td className="py-2 text-neutral-300">{imp.rows_inserted}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          </div>
        </>
      )}
    </div>
  )
}

