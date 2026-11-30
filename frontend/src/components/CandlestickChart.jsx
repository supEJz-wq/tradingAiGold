import { useEffect, useRef } from 'react'
import { ColorType, createChart } from 'lightweight-charts'
import { EmptyState } from './StatePanels'

export default function CandlestickChart({ candles = [], height = 340, title }) {
  const containerRef = useRef(null)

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
      .map((c) => {
        const rawTime = String(c.open_time_utc || '')
        const utcIso = rawTime.endsWith('Z') ? rawTime : `${rawTime}Z`
        return {
          time: Math.floor(new Date(utcIso).getTime() / 1000),
          open: Number(c.open),
          high: Number(c.high),
          low: Number(c.low),
          close: Number(c.close),
        }
      })
      .filter((c) => Number.isFinite(c.time) && Number.isFinite(c.close))
      .sort((a, b) => a.time - b.time)

    if (formatted.length > 0) {
      series.setData(formatted)
      chart.timeScale().fitContent()
    }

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
      chart.remove()
    }
  }, [candles, height])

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
      <div ref={containerRef} className="w-full" style={{ height }} />
    </div>
  )
}

