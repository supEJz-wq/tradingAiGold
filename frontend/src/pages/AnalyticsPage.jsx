import { useEffect, useState } from 'react'
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { EmptyState, ErrorBanner, LoadingState } from '../components/StatePanels'
import { getBacktests } from '../services/api'

export default function AnalyticsPage() {
  const [runs, setRuns] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)

  useEffect(() => {
    let active = true
    ;(async () => {
      try {
        const list = await getBacktests(50)
        if (active) setRuns(list)
      } catch (err) {
        if (active) setError(err.message)
      } finally {
        if (active) setLoading(false)
      }
    })()
    return () => {
      active = false
    }
  }, [])

  const chartData = runs.map((r) => ({
    label: `#${r.run_id} ${r.strategy_name}`,
    net_return_pct: Number(r.metrics?.net_return_pct || 0),
    max_drawdown_pct: Number(r.metrics?.max_drawdown_pct || 0),
    win_rate_pct: Number(((r.metrics?.win_rate || 0) * 100).toFixed(1)),
  }))

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-lg font-semibold text-neutral-100">Analytics</h1>
        <p className="text-xs text-neutral-400">
          Strategy comparison, drawdown profile, and transaction cost breakdown from stored
          backtests
        </p>
      </div>

      <ErrorBanner title="Analytics Load Error" message={error} />

      {loading ? (
        <LoadingState message="Loading strategy analytics..." />
      ) : runs.length === 0 ? (
        <EmptyState
          title="No Backtest Analytics Available"
          description="Run one or more strategies in Backtesting to compare returns, drawdowns, win rates, and trading costs."
        />
      ) : (
        <div className="space-y-6">
          <div className="rounded-lg border border-neutral-800/90 bg-[#111318] p-4">
            <h2 className="mb-3 text-xs font-semibold uppercase tracking-wider text-neutral-300">
              Strategy Return vs. Max Drawdown (%)
            </h2>
            <div style={{ width: '100%', height: 300 }}>
              <ResponsiveContainer>
                <BarChart data={chartData} margin={{ top: 10, right: 16, left: 0, bottom: 0 }}>
                  <CartesianGrid stroke="#1E222D" strokeDasharray="3 3" />
                  <XAxis dataKey="label" tick={{ fill: '#9CA3AF', fontSize: 11 }} />
                  <YAxis tick={{ fill: '#9CA3AF', fontSize: 11 }} />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: '#0E1015',
                      borderColor: '#2E3440',
                      fontSize: 12,
                      color: '#E5E7EB',
                    }}
                  />
                  <Legend wrapperStyle={{ fontSize: 12 }} />
                  <Bar dataKey="net_return_pct" name="Net Return %" fill="#D4A843" />
                  <Bar dataKey="max_drawdown_pct" name="Max Drawdown %" fill="#EF4444" />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </div>

          <div className="rounded-lg border border-neutral-800/90 bg-[#111318] p-4">
            <h2 className="mb-3 text-xs font-semibold uppercase tracking-wider text-neutral-300">
              Run Comparison Table ({runs.length})
            </h2>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-neutral-800 text-neutral-400">
                  <tr>
                    <th className="py-2 pr-3">Run</th>
                    <th className="py-2 pr-3">Strategy</th>
                    <th className="py-2 pr-3">Trades</th>
                    <th className="py-2 pr-3">Win Rate</th>
                    <th className="py-2 pr-3">Profit Factor</th>
                    <th className="py-2 pr-3">Max DD</th>
                    <th className="py-2">Total Costs</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-neutral-800/60 tabular-nums">
                  {runs.map((r) => (
                    <tr key={r.run_id}>
                      <td className="py-2 pr-3 font-medium text-neutral-200">#{r.run_id}</td>
                      <td className="py-2 pr-3 text-neutral-300">{r.strategy_name}</td>
                      <td className="py-2 pr-3">{r.metrics?.trade_count ?? 0}</td>
                      <td className="py-2 pr-3">
                        {((r.metrics?.win_rate ?? 0) * 100).toFixed(1)}%
                      </td>
                      <td className="py-2 pr-3">
                        {Number(r.metrics?.profit_factor ?? 0).toFixed(2)}
                      </td>
                      <td className="py-2 pr-3 text-red-300">
                        {Number(r.metrics?.max_drawdown_pct ?? 0).toFixed(2)}%
                      </td>
                      <td className="py-2">
                        ${Number(r.metrics?.total_costs ?? 0).toFixed(2)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}

