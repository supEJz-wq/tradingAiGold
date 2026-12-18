import { beforeEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { AppRoutes } from '../App'
import * as api from '../services/api'

vi.mock('lightweight-charts', () => ({
  ColorType: { Solid: 'solid' },
  LineStyle: { Solid: 0, Dashed: 2 },
  createChart: () => ({
    addCandlestickSeries: () => ({
      setData: vi.fn(),
      update: vi.fn(),
      createPriceLine: vi.fn(() => ({})),
      removePriceLine: vi.fn(),
      setMarkers: vi.fn(),
    }),
    timeScale: () => ({ fitContent: vi.fn(), scrollPosition: () => 0, scrollToRealTime: vi.fn() }),
    applyOptions: vi.fn(),
    remove: vi.fn(),
  }),
}))

vi.mock('../services/api', () => ({
  getApiHealth: vi.fn(),
  getDatabaseHealth: vi.fn(),
  getMt5Status: vi.fn(),
  getSymbols: vi.fn(),
  getCandles: vi.fn(),
  getMarketDataPatterns: vi.fn(),
  getImports: vi.fn(),
  getQualityIssues: vi.fn(),
  triggerMt5Sync: vi.fn(),
  openMarketDataStream: vi.fn(() => () => {}),
  getAnalysisSummary: vi.fn(),
  getAnalysisFeatures: vi.fn(),
  startTraining: vi.fn(),
  getTrainingSessions: vi.fn(),
  getModels: vi.fn(),
  approveModel: vi.fn(),
  rejectModel: vi.fn(),
  runBacktest: vi.fn(),
  getBacktests: vi.fn(),
  getBacktestDetail: vi.fn(),
  getBacktestTrades: vi.fn(),
  compareBacktests: vi.fn(),
  runCostSensitivity: vi.fn(),
  getRiskConfig: vi.fn(),
  updateRiskConfig: vi.fn(),
  resetRiskConfig: vi.fn(),
  getEmergencyStop: vi.fn(),
  triggerEmergencyStop: vi.fn(),
  resetEmergencyStop: vi.fn(),
  validateTrade: vi.fn(),
  getRiskEvents: vi.fn(),
  evaluateSignal: vi.fn(),
  getLatestSignal: vi.fn(),
  getSignals: vi.fn(),
  getSignalForwardReport: vi.fn(),
  getSignalMonitorStatus: vi.fn(),
  startSignalMonitor: vi.fn(),
  stopSignalMonitor: vi.fn(),
  getSignalsSecondBrain: vi.fn(),
  setSignalsSecondBrain: vi.fn(),
  getSignalsEngineMode: vi.fn(),
  setSignalsEngineMode: vi.fn(),
  getDemoTradingStatus: vi.fn(),
  setDemoAutoTrading: vi.fn(),
  setDemoSecondBrain: vi.fn(),
  setDemoNewsMode: vi.fn(),
  executeDemoSignal: vi.fn(),
  getDemoOpenPositions: vi.fn(),
  closeDemoPosition: vi.fn(),
  reconcileDemoPositions: vi.fn(),
  getDemoTrades: vi.fn(),
  getDemoPerformanceReport: vi.fn(),
  getBrainGraph: vi.fn(),
  createBrainNode: vi.fn(),
  updateBrainNode: vi.fn(),
  deleteBrainNode: vi.fn(),
  saveBrainNodePosition: vi.fn(),
  createBrainLink: vi.fn(),
  deleteBrainLink: vi.fn(),
  harvestBrainWins: vi.fn(),
  getNewsBias: vi.fn(),
  getNewsEvents: vi.fn(),
  getNewsHeadlines: vi.fn(),
  refreshNews: vi.fn(),
  scoreNewsHeadlines: vi.fn(),
  getNewsEventStudy: vi.fn(),
}))

function renderRoute(initialPath) {
  return render(
    <MemoryRouter initialEntries={[initialPath]}>
      <AppRoutes />
    </MemoryRouter>,
  )
}

const DEFAULT_MODEL = {
  model_id: 1,
  model_version: 'goldai_xgboost_mtf_s1',
  model_type: 'xgboost',
  feature_scope: 'MTF',
  approval_status: 'PENDING_REVIEW',
  is_active: false,
  metrics: { test: { f1_macro: 0.62, expectancy_r: 0.18, brier_multiclass: 0.41 } },
}

const DEFAULT_RUN = {
  run_id: 1,
  symbol_id: 1,
  strategy_name: 'rule_based_ema_rsi',
  initial_balance: 10000,
  final_balance: 10120,
  metrics: {
    trade_count: 1,
    win_rate: 1.0,
    net_pnl: 120.0,
    net_return_pct: 1.2,
    profit_factor: 2.0,
    expectancy: 120.0,
    max_drawdown_abs: 0.0,
    max_drawdown_pct: 0.0,
    total_costs: 4.5,
  },
  limitations: { execution_granularity: 'M15_CANDLE_OHLC' },
  equity_curve: [{ timestamp_utc: '2026-01-01T00:00:00', equity: 10120, drawdown_pct: 0 }],
}

beforeEach(() => {
  vi.clearAllMocks()
  api.getApiHealth.mockResolvedValue({ status: 'ok', app_name: 'GoldAI', version: '1.4.0' })
  api.getDatabaseHealth.mockResolvedValue({
    status: 'ok',
    database: 'connected',
    database_name: 'GoldAI_DB',
  })
  api.getMt5Status.mockResolvedValue({ connected: true, is_demo: true })
  api.getEmergencyStop.mockResolvedValue({
    active: false,
    reason: null,
    triggered_at_utc: null,
    auto_trading_enabled: false,
  })
  api.getSymbols.mockResolvedValue([{ symbol_id: 1, symbol_name: 'XAUUSD' }])
  api.getCandles.mockResolvedValue([
    {
      open_time_utc: '2026-01-01T00:00:00',
      open: 2600,
      high: 2605,
      low: 2598,
      close: 2603,
      spread_points: 20,
    },
  ])
  api.getMarketDataPatterns.mockResolvedValue({
    symbol_id: 1,
    timeframe: 'M15',
    order_blocks: [
      { direction: 'BUY', zone_low: 2598, zone_high: 2602, mitigated: false },
    ],
    breakers: [],
    fair_value_gaps: [],
    sweeps: [],
    structure_events: [],
    ote_zone: null,
  })
  api.getAnalysisSummary.mockResolvedValue({
    symbol_id: 1,
    mtf_trend_alignment: 2,
    timeframes: [
      {
        timeframe: 'M15',
        candle_count: 100,
        ema_9: 2601,
        ema_21: 2599,
        rsi_14: 58.2,
        atr_14: 4.2,
        trend_dir: 1,
        last_swing_high: 2610,
        last_swing_low: 2590,
      },
    ],
  })
  api.getImports.mockResolvedValue([])
  api.getQualityIssues.mockResolvedValue([])
  api.getTrainingSessions.mockResolvedValue([])
  api.getModels.mockResolvedValue([DEFAULT_MODEL])
  api.approveModel.mockResolvedValue({
    ...DEFAULT_MODEL,
    approval_status: 'APPROVED',
    is_active: true,
  })
  api.startTraining.mockResolvedValue({ status: 'accepted', message: 'Queued xgboost' })
  api.getBacktests.mockResolvedValue([DEFAULT_RUN])
  api.getBacktestDetail.mockResolvedValue(DEFAULT_RUN)
  api.getBacktestTrades.mockResolvedValue([])
  api.runBacktest.mockResolvedValue(DEFAULT_RUN)
  api.getRiskConfig.mockResolvedValue({
    max_risk_per_trade_pct: 0.0025,
    max_concurrent_positions: 1,
    max_trades_per_day: 20,
    daily_loss_cutoff_pct: 0.01,
    max_drawdown_cutoff_pct: 0.05,
    max_spread_points: 60,
    max_quote_age_seconds: 30,
    min_sl_points: 50,
    max_sl_points: 3000,
    min_tp_points: 50,
    max_entry_drift_atr: 0.35,
    max_spread_atr_ratio: 0.2,
    cooldown_minutes: 240,
    stop_loss_mandatory: true,
    take_profit_mandatory: true,
    martingale_enabled: false,
    grid_averaging_enabled: false,
    live_trading_enabled: false,
  })
  api.updateRiskConfig.mockImplementation(async (cfg) => cfg)
  api.resetRiskConfig.mockResolvedValue({
    max_risk_per_trade_pct: 0.0025,
    max_concurrent_positions: 1,
    max_trades_per_day: 20,
    daily_loss_cutoff_pct: 0.01,
    max_drawdown_cutoff_pct: 0.05,
    max_spread_points: 60,
    max_quote_age_seconds: 30,
    min_sl_points: 50,
    max_sl_points: 3000,
    min_tp_points: 50,
    max_entry_drift_atr: 0.35,
    max_spread_atr_ratio: 0.2,
    cooldown_minutes: 240,
    stop_loss_mandatory: true,
    take_profit_mandatory: true,
    martingale_enabled: false,
    grid_averaging_enabled: false,
    live_trading_enabled: false,
  })
  api.getRiskEvents.mockResolvedValue([])
  const sampleSignal = {
    signal_id: 10,
    symbol_id: 1,
    model_id: 1,
    model_version: 'goldai_xgboost_mtf_s1',
    decision_timeframe: 'M15',
    candle_open_time_utc: '2026-02-04T14:00:00',
    prediction_time_utc: '2026-02-04T14:15:02',
    reference_price: 2603.5,
    spread_points: 18,
    buy_probability: 0.64,
    sell_probability: 0.16,
    hold_probability: 0.2,
    final_signal: 'BUY',
    signal_status: 'GENERATED',
    risk_eligible: true,
    eligibility_note: 'ELIGIBLE',
  }
  api.getLatestSignal.mockResolvedValue(sampleSignal)
  api.getSignals.mockResolvedValue([sampleSignal])
  api.getSignalForwardReport.mockResolvedValue({
    symbol_id: 1,
    total_signals: 1,
    buy_count: 1,
    sell_count: 0,
    hold_count: 0,
    eligible_count: 1,
    ineligible_count: 0,
    eligibility_rate: 1.0,
    avg_buy_probability: 0.64,
    avg_sell_probability: 0.16,
    avg_hold_probability: 0.2,
    latest_signal_time_utc: '2026-02-04T14:15:02',
    latest_candle_age_minutes: 5.0,
    data_fresh: true,
    recent_error_count: 0,
  })
  api.getSignalMonitorStatus.mockResolvedValue({
    running: false,
    symbol_id: null,
    poll_interval_seconds: 60,
    last_run_utc: null,
    last_error: null,
    cycles_completed: 0,
  })
  api.evaluateSignal.mockResolvedValue({ created: true, signal: sampleSignal })
  api.startSignalMonitor.mockResolvedValue({ running: true, symbol_id: 1, poll_interval_seconds: 60, cycles_completed: 0 })
  api.stopSignalMonitor.mockResolvedValue({ running: false, symbol_id: 1, poll_interval_seconds: 60, cycles_completed: 1 })
  api.getSignalsSecondBrain.mockResolvedValue({
    mode: 'AI_ONLY',
    enabled: false,
    win_strategy_count: 5,
    best_expectancy_r: 0.58,
    matching_win_strategies: ['Backtest #44 goldai_xgboost_mtf_s81'],
  })
  api.setSignalsSecondBrain.mockResolvedValue({
    mode: 'BOTH',
    enabled: true,
    win_strategy_count: 5,
    best_expectancy_r: 0.58,
    matching_win_strategies: ['Backtest #44 goldai_xgboost_mtf_s81'],
  })
  api.getSignalsEngineMode.mockResolvedValue({
    mode: 'AI_ONLY',
    enabled: false,
    win_strategy_count: 5,
    best_expectancy_r: 0.58,
    matching_win_strategies: ['Backtest #44 goldai_xgboost_mtf_s81'],
  })
  api.setSignalsEngineMode.mockResolvedValue({
    mode: 'BOTH',
    enabled: true,
    win_strategy_count: 5,
    best_expectancy_r: 0.58,
    matching_win_strategies: ['Backtest #44 goldai_xgboost_mtf_s81'],
  })
  api.getDemoTradingStatus.mockResolvedValue({
    mt5_connected: true,
    is_demo: true,
    account_login: 900001,
    server_name: 'FakeBroker-Demo',
    balance: 10000,
    equity: 10000,
    open_positions_count: 1,
    auto_trading_enabled: false,
    emergency_stop_active: false,
    emergency_stop_reason: null,
  })
  api.setDemoAutoTrading.mockResolvedValue({
    mt5_connected: true,
    is_demo: true,
    account_login: 900001,
    balance: 10000,
    equity: 10000,
    auto_trading_enabled: true,
    second_brain_learning_enabled: false,
  })
  api.setDemoSecondBrain.mockResolvedValue({
    mt5_connected: true,
    is_demo: true,
    account_login: 900001,
    balance: 10000,
    equity: 10000,
    auto_trading_enabled: false,
    second_brain_learning_enabled: true,
    news_trading_mode: 'OFF',
  })
  api.setDemoNewsMode.mockResolvedValue({
    mt5_connected: true,
    is_demo: true,
    account_login: 900001,
    balance: 10000,
    equity: 10000,
    auto_trading_enabled: false,
    second_brain_learning_enabled: true,
    news_trading_mode: 'CONFLUENCE_ONLY',
  })
  api.getDemoOpenPositions.mockResolvedValue([
    {
      position_ticket: 7001,
      symbol_name: 'XAUUSD',
      direction: 'BUY',
      volume: 0.05,
      open_price: 2600.2,
      current_price: 2601.5,
      sl: 2595.2,
      tp: 2607.7,
      profit: 6.5,
    },
  ])
  api.closeDemoPosition.mockResolvedValue({ closed: true, position_ticket: 7001 })
  api.executeDemoSignal.mockResolvedValue({
    demo_trade_id: 1,
    execution_status: 'OPEN',
    mt5_position_ticket: 7001,
  })
  api.reconcileDemoPositions.mockResolvedValue({
    checked_trades: 1,
    reconciled_open: 1,
    reconciled_closed: 0,
    mismatches: 0,
  })
  api.getDemoTrades.mockResolvedValue([])
  api.getDemoPerformanceReport.mockResolvedValue({
    total_records: 1,
    open_count: 1,
    closed_count: 0,
    rejected_risk_count: 0,
    failed_execution_count: 0,
    win_rate: 0,
    realized_pnl_total: 0,
  })
  api.getBrainGraph.mockResolvedValue({
    nodes: [
      {
        brain_node_id: 1,
        title: 'London pullback',
        kind: 'TECHNIQUE',
        status: 'WIN',
        direction: 'LONG',
        timeframe: 'M15',
        session: 'London',
        rules_text: 'Buy first M15 pullback to EMA21 in London.',
        tags: ['ema', 'london'],
        source_type: 'BACKTEST',
        source_ref: 'backtest-1',
        trade_count: 240,
        win_rate: 0.52,
        expectancy_r: 0.31,
        profit_factor: 1.42,
        net_return_r: null,
        strength: 0.8,
        pos_x: null,
        pos_y: null,
        notes: null,
      },
      {
        brain_node_id: 2,
        title: 'GoldAI Core',
        kind: 'CONCEPT',
        status: 'ACTIVE',
        direction: 'BOTH',
        timeframe: 'M15',
        session: null,
        rules_text: null,
        tags: [],
        source_type: 'MANUAL',
        source_ref: 'goldai-core',
        trade_count: null,
        win_rate: null,
        expectancy_r: null,
        profit_factor: null,
        net_return_r: null,
        strength: 0.5,
        pos_x: null,
        pos_y: null,
        notes: null,
      },
    ],
    links: [
      {
        brain_link_id: 1,
        source_node_id: 1,
        target_node_id: 2,
        relation: 'TRADES_IN',
        weight: 1,
      },
    ],
    stats: { node_count: 2, link_count: 1, win_count: 1, candidate_count: 0, best_expectancy_r: 0.31 },
  })
  api.harvestBrainWins.mockResolvedValue({
    created_nodes: 0,
    updated_nodes: 1,
    created_links: 0,
    details: [],
  })
  api.updateBrainNode.mockResolvedValue({})
  api.getNewsBias.mockResolvedValue({
    symbol: 'XAUUSD',
    as_of_utc: '2026-12-12T12:00:00',
    bias: 'BUY',
    score: 0.42,
    confidence: 0.68,
    mode: 'HEADLINE_DRIVEN',
    aligned_pillars: 1,
    total_active_pillars: 1,
    pillars: [
      { pillar: 'macro_events', label: 'Macro Surprises', score: null, bias: 'NEUTRAL' },
      { pillar: 'fed_official', label: 'Federal Reserve', score: null, bias: 'NEUTRAL' },
      { pillar: 'headlines', label: 'Market & Gold Headlines', score: 0.42, bias: 'BUY' },
    ],
    next_high_impact_event: {
      title: 'FOMC Rate Decision',
      event_time_utc: '2027-01-27T19:00:00',
      minutes_until: 66614,
      currency: 'USD',
      impact: 'HIGH',
    },
    reasons: ['Cooler inflation lifts gold bias'],
  })
  api.getNewsEvents.mockResolvedValue([
    {
      news_event_id: 1,
      event_key: 'fomc-1',
      event_time_utc: '2027-01-27T19:00:00',
      currency: 'USD',
      title: 'FOMC Rate Decision',
      impact: 'HIGH',
      bias: 'NEUTRAL',
      source: 'fomc_csv',
    },
  ])
  api.getNewsHeadlines.mockResolvedValue([
    {
      headline_id: 1,
      url_hash: 'h1',
      published_at_utc: '2026-12-12T11:00:00',
      fetched_at_utc: '2026-12-12T11:05:00',
      title: 'Gold rallies as inflation cools',
      url: 'https://example.com/gold-rallies',
      source: 'fxstreet_news',
      relevance_score: 0.85,
      sentiment_score: 0.55,
      bias: 'BUY',
    },
  ])
  api.refreshNews.mockResolvedValue({
    events_created: 0,
    events_skipped: 48,
    headlines_created: 2,
    headlines_skipped: 45,
    headlines_scored: 2,
    sources: [{ source: 'fomc_csv', ok: true, fetched: 48, created: 0, skipped: 48 }],
  })
  api.scoreNewsHeadlines.mockResolvedValue({ scored_count: 1 })
  api.getNewsEventStudy.mockResolvedValue({
    studied_events: 70,
    timeframe: 'H1',
    seeded_nodes: 0,
    groups: [
      {
        title: 'US Initial Jobless Claims (FRED Weekly)',
        bias: 'BUY',
        event_count: 70,
        win_rate_4h: 0.5143,
        avg_return_4h_pct: 0.0154,
        expectancy_r_4h: 0.0309,
        profit_factor_4h: 1.0788,
      },
    ],
  })
})

describe('GoldAI Phase 7 Dashboard', () => {
  it('P7-TC-01: renders all 8 routes cleanly', async () => {
    const routes = [
      ['/', 'Dashboard Overview'],
      ['/market-analysis', 'Market Analysis'],
      ['/training', 'AI Training Center'],
      ['/backtesting', 'Backtesting'],
      ['/signals', 'Signals'],
      ['/news', 'News & Macro Bias'],
      ['/second-brain', 'Second Brain'],
      ['/demo-trading', 'Demo Trading & Risk Control'],
      ['/analytics', 'Analytics'],
      ['/settings', 'Settings'],
    ]

    for (const [path, heading] of routes) {
      const { unmount } = renderRoute(path)
      expect(await screen.findByRole('heading', { name: heading })).toBeInTheDocument()
      unmount()
    }
  })

  it('P7-TC-02: displays live telemetry and Emergency Stop alert banner when active', async () => {
    api.getEmergencyStop.mockResolvedValue({
      active: true,
      reason: 'Spread spike test',
      auto_trading_enabled: false,
    })
    renderRoute('/')
    expect(await screen.findByText(/API Online/i)).toBeInTheDocument()
    expect(await screen.findByText(/EMERGENCY STOP ACTIVE:/i)).toBeInTheDocument()
    expect(screen.getByText(/Spread spike test/i)).toBeInTheDocument()
  })

  it('P7-TC-03: submits training job and manually approves a pending model', async () => {
    renderRoute('/training')
    const startBtn = await screen.findByRole('button', { name: /Start Training/i })
    fireEvent.click(startBtn)
    await waitFor(() => expect(api.startTraining).toHaveBeenCalledTimes(1))

    const approveBtn = await screen.findByRole('button', { name: /Approve/i })
    fireEvent.click(approveBtn)
    await waitFor(() => expect(api.approveModel).toHaveBeenCalledWith(1))
  })

  it('P7-TC-04: runs backtest and displays candle-based simulation notice', async () => {
    renderRoute('/backtesting')
    expect(await screen.findByText(/M15_CANDLE_OHLC/i)).toBeInTheDocument()
    const runBtn = screen.getByRole('button', { name: /Run Backtest/i })
    fireEvent.click(runBtn)
    await waitFor(() => expect(api.runBacktest).toHaveBeenCalledTimes(1))
  })

  it('P9-TC-08: Demo Trading page manages Emergency Stop, auto-trading toggle, and explicit close', async () => {
    api.triggerEmergencyStop.mockResolvedValue({
      active: true,
      reason: 'Operator halt',
      auto_trading_enabled: false,
    })
    renderRoute('/demo-trading')

    expect(await screen.findByText(/#7001/i)).toBeInTheDocument()

    const confirmBox = screen.getByLabelText(/I confirm Demo-Account-Only execution/i)
    fireEvent.click(confirmBox)
    fireEvent.click(screen.getByRole('button', { name: /Enable Auto Demo Trading/i }))
    await waitFor(() =>
      expect(api.setDemoAutoTrading).toHaveBeenCalledWith({
        enabled: true,
        confirmDemoOnly: true,
      }),
    )

    fireEvent.click(screen.getByRole('button', { name: /Close Position/i }))
    await waitFor(() =>
      expect(api.closeDemoPosition).toHaveBeenCalledWith(
        7001,
        expect.objectContaining({ confirmClose: true }),
      ),
    )

    fireEvent.click(screen.getByRole('button', { name: /Execute Latest Eligible Signal \(Demo\)/i }))
    await waitFor(() => expect(api.executeDemoSignal).toHaveBeenCalledWith({ signal_id: 10 }))

    const reasonInput = screen.getByPlaceholderText(/Unusual spread spike/i)
    fireEvent.change(reasonInput, { target: { value: 'Operator halt' } })
    fireEvent.click(screen.getByRole('button', { name: /Activate Emergency Stop/i }))
    await waitFor(() => expect(api.triggerEmergencyStop).toHaveBeenCalledWith('Operator halt'))

    // Recording wins into the Second Brain is automatic — no Demo Trading
    // toggle exists anymore (the decider mode lives only on Signals).
    expect(screen.queryByLabelText(/Use Second Brain for auto trading experience/i)).not.toBeInTheDocument()
    expect(screen.queryByText(/Use Second Brain Memory/i)).not.toBeInTheDocument()

    const newsSelect = screen.getByLabelText(/News Trading Gate mode/i)
    fireEvent.change(newsSelect, { target: { value: 'CONFLUENCE_ONLY' } })
    await waitFor(() => expect(api.setDemoNewsMode).toHaveBeenCalledWith('CONFLUENCE_ONLY'))
  })

  it('P8-TC-06: Signals page displays live probabilities, eligibility, and evaluates M15 candle', async () => {
    api.getModels.mockResolvedValue([
      { ...DEFAULT_MODEL, approval_status: 'APPROVED', is_active: true },
    ])
    renderRoute('/signals')
    expect((await screen.findAllByText('goldai_xgboost_mtf_s1')).length).toBeGreaterThanOrEqual(1)
    expect(screen.getAllByText('BUY').length).toBeGreaterThanOrEqual(1)
    expect(screen.getByText('Risk Eligible')).toBeInTheDocument()

    const evalBtn = screen.getByRole('button', { name: /Evaluate Latest M15/i })
    fireEvent.click(evalBtn)
    await waitFor(() =>
      expect(api.evaluateSignal).toHaveBeenCalledWith({
        symbol_id: 1,
        buy_threshold: 0.4,
        sell_threshold: 0.4,
      }),
    )

    const bothModeBtn = screen.getByRole('radio', { name: /AI \+ Brain \(Both\)/i })
    fireEvent.click(bothModeBtn)
    await waitFor(() => expect(api.setSignalsEngineMode).toHaveBeenCalledWith('BOTH'))
  })

  it('P11-TC-01: Second Brain shows saved winner, inspector evidence, and harvest action', async () => {
    renderRoute('/second-brain')
    expect(await screen.findByRole('heading', { name: 'Second Brain' })).toBeInTheDocument()
    expect((await screen.findAllByText('London pullback')).length).toBeGreaterThanOrEqual(1)
    // Inspector defaults to the first WIN node and shows its evidence.
    expect(await screen.findByText(/Buy first M15 pullback/i)).toBeInTheDocument()
    expect(screen.getAllByText('0.31R').length).toBeGreaterThanOrEqual(1)

    fireEvent.click(screen.getByRole('button', { name: /Harvest winning strategies/i }))
    await waitFor(() => expect(api.harvestBrainWins).toHaveBeenCalledTimes(1))
  })

  it('P12-TC-01: News page renders bias snapshot, events, headlines, and refresh action', async () => {
    renderRoute('/news')
    expect(await screen.findByRole('heading', { name: 'News & Macro Bias' })).toBeInTheDocument()
    expect(await screen.findByText('Cooler inflation lifts gold bias')).toBeInTheDocument()
    expect(await screen.findByText('Gold rallies as inflation cools')).toBeInTheDocument()
    expect(
      (await screen.findAllByText('US Initial Jobless Claims (FRED Weekly)')).length,
    ).toBeGreaterThanOrEqual(1)

    fireEvent.click(screen.getByRole('button', { name: /Refresh News/i }))
    await waitFor(() => expect(api.refreshNews).toHaveBeenCalledWith(true))
  })

  it('P7-TC-07: Settings page updates Risk Config while keeping safety invariants locked', async () => {
    renderRoute('/settings')
    const spreadInput = await screen.findByLabelText(/Max Spread \(points\)/i)
    fireEvent.change(spreadInput, { target: { value: '45' } })
    fireEvent.click(screen.getByRole('button', { name: /Save Risk Limits/i }))

    await waitFor(() =>
      expect(api.updateRiskConfig).toHaveBeenCalledWith(
        expect.objectContaining({ max_spread_points: 45, live_trading_enabled: false }),
      ),
    )
    expect(screen.getByText(/Live Trading: Disabled/i)).toBeInTheDocument()
    expect(screen.getByText(/Martingale: Disabled/i)).toBeInTheDocument()

    // Reset-to-defaults button restores the normal settings.
    vi.spyOn(window, 'confirm').mockReturnValue(true)
    fireEvent.click(screen.getByRole('button', { name: /Reset to Defaults/i }))
    await waitFor(() => expect(api.resetRiskConfig).toHaveBeenCalled())
    await waitFor(() =>
      expect(screen.getByLabelText(/Max Spread \(points\)/i).value).toBe('60'),
    )
    expect(await screen.findByText(/Risk limits reset to normal defaults/i)).toBeInTheDocument()
  })
})

