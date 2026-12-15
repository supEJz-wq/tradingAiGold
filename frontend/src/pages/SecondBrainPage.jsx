import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  BrainCircuit,
  Eye,
  EyeOff,
  Link2,
  Maximize2,
  Minimize2,
  Palette,
  Plus,
  RefreshCw,
  Sparkles,
  Trash2,
  Trophy,
  X,
  ZoomIn,
  ZoomOut,
} from 'lucide-react'
import MetricCard from '../components/MetricCard'
import { ErrorBanner, LoadingState } from '../components/StatePanels'
import StatusBadge from '../components/StatusBadge'
import {
  createBrainLink,
  createBrainNode,
  deleteBrainLink,
  deleteBrainNode,
  getBrainGraph,
  harvestBrainWins,
  saveBrainNodePosition,
  updateBrainNode,
} from '../services/api'

// Clean matte category palette inspired by organized knowledge-graph constellations.
const CATEGORIES = [
  { key: 'core', label: 'Core Hub', color: '#A1A1AA' },
  { key: 'backtest_win', label: 'Backtest WIN', color: '#22C55E' },
  { key: 'model_win', label: 'AI Model WIN', color: '#6366F1' },
  { key: 'forward_win', label: 'Forward WIN', color: '#06B6D4' },
  { key: 'technique_win', label: 'Technique WIN', color: '#F97316' },
  { key: 'source', label: 'Evidence', color: '#EAB308' },
  { key: 'candidate', label: 'Candidate', color: '#71717A' },
  { key: 'trade', label: 'Winning Trade', color: '#607BFF' },
  { key: 'retired', label: 'Retired', color: '#F43F5E' },
]
const CATEGORY_COLOR = Object.fromEntries(CATEGORIES.map((c) => [c.key, c.color]))
const APPEARANCE_STORAGE_KEY = 'goldai.brain.appearance'
const DEFAULT_APPEARANCE = {
  colors: { ...CATEGORY_COLOR },
  lineColor: '#FFFFFF',
  lineWidth: 1.0,
  lineOpacity: 0.22,
}

function loadAppearance() {
  try {
    const raw = localStorage.getItem(APPEARANCE_STORAGE_KEY)
    if (!raw) return DEFAULT_APPEARANCE
    const parsed = JSON.parse(raw)
    return {
      colors: { ...CATEGORY_COLOR, ...(parsed.colors || {}) },
      lineColor: parsed.lineColor || '#FFFFFF',
      lineWidth: Number(parsed.lineWidth) || 1.0,
      lineOpacity: parsed.lineOpacity !== undefined ? Number(parsed.lineOpacity) : 0.22,
    }
  } catch {
    return DEFAULT_APPEARANCE
  }
}

// Spatial cluster anchors so related nodes stay neatly grouped with room for labels.
const CLUSTER_ANCHORS = {
  core: { x: 500, y: 300 },
  backtest_win: { x: 255, y: 200 },
  model_win: { x: 755, y: 235 },
  forward_win: { x: 255, y: 420 },
  technique_win: { x: 500, y: 125 },
  source: { x: 745, y: 435 },
  candidate: { x: 500, y: 475 },
  retired: { x: 145, y: 500 },
}

const VIEW_W = 1000
const VIEW_H = 620

const inputClass =
  'w-full rounded border border-neutral-800 bg-[#0B0E14] px-2.5 py-2 text-xs text-neutral-200 outline-none focus:border-amber-500/60'
const labelClass = 'mb-1 block text-[10px] font-medium uppercase tracking-wider text-neutral-500'

function nodeCategory(node) {
  if (node.kind === 'TRADE') return 'trade'
  if (node.kind === 'CONCEPT') return 'core'
  if (node.kind === 'SOURCE') return 'source'
  if (node.status === 'RETIRED') return 'retired'
  if (node.status === 'CANDIDATE') return 'candidate'
  if (node.status === 'WIN') {
    if (node.source_type === 'MODEL') return 'model_win'
    if (node.source_type === 'BACKTEST') return 'backtest_win'
    if (node.source_type === 'FORWARD') return 'forward_win'
    return 'technique_win'
  }
  return 'candidate'
}

function nodeColor(node, customColors = CATEGORY_COLOR) {
  return customColors[nodeCategory(node)] || '#71717A'
}

function layoutGraph(nodes, links, ignoreSavedPositions = false) {
  // Winning-trade satellites fan out in a clean sunflower spiral around their hub.
  if (nodes.some((n) => n.kind === 'TRADE')) {
    const coreNodes = nodes.filter((n) => n.kind !== 'TRADE')
    const coreIds = new Set(coreNodes.map((n) => n.brain_node_id))
    const coreLinks = links.filter(
      (l) => coreIds.has(l.source_node_id) && coreIds.has(l.target_node_id),
    )
    const pos = layoutGraph(coreNodes, coreLinks, ignoreSavedPositions)
    const hubByTrade = new Map()
    links.forEach((l) => {
      if (l.relation === 'WIN_TRADE_OF') hubByTrade.set(l.source_node_id, l.target_node_id)
    })
    const siblingIndex = new Map()
    const golden = Math.PI * (3 - Math.sqrt(5))
    nodes
      .filter((n) => n.kind === 'TRADE')
      .forEach((node) => {
        const hubId = hubByTrade.get(node.brain_node_id)
        const hubPos = pos.get(hubId) || { x: VIEW_W / 2, y: VIEW_H / 2 }
        const sibling = siblingIndex.get(hubId) || 0
        siblingIndex.set(hubId, sibling + 1)
        const angle = sibling * golden
        const radius = 34 + Math.sqrt(sibling + 1) * 14
        pos.set(node.brain_node_id, {
          x: Math.min(VIEW_W - 24, Math.max(24, hubPos.x + Math.cos(angle) * radius)),
          y: Math.min(VIEW_H - 24, Math.max(24, hubPos.y + Math.sin(angle) * radius * 0.85)),
        })
      })
    return pos
  }

  const pos = new Map()
  const byCategory = new Map()
  nodes.forEach((node) => {
    const cat = nodeCategory(node)
    if (!byCategory.has(cat)) byCategory.set(cat, [])
    byCategory.get(cat).push(node)
  })

  const golden = Math.PI * (3 - Math.sqrt(5))
  byCategory.forEach((group, cat) => {
    const anchor = CLUSTER_ANCHORS[cat] || { x: VIEW_W / 2, y: VIEW_H / 2 }
    group.forEach((node, i) => {
      if (
        !ignoreSavedPositions &&
        typeof node.pos_x === 'number' &&
        typeof node.pos_y === 'number'
      ) {
        pos.set(node.brain_node_id, { x: node.pos_x, y: node.pos_y })
        return
      }
      if (group.length === 1) {
        pos.set(node.brain_node_id, { x: anchor.x, y: anchor.y })
        return
      }
      const angle = i * golden
      const dist = 56 + Math.sqrt(i + 1) * 44
      pos.set(node.brain_node_id, {
        x: Math.min(VIEW_W - 72, Math.max(72, anchor.x + Math.cos(angle) * dist * 1.18)),
        y: Math.min(VIEW_H - 58, Math.max(54, anchor.y + Math.sin(angle) * dist * 0.78)),
      })
    })
  })

  const pinned = ignoreSavedPositions
    ? new Set()
    : new Set(
        nodes
          .filter((n) => typeof n.pos_x === 'number' && typeof n.pos_y === 'number')
          .map((n) => n.brain_node_id),
      )
  const ids = nodes.map((n) => n.brain_node_id)
  const catOf = new Map(nodes.map((n) => [n.brain_node_id, nodeCategory(n)]))

  // Clustered force layout with elliptical label-safe collision resolution.
  const minSepX = 128
  const minSepY = 74
  for (let iter = 0; iter < 160; iter += 1) {
    const forces = new Map(ids.map((id) => [id, { x: 0, y: 0 }]))
    for (let a = 0; a < ids.length; a += 1) {
      for (let b = a + 1; b < ids.length; b += 1) {
        const pa = pos.get(ids[a])
        const pb = pos.get(ids[b])
        let dx = pb.x - pa.x
        let dy = pb.y - pa.y
        if (dx === 0 && dy === 0) {
          dx = 1
          dy = 0.5
        }
        // Elliptical normalized distance so horizontal labels stay cleanly separated.
        const nx = dx / minSepX
        const ny = dy / minSepY
        const ndist = Math.hypot(nx, ny)
        if (ndist < 1.0) {
          const push = (1.0 - ndist) * 0.42
          const ux = nx / Math.max(0.001, ndist)
          const uy = ny / Math.max(0.001, ndist)
          forces.get(ids[a]).x -= ux * push * minSepX * 0.2
          forces.get(ids[a]).y -= uy * push * minSepY * 0.2
          forces.get(ids[b]).x += ux * push * minSepX * 0.2
          forces.get(ids[b]).y += uy * push * minSepY * 0.2
        } else {
          const dist2 = Math.max(1600, dx * dx + dy * dy)
          const dist = Math.sqrt(dist2)
          const f = 1800 / dist2
          forces.get(ids[a]).x -= (dx / dist) * f
          forces.get(ids[a]).y -= (dy / dist) * f
          forces.get(ids[b]).x += (dx / dist) * f
          forces.get(ids[b]).y += (dy / dist) * f
        }
      }
    }
    links.forEach((link) => {
      const pa = pos.get(link.source_node_id)
      const pb = pos.get(link.target_node_id)
      if (!pa || !pb) return
      const dx = pb.x - pa.x
      const dy = pb.y - pa.y
      const dist = Math.max(1, Math.hypot(dx, dy))
      const rest = 185
      const f = (dist - rest) * 0.004 * (link.weight || 1)
      const ux = dx / dist
      const uy = dy / dist
      forces.get(link.source_node_id).x += ux * f
      forces.get(link.source_node_id).y += uy * f
      forces.get(link.target_node_id).x -= ux * f
      forces.get(link.target_node_id).y -= uy * f
    })
    ids.forEach((id) => {
      if (pinned.has(id)) return
      const p = pos.get(id)
      const f = forces.get(id)
      const anchor = CLUSTER_ANCHORS[catOf.get(id)] || { x: VIEW_W / 2, y: VIEW_H / 2 }
      const pull = catOf.get(id) === 'core' ? 0.08 : 0.045
      p.x += (anchor.x - p.x) * pull + f.x
      p.y += (anchor.y - p.y) * pull + f.y
      p.x = Math.min(VIEW_W - 76, Math.max(76, p.x))
      p.y = Math.min(VIEW_H - 58, Math.max(50, p.y))
    })
  }
  return pos
}

function fmtPct(v) {
  if (v === null || v === undefined) return '—'
  return `${(Number(v) * 100).toFixed(1)}%`
}

function fmtNum(v, digits = 2) {
  if (v === null || v === undefined) return '—'
  return Number(v).toFixed(digits)
}

function fmtBytes(bytes) {
  if (!bytes || Number.isNaN(Number(bytes))) return '—'
  const b = Number(bytes)
  if (b < 1024) return `${b} B`
  if (b < 1024 * 1024) return `${(b / 1024).toFixed(1)} KB`
  if (b < 1024 * 1024 * 1024) return `${(b / (1024 * 1024)).toFixed(2)} MB`
  return `${(b / (1024 * 1024 * 1024)).toFixed(2)} GB`
}

function parseNewsMemory(notes) {
  if (!notes) return null
  try {
    const parsed = JSON.parse(notes)
    if (parsed && parsed.type === 'news_memory') return parsed
  } catch {
    /* plain text notes */
  }
  return null
}

function parseScenarioMemory(notes) {
  if (!notes) return null
  try {
    const parsed = JSON.parse(notes)
    if (parsed && parsed.scenario && typeof parsed.scenario === 'object') {
      return parsed.scenario
    }
  } catch {
    /* plain text notes */
  }
  return null
}

const EMPTY_FORM = {
  title: '',
  kind: 'TECHNIQUE',
  status: 'CANDIDATE',
  direction: 'BOTH',
  timeframe: 'M15',
  session: '',
  rules_text: '',
  trade_count: '',
  win_rate_pct: '',
  expectancy_r: '',
  profit_factor: '',
  source_type: 'MANUAL',
  source_ref: '',
  notes: '',
}

export default function SecondBrainPage() {
  const [graph, setGraph] = useState({ nodes: [], links: [], stats: {} })
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)
  const [notice, setNotice] = useState(null)
  const [selectedId, setSelectedId] = useState(null)
  const [hoverId, setHoverId] = useState(null)
  const [query, setQuery] = useState('')
  const [showCandidates, setShowCandidates] = useState(true)
  const [showTrades, setShowTrades] = useState(false)
  const [showSelectedTradesList, setShowSelectedTradesList] = useState(false)
  const [activeCategory, setActiveCategory] = useState(null)
  const [isFullscreen, setIsFullscreen] = useState(false)
  const [showAppearance, setShowAppearance] = useState(false)
  const [appearance, setAppearance] = useState(loadAppearance)
  const [positions, setPositions] = useState(new Map())
  const [view, setView] = useState({ k: 1, x: 0, y: 0 })
  const [showForm, setShowForm] = useState(false)
  const [form, setForm] = useState(EMPTY_FORM)
  const [formError, setFormError] = useState(null)
  const [saving, setSaving] = useState(false)
  const [harvesting, setHarvesting] = useState(false)
  const [linkTargetId, setLinkTargetId] = useState('')
  const [linkRelation, setLinkRelation] = useState('LINKS_TO')

  const svgRef = useRef(null)
  const dragRef = useRef(null)
  const movedRef = useRef(false)
  const targetViewRef = useRef({ k: 1, x: 0, y: 0 })
  const animFrameRef = useRef(null)

  const animateToView = useCallback((nextView) => {
    targetViewRef.current = nextView
    if (animFrameRef.current) return
    const step = () => {
      let done = false
      setView((cur) => {
        const tgt = targetViewRef.current
        const dk = tgt.k - cur.k
        const dx = tgt.x - cur.x
        const dy = tgt.y - cur.y
        if (Math.abs(dk) < 0.001 && Math.abs(dx) < 0.35 && Math.abs(dy) < 0.35) {
          done = true
          return tgt
        }
        return {
          k: cur.k + dk * 0.26,
          x: cur.x + dx * 0.26,
          y: cur.y + dy * 0.26,
        }
      })
      if (done) {
        animFrameRef.current = null
      } else {
        animFrameRef.current = requestAnimationFrame(step)
      }
    }
    animFrameRef.current = requestAnimationFrame(step)
  }, [])

  useEffect(() => () => {
    if (animFrameRef.current) cancelAnimationFrame(animFrameRef.current)
  }, [])

  const loadGraph = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const data = await getBrainGraph()
      const nodes = data.nodes || []
      const links = data.links || []
      setGraph({ nodes, links, stats: data.stats || {} })
      setPositions(layoutGraph(nodes, links))
      setSelectedId((prev) =>
        prev && nodes.some((n) => n.brain_node_id === prev)
          ? prev
          : nodes.find((n) => n.status === 'WIN')?.brain_node_id || nodes[0]?.brain_node_id || null,
      )
    } catch (err) {
      setError(err.message || 'Failed to load the Second Brain graph.')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    loadGraph()
  }, [loadGraph])

  useEffect(() => {
    try {
      localStorage.setItem(APPEARANCE_STORAGE_KEY, JSON.stringify(appearance))
    } catch {
      /* ignore storage quota errors */
    }
  }, [appearance])

  useEffect(() => {
    if (!isFullscreen) return undefined
    const onKeyDown = (event) => {
      if (event.key === 'Escape') setIsFullscreen(false)
    }
    const prevOverflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    window.addEventListener('keydown', onKeyDown)
    return () => {
      document.body.style.overflow = prevOverflow
      window.removeEventListener('keydown', onKeyDown)
    }
  }, [isFullscreen])

  useEffect(() => {
    const svg = svgRef.current
    if (!svg) return undefined
    const toSvgCoords = (clientX, clientY) => {
      try {
        const pt = new DOMPoint(clientX, clientY)
        const ctm = svg.getScreenCTM()
        if (ctm) {
          const p = pt.matrixTransform(ctm.inverse())
          return { sx: p.x, sy: p.y }
        }
      } catch {
        /* fallback */
      }
      const rect = svg.getBoundingClientRect()
      return {
        sx: ((clientX - rect.left) / Math.max(1, rect.width)) * VIEW_W,
        sy: ((clientY - rect.top) / Math.max(1, rect.height)) * VIEW_H,
      }
    }
    const handleWheel = (event) => {
      event.preventDefault()
      const delta = Math.max(-220, Math.min(220, event.deltaY))
      const factor = Math.exp(-delta * 0.0018)
      const cur = targetViewRef.current
      const nk = Math.min(4, Math.max(0.35, cur.k * factor))
      const { sx, sy } = toSvgCoords(event.clientX, event.clientY)
      const nx = sx - ((sx - cur.x) / cur.k) * nk
      const ny = sy - ((sy - cur.y) / cur.k) * nk
      animateToView({ k: nk, x: nx, y: ny })
    }
    svg.addEventListener('wheel', handleWheel, { passive: false })
    return () => svg.removeEventListener('wheel', handleWheel)
  }, [loading, isFullscreen, graph.nodes.length, animateToView])

  const degree = useMemo(() => {
    const map = new Map(graph.nodes.map((n) => [n.brain_node_id, 0]))
    graph.links.forEach((l) => {
      map.set(l.source_node_id, (map.get(l.source_node_id) || 0) + 1)
      map.set(l.target_node_id, (map.get(l.target_node_id) || 0) + 1)
    })
    return map
  }, [graph])

  const nodeById = useMemo(
    () => new Map(graph.nodes.map((n) => [n.brain_node_id, n])),
    [graph.nodes],
  )
  const selected = selectedId ? nodeById.get(selectedId) : null
  const selectedNewsMemory = selected ? parseNewsMemory(selected.notes) : null
  const selectedScenario = selected ? parseScenarioMemory(selected.notes) : null

  const categoryCounts = useMemo(() => {
    const counts = {}
    graph.nodes.forEach((n) => {
      const cat = nodeCategory(n)
      counts[cat] = (counts[cat] || 0) + 1
    })
    return counts
  }, [graph.nodes])

  const tradeCount = categoryCounts.trade || 0
  const coreLinkOptions = useMemo(
    () =>
      graph.nodes.filter(
        (n) => n.kind !== 'TRADE' && n.brain_node_id !== selectedId,
      ),
    [graph.nodes, selectedId],
  )

  const visibleNodes = useMemo(
    () =>
      graph.nodes.filter(
        (n) =>
          (showCandidates || n.status !== 'CANDIDATE') &&
          (showTrades || n.kind !== 'TRADE' || n.brain_node_id === selectedId) &&
          (!activeCategory || nodeCategory(n) === activeCategory),
      ),
    [graph.nodes, showCandidates, showTrades, selectedId, activeCategory],
  )
  const visibleIds = useMemo(
    () => new Set(visibleNodes.map((n) => n.brain_node_id)),
    [visibleNodes],
  )
  const visibleLinks = useMemo(
    () =>
      graph.links.filter(
        (l) => visibleIds.has(l.source_node_id) && visibleIds.has(l.target_node_id),
      ),
    [graph.links, visibleIds],
  )

  const matchIds = useMemo(() => {
    const q = query.trim().toLowerCase()
    if (!q) return null
    return new Set(
      graph.nodes
        .filter(
          (n) =>
            n.title.toLowerCase().includes(q) ||
            (n.tags || []).some((t) => String(t).toLowerCase().includes(q)),
        )
        .map((n) => n.brain_node_id),
    )
  }, [graph.nodes, query])

  function toGraphPoint(clientX, clientY) {
    const svg = svgRef.current
    if (!svg) return { x: 0, y: 0 }
    try {
      const pt = new DOMPoint(clientX, clientY)
      const ctm = svg.getScreenCTM()
      if (ctm) {
        const p = pt.matrixTransform(ctm.inverse())
        return { x: (p.x - view.x) / view.k, y: (p.y - view.y) / view.k }
      }
    } catch {
      /* fall through to rect approximation */
    }
    const rect = svg.getBoundingClientRect()
    const sx = ((clientX - rect.left) / rect.width) * VIEW_W
    const sy = ((clientY - rect.top) / rect.height) * VIEW_H
    return { x: (sx - view.x) / view.k, y: (sy - view.y) / view.k }
  }

  function onNodePointerDown(event, nodeId) {
    event.stopPropagation()
    const p = positions.get(nodeId)
    if (!p) return
    const gp = toGraphPoint(event.clientX, event.clientY)
    dragRef.current = { type: 'node', id: nodeId, dx: gp.x - p.x, dy: gp.y - p.y }
    movedRef.current = false
  }

  function onBackgroundPointerDown(event) {
    const gp = toGraphPoint(event.clientX, event.clientY)
    dragRef.current = { type: 'pan', startX: gp.x, startY: gp.y, viewX: view.x, viewY: view.y }
    movedRef.current = false
  }

  function onPointerMove(event) {
    const drag = dragRef.current
    if (!drag) return
    const gp = toGraphPoint(event.clientX, event.clientY)
    if (drag.type === 'node') {
      movedRef.current = true
      const nx = Math.min(VIEW_W - 30, Math.max(30, gp.x - drag.dx))
      const ny = Math.min(VIEW_H - 30, Math.max(30, gp.y - drag.dy))
      setPositions((prev) => new Map(prev).set(drag.id, { x: nx, y: ny }))
    } else if (drag.type === 'pan') {
      movedRef.current = true
      if (animFrameRef.current) {
        cancelAnimationFrame(animFrameRef.current)
        animFrameRef.current = null
      }
      setView((v) => {
        const next = {
          ...v,
          x: drag.viewX + (gp.x - drag.startX) * v.k,
          y: drag.viewY + (gp.y - drag.startY) * v.k,
        }
        targetViewRef.current = next
        return next
      })
    }
  }

  async function onPointerUp() {
    const drag = dragRef.current
    dragRef.current = null
    if (drag?.type === 'node' && movedRef.current) {
      const p = positions.get(drag.id)
      if (p) {
        try {
          await saveBrainNodePosition(drag.id, Math.round(p.x), Math.round(p.y))
        } catch {
          /* position is cosmetic; graph reload will re-place the node */
        }
      }
    }
  }

  function nodeRadius(node) {
    if (node.kind === 'TRADE') return 4.2
    if (node.kind === 'CONCEPT') return 16
    if (node.status === 'WIN') return 12 + (node.strength || 0.5) * 4.5
    if (node.kind === 'SOURCE') return 11
    return 10
  }

  function handleReorganize() {
    setPositions(layoutGraph(graph.nodes, graph.links, true))
    animateToView({ k: 1, x: 0, y: 0 })
    setNotice('Graph reorganized into clean category clusters.')
  }

  function focusNode(nodeId) {
    const p = positions.get(nodeId)
    if (!p) return
    const k = Math.max(1.5, targetViewRef.current.k)
    animateToView({
      k,
      x: VIEW_W / 2 - p.x * k,
      y: VIEW_H / 2 - p.y * k,
    })
  }

  async function handleHarvest() {
    setHarvesting(true)
    setError(null)
    setNotice(null)
    try {
      const result = await harvestBrainWins()
      await loadGraph()
      setNotice(
        `Harvest complete: ${result.created_nodes} new node(s) saved (incl. ${result.winning_trades_created || 0} winning trades), ` +
          `${result.updated_nodes} replaced with stronger evidence, ${result.skipped_weaker || 0} duplicate(s) kept as-is (not stronger), ` +
          `${result.created_links} new link(s).`,
      )
    } catch (err) {
      setError(err.message || 'Harvest failed.')
    } finally {
      setHarvesting(false)
    }
  }

  async function handleCreateNode(event) {
    event.preventDefault()
    setSaving(true)
    setFormError(null)
    try {
      const payload = {
        title: form.title.trim(),
        kind: form.kind,
        status: form.status,
        direction: form.direction,
        timeframe: form.timeframe || null,
        session: form.session || null,
        rules_text: form.rules_text || null,
        tags: [],
        source_type: form.source_type,
        source_ref: form.source_ref || null,
        trade_count: form.trade_count === '' ? null : Number(form.trade_count),
        win_rate: form.win_rate_pct === '' ? null : Number(form.win_rate_pct) / 100,
        expectancy_r: form.expectancy_r === '' ? null : Number(form.expectancy_r),
        profit_factor: form.profit_factor === '' ? null : Number(form.profit_factor),
        notes: form.notes || null,
      }
      const created = await createBrainNode(payload)
      setForm(EMPTY_FORM)
      setShowForm(false)
      await loadGraph()
      if (created?.brain_node_id) setSelectedId(created.brain_node_id)
      setNotice(`Saved "${payload.title}" into the Second Brain.`)
    } catch (err) {
      setFormError(err.message || 'Could not save this technique.')
    } finally {
      setSaving(false)
    }
  }

  async function handleNodeAction(action) {
    if (!selected) return
    setError(null)
    setNotice(null)
    try {
      if (action === 'WIN') {
        await updateBrainNode(selected.brain_node_id, { status: 'WIN' })
        setNotice(`"${selected.title}" is now saved as a proven WIN.`)
      } else if (action === 'RETIRE') {
        await updateBrainNode(selected.brain_node_id, { status: 'RETIRED' })
        setNotice(`"${selected.title}" retired — it no longer glows as a winner.`)
      } else if (action === 'DELETE') {
        if (typeof window !== 'undefined' && window.confirm) {
          if (!window.confirm(`Delete "${selected.title}" and its links from the brain?`)) return
        }
        await deleteBrainNode(selected.brain_node_id)
        setSelectedId(null)
        setNotice(`Deleted "${selected.title}".`)
      }
      await loadGraph()
    } catch (err) {
      setError(err.message || 'Action failed.')
    }
  }

  async function handleCreateLink(event) {
    event.preventDefault()
    if (!selected || !linkTargetId) return
    setError(null)
    try {
      await createBrainLink({
        source_node_id: selected.brain_node_id,
        target_node_id: Number(linkTargetId),
        relation: linkRelation.trim() || 'LINKS_TO',
        weight: 1,
      })
      await loadGraph()
    } catch (err) {
      setError(err.message || 'Could not create link.')
    }
  }

  async function handleDeleteLink(linkId) {
    setError(null)
    try {
      await deleteBrainLink(linkId)
      await loadGraph()
    } catch (err) {
      setError(err.message || 'Could not delete link.')
    }
  }

  const stats = graph.stats || {}
  const selectedLinks = selected
    ? graph.links.filter(
        (l) => l.source_node_id === selected.brain_node_id || l.target_node_id === selected.brain_node_id,
      )
    : []
  const selectedCoreLinks = selectedLinks.filter((l) => l.relation !== 'WIN_TRADE_OF')
  const selectedTradeLinks = selectedLinks.filter((l) => l.relation === 'WIN_TRADE_OF')
  const visibleTradeLinks = showSelectedTradesList ? selectedTradeLinks.slice(0, 25) : []

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <p className="text-[11px] font-semibold uppercase tracking-[0.22em] text-amber-400">
            Second Brain · Proven techniques only
          </p>
          <h1 className="mt-1 text-xl font-semibold text-neutral-50">Second Brain</h1>
          <p className="mt-1 max-w-2xl text-xs leading-relaxed text-neutral-400">
            A living map of what actually works. Only strategies with real evidence — at least 30
            trades, positive expectancy in R, and profit factor ≥ 1.0 — are saved here as glowing
            winners. Everything else stays a dim candidate until it earns its place.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={handleHarvest}
            disabled={harvesting}
            className="inline-flex items-center gap-1.5 rounded border border-amber-500/50 bg-amber-500/15 px-3 py-2 text-xs font-medium text-amber-200 transition hover:bg-amber-500/25 disabled:opacity-50"
          >
            {harvesting ? (
              <RefreshCw className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <Sparkles className="h-3.5 w-3.5" />
            )}
            Harvest winning strategies
          </button>
          <button
            type="button"
            onClick={() => setShowForm((v) => !v)}
            className="inline-flex items-center gap-1.5 rounded border border-neutral-700 bg-neutral-900 px-3 py-2 text-xs font-medium text-neutral-200 transition hover:border-amber-500/50 hover:text-amber-300"
          >
            <Plus className="h-3.5 w-3.5" />
            Add technique
          </button>
        </div>
      </div>

      <ErrorBanner message={error} />
      {notice && (
        <p className="rounded border border-emerald-900/70 bg-emerald-950/40 px-4 py-3 text-xs text-emerald-200" role="status">
          {notice}
        </p>
      )}

      <div className="grid grid-cols-2 gap-3 lg:grid-cols-3 xl:grid-cols-6">
        <MetricCard label="Saved winning techniques" value={String(stats.win_count ?? graph.nodes.filter((n) => n.status === 'WIN' && n.kind !== 'TRADE').length)} />
        <MetricCard label="Winning trades saved" value={String(stats.winning_trade_count ?? graph.nodes.filter((n) => n.kind === 'TRADE').length)} />
        <MetricCard label="Candidates in testing" value={String(stats.candidate_count ?? 0)} />
        <MetricCard label="Synapses (links)" value={String(stats.link_count ?? graph.links.length)} />
        <MetricCard
          label="Best expectancy"
          value={stats.best_expectancy_r === null || stats.best_expectancy_r === undefined ? '—' : `${fmtNum(stats.best_expectancy_r)}R`}
        />
        <MetricCard
          label="Brain storage (est.)"
          value={fmtBytes(stats.storage_bytes_estimate)}
        />
      </div>
      {stats.storage_bytes_estimate != null && (
        <p className="text-[11px] text-neutral-500">
          Stored in database <span className="text-neutral-300">GoldAI_DB</span> (
          <span className="text-neutral-300">BrainNodes</span> +{' '}
          <span className="text-neutral-300">BrainLinks</span>) · ~
          {fmtBytes(stats.avg_node_bytes_estimate)} per memory · estimate incl.
          text + row overhead
        </p>
      )}

      {showForm && (
        <form
          onSubmit={handleCreateNode}
          className="space-y-3 rounded-lg border border-neutral-800 bg-[#0D0F14] p-4"
        >
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-medium text-neutral-100">Save a technique into the brain</h2>
            <span className="text-[11px] text-neutral-500">
              WIN requires ≥30 trades · expectancy &gt; 0R · PF ≥ 1.0
            </span>
          </div>
          {formError && <ErrorBanner message={formError} />}
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <div>
              <label className={labelClass} htmlFor="brain-title">Name</label>
              <input id="brain-title" required value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} className={inputClass} placeholder="e.g. London pullback continuation" />
            </div>
            <div>
              <label className={labelClass} htmlFor="brain-kind">Kind</label>
              <select id="brain-kind" value={form.kind} onChange={(e) => setForm({ ...form, kind: e.target.value })} className={inputClass}>
                <option value="TECHNIQUE">Technique</option>
                <option value="STRATEGY">Strategy</option>
                <option value="CONCEPT">Concept</option>
              </select>
            </div>
            <div>
              <label className={labelClass} htmlFor="brain-status">Status</label>
              <select id="brain-status" value={form.status} onChange={(e) => setForm({ ...form, status: e.target.value })} className={inputClass}>
                <option value="CANDIDATE">Candidate (testing)</option>
                <option value="WIN">WIN (proven)</option>
              </select>
            </div>
            <div>
              <label className={labelClass} htmlFor="brain-direction">Direction</label>
              <select id="brain-direction" value={form.direction} onChange={(e) => setForm({ ...form, direction: e.target.value })} className={inputClass}>
                <option value="BOTH">Both sides</option>
                <option value="LONG">Long only</option>
                <option value="SHORT">Short only</option>
              </select>
            </div>
            <div>
              <label className={labelClass} htmlFor="brain-timeframe">Timeframe</label>
              <input id="brain-timeframe" value={form.timeframe} onChange={(e) => setForm({ ...form, timeframe: e.target.value })} className={inputClass} />
            </div>
            <div>
              <label className={labelClass} htmlFor="brain-session">Session</label>
              <input id="brain-session" value={form.session} onChange={(e) => setForm({ ...form, session: e.target.value })} className={inputClass} placeholder="e.g. London / NY overlap" />
            </div>
            <div>
              <label className={labelClass} htmlFor="brain-source">Evidence source</label>
              <select id="brain-source" value={form.source_type} onChange={(e) => setForm({ ...form, source_type: e.target.value })} className={inputClass}>
                <option value="MANUAL">Manual note</option>
                <option value="BACKTEST">Backtest run</option>
                <option value="MODEL">AI model</option>
                <option value="FORWARD">Forward paper trading</option>
              </select>
            </div>
            <div>
              <label className={labelClass} htmlFor="brain-sourceref">Source ref</label>
              <input id="brain-sourceref" value={form.source_ref} onChange={(e) => setForm({ ...form, source_ref: e.target.value })} className={inputClass} placeholder="model version / run #" />
            </div>
            <div>
              <label className={labelClass} htmlFor="brain-trades">Trades</label>
              <input id="brain-trades" type="number" min="0" value={form.trade_count} onChange={(e) => setForm({ ...form, trade_count: e.target.value })} className={inputClass} />
            </div>
            <div>
              <label className={labelClass} htmlFor="brain-winrate">Win rate %</label>
              <input id="brain-winrate" type="number" min="0" max="100" step="0.1" value={form.win_rate_pct} onChange={(e) => setForm({ ...form, win_rate_pct: e.target.value })} className={inputClass} />
            </div>
            <div>
              <label className={labelClass} htmlFor="brain-expectancy">Expectancy (R)</label>
              <input id="brain-expectancy" type="number" step="0.01" value={form.expectancy_r} onChange={(e) => setForm({ ...form, expectancy_r: e.target.value })} className={inputClass} />
            </div>
            <div>
              <label className={labelClass} htmlFor="brain-pf">Profit factor</label>
              <input id="brain-pf" type="number" min="0" step="0.01" value={form.profit_factor} onChange={(e) => setForm({ ...form, profit_factor: e.target.value })} className={inputClass} />
            </div>
          </div>
          <div>
            <label className={labelClass} htmlFor="brain-rules">Technique / rules</label>
            <textarea id="brain-rules" rows={3} value={form.rules_text} onChange={(e) => setForm({ ...form, rules_text: e.target.value })} className={inputClass} placeholder="How it works: entry, filter, exit — written so future-you can re-run it exactly." />
          </div>
          <div className="flex justify-end gap-2">
            <button type="button" onClick={() => setShowForm(false)} className="rounded border border-neutral-700 px-3 py-2 text-xs text-neutral-300 hover:bg-neutral-800">
              Cancel
            </button>
            <button type="submit" disabled={saving} className="rounded border border-amber-500/50 bg-amber-500/15 px-3 py-2 text-xs font-medium text-amber-200 hover:bg-amber-500/25 disabled:opacity-50">
              {saving ? 'Saving…' : 'Save into Second Brain'}
            </button>
          </div>
        </form>
      )}

      <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_340px]">
        <section
          className={
            isFullscreen
              ? 'fixed inset-0 z-50 flex flex-col bg-[#0A0A0D]'
              : 'overflow-hidden rounded-lg border border-neutral-800 bg-[#05070D]'
          }
        >
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-neutral-800/80 px-3 py-2">
            <div className="flex flex-wrap items-center gap-2">
              <BrainCircuit className="h-4 w-4 text-amber-400" />
              <input
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Search techniques, tags…"
                aria-label="Search brain nodes"
                className="w-44 rounded border border-neutral-800 bg-[#0B0E14] px-2.5 py-1.5 text-xs text-neutral-200 outline-none focus:border-amber-500/60"
              />
              <button
                type="button"
                onClick={() => setShowCandidates((v) => !v)}
                className="inline-flex items-center gap-1 rounded border border-neutral-700 px-2 py-1.5 text-[11px] text-neutral-300 hover:border-amber-500/50"
              >
                {showCandidates ? <Eye className="h-3.5 w-3.5" /> : <EyeOff className="h-3.5 w-3.5" />}
                {showCandidates ? 'Candidates visible' : 'Winners only'}
              </button>
              {tradeCount > 0 && (
                <button
                  type="button"
                  onClick={() => setShowTrades((v) => !v)}
                  className="inline-flex items-center gap-1 rounded border border-neutral-700 px-2 py-1.5 text-[11px] text-neutral-300 hover:border-amber-500/50"
                >
                  {showTrades ? <Eye className="h-3.5 w-3.5" /> : <EyeOff className="h-3.5 w-3.5" />}
                  {showTrades ? `Trades visible (${tradeCount})` : `Trades hidden (${tradeCount})`}
                </button>
              )}
            </div>
            <div className="flex items-center gap-1.5">
              <button
                type="button"
                aria-label="Graph style"
                onClick={() => setShowAppearance((v) => !v)}
                className={`inline-flex items-center gap-1 rounded border px-2 py-1.5 text-[11px] transition ${
                  showAppearance
                    ? 'border-amber-500/60 bg-amber-500/15 text-amber-200'
                    : 'border-neutral-700 text-neutral-300 hover:border-amber-500/50 hover:text-amber-200'
                }`}
              >
                <Palette className="h-3.5 w-3.5" /> Style
              </button>
              <button
                type="button"
                onClick={handleReorganize}
                className="rounded border border-neutral-700 px-2 py-1.5 text-[11px] text-neutral-300 hover:border-amber-500/50 hover:text-amber-200"
              >
                Auto-arrange
              </button>
              <button
                type="button"
                aria-label="Zoom in"
                onClick={() => {
                  const cur = targetViewRef.current
                  const nk = Math.min(4, cur.k * 1.25)
                  animateToView({
                    k: nk,
                    x: VIEW_W / 2 - ((VIEW_W / 2 - cur.x) / cur.k) * nk,
                    y: VIEW_H / 2 - ((VIEW_H / 2 - cur.y) / cur.k) * nk,
                  })
                }}
                className="rounded border border-neutral-700 p-1.5 text-neutral-300 hover:text-amber-300"
              >
                <ZoomIn className="h-3.5 w-3.5" />
              </button>
              <button
                type="button"
                aria-label="Zoom out"
                onClick={() => {
                  const cur = targetViewRef.current
                  const nk = Math.max(0.35, cur.k * 0.8)
                  animateToView({
                    k: nk,
                    x: VIEW_W / 2 - ((VIEW_W / 2 - cur.x) / cur.k) * nk,
                    y: VIEW_H / 2 - ((VIEW_H / 2 - cur.y) / cur.k) * nk,
                  })
                }}
                className="rounded border border-neutral-700 p-1.5 text-neutral-300 hover:text-amber-300"
              >
                <ZoomOut className="h-3.5 w-3.5" />
              </button>
              <button
                type="button"
                aria-label="Reset view"
                onClick={() => animateToView({ k: 1, x: 0, y: 0 })}
                className="rounded border border-neutral-700 p-1.5 text-neutral-300 hover:text-amber-300"
              >
                <RefreshCw className="h-3.5 w-3.5" />
              </button>
              <button
                type="button"
                aria-label={isFullscreen ? 'Exit full screen' : 'Full screen'}
                onClick={() => setIsFullscreen((v) => !v)}
                className="inline-flex items-center gap-1 rounded border border-neutral-700 px-2 py-1.5 text-[11px] text-neutral-300 hover:border-amber-500/50 hover:text-amber-200"
              >
                {isFullscreen ? (
                  <>
                    <Minimize2 className="h-3.5 w-3.5" /> Exit
                  </>
                ) : (
                  <>
                    <Maximize2 className="h-3.5 w-3.5" /> Full screen
                  </>
                )}
              </button>
            </div>
          </div>

          {loading ? (
            <LoadingState message="Waking the Second Brain…" />
          ) : graph.nodes.length === 0 ? (
            <div className="flex flex-col items-center justify-center gap-3 px-6 py-20 text-center">
              <BrainCircuit className="h-10 w-10 text-amber-500/70" />
              <p className="text-sm font-medium text-neutral-200">The brain is empty — no winners saved yet.</p>
              <p className="max-w-md text-xs text-neutral-400">
                Harvest pulls only proven winners from your trained models and backtests, or add a
                technique manually with its evidence.
              </p>
              <button type="button" onClick={handleHarvest} disabled={harvesting} className="inline-flex items-center gap-1.5 rounded border border-amber-500/50 bg-amber-500/15 px-3 py-2 text-xs font-medium text-amber-200 hover:bg-amber-500/25 disabled:opacity-50">
                <Sparkles className="h-3.5 w-3.5" /> Harvest winning strategies
              </button>
            </div>
          ) : (
            <div className={isFullscreen ? 'relative min-h-0 flex-1' : 'relative'}>
              <svg
                ref={svgRef}
                viewBox={`0 0 ${VIEW_W} ${VIEW_H}`}
                className={
                  isFullscreen
                    ? 'block h-full w-full cursor-grab touch-none overscroll-contain bg-[#0A0A0D] active:cursor-grabbing'
                    : 'block h-[580px] w-full cursor-grab touch-none overscroll-contain bg-[#0A0A0D] active:cursor-grabbing'
                }
                onPointerDown={onBackgroundPointerDown}
                onPointerMove={onPointerMove}
                onPointerUp={onPointerUp}
                onPointerLeave={onPointerUp}
                role="img"
                aria-label="Second Brain strategy graph"
              >
                <rect x={0} y={0} width={VIEW_W} height={VIEW_H} fill="#0A0A0D" />
                <g transform={`translate(${view.x} ${view.y}) scale(${view.k})`}>
                  {visibleLinks.map((link) => {
                    const a = positions.get(link.source_node_id)
                    const b = positions.get(link.target_node_id)
                    if (!a || !b) return null
                    const focusId = hoverId || selectedId
                    const isConnected =
                      focusId && (link.source_node_id === focusId || link.target_node_id === focusId)
                    const matchesSearch =
                      !matchIds ||
                      (matchIds.has(link.source_node_id) && matchIds.has(link.target_node_id))
                    const srcColor = nodeColor(
                      nodeById.get(link.source_node_id) || {},
                      appearance.colors,
                    )
                    return (
                      <line
                        key={link.brain_link_id}
                        x1={a.x}
                        y1={a.y}
                        x2={b.x}
                        y2={b.y}
                        stroke={isConnected ? srcColor : appearance.lineColor}
                        strokeWidth={
                          isConnected
                            ? Math.max(1.4, appearance.lineWidth * 1.55)
                            : appearance.lineWidth
                        }
                        strokeOpacity={
                          !matchesSearch
                            ? 0.04
                            : isConnected
                              ? 0.8
                              : focusId
                                ? Math.max(0.06, appearance.lineOpacity * 0.45)
                                : appearance.lineOpacity
                        }
                      />
                    )
                  })}
                  {visibleNodes.map((node) => {
                    const p = positions.get(node.brain_node_id)
                    if (!p) return null
                    const color = nodeColor(node, appearance.colors)
                    const r = nodeRadius(node)
                    const isSelected = node.brain_node_id === selectedId
                    const isHovered = node.brain_node_id === hoverId
                    const dimmed = matchIds ? !matchIds.has(node.brain_node_id) : false
                    const showLabel =
                      node.kind !== 'TRADE' || isSelected || isHovered
                    const shortTitle =
                      node.title.length > 26 ? `${node.title.slice(0, 26)}…` : node.title
                    return (
                      <g
                        key={node.brain_node_id}
                        transform={`translate(${p.x} ${p.y})`}
                        opacity={dimmed ? 0.15 : 1}
                        style={{ cursor: 'pointer' }}
                        onPointerDown={(e) => onNodePointerDown(e, node.brain_node_id)}
                        onClick={() => {
                          if (!movedRef.current) setSelectedId(node.brain_node_id)
                        }}
                        onDoubleClick={() => focusNode(node.brain_node_id)}
                        onPointerEnter={() => setHoverId(node.brain_node_id)}
                        onPointerLeave={() => setHoverId(null)}
                      >
                        <title>{node.title}</title>
                        {(isSelected || isHovered) && (
                          <circle
                            r={r + 4.5}
                            fill="none"
                            stroke={isSelected ? '#FFFFFF' : color}
                            strokeWidth={isSelected ? 1.8 : 1.2}
                            strokeOpacity={0.9}
                          />
                        )}
                        <circle
                          r={r}
                          fill={color}
                        />
                        {showLabel && (
                          <text
                            y={r + 12.5}
                            textAnchor="middle"
                            fill={isSelected || isHovered ? '#FFFFFF' : '#D4D4D8'}
                            fontSize={node.kind === 'CONCEPT' ? 10.5 : 9.5}
                            fontWeight={isSelected || node.kind === 'CONCEPT' ? 600 : 400}
                            fontFamily="system-ui, -apple-system, sans-serif"
                          >
                            {shortTitle}
                          </text>
                        )}
                        {node.status === 'WIN' && node.kind !== 'TRADE' && (
                          <text
                            y={r + 23}
                            textAnchor="middle"
                            fill={isSelected || isHovered ? '#A1A1AA' : '#71717A'}
                            fontSize={8.5}
                            fontFamily="system-ui, -apple-system, sans-serif"
                          >
                            {fmtNum(node.expectancy_r)}R · PF {fmtNum(node.profit_factor)}
                          </text>
                        )}
                      </g>
                    )
                  })}
                </g>
              </svg>

              {/* Floating top-right controls hint or style editor */}
              {showAppearance ? (
                <div className="absolute right-3 top-3 z-10 w-64 space-y-2.5 rounded-md border border-neutral-700/80 bg-[#0E1015]/95 p-3 text-[11px] text-neutral-200 shadow-xl backdrop-blur-sm">
                  <div className="flex items-center justify-between">
                    <span className="font-semibold text-neutral-100">Graph Style</span>
                    <button
                      type="button"
                      onClick={() => setAppearance(DEFAULT_APPEARANCE)}
                      className="text-[10px] text-amber-300 hover:text-amber-200"
                    >
                      Reset
                    </button>
                  </div>
                  <div className="space-y-1.5 border-t border-neutral-800 pt-2">
                    <div className="flex items-center justify-between">
                      <span className="text-neutral-400">Line thickness</span>
                      <span className="font-mono text-[10px] text-neutral-300">
                        {appearance.lineWidth.toFixed(1)}px
                      </span>
                    </div>
                    <input
                      type="range"
                      aria-label="Line thickness"
                      min="0.5"
                      max="4"
                      step="0.25"
                      value={appearance.lineWidth}
                      onChange={(e) =>
                        setAppearance((a) => ({ ...a, lineWidth: Number(e.target.value) }))
                      }
                      className="w-full accent-amber-400"
                    />
                    <div className="flex items-center justify-between">
                      <span className="text-neutral-400">Line brightness</span>
                      <span className="font-mono text-[10px] text-neutral-300">
                        {Math.round(appearance.lineOpacity * 100)}%
                      </span>
                    </div>
                    <input
                      type="range"
                      aria-label="Line brightness"
                      min="0.05"
                      max="0.9"
                      step="0.05"
                      value={appearance.lineOpacity}
                      onChange={(e) =>
                        setAppearance((a) => ({ ...a, lineOpacity: Number(e.target.value) }))
                      }
                      className="w-full accent-amber-400"
                    />
                    <label className="flex items-center justify-between pt-0.5">
                      <span className="text-neutral-400">Line color</span>
                      <input
                        type="color"
                        aria-label="Line color"
                        value={appearance.lineColor}
                        onChange={(e) =>
                          setAppearance((a) => ({ ...a, lineColor: e.target.value }))
                        }
                        className="h-5 w-8 cursor-pointer rounded border border-neutral-700 bg-transparent"
                      />
                    </label>
                  </div>
                  <div className="space-y-1 border-t border-neutral-800 pt-2">
                    <div className="text-[10px] font-medium uppercase tracking-wider text-neutral-500">
                      Node Colors
                    </div>
                    <div className="grid grid-cols-2 gap-1.5">
                      {CATEGORIES.map((cat) => (
                        <label
                          key={cat.key}
                          className="flex cursor-pointer items-center justify-between gap-1 rounded bg-[#0A0A0D] px-1.5 py-1 text-[10px]"
                        >
                          <span className="truncate text-neutral-300">{cat.label}</span>
                          <input
                            type="color"
                            aria-label={`${cat.label} color`}
                            value={appearance.colors[cat.key] || cat.color}
                            onChange={(e) =>
                              setAppearance((a) => ({
                                ...a,
                                colors: { ...a.colors, [cat.key]: e.target.value },
                              }))
                            }
                            className="h-4 w-5 shrink-0 cursor-pointer border-0 bg-transparent p-0"
                          />
                        </label>
                      ))}
                    </div>
                  </div>
                </div>
              ) : (
                <div className="pointer-events-none absolute right-3 top-3 rounded-md border border-neutral-800/80 bg-[#0E1015]/80 px-2.5 py-1.5 text-[10px] leading-relaxed text-neutral-400 backdrop-blur-sm">
                  <div>Scroll to zoom</div>
                  <div>Drag to pan / move node</div>
                  <div>Click node to inspect</div>
                </div>
              )}

              {/* Floating bottom-left Categories legend (clickable filter) */}
              <div className="absolute bottom-3 left-3 rounded-md border border-neutral-800/80 bg-[#0E1015]/85 p-2.5 text-[10px] backdrop-blur-sm">
                <div className="mb-1.5 flex items-center justify-between gap-4">
                  <span className="font-semibold text-neutral-200">Categories</span>
                  {activeCategory && (
                    <button
                      type="button"
                      onClick={() => setActiveCategory(null)}
                      className="text-[10px] text-amber-300 hover:text-amber-200"
                    >
                      Clear
                    </button>
                  )}
                </div>
                <div className="grid grid-cols-2 gap-x-3.5 gap-y-1">
                  {CATEGORIES.filter((c) => (categoryCounts[c.key] || 0) > 0 || c.key === activeCategory).map((cat) => {
                    const isActive = activeCategory === cat.key
                    return (
                      <button
                        key={cat.key}
                        type="button"
                        onClick={() =>
                          setActiveCategory((prev) => (prev === cat.key ? null : cat.key))
                        }
                        className={`inline-flex items-center gap-1.5 rounded px-1 py-0.5 text-left transition ${
                          isActive
                            ? 'bg-neutral-800 text-white'
                            : activeCategory
                              ? 'text-neutral-500 hover:text-neutral-300'
                              : 'text-neutral-300 hover:text-white'
                        }`}
                      >
                        <span
                          className="h-2 w-2 shrink-0 rounded-full"
                          style={{ backgroundColor: appearance.colors[cat.key] || cat.color }}
                        />
                        <span className="truncate">{cat.label}</span>
                        <span className="text-neutral-500">{categoryCounts[cat.key] || 0}</span>
                      </button>
                    )
                  })}
                </div>
              </div>
            </div>
          )}
          <div className="flex flex-wrap items-center justify-between gap-2 border-t border-neutral-800/80 px-3 py-2 text-[11px] text-neutral-500">
            <span>
              Showing {visibleNodes.length} of {graph.nodes.length} nodes · {visibleLinks.length} connections
            </span>
            <span>
              {isFullscreen
                ? 'Press Esc to exit full screen · Scroll to zoom · Drag to pan'
                : 'Click a category to filter · Click Auto-arrange to re-cluster'}
            </span>
          </div>
        </section>

        <aside className="rounded-lg border border-neutral-800 bg-[#0D0F14] p-4">
          {selected ? (
            <div className="space-y-3">
              <div className="flex items-start justify-between gap-2">
                <div>
                  <div className="flex flex-wrap items-center gap-1.5">
                    <StatusBadge
                      variant={selected.status === 'WIN' ? 'gold' : selected.status === 'RETIRED' ? 'danger' : 'neutral'}
                      label={selected.status}
                    />
                    <span className="rounded border border-neutral-700 px-1.5 py-0.5 text-[10px] font-medium uppercase tracking-wide text-neutral-400">
                      {selected.kind}
                    </span>
                    {selected.status === 'WIN' && <Trophy className="h-3.5 w-3.5 text-amber-400" />}
                  </div>
                  <h2 className="mt-2 text-sm font-semibold leading-snug text-neutral-50">{selected.title}</h2>
                  <p className="mt-0.5 text-[11px] text-neutral-500">
                    {selected.direction} · {selected.timeframe || 'M15'}
                    {selected.session ? ` · ${selected.session}` : ''}
                  </p>
                </div>
              </div>

              <dl className="grid grid-cols-2 gap-2 text-xs">
                <div className="rounded border border-neutral-800 bg-[#0B0E14] p-2">
                  <dt className="text-[10px] uppercase tracking-wide text-neutral-500">Trades</dt>
                  <dd className="mt-0.5 font-medium text-neutral-100">{selected.trade_count ?? '—'}</dd>
                </div>
                <div className="rounded border border-neutral-800 bg-[#0B0E14] p-2">
                  <dt className="text-[10px] uppercase tracking-wide text-neutral-500">Win rate</dt>
                  <dd className="mt-0.5 font-medium text-neutral-100">{fmtPct(selected.win_rate)}</dd>
                </div>
                <div className="rounded border border-neutral-800 bg-[#0B0E14] p-2">
                  <dt className="text-[10px] uppercase tracking-wide text-neutral-500">Expectancy</dt>
                  <dd className="mt-0.5 font-medium text-amber-300">{selected.expectancy_r == null ? '—' : `${fmtNum(selected.expectancy_r)}R`}</dd>
                </div>
                <div className="rounded border border-neutral-800 bg-[#0B0E14] p-2">
                  <dt className="text-[10px] uppercase tracking-wide text-neutral-500">Profit factor</dt>
                  <dd className="mt-0.5 font-medium text-neutral-100">{fmtNum(selected.profit_factor)}</dd>
                </div>
              </dl>

              <p className="text-[11px] text-neutral-500">
                Evidence: {selected.source_type}
                {selected.source_ref ? ` · ${selected.source_ref}` : ''} · neuron connections:{' '}
                {degree.get(selected.brain_node_id) || 0}
              </p>

              {selected.rules_text && (
                <div>
                  <h3 className="text-[10px] font-medium uppercase tracking-wider text-neutral-500">Technique</h3>
                  <p className="mt-1 whitespace-pre-wrap text-xs leading-relaxed text-neutral-300">{selected.rules_text}</p>
                </div>
              )}
              {selectedNewsMemory && (
                <div className="rounded border border-indigo-500/30 bg-indigo-950/20 p-2.5 text-[11px]">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold uppercase tracking-wider text-indigo-300">
                      News Memory at Entry
                    </span>
                    <StatusBadge
                      variant={
                        selectedNewsMemory.bias === 'BUY'
                          ? 'ok'
                          : selectedNewsMemory.bias === 'SELL'
                            ? 'danger'
                            : 'neutral'
                      }
                      label={`${selectedNewsMemory.bias} (${Number(selectedNewsMemory.score || 0).toFixed(2)})`}
                    />
                  </div>
                  <p className="mt-1 text-neutral-400">
                    Mode: <span className="text-neutral-200">{selectedNewsMemory.mode}</span> ·
                    Confidence: <span className="text-neutral-200">{Math.round((selectedNewsMemory.confidence || 0) * 100)}%</span> ·
                    Pillars: <span className="text-neutral-200">{selectedNewsMemory.aligned_pillars}/{selectedNewsMemory.total_active_pillars}</span>
                  </p>
                  {(selectedNewsMemory.reasons || []).length > 0 && (
                    <ul className="mt-1.5 space-y-1 text-neutral-300">
                      {selectedNewsMemory.reasons.slice(0, 3).map((r, i) => (
                        <li key={i} className="rounded bg-[#0B0E14]/80 px-2 py-1 text-[10px]">
                          {r}
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              )}
              {selectedScenario && (
                <div className="rounded border border-amber-500/30 bg-amber-950/20 p-2.5 text-[11px]">
                  <span className="font-semibold uppercase tracking-wider text-amber-300">
                    Winning Scenario (used for future recall)
                  </span>
                  <p className="mt-1 text-neutral-300">
                    {selectedScenario.direction || '—'} · {selectedScenario.timeframe || '—'} ·{' '}
                    {selectedScenario.session || '—'}
                    {selectedScenario.model_version
                      ? ` · model ${selectedScenario.model_version}`
                      : ''}
                    {selectedScenario.spread_points != null
                      ? ` · spread ${selectedScenario.spread_points}pt`
                      : ''}
                    {selectedScenario.entry_price != null
                      ? ` · entry ${Number(selectedScenario.entry_price).toFixed(2)}`
                      : ''}
                  </p>
                  {selectedScenario.buy_probability != null && (
                    <p className="mt-0.5 text-neutral-400">
                      At entry: BUY {Math.round(selectedScenario.buy_probability * 100)}% ·
                      SELL {Math.round((selectedScenario.sell_probability || 0) * 100)}% ·
                      HOLD {Math.round((selectedScenario.hold_probability || 0) * 100)}%
                    </p>
                  )}
                  {(selectedScenario.sl_distance != null ||
                    selectedScenario.risk_reward_ratio != null ||
                    selectedScenario.hold_minutes != null ||
                    selectedScenario.realized_r != null) && (
                    <p className="mt-0.5 text-neutral-400">
                      {selectedScenario.sl_distance != null &&
                        `SL dist ${Number(selectedScenario.sl_distance).toFixed(2)}`}
                      {selectedScenario.risk_reward_ratio != null &&
                        ` · RR ${Number(selectedScenario.risk_reward_ratio).toFixed(2)}`}
                      {selectedScenario.hold_minutes != null &&
                        ` · held ${Number(selectedScenario.hold_minutes).toFixed(0)}m`}
                      {selectedScenario.realized_r != null &&
                        ` · result ${Number(selectedScenario.realized_r) > 0 ? '+' : ''}${Number(selectedScenario.realized_r).toFixed(2)}R`}
                      {selectedScenario.lot_size != null &&
                        ` · lot ${Number(selectedScenario.lot_size).toFixed(2)}`}
                    </p>
                  )}
                  {selectedScenario.indicators &&
                    (selectedScenario.indicators.rsi_14 != null ||
                      selectedScenario.indicators.atr_14 != null) && (
                      <p className="mt-0.5 text-neutral-400">
                        Indicators at entry: RSI{' '}
                        {selectedScenario.indicators.rsi_14 != null
                          ? Number(selectedScenario.indicators.rsi_14).toFixed(1)
                          : '—'}{' '}
                        · ATR{' '}
                        {selectedScenario.indicators.atr_14 != null
                          ? Number(selectedScenario.indicators.atr_14).toFixed(2)
                          : '—'}{' '}
                        · trend {selectedScenario.indicators.trend_dir ?? '—'}
                      </p>
                    )}
                  {selectedScenario.exact_text && (
                    <p className="mt-1 break-words text-[10px] leading-relaxed text-neutral-500">
                      {selectedScenario.exact_text}
                    </p>
                  )}
                </div>
              )}
              {(selected.tags || []).length > 0 && (
                <div className="flex flex-wrap gap-1">
                  {(selected.tags || []).map((tag) => (
                    <span key={tag} className="rounded border border-neutral-700 px-1.5 py-0.5 text-[10px] text-neutral-400">
                      {tag}
                    </span>
                  ))}
                </div>
              )}

              <div className="flex flex-wrap gap-2">
                {selected.status !== 'WIN' && selected.kind !== 'CONCEPT' && selected.kind !== 'SOURCE' && (
                  <button type="button" onClick={() => handleNodeAction('WIN')} className="inline-flex items-center gap-1 rounded border border-amber-500/50 bg-amber-500/15 px-2.5 py-1.5 text-[11px] font-medium text-amber-200 hover:bg-amber-500/25">
                    <Trophy className="h-3.5 w-3.5" /> Save as proven WIN
                  </button>
                )}
                {selected.status === 'WIN' && (
                  <button type="button" onClick={() => handleNodeAction('RETIRE')} className="rounded border border-neutral-700 px-2.5 py-1.5 text-[11px] text-neutral-300 hover:bg-neutral-800">
                    Retire winner
                  </button>
                )}
                <button type="button" onClick={() => handleNodeAction('DELETE')} className="inline-flex items-center gap-1 rounded border border-red-900/70 px-2.5 py-1.5 text-[11px] text-red-300 hover:bg-red-950/50">
                  <Trash2 className="h-3.5 w-3.5" /> Delete
                </button>
              </div>

              <div>
                <h3 className="flex items-center gap-1.5 text-[10px] font-medium uppercase tracking-wider text-neutral-500">
                  <Link2 className="h-3.5 w-3.5" /> Connections ({selectedLinks.length})
                </h3>
                <ul className="mt-1.5 space-y-1">
                  {selectedCoreLinks.map((link) => {
                    const otherId =
                      link.source_node_id === selected.brain_node_id
                        ? link.target_node_id
                        : link.source_node_id
                    const other = nodeById.get(otherId)
                    return (
                      <li key={link.brain_link_id} className="flex items-center justify-between gap-2 rounded border border-neutral-800 bg-[#0B0E14] px-2 py-1.5 text-[11px]">
                        <button type="button" onClick={() => setSelectedId(otherId)} className="min-w-0 flex-1 truncate text-left text-neutral-300 hover:text-amber-300">
                          <span className="text-neutral-500">{link.relation}</span> → {other?.title || `#${otherId}`}
                        </button>
                        <button type="button" aria-label={`Remove link ${link.relation}`} onClick={() => handleDeleteLink(link.brain_link_id)} className="text-neutral-500 hover:text-red-300">
                          <X className="h-3.5 w-3.5" />
                        </button>
                      </li>
                    )
                  })}
                  {selectedTradeLinks.length > 0 && (
                    <li className="rounded border border-neutral-800 bg-[#0B0E14] px-2 py-1.5 text-[11px] text-neutral-400">
                      <div className="flex items-center justify-between gap-2">
                        <span>{selectedTradeLinks.length} winning trade satellite(s)</span>
                        <button
                          type="button"
                          onClick={() => setShowSelectedTradesList((v) => !v)}
                          className="text-amber-300 hover:text-amber-200"
                        >
                          {showSelectedTradesList ? 'Hide' : 'Show sample'}
                        </button>
                      </div>
                    </li>
                  )}
                  {visibleTradeLinks.map((link) => {
                    const otherId =
                      link.source_node_id === selected.brain_node_id
                        ? link.target_node_id
                        : link.source_node_id
                    const other = nodeById.get(otherId)
                    return (
                      <li key={link.brain_link_id} className="flex items-center justify-between gap-2 rounded border border-neutral-800/70 bg-[#0B0E14] px-2 py-1 text-[11px]">
                        <button type="button" onClick={() => setSelectedId(otherId)} className="min-w-0 flex-1 truncate text-left text-neutral-300 hover:text-amber-300">
                          <span className="text-amber-500/80">WIN</span> → {other?.title || `#${otherId}`}
                        </button>
                      </li>
                    )
                  })}
                  {selectedLinks.length === 0 && (
                    <li className="text-[11px] text-neutral-500">No connections yet — link it to related techniques below.</li>
                  )}
                </ul>
                <form onSubmit={handleCreateLink} className="mt-2 flex gap-1.5">
                  <select aria-label="Link target" value={linkTargetId} onChange={(e) => setLinkTargetId(e.target.value)} className={inputClass}>
                    <option value="">Select node…</option>
                    {coreLinkOptions.map((n) => (
                      <option key={n.brain_node_id} value={n.brain_node_id}>
                        {n.title}
                      </option>
                    ))}
                  </select>
                  <input aria-label="Link relation" value={linkRelation} onChange={(e) => setLinkRelation(e.target.value)} className="w-28 rounded border border-neutral-800 bg-[#0B0E14] px-2 py-2 text-xs uppercase text-neutral-200 outline-none focus:border-amber-500/60" />
                  <button type="submit" disabled={!linkTargetId} className="shrink-0 rounded border border-neutral-700 px-2.5 py-2 text-[11px] text-neutral-200 hover:border-amber-500/50 disabled:opacity-40">
                    Connect
                  </button>
                </form>
              </div>
            </div>
          ) : (
            <p className="text-xs text-neutral-500">
              Click any neuron in the graph to inspect its technique, evidence, and connections.
            </p>
          )}
        </aside>
      </div>
    </div>
  )
}
