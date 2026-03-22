"""
telegram_notifier.py - Notificacoes Telegram v2.0

Envia alertas de:
  - Entrada/Saida de posicoes
  - DCA executado
  - Stop Profit/Loss Global
  - Resumo de ciclo
"""

import os
import time
import requests
from typing import Optional
from config import TELEGRAM_BOT_TOKEN as TELEGRAM_TOKEN, TELEGRAM_CHAT_ID
from utils.logger import logger


class TelegramNotifier:
    """Envia notificacoes via Telegram."""

    def __init__(self):
        self.token = TELEGRAM_TOKEN
        self.chat_id = TELEGRAM_CHAT_ID
        self.enabled = bool(self.token and self.chat_id)
        self.base_url = f"https://api.telegram.org/bot{self.token}" if self.token else ""
        self._last_send = 0
        self._min_interval = 1.0  # Min 1s entre mensagens

    def send(self, text: str, parse_mode: str = "HTML") -> bool:
        """Envia mensagem."""
        if not self.enabled:
            return False

        # Rate limit
        now = time.time()
        if now - self._last_send < self._min_interval:
            time.sleep(self._min_interval - (now - self._last_send))

        try:
            resp = requests.post(
                f"{self.base_url}/sendMessage",
                json={
                    "chat_id": self.chat_id,
                    "text": text,
                    "parse_mode": parse_mode,
                    "disable_web_page_preview": True,
                },
                timeout=10,
            )
            self._last_send = time.time()
            return resp.status_code == 200
        except Exception as e:
            logger.debug(f"Telegram erro: {e}")
            return False

    def notify_entry(self, symbol: str, direction: str, price: float,
                     quantity: float, capital: float, score: float):
        self.send(
            f"<b>ENTRADA {direction}</b> {symbol}\n"
            f"Preco: {price:.4f}\n"
            f"Qtd: {quantity:.4f}\n"
            f"Capital: {capital:.2f} USDT\n"
            f"Score: {score:.0f}"
        )

    def notify_dca(self, symbol: str, dca_num: int, price: float,
                   avg_price: float, drop_pct: float):
        self.send(
            f"<b>DCA #{dca_num}</b> {symbol}\n"
            f"Preco: {price:.4f}\n"
            f"Medio: {avg_price:.4f}\n"
            f"Queda: {drop_pct:.2f}%"
        )

    def notify_close(self, symbol: str, reason: str, pnl: float,
                     dca_count: int, duration_min: float):
        emoji = "+" if pnl > 0 else ""
        self.send(
            f"<b>FECHOU</b> {symbol} ({reason})\n"
            f"P&L: {emoji}{pnl:.4f} USDT\n"
            f"DCAs: {dca_count}\n"
            f"Duracao: {duration_min:.0f} min"
        )

    def notify_global_tp(self, pnl: float, cycle: int, balance: float):
        self.send(
            f"<b>STOP PROFIT GLOBAL</b>\n"
            f"Ciclo #{cycle}\n"
            f"P&L: +{pnl:.4f} USDT\n"
            f"Saldo: {balance:.2f} USDT"
        )

    def notify_global_sl(self, pnl: float, cycle: int, balance: float):
        self.send(
            f"<b>STOP LOSS GLOBAL</b>\n"
            f"Ciclo #{cycle}\n"
            f"P&L: {pnl:.4f} USDT\n"
            f"Saldo: {balance:.2f} USDT"
        )

    def notify_status(self, text: str):
        self.send(f"<b>STATUS</b>\n{text}")


# Singleton
notifier = TelegramNotifier()
