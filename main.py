"""
main.py - DCA Bot Profissional v2.0
Menu interativo + Dashboard visual em tempo real.

Arquitetura:
  - Strategy Engine: EMA 9/21 + RSI + BB + ATR (15m)
  - Risk Manager: Position sizing por ATR, drawdown limits
  - DCA Engine: Averaging down inteligente
  - Portfolio Manager: Stop Profit Global, metricas avancadas
"""

import os
import sys
import time
from datetime import datetime

from config import (
    get_api_keys, validate_config,
    NUM_COINS, LEVERAGE, CAPITAL_PER_COIN_PCT, MARGIN_TYPE,
    GLOBAL_TAKE_PROFIT_PCT, GLOBAL_TAKE_PROFIT_USDT, GLOBAL_STOP_LOSS_PCT,
    DCA_LEVELS, MAX_DCA_ORDERS, INITIAL_ENTRY_PCT,
    MONITOR_INTERVAL, DCA_CHECK_INTERVAL, DASHBOARD_INTERVAL,
    SELECTION_COOLDOWN, TRAILING_CHECK_INTERVAL,
    TIMEFRAME, TIMEFRAME_TREND,
    EMA_FAST, EMA_SLOW, RSI_PERIOD, ATR_PERIOD,
    TP_ATR_MULT, SL_ATR_MULT, TRAILING_ACTIVATION_ATR, TRAILING_DISTANCE_ATR,
    TIME_STOP_MINUTES,
    RISK_PER_TRADE_PCT, MAX_EXPOSURE_PCT,
    DAILY_DRAWDOWN_LIMIT_PCT, GLOBAL_DRAWDOWN_LIMIT_PCT,
    MAX_CONSECUTIVE_LOSSES, PAUSE_AFTER_LOSSES_MIN,
)
from binance_client import BinanceClientWrapper
from strategy_engine import StrategyEngine
from dca_engine import DCAEngine
from risk_manager import RiskManager
from portfolio_manager import PortfolioManager
from utils.logger import logger
from utils.helpers import format_pnl, format_pct, format_price, timestamp_str


# ============================================
# CORES ANSI
# ============================================
class C:
    RESET = "\033[0m"
    BOLD = "\033[1m"
    DIM = "\033[2m"
    RED = "\033[91m"
    GREEN = "\033[92m"
    YELLOW = "\033[93m"
    BLUE = "\033[94m"
    MAGENTA = "\033[95m"
    CYAN = "\033[96m"
    WHITE = "\033[97m"
    BG_RED = "\033[41m"
    BG_GREEN = "\033[42m"
    BG_BLUE = "\033[44m"


def clear():
    os.system("cls" if os.name == "nt" else "clear")


def pnl_color(val):
    if val > 0:
        return C.GREEN
    elif val < 0:
        return C.RED
    return C.WHITE


def bar_visual(value, max_val, width=20):
    """Barra visual de P&L."""
    if max_val == 0:
        return C.DIM + "─" * width + C.RESET
    ratio = min(abs(value) / max_val, 1.0)
    filled = int(ratio * width)
    empty = width - filled
    if value >= 0:
        return f"{C.GREEN}{'█' * filled}{C.DIM}{'─' * empty}{C.RESET}"
    else:
        return f"{C.RED}{'░' * filled}{C.DIM}{'─' * empty}{C.RESET}"


def progress_bar(current, target, width=40):
    """Barra de progresso do stop profit global."""
    if target == 0:
        return C.DIM + "─" * width + C.RESET
    ratio = max(-1.0, min(current / target, 1.5))

    if ratio < 0:
        # Negativo - barra vermelha
        neg_ratio = min(abs(ratio), 1.0)
        filled = int(neg_ratio * (width // 2))
        bar = f"{C.RED}{'░' * filled}{C.DIM}{'─' * (width - filled)}{C.RESET}"
        return f"{bar} {C.RED}{ratio*100:.1f}%{C.RESET}"
    elif ratio >= 1.0:
        bar = f"{C.GREEN}{C.BOLD}{'█' * width}{C.RESET}"
        return f"{bar} {C.GREEN}{C.BOLD}{ratio*100:.1f}%{C.RESET}"
    else:
        filled = int(ratio * width)
        if ratio >= 0.7:
            color = C.GREEN
            char = "▓"
        elif ratio >= 0.3:
            color = C.YELLOW
            char = "▒"
        else:
            color = C.CYAN
            char = "░"
        bar = f"{color}{char * filled}{C.DIM}{'─' * (width - filled)}{C.RESET}"
        return f"{bar} {color}{ratio*100:.1f}%{C.RESET}"


# ============================================
# BANNER
# ============================================
BANNER = f"""
{C.CYAN}{C.BOLD}
  ╔══════════════════════════════════════════════════════════════════╗
  ║                                                                  ║
  ║    ██████╗  ██████╗ █████╗     ██████╗ ██████╗  ██████╗          ║
  ║    ██╔══██╗██╔════╝██╔══██╗    ██╔══██╗██╔══██╗██╔═══██╗         ║
  ║    ██║  ██║██║     ███████║    ██████╔╝██████╔╝██║   ██║         ║
  ║    ██║  ██║██║     ██╔══██║    ██╔═══╝ ██╔══██╗██║   ██║         ║
  ║    ██████╔╝╚██████╗██║  ██║    ██║     ██║  ██║╚██████╔╝         ║
  ║    ╚═════╝  ╚═════╝╚═╝  ╚═╝    ╚═╝     ╚═╝  ╚═╝ ╚═════╝          ║
  ║                                                                  ║
  ║       DCA Inteligente + Strategy Engine Profissional v2.0        ║
  ║       EMA 9/21 + RSI + BB + ATR | 5 Moedas + DCA + Global TP    ║
  ║                                                                  ║
  ╚══════════════════════════════════════════════════════════════════╝
{C.RESET}"""


DISCLAIMER = f"""
{C.YELLOW}{C.BOLD}  AVISO DE RISCO{C.RESET}
{C.YELLOW}  ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  Trading de criptomoedas envolve risco significativo de perda.
  Este bot e uma ferramenta automatizada, NAO uma garantia de lucro.
  Use apenas capital que voce pode perder.
  ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━{C.RESET}
"""


# ============================================
# SELECAO DE MODO
# ============================================
def select_mode() -> bool:
    print(f"\n  {C.BOLD}Selecione o modo de operacao:{C.RESET}\n")
    print(f"    {C.GREEN}[1]{C.RESET} TESTNET (simulacao segura)")
    print(f"    {C.RED}[2]{C.RESET} CONTA REAL (dinheiro real)")
    print()

    while True:
        choice = input(f"  {C.CYAN}Escolha (1/2): {C.RESET}").strip()
        if choice == "1":
            print(f"\n  {C.GREEN}Modo TESTNET selecionado{C.RESET}")
            return True
        elif choice == "2":
            print(f"\n  {C.RED}{C.BOLD}ATENCAO: Modo CONTA REAL{C.RESET}")
            print(f"  {C.RED}Voce esta prestes a operar com dinheiro REAL.{C.RESET}")
            confirm = input(f"\n  Digite {C.RED}{C.BOLD}CONFIRMO{C.RESET} para continuar: ").strip()
            if confirm == "CONFIRMO":
                print(f"\n  {C.RED}Modo CONTA REAL ativado{C.RESET}")
                return False
            else:
                print(f"  {C.YELLOW}Cancelado. Voltando ao menu.{C.RESET}")
        else:
            print(f"  {C.YELLOW}Opcao invalida.{C.RESET}")


# ============================================
# DASHBOARD
# ============================================
def render_dashboard(portfolio: PortfolioManager, dca: DCAEngine,
                     risk: RiskManager, strategy: StrategyEngine,
                     status: str = "Operando", last_action: str = "",
                     is_testnet: bool = True):
    """Renderiza o dashboard completo no terminal."""
    try:
        clear()
        stats = portfolio.get_session_stats()
        positions = dca.get_all_summaries()
        now = datetime.now().strftime("%H:%M:%S")
        mode = "TESTNET" if is_testnet else "REAL"
        mode_color = C.GREEN if is_testnet else C.RED

        W = 82  # Largura total

        # === HEADER ===
        print(f"  {C.CYAN}{C.BOLD}{'═' * W}{C.RESET}")
        print(f"  {C.CYAN}{C.BOLD}  DCA PRO v2.0{C.RESET}"
              f"  {C.DIM}│{C.RESET} {mode_color}{C.BOLD}{mode}{C.RESET}"
              f"  {C.DIM}│{C.RESET} {C.DIM}{now}{C.RESET}"
              f"  {C.DIM}│{C.RESET} {TIMEFRAME}"
              f"  {C.DIM}│{C.RESET} {LEVERAGE}x {MARGIN_TYPE}"
              f"  {C.DIM}│{C.RESET} {C.BOLD}{status}{C.RESET}")
        print(f"  {C.CYAN}{C.BOLD}{'═' * W}{C.RESET}")

        # === SALDO E P&L ===
        balance = stats.get("saldo_atual", 0)
        pnl_total = stats.get("pnl_total", 0)
        pnl_realizado = stats.get("pnl_realizado", 0)
        pnl_nao_realizado = stats.get("pnl_nao_realizado", 0)
        target = stats.get("target_tp", 0)

        print(f"\n  {C.BOLD}SALDO{C.RESET}: {C.WHITE}{C.BOLD}{balance:.2f} USDT{C.RESET}"
              f"  {C.DIM}│{C.RESET}  {C.BOLD}P&L Sessao{C.RESET}: "
              f"{pnl_color(pnl_total)}{C.BOLD}{format_pnl(pnl_total)} USDT{C.RESET}"
              f"  {C.DIM}│{C.RESET}  {C.BOLD}Ciclos{C.RESET}: {stats.get('ciclos', 0)}")

        print(f"  {C.DIM}Realizado: {format_pnl(pnl_realizado)} USDT"
              f"  │  Nao Realizado: {format_pnl(pnl_nao_realizado)} USDT"
              f"  │  Win Rate: {stats.get('win_rate', 0):.0f}%"
              f"  │  PF: {stats.get('profit_factor', 0):.2f}{C.RESET}")

        # === BARRA DE PROGRESSO DO STOP PROFIT ===
        print(f"\n  {C.BOLD}STOP PROFIT GLOBAL{C.RESET} "
              f"{C.DIM}(target: {format_pnl(target)} USDT){C.RESET}")
        print(f"  {progress_bar(pnl_nao_realizado, target, 55)}")

        # === RISK STATUS ===
        risk_stats = risk.get_stats()
        dd_daily = risk_stats.get("daily_dd_pct", 0)
        dd_color = C.RED if dd_daily < -3 else C.YELLOW if dd_daily < -1 else C.DIM
        pause_str = ""
        if risk_stats.get("is_paused"):
            pause_str = f"  {C.RED}{C.BOLD}PAUSADO: {risk_stats['pause_reason']} ({risk_stats['pause_remaining']}s){C.RESET}"

        print(f"\n  {C.DIM}DD Diario: {dd_color}{dd_daily:.1f}%{C.RESET}"
              f"  {C.DIM}│  Perdas Consec: {risk_stats.get('consecutive_losses', 0)}/{MAX_CONSECUTIVE_LOSSES}{C.RESET}"
              f"  {C.DIM}│  Max DD: {stats.get('max_drawdown', 0):.2f} USDT{C.RESET}"
              f"  {C.DIM}│  Avg Ciclo: {stats.get('avg_cycle_min', 0):.0f}min{C.RESET}"
              f"{pause_str}")

        # === TABELA DE POSICOES ===
        print(f"\n  {C.BOLD}{'─' * W}{C.RESET}")
        header = (
            f"  {C.BOLD}{'MOEDA':<11} {'DIR':>5} {'QTD':>10} {'P.MEDIO':>11} "
            f"{'P.ATUAL':>11} {'P&L':>9} {'P&L%':>7} {'DCA':>5} "
            f"{'TRAIL':>6} {'TEMPO':>6} {'STATUS':>8}{C.RESET}"
        )
        print(header)
        print(f"  {C.DIM}{'─' * W}{C.RESET}")

        if not positions:
            print(f"  {C.DIM}  Nenhuma posicao aberta. Aguardando selecao de moedas...{C.RESET}")
        else:
            max_pnl = max((abs(p.get("pnl", 0)) for p in positions), default=1)
            if max_pnl == 0:
                max_pnl = 1

            for p in positions:
                try:
                    symbol = p.get("symbol", "???").replace("USDT", "")
                    direction = p.get("direction", "?")
                    dir_color = C.GREEN if direction == "LONG" else C.RED
                    pnl = p.get("pnl", 0)
                    pnl_pct = p.get("pnl_pct", 0)
                    pc = pnl_color(pnl)
                    dca_str = f"{p.get('dca_count', 0)}/{p.get('max_dca', MAX_DCA_ORDERS)}"
                    elapsed = p.get("elapsed_min", 0)
                    time_str = f"{elapsed:.0f}m"
                    trailing = "ON" if p.get("trailing_active") else "---"
                    trail_color = C.GREEN if p.get("trailing_active") else C.DIM

                    # Status icon
                    if pnl > 0 and p.get("trailing_active"):
                        status_icon = f"{C.GREEN}TRAIL{C.RESET}"
                    elif pnl > 0:
                        status_icon = f"{C.GREEN}LUCRO{C.RESET}"
                    elif p.get("dca_count", 0) >= p.get("max_dca", MAX_DCA_ORDERS):
                        status_icon = f"{C.RED}MAXDC{C.RESET}"
                    elif p.get("dca_count", 0) > 0:
                        status_icon = f"{C.YELLOW}DCA-{p['dca_count']}{C.RESET}"
                    else:
                        status_icon = f"{C.CYAN}ENTRY{C.RESET}"

                    print(
                        f"  {C.BOLD}{symbol:<11}{C.RESET}"
                        f"{dir_color}{direction:>5}{C.RESET} "
                        f"{p.get('qty', 0):>10.4f} "
                        f"{format_price(p.get('avg_price', 0)):>11} "
                        f"{format_price(p.get('current_price', 0)):>11} "
                        f"{pc}{format_pnl(pnl):>9}{C.RESET} "
                        f"{pc}{pnl_pct:>6.2f}%{C.RESET} "
                        f"{C.YELLOW}{dca_str:>5}{C.RESET} "
                        f"{trail_color}{trailing:>6}{C.RESET} "
                        f"{C.DIM}{time_str:>6}{C.RESET} "
                        f"{status_icon}"
                    )

                    # Barra visual
                    print(f"  {'':>11} {bar_visual(pnl, max_pnl, 35)}"
                          f"  {C.DIM}SL:{format_price(p.get('sl_price', 0))} "
                          f"TP:{format_price(p.get('tp_price', 0))}{C.RESET}")

                except Exception:
                    pass

        print(f"  {C.BOLD}{'─' * W}{C.RESET}")

        # === RESUMO ===
        n_lucro = stats.get("posicoes_lucro", 0)
        n_perda = stats.get("posicoes_prejuizo", 0)
        n_total = stats.get("posicoes_ativas", 0)

        print(f"\n  {C.GREEN}Lucro: {n_lucro}{C.RESET}"
              f"  {C.RED}Perda: {n_perda}{C.RESET}"
              f"  {C.WHITE}Total: {n_total}/{NUM_COINS}{C.RESET}"
              f"  {C.DIM}│  Sessao: {stats.get('duracao_min', 0):.0f} min{C.RESET}")

        # === STOP LOSS GLOBAL ===
        sl_limit = stats.get("limite_sl", 0)
        if sl_limit != 0:
            sl_pct = (pnl_nao_realizado / sl_limit * 100)
        else:
            sl_pct = 0
        sl_color = C.RED + C.BOLD if sl_pct > 50 else C.YELLOW if sl_pct > 25 else C.DIM
        print(f"  {sl_color}Stop Loss Global: {format_pnl(sl_limit)} USDT ({sl_pct:.0f}% usado){C.RESET}")

        # === ULTIMA ACAO ===
        if last_action:
            print(f"\n  {C.MAGENTA}> {last_action}{C.RESET}")

        # === HISTORICO ===
        hist = stats.get("historico", [])
        if hist:
            print(f"\n  {C.BOLD}HISTORICO DE CICLOS{C.RESET}")
            print(f"  {C.DIM}{'─' * 60}{C.RESET}")
            for h in hist[-5:]:
                h_pnl = h.get("pnl", 0)
                h_color = C.GREEN if h_pnl > 0 else C.RED
                reason = h.get("reason", "?")
                r_color = C.GREEN if "PROFIT" in reason else C.RED
                print(
                    f"  {C.DIM}#{h.get('cycle', '?')}{C.RESET} "
                    f"{h.get('time', '?')} "
                    f"{h_color}{format_pnl(h_pnl):>10} USDT{C.RESET} "
                    f"{r_color}{reason:<18}{C.RESET} "
                    f"{C.DIM}{h.get('duration_min', 0):.0f}min "
                    f"Saldo: {h.get('balance_after', 0):.2f}{C.RESET}"
                )

        # Footer
        print(f"\n  {C.DIM}Ctrl+C para parar  │  Logs em ./logs/{C.RESET}")

    except Exception as e:
        # Dashboard NUNCA pode crashar o bot
        logger.error(f"Erro no dashboard: {e}")


# ============================================
# MENU
# ============================================
def show_menu():
    print(f"""
  {C.BOLD}MENU PRINCIPAL{C.RESET}
  {C.DIM}{'─' * 40}{C.RESET}
  {C.GREEN}[1]{C.RESET} Iniciar Bot (modo automatico)
  {C.CYAN}[2]{C.RESET} Ver saldo e posicoes
  {C.CYAN}[3]{C.RESET} Preview de selecao de moedas
  {C.CYAN}[4]{C.RESET} Configuracoes atuais
  {C.YELLOW}[5]{C.RESET} Fechar todas as posicoes
  {C.YELLOW}[6]{C.RESET} Trocar modo (Testnet/Real)
  {C.RED}[0]{C.RESET} Sair
  {C.DIM}{'─' * 40}{C.RESET}""")


def show_balance(client):
    """Mostra saldo e posicoes abertas."""
    print(f"\n  {C.CYAN}Consultando...{C.RESET}")
    try:
        balance = client.get_balance()
        positions = client.get_open_positions()
        print(f"\n  {C.BOLD}Saldo USDT{C.RESET}: {C.WHITE}{C.BOLD}{balance:.2f}{C.RESET}")
        if positions:
            print(f"\n  {C.BOLD}Posicoes abertas:{C.RESET}")
            for p in positions:
                pc = pnl_color(p["unrealized_pnl"])
                print(f"    {p['symbol']}: {p['side']} {p['quantity']:.4f} "
                      f"@ {p['entry_price']:.4f} | "
                      f"P&L: {pc}{p['unrealized_pnl']:.4f}{C.RESET}")
        else:
            print(f"  {C.DIM}Nenhuma posicao aberta.{C.RESET}")
    except Exception as e:
        print(f"  {C.RED}Erro: {e}{C.RESET}")
    input(f"\n  {C.DIM}Enter para voltar...{C.RESET}")


def preview_coins(client):
    """Preview da selecao de moedas."""
    print(f"\n  {C.CYAN}Analisando mercado (pode levar 30-60s)...{C.RESET}")
    try:
        strategy = StrategyEngine(client)
        coins = strategy.preview_selection()
        if coins:
            print(f"\n  {C.BOLD}Top {len(coins)} oportunidades:{C.RESET}")
            print(f"  {'─' * 70}")
            print(f"  {C.BOLD}{'MOEDA':<12} {'DIR':>5} {'SCORE':>6} {'RSI':>5} "
                  f"{'ATR%':>6} {'VOL':>5} {'SL%':>6} {'TP%':>6}{C.RESET}")
            print(f"  {'─' * 70}")
            for c in coins:
                dc = C.GREEN if c["direction"] == "LONG" else C.RED
                print(
                    f"  {c['symbol']:<12} {dc}{c['direction']:>5}{C.RESET} "
                    f"{c['score']:>6.1f} {c['rsi']:>5.1f} "
                    f"{c['atr_pct']*100:>5.2f}% "
                    f"{c.get('volume_ratio', 0):>5.1f}x "
                    f"{c['sl_distance_pct']*100:>5.2f}% "
                    f"{c['tp_distance_pct']*100:>5.2f}%"
                )
        else:
            print(f"  {C.YELLOW}Nenhuma oportunidade encontrada no momento.{C.RESET}")
    except Exception as e:
        print(f"  {C.RED}Erro: {e}{C.RESET}")
    input(f"\n  {C.DIM}Enter para voltar...{C.RESET}")


def show_config(is_testnet):
    """Mostra configuracoes atuais."""
    clear()
    mode = f"{C.GREEN}TESTNET{C.RESET}" if is_testnet else f"{C.RED}CONTA REAL{C.RESET}"
    print(f"""
  {C.BOLD}CONFIGURACOES ATUAIS{C.RESET}
  {C.DIM}{'─' * 50}{C.RESET}

  {C.BOLD}Modo{C.RESET}:              {mode}
  {C.BOLD}Moedas{C.RESET}:            {NUM_COINS} simultaneas
  {C.BOLD}Alavancagem{C.RESET}:       {LEVERAGE}x ({MARGIN_TYPE})
  {C.BOLD}Timeframe{C.RESET}:         {TIMEFRAME} (tendencia: {TIMEFRAME_TREND})

  {C.BOLD}ESTRATEGIA{C.RESET}
  {C.DIM}{'─' * 50}{C.RESET}
  EMA:               {EMA_FAST}/{EMA_SLOW}
  RSI:               Periodo {RSI_PERIOD}
  Bollinger:         {BB_PERIOD} periodos, {2.0} std
  ATR:               Periodo {ATR_PERIOD}
  TP:                {TP_ATR_MULT}x ATR
  SL:                {SL_ATR_MULT}x ATR
  Trailing:          Ativa {TRAILING_ACTIVATION_ATR}x ATR, Dist {TRAILING_DISTANCE_ATR}x ATR
  Time Stop:         {TIME_STOP_MINUTES} min

  {C.BOLD}RISCO{C.RESET}
  {C.DIM}{'─' * 50}{C.RESET}
  Risco/Trade:       {RISK_PER_TRADE_PCT*100:.1f}%
  Exposicao Max:     {MAX_EXPOSURE_PCT*100:.0f}%
  DD Diario:         {DAILY_DRAWDOWN_LIMIT_PCT*100:.0f}%
  DD Global:         {GLOBAL_DRAWDOWN_LIMIT_PCT*100:.0f}%
  Perdas Consec:     {MAX_CONSECUTIVE_LOSSES} -> pausa {PAUSE_AFTER_LOSSES_MIN}min

  {C.BOLD}DCA{C.RESET}
  {C.DIM}{'─' * 50}{C.RESET}
  Capital/Moeda:     {CAPITAL_PER_COIN_PCT*100:.0f}%
  Entrada Inicial:   {INITIAL_ENTRY_PCT*100:.0f}%
  Max DCAs:          {MAX_DCA_ORDERS}
  Niveis:            {', '.join(f'-{l[0]*100:.1f}%/{l[1]*100:.0f}%' for l in DCA_LEVELS)}

  {C.BOLD}STOP PROFIT GLOBAL{C.RESET}
  {C.DIM}{'─' * 50}{C.RESET}
  Take Profit:       {GLOBAL_TAKE_PROFIT_PCT*100:.1f}%{f' ou {GLOBAL_TAKE_PROFIT_USDT:.2f} USDT' if GLOBAL_TAKE_PROFIT_USDT > 0 else ''}
  Stop Loss:         {GLOBAL_STOP_LOSS_PCT*100:.1f}%
""")
    input(f"  {C.DIM}Enter para voltar...{C.RESET}")


def close_all_menu(client):
    """Menu para fechar todas as posicoes."""
    print(f"\n  {C.YELLOW}{C.BOLD}Fechar TODAS as posicoes?{C.RESET}")
    confirm = input(f"  Digite {C.RED}SIM{C.RESET} para confirmar: ").strip()
    if confirm == "SIM":
        print(f"  {C.CYAN}Fechando...{C.RESET}")
        closed = client.close_all_positions()
        print(f"  {C.GREEN}{closed} posicoes fechadas.{C.RESET}")
    else:
        print(f"  {C.DIM}Cancelado.{C.RESET}")
    input(f"\n  {C.DIM}Enter para voltar...{C.RESET}")


# ============================================
# BOT LOOP
# ============================================
def run_bot(client: BinanceClientWrapper, is_testnet: bool):
    """Loop principal do bot."""
    balance = client.get_balance()
    if balance <= 0:
        print(f"  {C.RED}Saldo insuficiente: {balance:.2f} USDT{C.RESET}")
        input(f"\n  {C.DIM}Enter para voltar...{C.RESET}")
        return

    # Inicializar componentes
    strategy = StrategyEngine(client)
    dca = DCAEngine(client)
    risk = RiskManager(balance)
    portfolio = PortfolioManager(dca, client, risk)
    portfolio.initialize(balance)

    status = "Iniciando..."
    last_action = "Bot iniciado"
    last_monitor = 0
    last_dca_check = 0
    last_dashboard = 0
    last_trailing_check = 0
    last_selection_attempt = 0

    logger.info(f"Bot iniciado | Saldo: {balance:.2f} USDT | Modo: {'TESTNET' if is_testnet else 'REAL'}")

    try:
        while True:
            now = time.time()

            # === 1. ATUALIZAR PRECOS ===
            if now - last_monitor >= MONITOR_INTERVAL:
                try:
                    dca.update_all_prices()
                    last_monitor = now
                except Exception as e:
                    logger.error(f"Erro ao atualizar precos: {e}")

            # === 2. VERIFICAR TRAILING STOP ===
            if now - last_trailing_check >= TRAILING_CHECK_INTERVAL:
                try:
                    for symbol in list(dca.positions.keys()):
                        exit_reason = dca.check_exits(symbol)
                        if exit_reason:
                            pnl = dca.close_position(symbol, reason=exit_reason)
                            if pnl is not None:
                                portfolio.total_realized_pnl += pnl
                                risk.record_trade(pnl)
                                last_action = f"FECHOU {symbol} ({exit_reason}): {format_pnl(pnl)} USDT"
                                logger.info(last_action)
                                # Cooldown no simbolo
                                strategy.set_cooldown(symbol, 1800)
                    last_trailing_check = now
                except Exception as e:
                    logger.error(f"Erro no check de saidas: {e}")

            # === 3. VERIFICAR DCA ===
            if now - last_dca_check >= DCA_CHECK_INTERVAL:
                try:
                    for symbol in list(dca.positions.keys()):
                        if dca.check_and_execute_dca(symbol):
                            pos = dca.positions.get(symbol)
                            if pos:
                                last_action = f"DCA #{pos.dca_count} {symbol} @ {format_price(pos.last_dca_price)}"
                    last_dca_check = now
                except Exception as e:
                    logger.error(f"Erro no DCA: {e}")

            # === 4. VERIFICAR STOP PROFIT / STOP LOSS GLOBAL ===
            if dca.count_active() > 0:
                try:
                    if portfolio.check_global_take_profit():
                        status = "STOP PROFIT!"
                        render_dashboard(portfolio, dca, risk, strategy, status, last_action, is_testnet)
                        pnl = portfolio.execute_global_take_profit()
                        last_action = f"STOP PROFIT GLOBAL: {format_pnl(pnl)} USDT"
                        logger.info(last_action)

                        # Atualizar saldo
                        new_balance = client.get_balance_safe()
                        if new_balance > 0:
                            balance = new_balance
                            portfolio.current_balance = balance
                            risk.update_balance(balance)

                        status = "Novo ciclo..."
                        time.sleep(3)
                        continue

                    if portfolio.check_global_stop_loss():
                        status = "STOP LOSS!"
                        render_dashboard(portfolio, dca, risk, strategy, status, last_action, is_testnet)
                        pnl = portfolio.execute_global_stop_loss()
                        last_action = f"STOP LOSS GLOBAL: {format_pnl(pnl)} USDT"
                        logger.info(last_action)

                        new_balance = client.get_balance_safe()
                        if new_balance > 0:
                            balance = new_balance
                            portfolio.current_balance = balance
                            risk.update_balance(balance)

                        status = "Recuperando..."
                        time.sleep(10)
                        continue

                except Exception as e:
                    logger.error(f"Erro no check global: {e}")

            # === 5. SELECIONAR E ABRIR NOVAS POSICOES ===
            needed = portfolio.needs_new_coins()
            if needed > 0 and (now - last_selection_attempt >= SELECTION_COOLDOWN):
                last_selection_attempt = now

                # Verificar se risk manager permite
                check = risk.can_open_position(dca.get_total_exposure())
                if not check["allowed"]:
                    status = f"Pausado: {check['reason']}"
                else:
                    status = "Selecionando moedas..."
                    try:
                        exclude = list(dca.positions.keys())
                        coins = strategy.select_best_coins(exclude=exclude, num_coins=needed)

                        if coins:
                            for signal in coins:
                                # Rechecar risco antes de cada entrada
                                check = risk.can_open_position(dca.get_total_exposure())
                                if not check["allowed"]:
                                    break

                                symbol = signal["symbol"]
                                direction = signal["direction"]
                                capital = balance * CAPITAL_PER_COIN_PCT

                                pos = dca.open_position(symbol, direction, capital, signal=signal)
                                if pos:
                                    last_action = (
                                        f"ENTRADA {direction} {symbol} @ {format_price(pos.avg_entry_price)} "
                                        f"| Score: {signal['score']:.0f} | ATR: {signal['atr_pct']*100:.2f}%"
                                    )
                                    status = "Operando"
                                time.sleep(0.5)
                        else:
                            status = f"Aguardando sinais ({SELECTION_COOLDOWN}s)"

                    except Exception as e:
                        logger.error(f"Erro na selecao: {e}")
                        status = "Erro na selecao"

            # === 6. FECHAR MOEDAS INDIVIDUAIS COM LUCRO BOM ===
            try:
                closed = portfolio.close_profitable_individual(min_profit_pct=1.5)
                for sym, pnl in closed:
                    last_action = f"FECHOU {sym} (lucro individual): {format_pnl(pnl)} USDT"
                    logger.info(last_action)
                    strategy.set_cooldown(sym, 1800)
            except Exception as e:
                logger.error(f"Erro ao fechar individuais: {e}")

            # === 7. DASHBOARD ===
            if now - last_dashboard >= DASHBOARD_INTERVAL:
                try:
                    if dca.count_active() > 0 or status != "Operando":
                        render_dashboard(portfolio, dca, risk, strategy, status, last_action, is_testnet)
                    last_dashboard = now
                except Exception as e:
                    logger.error(f"Erro no dashboard: {e}")

            # Sleep curto
            time.sleep(1)

    except KeyboardInterrupt:
        print(f"\n\n  {C.YELLOW}{C.BOLD}Bot interrompido pelo usuario.{C.RESET}")
        logger.info("Bot interrompido pelo usuario")

        if dca.count_active() > 0:
            print(f"\n  {C.YELLOW}Voce tem {dca.count_active()} posicoes abertas.{C.RESET}")
            choice = input(f"  Fechar todas? (s/n): ").strip().lower()
            if choice == "s":
                pnl = dca.close_all(reason="USER_STOP")
                print(f"  {C.GREEN}Posicoes fechadas. P&L: {format_pnl(pnl)} USDT{C.RESET}")
            else:
                print(f"  {C.YELLOW}Posicoes mantidas abertas na exchange.{C.RESET}")

        # Resumo final
        stats = portfolio.get_session_stats()
        print(f"\n  {C.BOLD}RESUMO DA SESSAO{C.RESET}")
        print(f"  {'─' * 45}")
        print(f"  Duracao:         {stats.get('duracao_min', 0):.0f} minutos")
        print(f"  Ciclos:          {stats.get('ciclos', 0)}")
        pnl_t = stats.get('pnl_total', 0)
        print(f"  P&L Total:       {pnl_color(pnl_t)}{format_pnl(pnl_t)} USDT{C.RESET}")
        pnl_r = stats.get('pnl_realizado', 0)
        print(f"  P&L Realizado:   {pnl_color(pnl_r)}{format_pnl(pnl_r)} USDT{C.RESET}")
        print(f"  Win Rate:        {stats.get('win_rate', 0):.0f}%")
        print(f"  Profit Factor:   {stats.get('profit_factor', 0):.2f}")
        print(f"  Max Drawdown:    {stats.get('max_drawdown', 0):.2f} USDT")
        print(f"  Saldo Final:     {stats.get('saldo_atual', 0):.2f} USDT")
        print()


# ============================================
# MAIN
# ============================================
def main():
    print(BANNER)
    print(DISCLAIMER)

    # Selecionar modo
    use_testnet = select_mode()

    # Validar config
    errors = validate_config(use_testnet)
    if errors:
        print(f"\n{C.RED}{C.BOLD}  Erros de configuracao:{C.RESET}")
        for e in errors:
            print(f"  {C.RED}  {e}{C.RESET}")
        print(f"\n  {C.YELLOW}Configure o arquivo .env e tente novamente.{C.RESET}")
        sys.exit(1)

    # Conectar
    api_key, api_secret = get_api_keys(use_testnet)
    print(f"\n  {C.CYAN}Conectando a Binance...{C.RESET}")

    try:
        client = BinanceClientWrapper(api_key, api_secret, testnet=use_testnet)
        balance = client.get_balance()
        print(f"  {C.GREEN}Conectado! Saldo: {balance:.2f} USDT{C.RESET}")
    except Exception as e:
        print(f"\n  {C.RED}Erro ao conectar: {e}{C.RESET}")
        sys.exit(1)

    # Menu principal
    while True:
        clear()
        mode_str = f"{C.GREEN}TESTNET{C.RESET}" if use_testnet else f"{C.RED}CONTA REAL{C.RESET}"
        print(f"\n  {C.BOLD}DCA Bot Profissional v2.0{C.RESET} | {mode_str} | Saldo: {balance:.2f} USDT")
        show_menu()

        choice = input(f"  {C.CYAN}Escolha: {C.RESET}").strip()

        if choice == "1":
            run_bot(client, use_testnet)
        elif choice == "2":
            show_balance(client)
        elif choice == "3":
            preview_coins(client)
        elif choice == "4":
            show_config(use_testnet)
        elif choice == "5":
            close_all_menu(client)
        elif choice == "6":
            use_testnet = select_mode()
            api_key, api_secret = get_api_keys(use_testnet)
            try:
                client = BinanceClientWrapper(api_key, api_secret, testnet=use_testnet)
                balance = client.get_balance()
                print(f"  {C.GREEN}Reconectado! Saldo: {balance:.2f} USDT{C.RESET}")
                time.sleep(1)
            except Exception as e:
                print(f"  {C.RED}Erro: {e}{C.RESET}")
                time.sleep(2)
        elif choice == "0":
            print(f"\n  {C.DIM}Ate logo!{C.RESET}\n")
            sys.exit(0)
        else:
            print(f"  {C.YELLOW}Opcao invalida.{C.RESET}")
            time.sleep(1)


if __name__ == "__main__":
    main()
