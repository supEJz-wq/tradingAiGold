import { useEffect, useRef } from 'react'
import { ColorType, LineStyle, createChart } from 'lightweight-charts'
import { EmptyState } from './StatePanels'

function toEpochSeconds(rawTime) {
  const text = String(rawTime || '')
  const utcIso = text.endsWith('Z') ? text : `${text}Z`
  return Math.floor(new Date(utcIso).getTime() / 1000)
}

function toChartBar(candle) {
  return {
    time: toEpochSeconds(candle.open_time_utc),
    open: Number(candle.open),
    high: Number(candle.high),
    low: Number(candle.low),
    close: Number(candle.close),
  }
}

export default function CandlestickChart({ candles = [], height = 340, title, liveCandle, patterns }) {
  const containerRef = useRef(null)
  const chartRef = useRef(null)
  const seriesRef = useRef(null)

  useEffect(() => {
    const container = containerRef.current
    if (!container || candles.length === 0) return undefined

    const chart = createChart(container, {
      width: container.clientWidth || 640,
      height,
      layout: {
        background: { type: ColorType.Solid, color: '#0B0D12' },
        textColor: '#9CA3AF',
      },
      grid: {
        vertLines: { color: '#1A1E29' },
        horzLines: { color: '#1A1E29' },
      },
      crosshair: {
        vertLine: { color: '#D4A843', width: 1, style: 2 },
        horzLine: { color: '#D4A843', width: 1, style: 2 },
      },
      timeScale: {
        borderColor: '#1F2430',
        timeVisible: true,
        secondsVisible: false,
      },
      rightPriceScale: {
        borderColor: '#1F2430',
      },
    })

    const series = chart.addCandlestickSeries({
      upColor: '#10B981',
      downColor: '#EF4444',
      borderVisible: false,
      wickUpColor: '#10B981',
      wickDownColor: '#EF4444',
    })

    const formatted = candles
      .map(toChartBar)
      .filter((c) => Number.isFinite(c.time) && Number.isFinite(c.close))
      .sort((a, b) => a.time - b.time)

    if (formatted.length > 0) {
      series.setData(formatted)
      chart.timeScale().fitContent()
    }
    chartRef.current = chart
    seriesRef.current = series

    const observer = new ResizeObserver((entries) => {
      for (const entry of entries) {
        if (entry.contentRect.width > 0) {
          chart.applyOptions({ width: entry.contentRect.width })
        }
      }
    })
    observer.observe(container)

    return () => {
      observer.disconnect()
      chartRef.current = null
      seriesRef.current = null
      chart.remove()
    }
  }, [candles, height])

  // Pattern overlays: order-block/breaker zones (solid/dashed price lines),
  // recent FVG bounds, OTE band, sweep + structure markers.
  useEffect(() => {
    const series = seriesRef.current
    if (!series || !patterns) return undefined
    const lines = []
    const addLine = (price, color, lineTitle, style = LineStyle.Solid) => {
      try {
        lines.push(
          series.createPriceLine({
            price: Number(price),
            color,
            lineWidth: 1,
            lineStyle: style,
            axisLabelVisible: true,
            title: lineTitle,
          }),
        )
      } catch {
        // Series recreated mid-flight; next patterns refresh re-adds lines.
      }
    }
    ;(patterns.order_blocks || []).forEach((ob) => {
      const color = ob.direction === 'BUY' ? '#10B981' : '#EF4444'
      addLine(ob.zone_high, color, `OB ${ob.direction}`)
      addLine(ob.zone_low, color, '')
    })
    ;(patterns.breakers || []).forEach((br) => {
      const color = br.direction === 'BUY' ? '#34D399' : '#F87171'
      addLine(br.zone_high, color, `BRK ${br.direction}`, LineStyle.Dashed)
      addLine(br.zone_low, color, '', LineStyle.Dashed)
    })
    ;(patterns.supply_demand || []).forEach((zone) => {
      const color = zone.direction === 'BUY' ? '#F59E0B' : '#F97316'
      addLine(zone.zone_high, color, `S/D ${zone.direction}`)
      addLine(zone.zone_low, color, '')
    })
    ;(patterns.rejection_blocks || []).forEach((zone) => {
      const color = zone.direction === 'BUY' ? '#EC4899' : '#DB2777'
      addLine(zone.zone_high, color, `REJ ${zone.direction}`, LineStyle.Dashed)
      addLine(zone.zone_low, color, '', LineStyle.Dashed)
    })
    ;(patterns.fair_value_gaps || []).slice(-3).forEach((fvg) => {
      addLine(fvg.zone_high, '#D4A843', 'FVG', LineStyle.Dashed)
      addLine(fvg.zone_low, '#D4A843', '', LineStyle.Dashed)
    })
    if (patterns.ote_zone) {
      addLine(patterns.ote_zone.zone_high, '#A78BFA', `OTE ${patterns.ote_zone.direction}`)
      addLine(patterns.ote_zone.zone_low, '#A78BFA', '')
    }
    const barTimes = new Set(candles.map((c) => toEpochSeconds(c.open_time_utc)))
    const markers = []
    ;(patterns.sweeps || []).forEach((sweep) => {
      const time = toEpochSeconds(sweep.time)
      if (!barTimes.has(time)) return
      markers.push({
        time,
        position: sweep.bias === 'BUY' ? 'belowBar' : 'aboveBar',
        color: sweep.bias === 'BUY' ? '#10B981' : '#EF4444',
        shape: sweep.bias === 'BUY' ? 'arrowUp' : 'arrowDown',
        text: 'SWEEP',
      })
    })
    ;(patterns.structure_events || []).forEach((event) => {
      const time = toEpochSeconds(event.time)
      if (!barTimes.has(time)) return
      markers.push({
        time,
        position: event.direction === 'BUY' ? 'belowBar' : 'aboveBar',
        color: event.direction === 'BUY' ? '#38BDF8' : '#FB923C',
        shape: 'circle',
        text: event.type,
      })
    })
    markers.sort((a, b) => a.time - b.time)
    try {
      series.setMarkers(markers)
    } catch {
      // Markers outside the loaded range are ignored by the chart.
    }
    return () => {
      lines.forEach((line) => {
        try {
          series.removePriceLine(line)
        } catch {
          // Chart already removed.
        }
      })
      try {
        series.setMarkers([])
      } catch {
        // Chart already removed.
      }
    }
  }, [patterns, candles])

  // Live updates: replace/append the last bar and keep it in view.
  useEffect(() => {
    if (!liveCandle || !seriesRef.current) return
    const bar = toChartBar(liveCandle)
    if (Number.isFinite(bar.time) && Number.isFinite(bar.close)) {
      seriesRef.current.update(bar)
      const timeScale = chartRef.current?.timeScale()
      // Follow the newest bar only when the user has not scrolled back.
      if (timeScale && timeScale.scrollPosition() <= 1) {
        timeScale.scrollToRealTime()
      }
    }
  }, [liveCandle])

  if (!candles || candles.length === 0) {
    return (
      <EmptyState
        title={title ? `${title} — No Candles Loaded` : 'No Candle Data Available'}
        description="Connect your MT5 demo terminal and run a Market Data sync in Market Analysis to load XAU/USD candles."
      />
    )
  }

  return (
    <div className="rounded-lg border border-neutral-800/90 bg-[#0B0D12] p-3">
      {title && (
        <div className="mb-2 flex items-center justify-between text-xs text-neutral-400">
          <span className="font-medium text-neutral-200">{title}</span>
          <span className="tabular-nums">{candles.length} bars</span>
        </div>
      )}
      {patterns && (
        <div className="mb-2 flex flex-wrap gap-x-3 gap-y-1 text-[11px] text-neutral-500">
          <span>
            <span className="text-emerald-400">— OB zone</span> (order block, green=buy-side / red=sell-side)
          </span>
          <span>
            <span className="text-emerald-300">╌ BRK</span> breaker
          </span>
          <span>
            <span className="text-yellow-500">╌ FVG</span> fair value gap
          </span>
          <span>
            <span className="text-amber-500">— S/D</span> supply/demand zone
          </span>
          <span>
            <span className="text-pink-500">╌ REJ</span> rejection block
          </span>
          <span>
            <span className="text-violet-300">— OTE</span> optimal trade entry band
          </span>
          <span>▲▼ SWEEP · ● BOS/CHoCH markers</span>
        </div>
      )}
      <div ref={containerRef} className="w-full" style={{ height }} />
    </div>
  )
}

