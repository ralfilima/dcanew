# DCA Bot Profissional v2.0

Bot de trading automatizado para Binance Futures com estrategia DCA inteligente, Strategy Engine profissional e Stop Profit Global.

## Conceito

**"Transformar quedas em oportunidades"** - Em vez de usar Stop Loss que realiza prejuizo, o bot faz DCA (Dollar Cost Averaging) automatico quando o preco cai, baixando o preco medio ate a posicao ficar lucrativa. O Stop Profit e GLOBAL: quando a soma das 5 moedas atinge o target, fecha TUDO.

## Arquitetura

```
main.py                 Menu interativo + Dashboard visual
  |
  +-- strategy_engine.py   Selecao de moedas (EMA 9/21 + RSI + BB + ATR)
  +-- risk_manager.py      Position sizing por ATR, drawdown limits
  +-- dca_engine.py        Motor DCA com averaging down
  +-- portfolio_manager.py Stop Profit Global, metricas avancadas
  +-- binance_client.py    Wrapper da API com Circuit Breaker + Retry
  +-- telegram_notifier.py Notificacoes Telegram
```

## Estrategia

### Sinais de Entrada (Timeframe: 15m)

| Indicador | LONG | SHORT |
|-----------|------|-------|
| EMA 9/21 | EMA 9 > EMA 21 | EMA 9 < EMA 21 |
| RSI | > 40 | < 60 |
| Bollinger | Preco > Banda Media | Preco < Banda Media |
| Volume | > Media 20 periodos | > Media 20 periodos |
| ATR | 0.5% - 2.0% | 0.5% - 2.0% |

### DCA (5 Niveis)

| Nivel | Queda desde ultimo DCA | Capital adicionado |
|-------|------------------------|--------------------|
| 1 | -0.5% | 20% do restante |
| 2 | -1.0% | 25% do restante |
| 3 | -2.0% | 30% do restante |
| 4 | -3.5% | 50% do restante |
| 5 | -5.0% | 100% (all-in) |

### Saidas

- **Stop Profit Global**: Soma das 5 moedas >= +0.5% do capital -> fecha TUDO
- **Stop Loss Global**: Soma das 5 moedas <= -3.0% do capital -> fecha TUDO (emergencia)
- **Trailing Stop**: Ativa apos lucro > 1x ATR, distancia 0.5x ATR
- **Time Stop**: Fecha apos 240 minutos
- **Lucro Individual**: Moeda com > +1.5% de lucro e fechada individualmente

## Instalacao

```bash
# 1. Clonar/extrair o projeto
cd binance_dca_pro

# 2. Instalar dependencias
pip install -r requirements.txt

# 3. Configurar credenciais
cp .env.example .env
# Editar .env com suas chaves da Binance

# 4. Executar
python main.py
```

## Configuracao (.env)

```env
# Testnet (seguro para testes)
BINANCE_TESTNET_API_KEY=sua_testnet_key
BINANCE_TESTNET_API_SECRET=sua_testnet_secret

# Conta Real
BINANCE_API_KEY=sua_api_key
BINANCE_API_SECRET=sua_api_secret

# Telegram (opcional)
TELEGRAM_BOT_TOKEN=seu_bot_token
TELEGRAM_CHAT_ID=seu_chat_id
```

### Obter chaves Testnet

1. Acesse https://testnet.binancefuture.com
2. Faca login com GitHub
3. Copie API Key e Secret

## Menu Interativo

```
[1] Iniciar Bot (modo automatico)
[2] Ver saldo e posicoes
[3] Preview de selecao de moedas
[4] Configuracoes atuais
[5] Fechar todas as posicoes
[6] Trocar modo (Testnet/Real)
[0] Sair
```

## Dashboard

O dashboard mostra em tempo real:
- Saldo e P&L da sessao
- Barra de progresso do Stop Profit Global
- Tabela com todas as 5 moedas (preco medio, atual, P&L, DCAs, trailing)
- Barras visuais de P&L por moeda
- Metricas de risco (drawdown, perdas consecutivas)
- Historico de ciclos

## Gestao de Risco

- **Risco por trade**: 1% do capital
- **Exposicao maxima**: 30% do capital
- **Drawdown diario**: 5% -> pausa
- **Drawdown global**: 20% -> para
- **Perdas consecutivas**: 3 -> pausa 30min
- **Circuit Breaker**: 10 falhas de API -> pausa 120s

## Arquivos

| Arquivo | Linhas | Funcao |
|---------|--------|--------|
| main.py | ~550 | Menu interativo + Dashboard |
| dca_engine.py | ~350 | Motor DCA + Trailing |
| strategy_engine.py | ~280 | Indicadores + Selecao |
| binance_client.py | ~500 | Wrapper API + Circuit Breaker |
| portfolio_manager.py | ~250 | Stop Profit Global + Metricas |
| risk_manager.py | ~200 | Position Sizing + Drawdown |
| config.py | ~150 | Configuracoes |
| telegram_notifier.py | ~100 | Notificacoes |

## Aviso de Risco

Trading de criptomoedas envolve risco significativo de perda. Este bot e uma ferramenta automatizada, NAO uma garantia de lucro. Use apenas capital que voce pode perder.
