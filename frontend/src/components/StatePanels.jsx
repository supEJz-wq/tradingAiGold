import { AlertTriangle, Inbox, Lock, RefreshCw } from 'lucide-react'

export function LoadingState({ message = 'Loading terminal data...' }) {
  return (
    <div className="flex items-center justify-center gap-2.5 rounded-lg border border-neutral-800 bg-[#111318] px-4 py-10 text-xs text-neutral-400">
      <RefreshCw className="h-4 w-4 animate-spin text-amber-400" />
      <span>{message}</span>
    </div>
  )
}

export function EmptyState({ title, description, action }) {
  return (
    <div className="flex flex-col items-center justify-center rounded-lg border border-dashed border-neutral-800 bg-[#0E1015] px-6 py-10 text-center">
      <Inbox className="mb-2.5 h-6 w-6 text-neutral-500" />
      <h3 className="text-sm font-medium text-neutral-200">{title}</h3>
      {description && <p className="mt-1 max-w-md text-xs text-neutral-400">{description}</p>}
      {action && <div className="mt-4">{action}</div>}
    </div>
  )
}

export function ErrorBanner({ title = 'Request Error', message }) {
  if (!message) return null
  return (
    <div
      role="alert"
      className="flex items-start gap-2.5 rounded-lg border border-red-900/70 bg-red-950/40 px-4 py-3 text-xs text-red-200"
    >
      <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-red-400" />
      <div>
        <div className="font-semibold text-red-300">{title}</div>
        <div className="mt-0.5 text-red-200/90">{message}</div>
      </div>
    </div>
  )
}

export function PhaseGateNotice({ phaseLabel, title, description }) {
  return (
    <div className="rounded-lg border border-amber-500/30 bg-amber-500/5 p-4">
      <div className="flex items-start gap-3">
        <div className="flex h-7 w-7 shrink-0 items-center justify-center rounded border border-amber-500/40 bg-amber-500/10 text-amber-400">
          <Lock className="h-3.5 w-3.5" />
        </div>
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-xs font-semibold uppercase tracking-wider text-amber-400">
              {phaseLabel}
            </span>
            <span className="rounded border border-neutral-700 bg-neutral-900 px-1.5 py-0.5 text-[10px] font-medium text-neutral-300">
              Unavailable Until Implemented
            </span>
          </div>
          <h3 className="mt-1 text-sm font-medium text-neutral-100">{title}</h3>
          <p className="mt-1 text-xs leading-relaxed text-neutral-400">{description}</p>
        </div>
      </div>
    </div>
  )
}

