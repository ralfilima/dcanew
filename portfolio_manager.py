"""
portfolio_manager.py - Gestao de Portfolio Profissional v2.0

Funcionalidades:
  - Stop Profit Global (fecha TUDO quando soma das 5 moedas atinge target)
  - Stop Loss Global de emergencia
  - Metricas avancadas (Sharpe, Profit Factor, Max Drawdown)
  - Historico de ciclos persistido em JSON
  - Integracao com Risk Manager
"""

import time
import json
import os
from typing import Dict, List, Optional, Tuple
from datetime import datetime

from dca_engine import DCAEngine
from binance_client import BinanceClientWrapper
from risk_manager import RiskManager
from config import (
    GLOBAL_TAKE_PROFIT_PCT, GLOBAL_TAKE_PROFIT_USDT,
    GLOBAL_STOP_LOSS_PCT, NUM_COINS, DATA_DIR,
)
from utils.logger import logger
from utils.helpers import format_pnl, format_pct


class PortfolioManager:
    """Gerencia o portfolio global com stop profit e metricas."""

    def __init__(self, dca: DCAEngine, client: BinanceClientWrapper, risk: RiskManager):
        self.dca = dca
        self.client = client
        self.risk = risk
        self.initial_balance = 0.0
        self.current_balance = 0.0
        self.session_start = time.time()
        self.total_realized_pnl = 0.0
        self.cycle_start_time = 0.0
        self.cycle_count = 0
        self.history: List[Dict] = []
        self.pnl_history: List[float] = []  # Para calcular Sharpe e Max DD
        self._history_file = os.path.join(DATA_DIR, "cycle_history.json")

        # Carregar historico anterior
        self._load_history()

    def initialize(self, balance: float):
        """Inicializa com saldo."""
        self.initial_balance = balance
        self.current_balance = balance
        self.cycle_start_time = time.time()
        self.risk.update_balance(balance)
        logger.info(f"Portfolio inicializado com {balance:.2f} USDT")

    def get_take_profit_target(self) -> float:
        if GLOBAL_TAKE_PROFIT_USDT > 0:
            return GLOBAL_TAKE_PROFIT_USDT
        return self.current_balance * GLOBAL_TAKE_PROFIT_PCT

    def get_stop_loss_limit(self) -> float:
        return -(self.current_balance * GLOBAL_STOP_LOSS_PCT)

    def check_global_take_profit(self) -> bool:
        global_pnl = self.dca.get_global_pnl()
        target = self.get_take_profit_target()
        return global_pnl >= target

    def check_global_stop_loss(self) -> bool:
        global_pnl = self.dca.get_global_pnl()
        limit = self.get_stop_loss_limit()
        return global_pnl <= limit

    def execute_global_take_profit(self) -> float:
        logger.info("=== STOP PROFIT GLOBAL ATINGIDO! Fechando todas as posicoes ===")
        pnl = self.dca.close_all(reason="GLOBAL_TAKE_PROFIT")
        self._record_cycle(pnl, "TAKE_PROFIT")
        return pnl

    def execute_global_stop_loss(self) -> float:
        logger.info("=== STOP LOSS GLOBAL ATINGIDO! Fechando todas as posicoes ===")
        pnl = self.dca.close_all(reason="GLOBAL_STOP_LOSS")
        self._record_cycle(pnl, "STOP_LOSS")
        return pnl

    def close_profitable_individual(self, min_profit_pct: float = 1.0) -> List[Tuple[str, float]]:
        """Fecha moedas individuais que estao no lucro acima de min_profit_pct."""
        closed = []
        for symbol, pos in list(self.dca.positions.items()):
            if pos.is_profitable() and pos.unrealized_pnl_pct >= min_profit_pct:
                pnl = self.dca.close_position(symbol, reason="INDIVIDUAL_PROFIT")
                if pnl is not None:
                    closed.append((symbol, pnl))
                    self.total_realized_pnl += pnl
                    self.risk.record_trade(pnl)
        return closed

    def _record_cycle(self, pnl: float, reason: str):
        """Registra um ciclo completo."""
        self.total_realized_pnl += pnl
        self.cycle_count += 1
        self.pnl_history.append(pnl)
        duration = time.time() - self.cycle_start_time

        # Atualizar saldo
        balance = self.client.get_balance_safe()
        if balance > 0:
            self.current_balance = balance
        else:
            self.current_balance = self.initial_balance + self.total_realized_pnl

        self.risk.update_balance(self.current_balance)
        self.risk.record_trade(pnl)

        entry = {
            "cycle": self.cycle_count,
            "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "pnl": round(pnl, 4),
            "reason": reason,
            "duration_min": round(duration / 60, 1),
            "balance_after": round(self.current_balance, 2),
        }
        self.history.append(entry)

        logger.info(
            f"Ciclo #{self.cycle_count} encerrado ({reason}): "
            f"P&L = {format_pnl(pnl)} USDT | "
            f"Duracao: {duration/60:.1f} min | "
            f"Saldo: {self.current_balance:.2f} USDT"
        )

        self.cycle_start_time = time.time()
        self._save_history()

    def _save_history(self):
        """Salva historico em JSON."""
        try:
            with open(self._history_file, "w") as f:
                json.dump(self.history[-100:], f, indent=2)
        except Exception:
            pass

    def _load_history(self):
        """Carrega historico anterior."""
        try:
            if os.path.exists(self._history_file):
                with open(self._history_file, "r") as f:
                    self.history = json.load(f)
                    self.pnl_history = [h.get("pnl", 0) for h in self.history]
        except Exception:
            pass

    # ============================================
    # METRICAS AVANCADAS
    # ============================================

    def get_profit_factor(self) -> float:
        """Profit Factor = soma lucros / soma perdas."""
        gains = sum(p for p in self.pnl_history if p > 0)
        losses = abs(sum(p for p in self.pnl_history if p < 0))
        if losses == 0:
            return float("inf") if gains > 0 else 0
        return gains / losses

    def get_max_drawdown(self) -> float:
        """Max Drawdown em USDT."""
        if not self.pnl_history:
            return 0
        cumulative = 0
        peak = 0
        max_dd = 0
        for pnl in self.pnl_history:
            cumulative += pnl
            if cumulative > peak:
                peak = cumulative
            dd = peak - cumulative
            if dd > max_dd:
                max_dd = dd
        return max_dd

    def get_avg_cycle_duration(self) -> float:
        """Duracao media dos ciclos em minutos."""
        durations = [h.get("duration_min", 0) for h in self.history if h.get("duration_min", 0) > 0]
        if not durations:
            return 0
        return sum(durations) / len(durations)

    # ============================================
    # STATS
    # ============================================

    def get_session_stats(self) -> Dict:
        global_pnl = self.dca.get_global_pnl()
        target = self.get_take_profit_target()
        stop = self.get_stop_loss_limit()
        duration = time.time() - self.session_start
        risk_stats = self.risk.get_stats()

        return {
            "saldo_inicial": self.initial_balance,
            "saldo_atual": self.current_balance,
            "pnl_realizado": self.total_realized_pnl,
            "pnl_nao_realizado": global_pnl,
            "pnl_total": self.total_realized_pnl + global_pnl,
            "target_tp": target,
            "limite_sl": stop,
            "progresso_tp": (global_pnl / target * 100) if target > 0 else 0,
            "ciclos": self.cycle_count,
            "trades_total": risk_stats["total_trades"],
            "trades_win": risk_stats["winning_trades"],
            "trades_loss": risk_stats["losing_trades"],
            "win_rate": risk_stats["win_rate"],
            "profit_factor": self.get_profit_factor(),
            "max_drawdown": self.get_max_drawdown(),
            "avg_cycle_min": self.get_avg_cycle_duration(),
            "duracao_min": duration / 60,
            "posicoes_ativas": self.dca.count_active(),
            "posicoes_lucro": self.dca.count_profitable(),
            "posicoes_prejuizo": self.dca.count_negative(),
            "daily_dd_pct": risk_stats["daily_dd_pct"],
            "consecutive_losses": risk_stats["consecutive_losses"],
            "is_paused": risk_stats["is_paused"],
            "pause_reason": risk_stats["pause_reason"],
            "pause_remaining": risk_stats["pause_remaining"],
            "historico": self.history[-10:],
        }

    def needs_new_coins(self) -> int:
        active = self.dca.count_active()
        return max(0, NUM_COINS - active)

    def get_portfolio_summary(self) -> List[Dict]:
        return self.dca.get_all_summaries()
