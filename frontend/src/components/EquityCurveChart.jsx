import {
  Area,
  AreaChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { EmptyState } from './StatePanels'

export default function EquityCurveChart({ data = [], height = 280 }) {
  if (!data || data.length === 0) {
    return (
      <EmptyState
        title="No Equity Curve Yet"
        description="Run a historical backtest to visualize balance progression and drawdown."
      />
    )
  }

  const chartData = data.map((pt, idx) => ({
    idx,
    time: String(pt.timestamp_utc || '').slice(0, 16).replace('T', ' '),
    equity: Number(pt.equity),
    drawdown_pct: Number(pt.drawdown_pct || 0),
  }))

  return (
    <div className="rounded-lg border border-neutral-800/90 bg-[#111318] p-4">
      <div className="mb-3 flex items-center justify-between">
        <h3 className="text-xs font-semibold uppercase tracking-wider text-neutral-300">
          Simulated Equity Curve (USD)
        </h3>
        <span className="tabular-nums text-xs text-neutral-400">{chartData.length} bars</span>
      </div>
      <div style={{ width: '100%', height }}>
        <ResponsiveContainer>
          <AreaChart data={chartData} margin={{ top: 8, right: 12, left: 4, bottom: 0 }}>
            <CartesianGrid stroke="#1E222D" strokeDasharray="3 3" />
            <XAxis
              dataKey="time"
              tick={{ fill: '#9CA3AF', fontSize: 10 }}
              minTickGap={36}
              stroke="#2A303E"
            />
            <YAxis
              domain={['auto', 'auto']}
              tick={{ fill: '#9CA3AF', fontSize: 10 }}
              stroke="#2A303E"
              width={64}
            />
            <Tooltip
              contentStyle={{
                backgroundColor: '#0E1015',
                borderColor: '#2E3440',
                fontSize: 12,
                color: '#E5E7EB',
              }}
            />
            <Area
              type="monotone"
              dataKey="equity"
              stroke="#D4A843"
              strokeWidth={2}
              fill="#D4A843"
              fillOpacity={0.14}
              isAnimationActive={false}
            />
          </AreaChart>
        </ResponsiveContainer>
      </div>
    </div>
  )
}

