import { useCallback, useEffect, useState } from 'react'
import { NavLink, Outlet } from 'react-router-dom'
import {
  Activity,
  BarChart3,
  BrainCircuit,
  CandlestickChart as ChartIcon,
  History,
  LayoutDashboard,
  Menu,
  Network,
  Newspaper,
  Radio,
  RefreshCw,
  Settings,
  ShieldAlert,
  Terminal,
  X,
} from 'lucide-react'
import { getApiHealth, getDatabaseHealth, getEmergencyStop, getMt5Status } from '../services/api'
import StatusBadge from '../components/StatusBadge'

const NAV_ITEMS = [
  { to: '/', label: 'Dashboard', icon: LayoutDashboard, end: true },
  { to: '/market-analysis', label: 'Market Analysis', icon: ChartIcon },
  { to: '/training', label: 'AI Training Center', icon: BrainCircuit },
  { to: '/backtesting', label: 'Backtesting', icon: History },
  { to: '/signals', label: 'Signals', icon: Radio },
  { to: '/news', label: 'News Bias', icon: Newspaper },
  { to: '/second-brain', label: 'Second Brain', icon: Network },
  { to: '/demo-trading', label: 'Demo Trading', icon: ShieldAlert },
  { to: '/analytics', label: 'Analytics', icon: BarChart3 },
  { to: '/settings', label: 'Settings', icon: Settings },
]

export default function TerminalLayout() {
  const [sidebarOpen, setSidebarOpen] = useState(false)
  const [telemetry, setTelemetry] = useState({
    loading: true,
    apiOk: false,
    dbOk: false,
    mt5Connected: false,
    mt5Demo: false,
    emergencyStop: { active: false, reason: null, auto_trading_enabled: false },
  })

  const refreshTelemetry = useCallback(async () => {
    setTelemetry((prev) => ({ ...prev, loading: true }))
    const [apiRes, dbRes, mt5Res, stopRes] = await Promise.allSettled([
      getApiHealth(),
      getDatabaseHealth(),
      getMt5Status(),
      getEmergencyStop(),
    ])

    setTelemetry({
      loading: false,
      apiOk: apiRes.status === 'fulfilled' && apiRes.value?.status === 'ok',
      dbOk: dbRes.status === 'fulfilled' && dbRes.value?.database === 'connected',
      mt5Connected: mt5Res.status === 'fulfilled' && Boolean(mt5Res.value?.connected),
      mt5Demo: mt5Res.status === 'fulfilled' && Boolean(mt5Res.value?.is_demo),
      emergencyStop:
        stopRes.status === 'fulfilled' && stopRes.value
          ? stopRes.value
          : { active: false, reason: null, auto_trading_enabled: false },
    })
  }, [])

  useEffect(() => {
    refreshTelemetry()
  }, [refreshTelemetry])

  return (
    <div className="flex min-h-screen bg-[#090A0D] text-neutral-100">
      {sidebarOpen && (
        <div
          className="fixed inset-0 z-30 bg-black/60 lg:hidden"
          onClick={() => setSidebarOpen(false)}
        />
      )}

      <aside
        className={`fixed inset-y-0 left-0 z-40 flex w-60 flex-col border-r border-neutral-800/90 bg-[#0D0F14] transition-transform lg:static lg:translate-x-0 ${
          sidebarOpen ? 'translate-x-0' : '-translate-x-full'
        }`}
      >
        <div className="flex items-center justify-between border-b border-neutral-800/90 px-4 py-4">
          <div className="flex items-center gap-2.5">
            <div className="flex h-8 w-8 items-center justify-center rounded border border-amber-500/40 bg-amber-500/10 text-amber-400">
              <Terminal className="h-4 w-4" />
            </div>
            <div>
              <div className="text-sm font-semibold tracking-wide text-neutral-100">
                GoldAI <span className="text-amber-400">v1.3</span>
              </div>
              <div className="text-[11px] text-neutral-400">XAU/USD · M15 Scalping</div>
            </div>
          </div>
          <button
            type="button"
            onClick={() => setSidebarOpen(false)}
            aria-label="Close navigation"
            className="rounded p-1 text-neutral-400 hover:bg-neutral-800 lg:hidden"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <nav className="flex-1 space-y-1 p-3" aria-label="Primary Navigation">
          {NAV_ITEMS.map(({ to, label, icon: Icon, end }) => (
            <NavLink
              key={to}
              to={to}
              end={end}
              onClick={() => setSidebarOpen(false)}
              className={({ isActive }) =>
                `flex items-center gap-2.5 rounded-md px-3 py-2 text-xs font-medium transition ${
                  isActive
                    ? 'border border-amber-500/35 bg-amber-500/10 text-amber-300'
                    : 'border border-transparent text-neutral-400 hover:bg-neutral-800/60 hover:text-neutral-200'
                }`
              }
            >
              <Icon className="h-4 w-4 shrink-0" />
              <span>{label}</span>
            </NavLink>
          ))}
        </nav>

        <div className="border-t border-neutral-800/90 p-3 text-[11px] text-neutral-400">
          <div className="flex items-center justify-between">
            <span>Execution Mode</span>
            <span className="font-medium text-amber-300">Demo Only</span>
          </div>
          <div className="mt-1 flex items-center justify-between">
            <span>Live Trading</span>
            <span className="text-neutral-500">Disabled</span>
          </div>
        </div>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-20 border-b border-neutral-800/90 bg-[#0D0F14]/95 px-4 py-3 backdrop-blur-sm sm:px-6">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2.5">
              <button
                type="button"
                onClick={() => setSidebarOpen(true)}
                aria-label="Open navigation"
                className="rounded border border-neutral-800 bg-neutral-900 p-1.5 text-neutral-300 lg:hidden"
              >
                <Menu className="h-4 w-4" />
              </button>
              <div className="flex items-center gap-1.5 text-xs text-neutral-400">
                <Activity className="h-3.5 w-3.5 text-amber-400" />
                <span className="font-medium text-neutral-200">Local Terminal</span>
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <StatusBadge
                variant={telemetry.loading ? 'loading' : telemetry.apiOk ? 'ok' : 'danger'}
                label={telemetry.apiOk ? 'API Online' : 'API Offline'}
              />
              <StatusBadge
                variant={telemetry.loading ? 'loading' : telemetry.dbOk ? 'ok' : 'danger'}
                label={telemetry.dbOk ? 'GoldAI_DB' : 'DB Offline'}
              />
              <StatusBadge
                variant={
                  telemetry.loading
                    ? 'loading'
                    : telemetry.mt5Connected && telemetry.mt5Demo
                      ? 'ok'
                      : 'warn'
                }
                label={
                  telemetry.mt5Connected && telemetry.mt5Demo ? 'MT5 Demo' : 'MT5 Disconnected'
                }
              />
              <StatusBadge
                variant={telemetry.emergencyStop.active ? 'danger' : 'gold'}
                label={telemetry.emergencyStop.active ? 'EMERGENCY STOP' : 'Risk Guard Ready'}
              />
              <button
                type="button"
                onClick={refreshTelemetry}
                className="inline-flex items-center gap-1 rounded border border-neutral-700 bg-neutral-900 px-2.5 py-1 text-[11px] font-medium text-neutral-300 transition hover:border-amber-500/50 hover:text-amber-300"
              >
                <RefreshCw className={`h-3 w-3 ${telemetry.loading ? 'animate-spin' : ''}`} />
                Refresh
              </button>
            </div>
          </div>
        </header>

        {telemetry.emergencyStop.active && (
          <div
            role="alert"
            className="border-b border-red-900/80 bg-red-950/60 px-4 py-2.5 text-xs text-red-200 sm:px-6"
          >
            <span className="font-semibold text-red-300">EMERGENCY STOP ACTIVE:</span>{' '}
            {telemetry.emergencyStop.reason || 'New demo orders are blocked.'} Manual reactivation is
            required in Demo Trading.
          </div>
        )}

        <main className="mx-auto w-full max-w-7xl flex-1 p-4 sm:p-6">
          <Outlet context={{ telemetry, refreshTelemetry }} />
        </main>
      </div>
    </div>
  )
}

