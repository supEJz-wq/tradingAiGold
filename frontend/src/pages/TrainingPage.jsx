import { useCallback, useEffect, useState } from 'react'
import { Check, Play, X } from 'lucide-react'
import { EmptyState, ErrorBanner, LoadingState } from '../components/StatePanels'
import StatusBadge from '../components/StatusBadge'
import {
  approveModel,
  getModels,
  getSymbols,
  getTrainingSessions,
  rejectModel,
  startTraining,
} from '../services/api'

const fmtPct = (v) => (v != null ? `${(v * 100).toFixed(1)}%` : '—')

// Breakeven win rate for the default TP 1.5R / SL 1.0R payoff is ~40%.
const winRateClass = (v) => {
  if (v == null) return 'text-neutral-200'
  if (v >= 0.4) return 'text-emerald-300'
  if (v >= 0.35) return 'text-amber-300'
  return 'text-red-300'
}

export default function TrainingPage() {
  const [symbols, setSymbols] = useState([])
  const [sessions, setSessions] = useState([])
  const [models, setModels] = useState([])
  const [loading, setLoading] = useState(true)
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState(null)
  const [notice, setNotice] = useState(null)

  const [form, setForm] = useState({
    symbol_id: 1,
    model_type: 'xgboost',
    feature_scope: 'MTF',
    dataset_version: 'xauusd_m15_v1',
    horizon_bars: 16,
    tp_atr_mult: 1.5,
    sl_atr_mult: 1.0,
  })

  const loadAll = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const [symList, sessList, modelList] = await Promise.all([
        getSymbols(),
        getTrainingSessions(50),
        getModels(50),
      ])
      setSymbols(symList)
      if (symList.length > 0) {
        setForm((prev) => ({ ...prev, symbol_id: symList[0].symbol_id }))
      }
      setSessions(sessList)
      setModels(modelList)
    } catch (err) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    loadAll()
  }, [loadAll])

  // Phase 10 follow-up: poll quietly so RUNNING sessions progress to
  // COMPLETED / FAILED without a manual page refresh.
  useEffect(() => {
    const refreshLive = async () => {
      try {
        const [sessList, modelList] = await Promise.all([
          getTrainingSessions(50),
          getModels(50),
        ])
        setSessions(sessList)
        setModels(modelList)
      } catch {
        // Keep the last known state if a background poll fails.
      }
    }
    const timer = setInterval(refreshLive, 5000)
    return () => clearInterval(timer)
  }, [])

  const handleStartTraining = async (e) => {
    e.preventDefault()
    setSubmitting(true)
    setError(null)
    setNotice(null)
    try {
      const res = await startTraining({
        ...form,
        symbol_id: Number(form.symbol_id),
        horizon_bars: Number(form.horizon_bars),
        tp_atr_mult: Number(form.tp_atr_mult),
        sl_atr_mult: Number(form.sl_atr_mult),
      })
      setNotice(res.message || 'Training job queued. Newly trained models require manual approval.')
      await loadAll()
    } catch (err) {
      setError(err.message)
    } finally {
      setSubmitting(false)
    }
  }

  const handleApprove = async (modelId) => {
    setError(null)
    setNotice(null)
    try {
      const updated = await approveModel(modelId)
      setNotice(`Model ${updated.model_version} manually approved and activated.`)
      await loadAll()
    } catch (err) {
      setError(err.message)
    }
  }

  const handleReject = async (modelId) => {
    setError(null)
    setNotice(null)
    try {
      const updated = await rejectModel(modelId)
      setNotice(`Model ${updated.model_version} marked REJECTED.`)
      await loadAll()
    } catch (err) {
      setError(err.message)
    }
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-lg font-semibold text-neutral-100">AI Training Center</h1>
        <p className="text-xs text-neutral-400">
          Chronological training, walk-forward evaluation, and manual model registry approval
        </p>
      </div>

      <ErrorBanner title="Training / Registry Error" message={error} />
      {notice && (
        <div className="rounded-lg border border-amber-500/40 bg-amber-500/10 px-4 py-2.5 text-xs text-amber-200">
          {notice}
        </div>
      )}

      <form
        onSubmit={handleStartTraining}
        className="rounded-lg border border-neutral-800/90 bg-[#111318] p-4"
      >
        <h2 className="mb-3 text-xs font-semibold uppercase tracking-wider text-neutral-300">
          Launch Training Experiment
        </h2>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <label className="block text-xs">
            <span className="mb-1 block text-neutral-400">Symbol</span>
            <select
              value={form.symbol_id}
              onChange={(e) => setForm({ ...form, symbol_id: Number(e.target.value) })}
              className="w-full rounded border border-neutral-700 bg-neutral-900 px-2.5 py-1.5 text-neutral-100"
            >
              {symbols.length === 0 ? (
                <option value={1}>Symbol #1 (Default)</option>
              ) : (
                symbols.map((s) => (
                  <option key={s.symbol_id} value={s.symbol_id}>
                    {s.symbol_name} (#{s.symbol_id})
                  </option>
                ))
              )}
            </select>
          </label>

          <label className="block text-xs">
            <span className="mb-1 block text-neutral-400">Model Family</span>
            <select
              value={form.model_type}
              onChange={(e) => setForm({ ...form, model_type: e.target.value })}
              className="w-full rounded border border-neutral-700 bg-neutral-900 px-2.5 py-1.5 text-neutral-100"
            >
              <option value="xgboost">XGBoost Candidate</option>
              <option value="logistic_regression">Logistic Regression Baseline</option>
              <option value="rule_based">Rule-Based Baseline</option>
            </select>
          </label>

          <label className="block text-xs">
            <span className="mb-1 block text-neutral-400">Feature Scope</span>
            <select
              value={form.feature_scope}
              onChange={(e) => setForm({ ...form, feature_scope: e.target.value })}
              className="w-full rounded border border-neutral-700 bg-neutral-900 px-2.5 py-1.5 text-neutral-100"
            >
              <option value="MTF">Multi-Timeframe (M15+H1+H4+D1)</option>
              <option value="M15_ONLY">M15 Only</option>
            </select>
          </label>

          <label className="block text-xs">
            <span className="mb-1 block text-neutral-400">Horizon (M15 Bars)</span>
            <input
              type="number"
              min={4}
              max={96}
              value={form.horizon_bars}
              onChange={(e) => setForm({ ...form, horizon_bars: Number(e.target.value) })}
              className="w-full rounded border border-neutral-700 bg-neutral-900 px-2.5 py-1.5 text-neutral-100"
            />
          </label>
        </div>

        <div className="mt-4 flex flex-wrap items-center justify-between gap-3">
          <span className="text-[11px] text-neutral-400">
            Note: Training runs in the background and never auto-activates a new model.
          </span>
          <button
            type="submit"
            disabled={submitting}
            className="inline-flex items-center gap-1.5 rounded border border-amber-500/40 bg-amber-500/15 px-3.5 py-1.5 text-xs font-medium text-amber-300 hover:bg-amber-500/25 disabled:opacity-50"
          >
            <Play className="h-3.5 w-3.5" />
            {submitting ? 'Queuing...' : 'Start Training'}
          </button>
        </div>
      </form>

      {loading ? (
        <LoadingState message="Loading model registry and training history..." />
      ) : (
        <div className="space-y-6">
          <div className="rounded-lg border border-neutral-800/90 bg-[#111318] p-4">
            <h2 className="mb-3 text-xs font-semibold uppercase tracking-wider text-neutral-300">
              Model Registry & Approval ({models.length})
            </h2>
            {models.length === 0 ? (
              <EmptyState
                title="No Trained Models Yet"
                description="Sync MT5 historical candles and start a training session to register candidate models."
              />
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-neutral-800 text-neutral-400">
                    <tr>
                      <th className="py-2 pr-3">Version</th>
                      <th className="py-2 pr-3">Type / Scope</th>
                      <th className="py-2 pr-3">Test F1</th>
                      <th className="py-2 pr-3">Test Expectancy (R)</th>
                      <th
                        className="py-2 pr-3"
                        title="Win rate / profit factor prefer thresholded test metrics (bundle-swept thresholds, matching live inference); older models without thresholded metrics fall back to argmax test metrics."
                      >
                        Test Win Rate
                      </th>
                      <th className="py-2 pr-3">Test PF</th>
                      <th className="py-2 pr-3">Status</th>
                      <th className="py-2 text-right">Manual Action</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-neutral-800/60 tabular-nums">
                    {models.map((m) => {
                      const test = m.metrics?.test || {}
                      const testThr = m.metrics?.test_thresholded || {}
                      const winRate = testThr.win_rate ?? test.win_rate
                      const profitFactor = testThr.profit_factor ?? test.profit_factor
                      return (
                        <tr key={m.model_id}>
                          <td className="py-2.5 pr-3 font-medium text-neutral-100">
                            {m.model_version}
                          </td>
                          <td className="py-2.5 pr-3 text-neutral-300">
                            {m.model_type} · {m.feature_scope}
                          </td>
                          <td className="py-2.5 pr-3 text-neutral-200">
                            {test.f1_macro != null ? test.f1_macro.toFixed(3) : '—'}
                          </td>
                          <td className="py-2.5 pr-3 text-neutral-200">
                            {test.expectancy_r != null ? test.expectancy_r.toFixed(3) : '—'}
                          </td>
                          <td className={`py-2.5 pr-3 font-medium ${winRateClass(winRate)}`}>
                            {fmtPct(winRate)}
                          </td>
                          <td className="py-2.5 pr-3 text-neutral-200">
                            {profitFactor != null ? profitFactor.toFixed(2) : '—'}
                          </td>
                          <td className="py-2.5 pr-3">
                            <StatusBadge
                              variant={
                                m.is_active
                                  ? 'ok'
                                  : m.approval_status === 'REJECTED'
                                    ? 'danger'
                                    : 'warn'
                              }
                              label={m.is_active ? 'ACTIVE' : m.approval_status}
                            />
                          </td>
                          <td className="py-2.5 text-right">
                            <div className="inline-flex gap-1.5">
                              <button
                                type="button"
                                onClick={() => handleApprove(m.model_id)}
                                className="inline-flex items-center gap-1 rounded border border-emerald-700/70 bg-emerald-950/50 px-2 py-1 text-[11px] font-medium text-emerald-300 hover:bg-emerald-900/60"
                              >
                                <Check className="h-3 w-3" />
                                Approve
                              </button>
                              <button
                                type="button"
                                onClick={() => handleReject(m.model_id)}
                                className="inline-flex items-center gap-1 rounded border border-red-800/70 bg-red-950/50 px-2 py-1 text-[11px] font-medium text-red-300 hover:bg-red-900/60"
                              >
                                <X className="h-3 w-3" />
                                Reject
                              </button>
                            </div>
                          </td>
                        </tr>
                      )
                    })}
                  </tbody>
                </table>
                <p className="mt-2 text-[11px] text-neutral-500">
                  Win rate / PF prefer thresholded test metrics (bundle-swept
                  thresholds, matching live inference); older models fall back to
                  argmax test metrics. Breakeven
                  win rate ≈ 40% at TP 1.5R / SL 1.0R. Green ≥40%, amber ≥35%, red below.
                </p>
              </div>
            )}
          </div>

          <div className="rounded-lg border border-neutral-800/90 bg-[#111318] p-4">
            <h2 className="mb-3 text-xs font-semibold uppercase tracking-wider text-neutral-300">
              Training Experiment History ({sessions.length})
            </h2>
            {sessions.length === 0 ? (
              <EmptyState
                title="No Training Sessions Recorded"
                description="Completed and queued training runs will appear here."
              />
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-neutral-800 text-neutral-400">
                    <tr>
                      <th className="py-2 pr-3">Session</th>
                      <th className="py-2 pr-3">Model / Scope</th>
                      <th className="py-2 pr-3">Status</th>
                      <th className="py-2 pr-3">Walk-Forward F1</th>
                      <th className="py-2">Test Brier</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-neutral-800/60 tabular-nums">
                    {sessions.map((s) => (
                      <tr key={s.session_id}>
                        <td className="py-2 pr-3 font-medium text-neutral-200">
                          #{s.session_id}
                        </td>
                        <td className="py-2 pr-3 text-neutral-300">
                          {s.model_type} · {s.feature_scope}
                        </td>
                        <td className="py-2 pr-3">
                          <StatusBadge
                            variant={
                              s.status === 'COMPLETED'
                                ? 'ok'
                                : s.status === 'FAILED'
                                  ? 'danger'
                                  : s.status === 'RUNNING'
                                    ? 'loading'
                                    : 'warn'
                            }
                            label={s.status}
                          />
                          {s.error_message && (
                            <p
                              className="mt-1 max-w-[16rem] truncate text-[10px] text-red-400"
                              title={s.error_message}
                            >
                              {s.error_message}
                            </p>
                          )}
                        </td>
                        <td className="py-2 pr-3 text-neutral-300">
                          {s.metrics?.walk_forward_f1_mean != null
                            ? s.metrics.walk_forward_f1_mean.toFixed(3)
                            : '—'}
                        </td>
                        <td className="py-2 text-neutral-300">
                          {s.metrics?.test?.brier_multiclass != null
                            ? s.metrics.test.brier_multiclass.toFixed(3)
                            : '—'}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  )
}

