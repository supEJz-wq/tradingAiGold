const TONE_MAP = {
  default: 'text-neutral-100',
  gold: 'text-amber-400',
  ok: 'text-emerald-400',
  danger: 'text-red-400',
  warn: 'text-amber-300',
}

export default function MetricCard({ label, value, subtitle, tone = 'default', icon: Icon }) {
  const valueClass = TONE_MAP[tone] || TONE_MAP.default

  return (
    <div className="rounded-lg border border-neutral-800/90 bg-[#111318] p-4">
      <div className="mb-1.5 flex items-center justify-between">
        <span className="text-[11px] font-medium uppercase tracking-wider text-neutral-400">
          {label}
        </span>
        {Icon && <Icon className="h-4 w-4 text-amber-400/80" />}
      </div>
      <div className={`tabular-nums text-xl font-semibold ${valueClass}`}>{value}</div>
      {subtitle && <p className="mt-1 text-xs text-neutral-400">{subtitle}</p>}
    </div>
  )
}

