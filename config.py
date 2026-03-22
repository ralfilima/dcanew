"""
config.py - Configuracoes do DCA Bot Profissional v2.0

Arquitetura:
  - Strategy Engine: EMA 9/21 + RSI + Bollinger Bands + ATR (15m)
  - Risk Manager: Position sizing por ATR, drawdown limits, circuit breakers
  - DCA Engine: Averaging down inteligente com niveis progressivos
  - Portfolio Manager: Stop Profit Global, metricas avancadas
"""

import os
from dotenv import load_dotenv

load_dotenv()

# ============================================
# CREDENCIAIS
# ============================================
BINANCE_API_KEY = os.getenv("BINANCE_API_KEY", "")
BINANCE_API_SECRET = os.getenv("BINANCE_API_SECRET", "")
BINANCE_TESTNET_API_KEY = os.getenv("BINANCE_TESTNET_API_KEY", "")
BINANCE_TESTNET_API_SECRET = os.getenv("BINANCE_TESTNET_API_SECRET", "")
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")
USE_TESTNET = os.getenv("USE_TESTNET", "true").lower() == "true"

# ============================================
# PORTFOLIO
# ============================================
NUM_COINS = 5                      # Moedas simultaneas
LEVERAGE = 5                       # Alavancagem (5x conforme doc, margem isolada)
MARGIN_TYPE = "ISOLATED"           # ISOLATED ou CROSSED
TIMEFRAME = "15m"                  # Timeframe principal para sinais
TIMEFRAME_TREND = "1h"            # Timeframe para confirmar tendencia

# ============================================
# ESTRATEGIA (EMA + RSI + BB + ATR + Volume)
# ============================================
EMA_FAST = 9
EMA_SLOW = 21
RSI_PERIOD = 14
RSI_LONG_MIN = 40                  # RSI minimo para LONG (evita overbought extremo)
RSI_SHORT_MAX = 60                 # RSI maximo para SHORT (evita oversold extremo)
BB_PERIOD = 20
BB_STD = 2.0
ATR_PERIOD = 14
VOL_MA_PERIOD = 20                 # Media de volume para confirmar interesse

# Filtros de qualidade
MIN_ATR_PCT = 0.005                # ATR minimo 0.5% (precisa de volatilidade)
MAX_ATR_PCT = 0.02                 # ATR maximo 2.0% (muito volatil = perigoso)
MIN_VOLUME_24H = 10_000_000       # Volume minimo 24h em USDT
MIN_PRICE = 0.01                   # Preco minimo em USDT
TOP_CANDIDATES = 30                # Quantas moedas analisar

# ============================================
# SAIDAS (baseadas em ATR)
# ============================================
TP_ATR_MULT = 2.0                  # Take Profit = 2x ATR do preco de entrada
SL_ATR_MULT = 1.0                  # Stop Loss = 1x ATR do preco de entrada
TRAILING_ACTIVATION_ATR = 1.0      # Ativa trailing apos lucro > 1x ATR
TRAILING_DISTANCE_ATR = 0.5        # Distancia do trailing = 0.5x ATR
TIME_STOP_MINUTES = 240            # Fechar posicao apos 4 horas (240 min)

# ============================================
# GESTAO DE RISCO
# ============================================
RISK_PER_TRADE_PCT = 0.01          # 1% do capital por trade (ex: $5000 -> $50 risco)
MAX_EXPOSURE_PCT = 0.30            # Exposicao maxima total: 30% do capital
DAILY_DRAWDOWN_LIMIT_PCT = 0.05    # Drawdown diario maximo: 5%
GLOBAL_DRAWDOWN_LIMIT_PCT = 0.20   # Drawdown total maximo: 20%
MAX_CONSECUTIVE_LOSSES = 3         # 3 stops consecutivos -> pausa
PAUSE_AFTER_LOSSES_MIN = 30        # Pausa de 30 minutos apos 3 stops

# ============================================
# DCA (Dollar Cost Averaging)
# ============================================
CAPITAL_PER_COIN_PCT = 0.15        # 15% do saldo por moeda (5 x 15% = 75%, 25% reserva)
INITIAL_ENTRY_PCT = 0.25           # 25% do capital da moeda na 1a entrada

# DCA Levels: (queda_desde_ultimo_dca, pct_capital_restante)
DCA_LEVELS = [
    (0.005, 0.20),   # Nivel 1: -0.5% -> adiciona 20% do restante
    (0.010, 0.25),   # Nivel 2: -1.0% -> adiciona 25% do restante
    (0.020, 0.30),   # Nivel 3: -2.0% -> adiciona 30% do restante
    (0.035, 0.50),   # Nivel 4: -3.5% -> adiciona 50% do restante
    (0.050, 1.00),   # Nivel 5: -5.0% -> usa TODO o restante (all-in)
]
MAX_DCA_ORDERS = 5

# ============================================
# STOP PROFIT GLOBAL
# ============================================
GLOBAL_TAKE_PROFIT_PCT = 0.005     # +0.5% do capital total = fecha tudo
GLOBAL_TAKE_PROFIT_USDT = 0.0      # Ou valor fixo em USDT (0 = usar %)
GLOBAL_STOP_LOSS_PCT = 0.03        # -3% do capital = fecha tudo (emergencia)

# ============================================
# INTERVALOS
# ============================================
MONITOR_INTERVAL = 5               # Atualizar precos a cada 5s
DCA_CHECK_INTERVAL = 10            # Verificar DCA a cada 10s
DASHBOARD_INTERVAL = 3             # Atualizar dashboard a cada 3s
SELECTION_COOLDOWN = 30            # Esperar 30s entre tentativas de selecao
TRAILING_CHECK_INTERVAL = 5        # Verificar trailing stop a cada 5s

# ============================================
# CIRCUIT BREAKER
# ============================================
CB_FAILURE_THRESHOLD = 10
CB_RECOVERY_TIMEOUT = 120
CB_HALF_OPEN_MAX_CALLS = 3
RETRY_MAX_ATTEMPTS = 3
RETRY_BASE_DELAY = 1.0
RETRY_MAX_DELAY = 30.0

# ============================================
# CAMINHOS
# ============================================
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
LOG_DIR = os.path.join(BASE_DIR, "logs")
DATA_DIR = os.path.join(BASE_DIR, "data")
os.makedirs(LOG_DIR, exist_ok=True)
os.makedirs(DATA_DIR, exist_ok=True)


def get_api_keys(use_testnet=None):
    if use_testnet is None:
        use_testnet = USE_TESTNET
    if use_testnet:
        return BINANCE_TESTNET_API_KEY, BINANCE_TESTNET_API_SECRET
    return BINANCE_API_KEY, BINANCE_API_SECRET


def validate_config(use_testnet=None):
    if use_testnet is None:
        use_testnet = USE_TESTNET
    errors = []
    key, secret = get_api_keys(use_testnet)
    mode = "TESTNET" if use_testnet else "REAL"
    if not key or key.startswith("sua_"):
        errors.append(f"API Key ({mode}) nao configurada no .env")
    if not secret or secret.startswith("sua_"):
        errors.append(f"API Secret ({mode}) nao configurado no .env")
    return errors
