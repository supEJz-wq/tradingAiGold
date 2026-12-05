import { beforeEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { AppRoutes } from '../App'
import * as api from '../services/api'

vi.mock('lightweight-charts', () => ({
  ColorType: { Solid: 'solid' },
  createChart: () => ({
    addCandlestickSeries: () => ({ setData: vi.fn() }),
    timeScale: () => ({ fitContent: vi.fn() }),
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
  getImports: vi.fn(),
  getQualityIssues: vi.fn(),
  triggerMt5Sync: vi.fn(),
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
  getDemoTradingStatus: vi.fn(),
  setDemoAutoTrading: vi.fn(),
  executeDemoSignal: vi.fn(),
  getDemoOpenPositions: vi.fn(),
  closeDemoPosition: vi.fn(),
  reconcileDemoPositions: vi.fn(),
  getDemoTrades: vi.fn(),
  getDemoPerformanceReport: vi.fn(),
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
    daily_loss_cutoff_pct: 0.01,
    max_drawdown_cutoff_pct: 0.05,
    max_spread_points: 60,
    max_quote_age_seconds: 30,
    min_sl_points: 50,
    max_sl_points: 3000,
    min_tp_points: 50,
    stop_loss_mandatory: true,
    take_profit_mandatory: true,
    martingale_enabled: false,
    grid_averaging_enabled: false,
    live_trading_enabled: false,
  })
  api.updateRiskConfig.mockImplementation(async (cfg) => cfg)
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
})

describe('GoldAI Phase 7 Dashboard', () => {
  it('P7-TC-01: renders all 8 routes cleanly', async () => {
    const routes = [
      ['/', 'Dashboard Overview'],
      ['/market-analysis', 'Market Analysis'],
      ['/training', 'AI Training Center'],
      ['/backtesting', 'Backtesting'],
      ['/signals', 'Signals'],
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
    await waitFor(() => expect(api.evaluateSignal).toHaveBeenCalledWith({ symbol_id: 1 }))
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
  })
})

