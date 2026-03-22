"""
strategy_engine.py - Strategy Engine Profissional v2.0

Estrategia: EMA 9/21 + RSI + Bollinger Bands + ATR + Volume (15m)

Sinais LONG:
  1. EMA 9 > EMA 21 (tendencia de alta)
  2. RSI > 40 (nao sobrevendido extremo)
  3. Preco acima da banda media de Bollinger (momentum)
  4. Volume > media de 20 periodos (interesse do mercado)
  5. ATR entre 0.5% e 2.0% (volatilidade saudavel)

Sinais SHORT:
  1. EMA 9 < EMA 21 (tendencia de baixa)
  2. RSI < 60 (nao sobrecomprado extremo)
  3. Preco abaixo da banda media de Bollinger
  4. Volume > media de 20 periodos
  5. ATR entre 0.5% e 2.0%

Saidas baseadas em ATR:
  - TP = 2.0 x ATR
  - SL = 1.0 x ATR
  - Trailing: ativa apos lucro > 1.0 x ATR, distancia 0.5 x ATR
"""

import time
import numpy as np
import pandas as pd
from typing import Dict, List, Optional, Tuple

from binance_client import BinanceClientWrapper
from config import (
    TIMEFRAME, TIMEFRAME_TREND, TOP_CANDIDATES,
    EMA_FAST, EMA_SLOW, RSI_PERIOD, RSI_LONG_MIN, RSI_SHORT_MAX,
    BB_PERIOD, BB_STD, ATR_PERIOD, VOL_MA_PERIOD,
    MIN_ATR_PCT, MAX_ATR_PCT, MIN_VOLUME_24H, MIN_PRICE,
    TP_ATR_MULT, SL_ATR_MULT,
    TRAILING_ACTIVATION_ATR, TRAILING_DISTANCE_ATR,
    NUM_COINS,
)
from utils.logger import logger


# ============================================
# INDICADORES TECNICOS
# ============================================

def calc_ema(series: pd.Series, period: int) -> pd.Series:
    """Exponential Moving Average."""
    return series.ewm(span=period, adjust=False).mean()


def calc_rsi(series: pd.Series, period: int = 14) -> pd.Series:
    """Relative Strength Index."""
    delta = series.diff()
    gain = delta.where(delta > 0, 0.0)
    loss = (-delta).where(delta < 0, 0.0)
    avg_gain = gain.ewm(com=period - 1, min_periods=period).mean()
    avg_loss = loss.ewm(com=period - 1, min_periods=period).mean()
    rs = avg_gain / avg_loss.replace(0, 1e-10)
    return 100 - (100 / (1 + rs))


def calc_bollinger(series: pd.Series, period: int = 20, std: float = 2.0) -> Tuple[pd.Series, pd.Series, pd.Series]:
    """Bollinger Bands. Retorna (upper, middle, lower)."""
    middle = series.rolling(window=period).mean()
    rolling_std = series.rolling(window=period).std()
    upper = middle + (rolling_std * std)
    lower = middle - (rolling_std * std)
    return upper, middle, lower


def calc_atr(high: pd.Series, low: pd.Series, close: pd.Series, period: int = 14) -> pd.Series:
    """Average True Range."""
    tr1 = high - low
    tr2 = (high - close.shift(1)).abs()
    tr3 = (low - close.shift(1)).abs()
    tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
    return tr.rolling(window=period).mean()


def calc_volume_ma(volume: pd.Series, period: int = 20) -> pd.Series:
    """Media movel de volume."""
    return volume.rolling(window=period).mean()


def _scalar(val) -> float:
    """Converte qualquer valor numpy/pandas para float nativo Python."""
    try:
        f = float(val)
        if np.isnan(f) or np.isinf(f):
            return 0.0
        return f
    except (TypeError, ValueError):
        return 0.0


# ============================================
# ANALISE DE ATIVO
# ============================================

def build_dataframe(klines: List) -> pd.DataFrame:
    """Converte klines da Binance em DataFrame com indicadores."""
    df = pd.DataFrame(klines, columns=[
        "open_time", "open", "high", "low", "close", "volume",
        "close_time", "quote_volume", "trades", "taker_buy_base",
        "taker_buy_quote", "ignore"
    ])
    for col in ["open", "high", "low", "close", "volume", "quote_volume"]:
        df[col] = pd.to_numeric(df[col], errors="coerce")

    # Indicadores
    df["ema_fast"] = calc_ema(df["close"], EMA_FAST)
    df["ema_slow"] = calc_ema(df["close"], EMA_SLOW)
    df["rsi"] = calc_rsi(df["close"], RSI_PERIOD)
    df["bb_upper"], df["bb_middle"], df["bb_lower"] = calc_bollinger(df["close"], BB_PERIOD, BB_STD)
    df["atr"] = calc_atr(df["high"], df["low"], df["close"], ATR_PERIOD)
    df["vol_ma"] = calc_volume_ma(df["volume"], VOL_MA_PERIOD)
    df["atr_pct"] = df["atr"] / df["close"]

    return df


def analyze_asset(client: BinanceClientWrapper, symbol: str) -> Optional[Dict]:
    """
    Analisa um ativo e retorna sinal de entrada se houver.
    Retorna None se nao houver sinal.
    """
    try:
        klines = client.get_klines(symbol, interval=TIMEFRAME, limit=100)
        df = build_dataframe(klines)

        if len(df) < 50:
            return None

        # Pegar ultimo candle completo (penultimo, pois o ultimo esta em formacao)
        last = df.iloc[-2]

        close = _scalar(last["close"])
        ema_f = _scalar(last["ema_fast"])
        ema_s = _scalar(last["ema_slow"])
        rsi = _scalar(last["rsi"])
        bb_upper = _scalar(last["bb_upper"])
        bb_middle = _scalar(last["bb_middle"])
        bb_lower = _scalar(last["bb_lower"])
        atr = _scalar(last["atr"])
        atr_pct = _scalar(last["atr_pct"])
        vol = _scalar(last["volume"])
        vol_ma = _scalar(last["vol_ma"])

        # Validacoes basicas
        if close <= 0 or atr <= 0 or ema_f <= 0 or ema_s <= 0:
            return None

        # Filtro de ATR (volatilidade saudavel)
        if atr_pct < MIN_ATR_PCT or atr_pct > MAX_ATR_PCT:
            return None

        # Filtro de volume
        if vol_ma > 0 and vol < vol_ma * 0.5:
            return None  # Volume muito abaixo da media

        # Calcular score de qualidade (0-100)
        score = 0.0
        direction = None

        # === SINAL LONG ===
        if ema_f > ema_s and rsi > RSI_LONG_MIN and close > bb_middle:
            direction = "LONG"
            # Score baseado na forca do sinal
            ema_spread = (ema_f - ema_s) / ema_s * 100
            score += min(30, ema_spread * 10)  # EMA spread (max 30)
            score += min(20, (rsi - RSI_LONG_MIN) / 2)  # RSI (max 20)
            bb_pos = (close - bb_middle) / (bb_upper - bb_middle) if bb_upper != bb_middle else 0
            score += min(20, bb_pos * 20)  # BB position (max 20)
            vol_ratio = vol / vol_ma if vol_ma > 0 else 1
            score += min(20, vol_ratio * 10)  # Volume (max 20)
            score += min(10, atr_pct * 500)  # ATR (max 10)

        # === SINAL SHORT ===
        elif ema_f < ema_s and rsi < RSI_SHORT_MAX and close < bb_middle:
            direction = "SHORT"
            ema_spread = (ema_s - ema_f) / ema_s * 100
            score += min(30, ema_spread * 10)
            score += min(20, (RSI_SHORT_MAX - rsi) / 2)
            bb_pos = (bb_middle - close) / (bb_middle - bb_lower) if bb_middle != bb_lower else 0
            score += min(20, bb_pos * 20)
            vol_ratio = vol / vol_ma if vol_ma > 0 else 1
            score += min(20, vol_ratio * 10)
            score += min(10, atr_pct * 500)

        if direction is None:
            return None

        # Calcular SL/TP baseados em ATR
        if direction == "LONG":
            sl_price = close - (atr * SL_ATR_MULT)
            tp_price = close + (atr * TP_ATR_MULT)
        else:
            sl_price = close + (atr * SL_ATR_MULT)
            tp_price = close - (atr * TP_ATR_MULT)

        # Trailing params
        trailing_activation = atr * TRAILING_ACTIVATION_ATR
        trailing_distance = atr * TRAILING_DISTANCE_ATR

        return {
            "symbol": symbol,
            "direction": direction,
            "score": round(score, 1),
            "price": close,
            "atr": atr,
            "atr_pct": atr_pct,
            "rsi": rsi,
            "ema_fast": ema_f,
            "ema_slow": ema_s,
            "bb_middle": bb_middle,
            "volume_ratio": vol / vol_ma if vol_ma > 0 else 1,
            "sl_price": sl_price,
            "tp_price": tp_price,
            "sl_distance_pct": abs(close - sl_price) / close,
            "tp_distance_pct": abs(tp_price - close) / close,
            "trailing_activation": trailing_activation,
            "trailing_distance": trailing_distance,
        }

    except Exception as e:
        logger.debug(f"Erro ao analisar {symbol}: {e}")
        return None


# ============================================
# SELECAO DE MOEDAS
# ============================================

class StrategyEngine:
    """Seleciona as melhores moedas para operar."""

    def __init__(self, client: BinanceClientWrapper):
        self.client = client
        self._cooldowns: Dict[str, float] = {}  # symbol -> timestamp
        self._last_selection_time = 0

    def set_cooldown(self, symbol: str, seconds: float = 3600):
        """Define cooldown para um simbolo (evita re-entrada imediata)."""
        self._cooldowns[symbol] = time.time() + seconds

    def is_on_cooldown(self, symbol: str) -> bool:
        """Verifica se um simbolo esta em cooldown."""
        expire = self._cooldowns.get(symbol, 0)
        if time.time() > expire:
            self._cooldowns.pop(symbol, None)
            return False
        return True

    def get_tradeable_symbols(self) -> List[str]:
        """Retorna lista de simbolos USDT-M Futures com volume e preco minimos."""
        try:
            tickers = self.client.get_ticker_24h()
            symbols = []
            for t in tickers:
                sym = t.get("symbol", "")
                if not sym.endswith("USDT"):
                    continue
                vol_24h = float(t.get("quoteVolume", 0))
                price = float(t.get("lastPrice", 0))
                if vol_24h >= MIN_VOLUME_24H and price >= MIN_PRICE:
                    symbols.append({
                        "symbol": sym,
                        "volume": vol_24h,
                        "price": price,
                        "change_pct": float(t.get("priceChangePercent", 0)),
                    })
            # Ordenar por volume (top candidates)
            symbols.sort(key=lambda x: x["volume"], reverse=True)
            return [s["symbol"] for s in symbols[:TOP_CANDIDATES]]
        except Exception as e:
            logger.error(f"Erro ao buscar simbolos: {e}")
            return []

    def select_best_coins(self, exclude: List[str] = None, num_coins: int = None) -> List[Dict]:
        """
        Seleciona as melhores moedas para operar.
        Retorna lista de oportunidades ordenadas por score.
        """
        if num_coins is None:
            num_coins = NUM_COINS
        if exclude is None:
            exclude = []

        symbols = self.get_tradeable_symbols()
        if not symbols:
            logger.warning("Nenhum simbolo encontrado")
            return []

        opportunities = []
        analyzed = 0

        for symbol in symbols:
            # Pular simbolos excluidos ou em cooldown
            if symbol in exclude:
                continue
            if self.is_on_cooldown(symbol):
                continue

            signal = analyze_asset(self.client, symbol)
            analyzed += 1

            if signal:
                opportunities.append(signal)

            # Rate limit
            time.sleep(0.1)

        # Ordenar por score (maior = melhor)
        opportunities.sort(key=lambda x: x["score"], reverse=True)

        logger.info(
            f"Selecao: {analyzed} analisados, {len(opportunities)} com sinal. "
            f"Top {num_coins}: {[o['symbol'] + '(' + o['direction'] + ')' for o in opportunities[:num_coins]]}"
        )

        return opportunities[:num_coins]

    def preview_selection(self) -> List[Dict]:
        """Preview da selecao sem abrir posicoes."""
        return self.select_best_coins(num_coins=10)
