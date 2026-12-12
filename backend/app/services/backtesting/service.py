import json
from dataclasses import asdict
from datetime import datetime
from decimal import Decimal
from typing import Any

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from ai.features.pipeline import build_multi_timeframe_features
from ai.registry.artifact_store import load_model_bundle
from app.models.ai import AIModel
from app.models.backtesting import BacktestRun, BacktestTrade
from app.models.market_data import TradingSymbol
from app.schemas.backtesting import BacktestRunRequest, CostSensitivityRequest
from app.services.analysis.service import TIMEFRAMES, AnalysisService
from trading.backtesting.engine import BacktestEngine
from trading.backtesting.models import (
    BacktestConfig,
    BacktestReport,
    SymbolContractSpec,
)
from trading.backtesting.sensitivity import (
    compare_backtest_runs,
    run_cost_sensitivity,
)
from trading.strategies.base import (
    ModelBundleStrategy,
    RuleBasedStrategy,
    Strategy,
)


def _dec(value: float, places: int) -> Decimal:
    return Decimal(f"{value:.{places}f}")


class BacktestService:
    """Loads market data/models, executes isolated backtests, and persists reports."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def _load_symbol_spec(self, symbol_id: int) -> SymbolContractSpec:
        sym = self.db.scalar(select(TradingSymbol).where(TradingSymbol.SymbolID == symbol_id))
        if sym is None:
            raise LookupError(f"TradingSymbol {symbol_id} not found.")
        return SymbolContractSpec(
            symbol_name=sym.SymbolName,
            contract_size=float(sym.ContractSize),
            point_size=float(sym.PointSize),
            min_lot=float(sym.MinLot),
            max_lot=float(sym.MaxLot),
            lot_step=float(sym.LotStep),
        )

    def _load_feature_df(
        self,
        symbol_id: int,
        start_utc: datetime | None,
        end_utc: datetime | None,
    ) -> pd.DataFrame:
        analysis = AnalysisService(db=self.db)
        candles_by_tf = {
            tf: analysis.load_candles_df(symbol_id=symbol_id, timeframe=tf, limit=15000)
            for tf in TIMEFRAMES
        }
        mtf_df = build_multi_timeframe_features(candles_by_tf)
        if mtf_df.empty:
            raise ValueError(f"No M15 candles available for symbol_id={symbol_id}.")

        if start_utc is not None:
            mtf_df = pd.DataFrame(mtf_df.loc[mtf_df["open_time_utc"] >= start_utc])
        if end_utc is not None:
            mtf_df = pd.DataFrame(mtf_df.loc[mtf_df["open_time_utc"] <= end_utc])
        mtf_df = mtf_df.reset_index(drop=True)
        if mtf_df.empty:
            raise ValueError("No candles remain in the requested backtest date window.")
        return mtf_df

    def _resolve_strategy(self, req: BacktestRunRequest) -> tuple[Strategy, int | None]:
        if req.strategy_type == "rule_based":
            return RuleBasedStrategy(), None

        if req.model_id is None:
            raise ValueError("model_id is required when strategy_type='model'.")
        model_row = self.db.scalar(select(AIModel).where(AIModel.ModelID == req.model_id))
        if model_row is None:
            raise LookupError(f"AIModel {req.model_id} not found.")

        bundle = load_model_bundle(model_row.ArtifactPath)
        # Only override bundle-swept thresholds when the caller set them.
        explicit = req.model_fields_set
        strategy = ModelBundleStrategy(
            bundle=bundle,
            buy_threshold=req.buy_threshold if "buy_threshold" in explicit else None,
            sell_threshold=req.sell_threshold if "sell_threshold" in explicit else None,
            name=model_row.ModelVersion,
        )
        return strategy, model_row.ModelID

    @staticmethod
    def _build_config(req: BacktestRunRequest, strategy: Strategy | None = None) -> BacktestConfig:
        bundle_strategy = strategy if isinstance(strategy, ModelBundleStrategy) else None
        return BacktestConfig(
            initial_balance=req.initial_balance,
            risk_per_trade_pct=req.risk_per_trade_pct,
            sl_atr_mult=req.sl_atr_mult,
            tp_atr_mult=req.tp_atr_mult,
            max_holding_bars=req.max_holding_bars,
            default_spread_points=req.default_spread_points,
            slippage_points=req.slippage_points,
            commission_per_lot=req.commission_per_lot,
            buy_threshold=(
                req.buy_threshold
                if req.buy_threshold is not None
                else (bundle_strategy.buy_threshold if bundle_strategy else 0.60)
            ),
            sell_threshold=(
                req.sell_threshold
                if req.sell_threshold is not None
                else (bundle_strategy.sell_threshold if bundle_strategy else 0.60)
            ),
            trailing_stop_r=req.trailing_stop_r,
            cooldown_bars=req.cooldown_bars,
        )

    def run_backtest(self, req: BacktestRunRequest) -> tuple[BacktestRun, BacktestReport]:
        spec = self._load_symbol_spec(req.symbol_id)
        feature_df = self._load_feature_df(req.symbol_id, req.start_utc, req.end_utc)
        strategy, model_id = self._resolve_strategy(req)
        config = self._build_config(req, strategy)

        report = BacktestEngine(spec=spec, config=config).run(feature_df, strategy)

        config_payload = {**report.config, "limitations": report.limitations}
        equity_payload = [
            {
                "timestamp_utc": pt.timestamp_utc.isoformat(),
                "equity": pt.equity,
                "drawdown_pct": pt.drawdown_pct,
            }
            for pt in report.equity_curve
        ]

        run_row = BacktestRun(
            SymbolID=req.symbol_id,
            ModelID=model_id,
            StrategyName=report.strategy_name,
            DatasetVersion=req.dataset_version,
            StartUTC=report.start_utc,
            EndUTC=report.end_utc,
            InitialBalance=_dec(report.initial_balance, 2),
            FinalBalance=_dec(report.final_balance, 2),
            ConfigJSON=json.dumps(config_payload),
            MetricsJSON=json.dumps(report.metrics),
            EquityCurveJSON=json.dumps(equity_payload),
            Status="COMPLETED",
        )
        self.db.add(run_row)
        self.db.flush()

        for trade in report.trades:
            self.db.add(
                BacktestTrade(
                    RunID=run_row.RunID,
                    Direction=trade.direction,
                    SignalTimeUTC=trade.signal_time_utc,
                    EntryTimeUTC=trade.entry_time_utc,
                    ExitTimeUTC=trade.exit_time_utc,
                    EntryPrice=_dec(trade.entry_price, 5),
                    ExitPrice=_dec(trade.exit_price, 5),
                    StopLossPrice=_dec(trade.stop_loss_price, 5),
                    TakeProfitPrice=_dec(trade.take_profit_price, 5),
                    LotSize=_dec(trade.lot_size, 4),
                    SpreadCost=_dec(trade.spread_cost, 4),
                    SlippageCost=_dec(trade.slippage_cost, 4),
                    CommissionCost=_dec(trade.commission_cost, 4),
                    GrossPnL=_dec(trade.gross_pnl, 4),
                    NetPnL=_dec(trade.net_pnl, 4),
                    ExitReason=trade.exit_reason,
                )
            )

        self.db.commit()
        return run_row, report

    def run_sensitivity(self, req: CostSensitivityRequest) -> dict[str, Any]:
        spec = self._load_symbol_spec(req.symbol_id)
        feature_df = self._load_feature_df(req.symbol_id, req.start_utc, req.end_utc)
        strategy, _ = self._resolve_strategy(req)
        base_config = self._build_config(req, strategy)

        scenarios = run_cost_sensitivity(
            feature_df=feature_df,
            strategy=strategy,
            spec=spec,
            base_config=base_config,
            multipliers=tuple(req.multipliers),
        )
        return {
            "symbol_id": req.symbol_id,
            "strategy_name": strategy.name,
            "limitations": {
                "execution_granularity": "M15_CANDLE_OHLC",
                "entry_timing": "next_bar_open",
                "intrabar_ambiguity_policy": "conservative_stop_loss_first",
                "tick_data_used": False,
                "base_config": asdict(base_config),
            },
            "scenarios": scenarios,
        }

    def list_runs(self, limit: int = 50) -> list[BacktestRun]:
        return list(
            self.db.scalars(
                select(BacktestRun).order_by(BacktestRun.CreatedAtUTC.desc()).limit(limit)
            ).all()
        )

    def get_run(self, run_id: int) -> BacktestRun:
        row = self.db.scalar(select(BacktestRun).where(BacktestRun.RunID == run_id))
        if row is None:
            raise LookupError(f"BacktestRun {run_id} not found.")
        return row

    def list_trades(self, run_id: int, limit: int = 1000) -> list[BacktestTrade]:
        self.get_run(run_id)
        return list(
            self.db.scalars(
                select(BacktestTrade)
                .where(BacktestTrade.RunID == run_id)
                .order_by(BacktestTrade.EntryTimeUTC.asc())
                .limit(limit)
            ).all()
        )

    def compare_runs(self, run_ids: list[int]) -> list[dict[str, Any]]:
        rows = list(
            self.db.scalars(
                select(BacktestRun)
                .where(BacktestRun.RunID.in_(run_ids))
                .order_by(BacktestRun.RunID.asc())
            ).all()
        )
        payloads = [
            {
                "run_id": r.RunID,
                "strategy_name": r.StrategyName,
                "model_id": r.ModelID,
                "start_utc": r.StartUTC.isoformat(),
                "end_utc": r.EndUTC.isoformat(),
                "initial_balance": float(r.InitialBalance),
                "final_balance": float(r.FinalBalance),
                "metrics": json.loads(r.MetricsJSON),
            }
            for r in rows
        ]
        return compare_backtest_runs(payloads)
