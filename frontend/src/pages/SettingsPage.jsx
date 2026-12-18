import { useCallback, useEffect, useState } from 'react'
import { useOutletContext } from 'react-router-dom'
import { Lock, RotateCcw, Save } from 'lucide-react'
import { ErrorBanner, LoadingState } from '../components/StatePanels'
import StatusBadge from '../components/StatusBadge'
import { getModels, getRiskConfig, resetRiskConfig, updateRiskConfig } from '../services/api'

export default function SettingsPage() {
  const { telemetry } = useOutletContext()
  const [config, setConfig] = useState(null)
  const [activeModel, setActiveModel] = useState(null)
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState(null)
  const [savedMsg, setSavedMsg] = useState(null)

  const loadSettings = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const [cfg, models] = await Promise.all([getRiskConfig(), getModels(50)])
      setConfig(cfg)
      setActiveModel(models.find((m) => m.is_active) || null)
    } catch (err) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    loadSettings()
  }, [loadSettings])

  const handleSave = async (e) => {
    e.preventDefault()
    if (!config) return
    setSaving(true)
    setError(null)
    setSavedMsg(null)
    try {
      const updated = await updateRiskConfig({
        ...config,
        max_risk_per_trade_pct: Number(config.max_risk_per_trade_pct),
        max_concurrent_positions: Number(config.max_concurrent_positions),
        max_trades_per_day: Number(config.max_trades_per_day),
        daily_loss_cutoff_pct: Number(config.daily_loss_cutoff_pct),
        max_drawdown_cutoff_pct: Number(config.max_drawdown_cutoff_pct),
        max_spread_points: Number(config.max_spread_points),
        max_quote_age_seconds: Number(config.max_quote_age_seconds),
        min_sl_points: Number(config.min_sl_points),
        max_sl_points: Number(config.max_sl_points),
        min_tp_points: Number(config.min_tp_points),
        max_entry_drift_atr: Number(config.max_entry_drift_atr),
        max_spread_atr_ratio: Number(config.max_spread_atr_ratio),
        cooldown_minutes: Number(config.cooldown_minutes),
      })
      setConfig(updated)
      setSavedMsg('Demo risk configuration saved to GoldAI_DB.')
    } catch (err) {
      setError(err.message)
    } finally {
      setSaving(false)
    }
  }

  const handleResetDefaults = async () => {
    const confirmed = window.confirm(
      'Reset all risk limits to the normal defaults? Your current values ' +
        '(entry drift, daily loss cutoff, concurrent positions, cooldown…) will be replaced.',
    )
    if (!confirmed) return
    setSaving(true)
    setError(null)
    setSavedMsg(null)
    try {
      const updated = await resetRiskConfig()
      setConfig(updated)
      setSavedMsg('Risk limits reset to normal defaults.')
    } catch (err) {
      setError(err.message)
    } finally {
      setSaving(false)
    }
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-lg font-semibold text-neutral-100">Settings</h1>
        <p className="text-xs text-neutral-400">
          Environment connectivity, demo risk limits, and permanently enforced safety invariants
        </p>
      </div>

      <ErrorBanner title="Settings Error" message={error} />
      {savedMsg && (
        <div className="rounded-lg border border-emerald-800/60 bg-emerald-950/40 px-4 py-2.5 text-xs text-emerald-300">
          {savedMsg}
        </div>
      )}

      <div className="grid gap-4 sm:grid-cols-3">
        <div className="rounded-lg border border-neutral-800/90 bg-[#111318] p-4 text-xs">
          <div className="mb-2 flex items-center justify-between">
            <span className="font-semibold text-neutral-200">SQL Server (GoldAI_DB)</span>
            <StatusBadge
              variant={telemetry.dbOk ? 'ok' : 'danger'}
              label={telemetry.dbOk ? 'Connected' : 'Disconnected'}
            />
          </div>
          <p className="text-neutral-400">Configured via backend .env (never exposed to browser).</p>
        </div>

        <div className="rounded-lg border border-neutral-800/90 bg-[#111318] p-4 text-xs">
          <div className="mb-2 flex items-center justify-between">
            <span className="font-semibold text-neutral-200">MT5 Terminal</span>
            <StatusBadge
              variant={telemetry.mt5Connected && telemetry.mt5Demo ? 'ok' : 'warn'}
              label={telemetry.mt5Connected && telemetry.mt5Demo ? 'Demo Verified' : 'Disconnected'}
            />
          </div>
          <p className="text-neutral-400">Local Windows desktop terminal (demo account only).</p>
        </div>

        <div className="rounded-lg border border-neutral-800/90 bg-[#111318] p-4 text-xs">
          <div className="mb-2 flex items-center justify-between">
            <span className="font-semibold text-neutral-200">Active AI Model</span>
            <StatusBadge
              variant={activeModel ? 'ok' : 'neutral'}
              label={activeModel ? 'Approved' : 'None'}
            />
          </div>
          <p className="truncate text-neutral-300">
            {activeModel ? activeModel.model_version : 'Approve a model in AI Training Center'}
          </p>
        </div>
      </div>

      {loading || !config ? (
        <LoadingState message="Loading risk configuration..." />
      ) : (
        <form
          onSubmit={handleSave}
          className="space-y-5 rounded-lg border border-neutral-800/90 bg-[#111318] p-5"
        >
          <div className="flex items-center justify-between">
            <h2 className="text-xs font-semibold uppercase tracking-wider text-neutral-300">
              Demo Risk Management Parameters
            </h2>
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={handleResetDefaults}
                disabled={saving}
                className="inline-flex items-center gap-1.5 rounded border border-neutral-700 bg-neutral-900 px-3.5 py-1.5 text-xs font-medium text-neutral-300 hover:border-neutral-500 disabled:opacity-50"
              >
                <RotateCcw className="h-3.5 w-3.5" />
                Reset to Defaults
              </button>
              <button
                type="submit"
                disabled={saving}
                className="inline-flex items-center gap-1.5 rounded border border-amber-500/40 bg-amber-500/15 px-3.5 py-1.5 text-xs font-medium text-amber-300 hover:bg-amber-500/25 disabled:opacity-50"
              >
                <Save className="h-3.5 w-3.5" />
                {saving ? 'Saving...' : 'Save Risk Limits'}
              </button>
            </div>
          </div>

          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            <label className="block text-xs">
              <span className="mb-1 block text-neutral-400">Max Risk / Trade (fraction, e.g. 0.0025)</span>
              <input
                type="number"
                step="0.0005"
                min="0.0005"
                max="0.01"
                value={config.max_risk_per_trade_pct}
                onChange={(e) =>
                  setConfig({ ...config, max_risk_per_trade_pct: e.target.value })
                }
                className="w-full rounded border border-neutral-700 bg-neutral-900 px-3 py-1.5 text-neutral-100"
              />
            </label>

            <label className="block text-xs">
              <span className="mb-1 block text-neutral-400">Max Concurrent Positions</span>
              <input
                type="number"
                min="1"
                max="10"
                value={config.max_concurrent_positions}
                onChange={(e) =>
                  setConfig({ ...config, max_concurrent_positions: e.target.value })
                }
                className="w-full rounded border border-neutral-700 bg-neutral-900 px-3 py-1.5 text-neutral-100"
              />
            </label>

            <label className="block text-xs">
              <span className="mb-1 block text-neutral-400">Max Trades Per Day</span>
              <input
                type="number"
                min="1"
                max="200"
                value={config.max_trades_per_day}
                onChange={(e) =>
                  setConfig({ ...config, max_trades_per_day: e.target.value })
                }
                className="w-full rounded border border-neutral-700 bg-neutral-900 px-3 py-1.5 text-neutral-100"
              />
            </label>

            <label className="block text-xs">
              <span className="mb-1 block text-neutral-400">Daily Loss Cutoff (fraction, e.g. 0.01)</span>
              <input
                type="number"
                step="0.0025"
                min="0.0025"
                max="0.05"
                value={config.daily_loss_cutoff_pct}
                onChange={(e) =>
                  setConfig({ ...config, daily_loss_cutoff_pct: e.target.value })
                }
                className="w-full rounded border border-neutral-700 bg-neutral-900 px-3 py-1.5 text-neutral-100"
              />
            </label>

            <label className="block text-xs">
              <span className="mb-1 block text-neutral-400">Max Drawdown Cutoff (fraction, e.g. 0.05)</span>
              <input
                type="number"
                step="0.005"
                min="0.005"
                max="0.2"
                value={config.max_drawdown_cutoff_pct}
                onChange={(e) =>
                  setConfig({ ...config, max_drawdown_cutoff_pct: e.target.value })
                }
                className="w-full rounded border border-neutral-700 bg-neutral-900 px-3 py-1.5 text-neutral-100"
              />
            </label>

            <label className="block text-xs">
              <span className="mb-1 block text-neutral-400">Max Spread (points)</span>
              <input
                type="number"
                min="0"
                max="500"
                value={config.max_spread_points}
                onChange={(e) => setConfig({ ...config, max_spread_points: e.target.value })}
                className="w-full rounded border border-neutral-700 bg-neutral-900 px-3 py-1.5 text-neutral-100"
              />
            </label>

            <label className="block text-xs">
              <span className="mb-1 block text-neutral-400">Max Quote Age (seconds)</span>
              <input
                type="number"
                min="5"
                max="120"
                value={config.max_quote_age_seconds}
                onChange={(e) =>
                  setConfig({ ...config, max_quote_age_seconds: e.target.value })
                }
                className="w-full rounded border border-neutral-700 bg-neutral-900 px-3 py-1.5 text-neutral-100"
              />
            </label>

            <label className="block text-xs">
              <span className="mb-1 block text-neutral-400">
                Max Entry Drift (×ATR, e.g. 0.35)
              </span>
              <input
                type="number"
                step="0.05"
                min="0.05"
                max="2"
                value={config.max_entry_drift_atr}
                onChange={(e) =>
                  setConfig({ ...config, max_entry_drift_atr: e.target.value })
                }
                className="w-full rounded border border-neutral-700 bg-neutral-900 px-3 py-1.5 text-neutral-100"
              />
            </label>

            <label className="block text-xs">
              <span className="mb-1 block text-neutral-400">
                Max Spread in ATR (×ATR, e.g. 0.20)
              </span>
              <input
                type="number"
                step="0.05"
                min="0.05"
                max="1"
                value={config.max_spread_atr_ratio}
                onChange={(e) =>
                  setConfig({ ...config, max_spread_atr_ratio: e.target.value })
                }
                className="w-full rounded border border-neutral-700 bg-neutral-900 px-3 py-1.5 text-neutral-100"
              />
            </label>

            <label className="block text-xs">
              <span className="mb-1 block text-neutral-400">Trade Cooldown (minutes)</span>
              <input
                type="number"
                min="0"
                max="1440"
                value={config.cooldown_minutes}
                onChange={(e) =>
                  setConfig({ ...config, cooldown_minutes: e.target.value })
                }
                className="w-full rounded border border-neutral-700 bg-neutral-900 px-3 py-1.5 text-neutral-100"
              />
            </label>
          </div>

          <div className="border-t border-neutral-800 pt-4">
            <div className="mb-2 flex items-center gap-1.5 text-[11px] font-medium text-neutral-400">
              <Lock className="h-3.5 w-3.5 text-amber-400" />
              Permanently Locked Safety Invariants
            </div>
            <div className="flex flex-wrap gap-2">
              <StatusBadge variant="danger" label="Live Trading: Disabled" />
              <StatusBadge variant="ok" label="Stop-Loss: Mandatory" />
              <StatusBadge variant="ok" label="Take-Profit: Mandatory" />
              <StatusBadge variant="neutral" label="Martingale: Disabled" />
              <StatusBadge variant="neutral" label="Grid Averaging: Disabled" />
            </div>
          </div>
        </form>
      )}
    </div>
  )
}

