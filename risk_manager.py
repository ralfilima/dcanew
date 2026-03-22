"""
risk_manager.py - Gestao de Risco Profissional v2.0

Funcionalidades:
  - Position sizing baseado em ATR (risco fixo por trade)
  - Drawdown diario e total com limites
  - Circuit breaker por perdas consecutivas
  - Validacao de exposicao maxima
  - Cap de nocional por posicao
"""

import time
from typing import Dict, Optional
from datetime import datetime, date

from config import (
    RISK_PER_TRADE_PCT, LEVERAGE, MAX_EXPOSURE_PCT,
    DAILY_DRAWDOWN_LIMIT_PCT, GLOBAL_DRAWDOWN_LIMIT_PCT,
    MAX_CONSECUTIVE_LOSSES, PAUSE_AFTER_LOSSES_MIN,
    SL_ATR_MULT, TP_ATR_MULT, CAPITAL_PER_COIN_PCT,
)
from utils.logger import logger


class RiskManager:
    """Gerencia risco do portfolio."""

    def __init__(self, initial_balance: float):
        self.initial_balance = initial_balance
        self.current_balance = initial_balance
        self.daily_start_balance = initial_balance
        self.daily_start_date = date.today()

        # Contadores
        self.consecutive_losses = 0
        self.total_trades = 0
        self.winning_trades = 0
        self.losing_trades = 0
        self.total_pnl = 0.0
        self.daily_pnl = 0.0

        # Pausa
        self.paused_until = 0.0
        self.pause_reason = ""

    def update_balance(self, balance: float):
        """Atualiza saldo atual."""
        self.current_balance = balance
        # Reset diario
        today = date.today()
        if today != self.daily_start_date:
            self.daily_start_balance = balance
            self.daily_start_date = today
            self.daily_pnl = 0.0
            logger.info(f"Reset diario: saldo base = {balance:.2f} USDT")

    def record_trade(self, pnl: float):
        """Registra resultado de um trade."""
        self.total_trades += 1
        self.total_pnl += pnl
        self.daily_pnl += pnl

        if pnl > 0:
            self.winning_trades += 1
            self.consecutive_losses = 0
        else:
            self.losing_trades += 1
            self.consecutive_losses += 1

        # Verificar circuit breaker
        if self.consecutive_losses >= MAX_CONSECUTIVE_LOSSES:
            self._activate_pause(
                f"{self.consecutive_losses} perdas consecutivas",
                PAUSE_AFTER_LOSSES_MIN * 60
            )

    def calculate_position_size(self, balance: float, atr: float, price: float) -> Dict:
        """
        Calcula tamanho da posicao baseado em risco fixo por ATR.

        Logica:
          - Risco por trade = 1% do capital
          - SL = 1x ATR
          - Quantidade = risco / (SL_ATR_MULT * ATR)
          - Nocional = quantidade * preco
          - Cap: nocional nao pode exceder CAPITAL_PER_COIN_PCT * balance * LEVERAGE
        """
        if atr <= 0 or price <= 0 or balance <= 0:
            return {"quantity": 0, "notional": 0, "risk_usdt": 0, "reason": "dados invalidos"}

        # Risco em USDT
        risk_usdt = balance * RISK_PER_TRADE_PCT

        # SL distance em preco
        sl_distance = atr * SL_ATR_MULT

        # Quantidade baseada no risco
        quantity = risk_usdt / sl_distance

        # Nocional
        notional = quantity * price

        # Cap de nocional: max CAPITAL_PER_COIN_PCT * balance * LEVERAGE
        max_notional = balance * CAPITAL_PER_COIN_PCT * LEVERAGE
        if notional > max_notional:
            notional = max_notional
            quantity = notional / price

        # Cap de exposicao total
        max_total_notional = balance * MAX_EXPOSURE_PCT * LEVERAGE
        if notional > max_total_notional:
            notional = max_total_notional
            quantity = notional / price

        # Garantir nocional minimo
        if notional < 5.0:
            return {"quantity": 0, "notional": 0, "risk_usdt": 0, "reason": "nocional muito baixo"}

        return {
            "quantity": quantity,
            "notional": notional,
            "risk_usdt": risk_usdt,
            "sl_distance": sl_distance,
            "tp_distance": atr * TP_ATR_MULT,
            "capital_allocated": notional / LEVERAGE,
            "reason": "ok",
        }

    def can_open_position(self, current_exposure: float = 0) -> Dict:
        """
        Verifica se pode abrir nova posicao.
        Retorna dict com 'allowed' (bool) e 'reason' (str).
        """
        # Verificar pausa
        if self.is_paused():
            remaining = int(self.paused_until - time.time())
            return {
                "allowed": False,
                "reason": f"Pausado: {self.pause_reason} ({remaining}s restantes)"
            }

        # Verificar drawdown diario
        if self.daily_start_balance > 0:
            daily_dd = self.daily_pnl / self.daily_start_balance
            if daily_dd <= -DAILY_DRAWDOWN_LIMIT_PCT:
                self._activate_pause("Drawdown diario atingido", 1800)
                return {
                    "allowed": False,
                    "reason": f"Drawdown diario {daily_dd*100:.1f}% >= limite {DAILY_DRAWDOWN_LIMIT_PCT*100:.0f}%"
                }

        # Verificar drawdown global
        if self.initial_balance > 0:
            global_dd = self.total_pnl / self.initial_balance
            if global_dd <= -GLOBAL_DRAWDOWN_LIMIT_PCT:
                return {
                    "allowed": False,
                    "reason": f"Drawdown global {global_dd*100:.1f}% >= limite {GLOBAL_DRAWDOWN_LIMIT_PCT*100:.0f}%"
                }

        # Verificar exposicao maxima
        max_exposure = self.current_balance * MAX_EXPOSURE_PCT * LEVERAGE
        if current_exposure >= max_exposure:
            return {
                "allowed": False,
                "reason": f"Exposicao maxima atingida: {current_exposure:.0f} >= {max_exposure:.0f}"
            }

        return {"allowed": True, "reason": "ok"}

    def is_paused(self) -> bool:
        """Verifica se o bot esta pausado."""
        if time.time() >= self.paused_until:
            if self.pause_reason:
                logger.info(f"Pausa encerrada: {self.pause_reason}")
                self.pause_reason = ""
                self.consecutive_losses = 0
            return False
        return True

    def _activate_pause(self, reason: str, duration_seconds: float):
        """Ativa pausa no bot."""
        self.paused_until = time.time() + duration_seconds
        self.pause_reason = reason
        logger.warning(f"PAUSA ATIVADA: {reason} ({duration_seconds/60:.0f} min)")

    def get_stats(self) -> Dict:
        """Retorna estatisticas de risco."""
        win_rate = (self.winning_trades / self.total_trades * 100) if self.total_trades > 0 else 0
        daily_dd_pct = (self.daily_pnl / self.daily_start_balance * 100) if self.daily_start_balance > 0 else 0
        global_dd_pct = (self.total_pnl / self.initial_balance * 100) if self.initial_balance > 0 else 0

        return {
            "total_trades": self.total_trades,
            "winning_trades": self.winning_trades,
            "losing_trades": self.losing_trades,
            "win_rate": win_rate,
            "consecutive_losses": self.consecutive_losses,
            "total_pnl": self.total_pnl,
            "daily_pnl": self.daily_pnl,
            "daily_dd_pct": daily_dd_pct,
            "global_dd_pct": global_dd_pct,
            "is_paused": self.is_paused(),
            "pause_reason": self.pause_reason,
            "pause_remaining": max(0, int(self.paused_until - time.time())),
        }
