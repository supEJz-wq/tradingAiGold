import { AlertTriangle, CheckCircle2, Clock, RefreshCw, ShieldAlert } from 'lucide-react'

const VARIANTS = {
  ok: 'border-emerald-800/70 bg-emerald-950/50 text-emerald-300',
  warn: 'border-amber-700/70 bg-amber-950/50 text-amber-300',
  danger: 'border-red-800/70 bg-red-950/50 text-red-300',
  gold: 'border-amber-500/50 bg-amber-500/10 text-amber-300',
  neutral: 'border-neutral-700 bg-neutral-900 text-neutral-300',
  loading: 'border-neutral-700 bg-neutral-900 text-neutral-300',
}

export default function StatusBadge({ variant = 'neutral', label, icon }) {
  const cls = VARIANTS[variant] || VARIANTS.neutral

  const renderIcon = () => {
    if (icon) return icon
    if (variant === 'loading') return <RefreshCw className="h-3 w-3 animate-spin text-amber-400" />
    if (variant === 'ok') return <CheckCircle2 className="h-3 w-3" />
    if (variant === 'danger') return <ShieldAlert className="h-3 w-3" />
    if (variant === 'warn') return <AlertTriangle className="h-3 w-3" />
    return <Clock className="h-3 w-3 opacity-75" />
  }

  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded border px-2 py-0.5 text-[11px] font-medium ${cls}`}
    >
      {renderIcon()}
      <span>{label}</span>
    </span>
  )
}

