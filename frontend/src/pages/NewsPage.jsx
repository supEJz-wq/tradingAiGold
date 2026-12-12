import { useCallback, useEffect, useState } from 'react'
import { ExternalLink, Newspaper, RefreshCw, Sparkles } from 'lucide-react'
import MetricCard from '../components/MetricCard'
import { EmptyState, ErrorBanner, LoadingState } from '../components/StatePanels'
import StatusBadge from '../components/StatusBadge'
import {
  getNewsBias,
  getNewsEventStudy,
  getNewsEvents,
  getNewsHeadlines,
  refreshNews,
  scoreNewsHeadlines,
} from '../services/api'

function biasVariant(bias) {
  if (bias === 'BUY') return 'ok'
  if (bias === 'SELL') return 'danger'
  return 'neutral'
}

function fmtDateTime(raw) {
  if (!raw) return '—'
  return String(raw).replace('T', ' ').slice(0, 16) + ' UTC'
}

function fmtCountdown(mins) {
  if (mins === null || mins === undefined) return 'None'
  if (mins < 60) return `${mins}m`
  if (mins < 1440) return `${Math.floor(mins / 60)}h ${mins % 60}m`
  return `${Math.floor(mins / 1440)}d ${Math.floor((mins % 1440) / 60)}h`
}

export default function NewsPage() {
  const [bias, setBias] = useState(null)
  const [events, setEvents] = useState([])
  const [headlines, setHeadlines] = useState([])
  const [eventStudy, setEventStudy] = useState(null)
  const [sourceFilter, setSourceFilter] = useState('')
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)
  const [notice, setNotice] = useState(null)

  const loadData = useCallback(async (src = sourceFilter) => {
    setLoading(true)
    setError(null)
    try {
      const [biasRes, evRes, hlRes, studyRes] = await Promise.all([
        getNewsBias(72),
        getNewsEvents({ upcomingOnly: true, limit: 20 }),
        getNewsHeadlines({ source: src, limit: 50 }),
        getNewsEventStudy(false).catch(() => null),
      ])
      setBias(biasRes)
      setEvents(evRes || [])
      setHeadlines(hlRes || [])
      setEventStudy(studyRes)
    } catch (err) {
      setError(err.message || 'Failed to load news data.')
    } finally {
      setLoading(false)
    }
  }, [sourceFilter])

  useEffect(() => {
    loadData(sourceFilter)
  }, [loadData, sourceFilter])

  const handleRefresh = async () => {
    setBusy(true)
    setError(null)
    setNotice(null)
    try {
      const res = await refreshNews(true)
      const okSources = (res.sources || []).filter((s) => s.ok).length
      const totalSources = (res.sources || []).length
      setNotice(
        `Refreshed ${okSources}/${totalSources} sources: +${res.events_created} events, ` +
          `+${res.headlines_created} headlines (${res.headlines_scored || 0} scored).`,
      )
      await loadData(sourceFilter)
    } catch (err) {
      setError(err.message || 'News refresh failed.')
    } finally {
      setBusy(false)
    }
  }

  const handleRescore = async () => {
    setBusy(true)
    setError(null)
    setNotice(null)
    try {
      const res = await scoreNewsHeadlines(true)
      setNotice(`Rescored ${res.scored_count} headline(s) with deterministic rules.`)
      await loadData(sourceFilter)
    } catch (err) {
      setError(err.message || 'Rescoring failed.')
    } finally {
      setBusy(false)
    }
  }

  const nextEv = bias?.next_high_impact_event

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <p className="text-[11px] font-semibold uppercase tracking-[0.22em] text-amber-400">
            News Intelligence · Shadow Mode
          </p>
          <h1 className="mt-1 text-xl font-semibold text-neutral-50">News & Macro Bias</h1>
          <p className="mt-1 max-w-2xl text-xs text-neutral-400">
            Multi-pillar XAU/USD bias from macro calendar surprises, Federal Reserve releases, and
            gold/market headlines. Runs in shadow mode only — never alters live demo orders.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            disabled={busy}
            onClick={handleRescore}
            className="inline-flex items-center gap-1.5 rounded border border-neutral-700 bg-neutral-900 px-3 py-2 text-xs font-medium text-neutral-200 hover:border-amber-500/50 disabled:opacity-50"
          >
            <Sparkles className="h-3.5 w-3.5" />
            Rescore
          </button>
          <button
            type="button"
            disabled={busy}
            onClick={handleRefresh}
            className="inline-flex items-center gap-1.5 rounded border border-amber-500/50 bg-amber-500/15 px-3 py-2 text-xs font-medium text-amber-200 hover:bg-amber-500/25 disabled:opacity-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${busy ? 'animate-spin' : ''}`} />
            Refresh News
          </button>
        </div>
      </div>

      <ErrorBanner title="News Error" message={error} />
      {notice && (
        <p className="rounded border border-emerald-900/70 bg-emerald-950/40 px-4 py-2.5 text-xs text-emerald-200">
          {notice}
        </p>
      )}

      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <MetricCard
          label="XAU/USD News Bias"
          value={bias?.bias || 'NEUTRAL'}
          subtitle={`Score ${bias ? Number(bias.score).toFixed(2) : '0.00'} (-1 to +1)`}
          tone={bias?.bias === 'BUY' ? 'ok' : bias?.bias === 'SELL' ? 'danger' : 'default'}
        />
        <MetricCard
          label="Confidence"
          value={`${bias ? Math.round(Number(bias.confidence) * 100) : 0}%`}
          subtitle={`${bias?.aligned_pillars ?? 0} of ${bias?.total_active_pillars ?? 0} active pillars aligned`}
        />
        <MetricCard
          label="Market Mode"
          value={bias?.mode || 'QUIET'}
          subtitle="Time-decayed 72h lookback"
        />
        <MetricCard
          label="Next HIGH Event"
          value={nextEv ? fmtCountdown(nextEv.minutes_until) : 'None'}
          subtitle={nextEv ? `${nextEv.title} (${fmtDateTime(nextEv.event_time_utc)})` : 'No upcoming HIGH event'}
          tone="gold"
        />
      </div>

      {loading ? (
        <LoadingState message="Loading news intelligence..." />
      ) : (
        <>
          <div className="grid gap-4 lg:grid-cols-2">
            <section className="rounded-lg border border-neutral-800 bg-[#0D0F14] p-4">
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-xs font-semibold uppercase tracking-wider text-neutral-300">
                Historical Macro Event Study ({eventStudy?.studied_events ?? 0} events · {eventStudy?.timeframe || '—'})
              </h2>
              <span className="text-[11px] text-neutral-500">
                4h post-release XAU/USD reaction (actual vs. previous)
              </span>
            </div>
            {!eventStudy || !(eventStudy.groups || []).length ? (
              <EmptyState
                title="No Event Study Data Yet"
                description="Run scripts/backfill_news_history.py or POST /api/v1/news/backfill to compute historical XAU/USD reactions."
              />
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-neutral-800 text-[10px] uppercase text-neutral-500">
                    <tr>
                      <th className="py-1.5 pr-3">Macro Event</th>
                      <th className="py-1.5 pr-3">Bias</th>
                      <th className="py-1.5 pr-3">Events</th>
                      <th className="py-1.5 pr-3">4h Win Rate</th>
                      <th className="py-1.5 pr-3">Avg 4h Return</th>
                      <th className="py-1.5 pr-3">Expectancy</th>
                      <th className="py-1.5">Profit Factor</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-neutral-800/60 text-neutral-300">
                    {eventStudy.groups.map((g) => (
                      <tr key={`${g.title}-${g.bias}`}>
                        <td className="py-2 pr-3 font-medium text-neutral-100">{g.title}</td>
                        <td className="py-2 pr-3">
                          <StatusBadge variant={biasVariant(g.bias)} label={g.bias} />
                        </td>
                        <td className="py-2 pr-3">{g.event_count}</td>
                        <td className="py-2 pr-3">
                          {g.win_rate_4h == null ? '—' : `${(Number(g.win_rate_4h) * 100).toFixed(1)}%`}
                        </td>
                        <td className="py-2 pr-3">
                          {g.avg_return_4h_pct == null ? '—' : `${Number(g.avg_return_4h_pct).toFixed(3)}%`}
                        </td>
                        <td className="py-2 pr-3">
                          {g.expectancy_r_4h == null ? '—' : `${Number(g.expectancy_r_4h).toFixed(2)}R`}
                        </td>
                        <td className="py-2">
                          {g.profit_factor_4h == null ? '—' : Number(g.profit_factor_4h).toFixed(2)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>

          <section className="rounded-lg border border-neutral-800 bg-[#0D0F14] p-4">
              <h2 className="mb-3 text-xs font-semibold uppercase tracking-wider text-neutral-300">
                Pillar Confirmation
              </h2>
              <div className="space-y-2">
                {(bias?.pillars || []).map((p) => (
                  <div
                    key={p.pillar}
                    className="flex items-center justify-between rounded border border-neutral-800 bg-[#0B0E14] px-3 py-2 text-xs"
                  >
                    <div>
                      <div className="font-medium text-neutral-200">{p.label}</div>
                      <div className="text-[11px] text-neutral-500">
                        Score: {p.score === null || p.score === undefined ? 'No recent data' : Number(p.score).toFixed(3)}
                      </div>
                    </div>
                    <StatusBadge variant={biasVariant(p.bias)} label={p.bias} />
                  </div>
                ))}
              </div>
              {bias?.reasons?.length > 0 && (
                <div className="mt-4">
                  <h3 className="mb-1.5 text-[10px] font-semibold uppercase tracking-wider text-neutral-500">
                    Top Drivers
                  </h3>
                  <ul className="space-y-1 text-xs text-neutral-300">
                    {bias.reasons.map((r, i) => (
                      <li key={i} className="rounded border border-neutral-800/70 bg-[#0B0E14] px-2.5 py-1.5">
                        {r}
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </section>

            <section className="rounded-lg border border-neutral-800 bg-[#0D0F14] p-4">
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-xs font-semibold uppercase tracking-wider text-neutral-300">
                Historical Macro Event Study ({eventStudy?.studied_events ?? 0} events · {eventStudy?.timeframe || '—'})
              </h2>
              <span className="text-[11px] text-neutral-500">
                4h post-release XAU/USD reaction (actual vs. previous)
              </span>
            </div>
            {!eventStudy || !(eventStudy.groups || []).length ? (
              <EmptyState
                title="No Event Study Data Yet"
                description="Run scripts/backfill_news_history.py or POST /api/v1/news/backfill to compute historical XAU/USD reactions."
              />
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-neutral-800 text-[10px] uppercase text-neutral-500">
                    <tr>
                      <th className="py-1.5 pr-3">Macro Event</th>
                      <th className="py-1.5 pr-3">Bias</th>
                      <th className="py-1.5 pr-3">Events</th>
                      <th className="py-1.5 pr-3">4h Win Rate</th>
                      <th className="py-1.5 pr-3">Avg 4h Return</th>
                      <th className="py-1.5 pr-3">Expectancy</th>
                      <th className="py-1.5">Profit Factor</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-neutral-800/60 text-neutral-300">
                    {eventStudy.groups.map((g) => (
                      <tr key={`${g.title}-${g.bias}`}>
                        <td className="py-2 pr-3 font-medium text-neutral-100">{g.title}</td>
                        <td className="py-2 pr-3">
                          <StatusBadge variant={biasVariant(g.bias)} label={g.bias} />
                        </td>
                        <td className="py-2 pr-3">{g.event_count}</td>
                        <td className="py-2 pr-3">
                          {g.win_rate_4h == null ? '—' : `${(Number(g.win_rate_4h) * 100).toFixed(1)}%`}
                        </td>
                        <td className="py-2 pr-3">
                          {g.avg_return_4h_pct == null ? '—' : `${Number(g.avg_return_4h_pct).toFixed(3)}%`}
                        </td>
                        <td className="py-2 pr-3">
                          {g.expectancy_r_4h == null ? '—' : `${Number(g.expectancy_r_4h).toFixed(2)}R`}
                        </td>
                        <td className="py-2">
                          {g.profit_factor_4h == null ? '—' : Number(g.profit_factor_4h).toFixed(2)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>

          <section className="rounded-lg border border-neutral-800 bg-[#0D0F14] p-4">
              <h2 className="mb-3 text-xs font-semibold uppercase tracking-wider text-neutral-300">
                Upcoming Macro Events ({events.length})
              </h2>
              {events.length === 0 ? (
                <EmptyState
                  title="No Upcoming Events"
                  description="Click Refresh News to import bundled FOMC calendar events."
                />
              ) : (
                <div className="max-h-64 overflow-y-auto">
                  <table className="w-full text-left text-xs">
                    <thead className="border-b border-neutral-800 text-[10px] uppercase text-neutral-500">
                      <tr>
                        <th className="py-1.5 pr-2">Time (UTC)</th>
                        <th className="py-1.5 pr-2">Event</th>
                        <th className="py-1.5">Impact</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-neutral-800/60 text-neutral-300">
                      {events.map((ev) => (
                        <tr key={ev.news_event_id}>
                          <td className="py-2 pr-2 font-mono text-[11px] text-neutral-400">
                            {fmtDateTime(ev.event_time_utc)}
                          </td>
                          <td className="py-2 pr-2">{ev.title}</td>
                          <td className="py-2">
                            <StatusBadge
                              variant={ev.impact === 'HIGH' ? 'danger' : 'warn'}
                              label={ev.impact}
                            />
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </section>
          </div>

          <section className="rounded-lg border border-neutral-800 bg-[#0D0F14] p-4">
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-xs font-semibold uppercase tracking-wider text-neutral-300">
                Historical Macro Event Study ({eventStudy?.studied_events ?? 0} events · {eventStudy?.timeframe || '—'})
              </h2>
              <span className="text-[11px] text-neutral-500">
                4h post-release XAU/USD reaction (actual vs. previous)
              </span>
            </div>
            {!eventStudy || !(eventStudy.groups || []).length ? (
              <EmptyState
                title="No Event Study Data Yet"
                description="Run scripts/backfill_news_history.py or POST /api/v1/news/backfill to compute historical XAU/USD reactions."
              />
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-neutral-800 text-[10px] uppercase text-neutral-500">
                    <tr>
                      <th className="py-1.5 pr-3">Macro Event</th>
                      <th className="py-1.5 pr-3">Bias</th>
                      <th className="py-1.5 pr-3">Events</th>
                      <th className="py-1.5 pr-3">4h Win Rate</th>
                      <th className="py-1.5 pr-3">Avg 4h Return</th>
                      <th className="py-1.5 pr-3">Expectancy</th>
                      <th className="py-1.5">Profit Factor</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-neutral-800/60 text-neutral-300">
                    {eventStudy.groups.map((g) => (
                      <tr key={`${g.title}-${g.bias}`}>
                        <td className="py-2 pr-3 font-medium text-neutral-100">{g.title}</td>
                        <td className="py-2 pr-3">
                          <StatusBadge variant={biasVariant(g.bias)} label={g.bias} />
                        </td>
                        <td className="py-2 pr-3">{g.event_count}</td>
                        <td className="py-2 pr-3">
                          {g.win_rate_4h == null ? '—' : `${(Number(g.win_rate_4h) * 100).toFixed(1)}%`}
                        </td>
                        <td className="py-2 pr-3">
                          {g.avg_return_4h_pct == null ? '—' : `${Number(g.avg_return_4h_pct).toFixed(3)}%`}
                        </td>
                        <td className="py-2 pr-3">
                          {g.expectancy_r_4h == null ? '—' : `${Number(g.expectancy_r_4h).toFixed(2)}R`}
                        </td>
                        <td className="py-2">
                          {g.profit_factor_4h == null ? '—' : Number(g.profit_factor_4h).toFixed(2)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>

          <section className="rounded-lg border border-neutral-800 bg-[#0D0F14] p-4">
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
              <h2 className="inline-flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-neutral-300">
                <Newspaper className="h-3.5 w-3.5 text-amber-400" />
                Latest Headlines ({headlines.length})
              </h2>
              <select
                aria-label="Filter headline source"
                value={sourceFilter}
                onChange={(e) => setSourceFilter(e.target.value)}
                className="rounded border border-neutral-800 bg-[#0B0E14] px-2.5 py-1.5 text-xs text-neutral-200 outline-none focus:border-amber-500/60"
              >
                <option value="">All sources</option>
                <option value="fed_monetary">Federal Reserve</option>
                <option value="fed_speeches">Fed Speeches</option>
                <option value="fxstreet_news">FXStreet</option>
                <option value="kitco_gold">Kitco Gold</option>
                <option value="gdelt">GDELT</option>
              </select>
            </div>
            {headlines.length === 0 ? (
              <EmptyState
                title="No Headlines Loaded"
                description="Click Refresh News to fetch and score live headlines."
              />
            ) : (
              <ul className="divide-y divide-neutral-800/70">
                {headlines.map((hl) => (
                  <li key={hl.headline_id} className="flex flex-wrap items-start justify-between gap-2 py-2.5 text-xs">
                    <div className="min-w-0 flex-1">
                      <a
                        href={hl.url}
                        target="_blank"
                        rel="noreferrer"
                        className="inline-flex items-center gap-1 font-medium text-neutral-100 hover:text-amber-300"
                      >
                        <span className="line-clamp-2">{hl.title}</span>
                        <ExternalLink className="h-3 w-3 shrink-0 text-neutral-500" />
                      </a>
                      <p className="mt-0.5 text-[11px] text-neutral-500">
                        {hl.source} · {fmtDateTime(hl.published_at_utc)} · Relevance{' '}
                        {Number(hl.relevance_score).toFixed(2)} · Sentiment{' '}
                        {Number(hl.sentiment_score).toFixed(2)}
                      </p>
                    </div>
                    <StatusBadge variant={biasVariant(hl.bias)} label={hl.bias} />
                  </li>
                ))}
              </ul>
            )}
          </section>
        </>
      )}
    </div>
  )
}

