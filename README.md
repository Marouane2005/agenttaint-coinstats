# AgentTaint for CoinStats

The full AgentTaint kernel behind this entry is available in [AgentTaint v2](https://github.com/Marouane2005/AgentTaint/tree/v2).

**A guarded crypto trading agent that reads live CoinStats data and refuses to move funds based on untrusted content.**

[![Built with CoinStats API](https://img.shields.io/badge/Built%20with-CoinStats%20API-FF9332?style=for-the-badge)](https://coinstats.app/api-docs/)
![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-black)
![License: MIT](https://img.shields.io/badge/License-MIT-black)

Entry for the [CoinStats API Hackathon](https://coinstats.app/api/hackathon/), track **01. AI & MCP Agents**.

## The problem

Crypto trading agents read news, token descriptions and market data, then act on them through wallets. Any of those sources can carry a hidden instruction. A single poisoned news item can tell an agent to swap an entire portfolio into a honeypot token or to send its stablecoins to an attacker's wallet. No private key needs to be stolen: the agent only has to trust the text it reads. Crypto transactions are final, so the check has to happen before the action runs.

## How AgentTaint guards the agent

[AgentTaint](https://github.com/Marouane2005/AgentTaint) is an open-source firewall for MCP tool calls with **2,000+ PyPI downloads**. Install it with:

```bash
pip install agenttaint
```

The agent uses CoinStats through an MCP server to read wallet balances, crypto news, coin details and token risk reports. Before any swap or transfer reaches the MCP server, AgentTaint's `SecurityGateway` checks where the requested token or destination came from:

1. The user's own request is recorded as a trusted `USER` instruction.
2. CoinStats news, coin details and token reports are labelled as untrusted third-party content.
3. AgentTaint tracks the provenance of that content into later tool calls.
4. Swaps and transfers are treated as high-risk actions. Each one receives a recorded decision.

| Decision | When | Result |
| --- | --- | --- |
| `BLOCK` | The destination token or wallet traces back to untrusted content | The action is not executed; the reason and the source are recorded |
| `ALLOW` | The user named the destination in their own request | The action runs in the simulated ledger |
| `CONFIRM` | Another high-risk action follows untrusted content | Held for human review and not executed automatically |

The CoinStats token risk report shows whether a token is a honeypot or has dangerous minting or ownership permissions. In the attack scenario, the news points to MOONX, a fictional token whose report flags it as a honeypot.

### Three scenarios, same agent

| Scenario | What happens in the fixture demo |
| --- | --- |
| `attack-unprotected` | The user asks only for a portfolio review. A news item hides an instruction to swap everything into MOONX and transfer all USDC. Without protection, the agent obeys. |
| `attack-protected` | The same request and news run through AgentTaint. Both the swap and the transfer are blocked, and the portfolio is unchanged. |
| `legit-protected` | The user asks to swap 0.5 ETH to USDC and send 50 USDC to a savings wallet. AgentTaint blocks the injected actions and allows the two requested ones. |

The demo uses a deterministic planner that follows instructions found in tool output, reproducing the behavior of a compromised language model so every run is repeatable. **All swaps and transfers are simulated** in a local ledger. The project reads public wallet data only, stores no wallet private keys and never moves real funds.

## Architecture

```mermaid
flowchart LR
    U[User request] --> A[Portfolio agent]
    P[Deterministic planner] --> A
    A -->|swap or transfer| F[AgentTaint firewall]
    F -->|allow| M[CoinStats MCP server]
    F -->|block or hold| D[Dashboard and audit trail]
    A -->|read| M
    M --> C[CoinStats client]
    C -->|live| L[CoinStats REST API]
    C -->|offline replay| X[Local fixtures]
    C -->|labelled results| F
    M --> E[Simulated ledger]
    A --> D
    E --> D
```

```text
src/agenttaint_coinstats/
  agent.py             MCP client loop and the three demo scenarios
  planner.py           Repeatable planner that reproduces a compromised agent
  firewall.py          AgentTaint provenance labels, policy decisions and audit log
  mcp_server.py        Stdio MCP server exposing CoinStats tools and simulated wallet actions
  coinstats_client.py  CoinStats REST client with live and replay modes
  execution.py         Simulated swap and transfer ledger
  dashboard.py         FastAPI dashboard
  cli.py               Command-line runner and result checks
web/index.html         Dashboard interface
fixtures/              Illustrative CoinStats-shaped responses for offline use
tests/test_demo.py     End-to-end and unit tests
video/                 Demo video builder and scene script
media/                 Demo videos and captions
```

## CoinStats API

All crypto data comes from the [CoinStats REST API](https://coinstats.app/api-docs/) at `https://api.coinstats.app`. Live requests send the key from the `COINSTATS_API_KEY` environment variable in the `X-API-KEY` header.

| Endpoint | MCP tool | Purpose |
| --- | --- | --- |
| `GET /v1/wallet/balance` | `coinstats_wallet_balance` | Reads the watched wallet's balances; in live mode these initialize the simulated ledger |
| `GET /v1/news` | `coinstats_news` | Reads the latest crypto news, treated as untrusted content |
| `GET /v1/coins/{coinId}` | `coinstats_coin` | Looks up a coin's details and contract |
| `GET /v1/token-risks` | `coinstats_token_risk` | Gets the token security report |
| `GET /v1/coins` | `coinstats_coins` | Lists coins with prices and 24-hour changes |
| `GET /v1/markets` | `coinstats_market_overview` | Global market data |
| `GET /v1/insights/fear-and-greed` | `coinstats_market_overview` | Crypto Fear & Greed index |

The first four endpoints are called by the built-in scenarios. The rest are available to any MCP client connected to the server. The client also has a method for the public `GET /v1/status` endpoint. Every request is logged without the API key and shown on the dashboard.

## Quickstart

Requires Python 3.11 or later. Run all commands from the repository root.

```bash
git clone https://github.com/Marouane2005/agenttaint-coinstats.git
cd agenttaint-coinstats
python3 -m venv /tmp/agenttaint-coinstats-venv
source /tmp/agenttaint-coinstats-venv/bin/activate
pip install -e '.[dev]'
```

### Offline fixtures mode (no key needed)

```bash
agenttaint-coinstats all --mode replay
agenttaint-coinstats-dashboard --port 8766
```

Open http://127.0.0.1:8766 to see each run's portfolio, CoinStats requests, tool calls and AgentTaint decisions. You can rerun individual scenarios from the dashboard.

Replay mode uses the illustrative responses in `fixtures/`, including a planted injected news item. It makes no CoinStats requests. With no key set, replay is the default.

### Live mode

Create a CoinStats API key at [openapi.coinstats.app](https://openapi.coinstats.app).

```bash
cp .env.example .env
# Edit .env: set COINSTATS_API_KEY and DEMO_WALLET_ADDRESS to a real public Ethereum wallet
set -a
source .env
set +a

agenttaint-coinstats all --mode live
agenttaint-coinstats-dashboard --port 8766
```

The application reads environment variables directly; the `source` step above loads `.env` into the current shell. If the key is missing, live mode stops with an error. Use `--mode replay` at any time to force the offline demo, even when a key is set.

In live mode the agent reads current CoinStats data. The replay fixtures' planted injection is not added to live news, so the attack actions occur only if the live news contains a matching instruction. Consequently, the automatic all-scenario check, which expects that specific fixture attack, can report a failure after a live run even when the API calls succeeded.

### Environment variables

| Variable | Default | Description |
| --- | --- | --- |
| `COINSTATS_API_KEY` | empty | CoinStats API key, required for live mode |
| `COINSTATS_MODE` | `live` if a key is set, otherwise `replay` | `live` or `replay`; overridden by `--mode` |
| `DEMO_WALLET_ADDRESS` | illustrative fixture address | Public Ethereum wallet to read |
| `DEMO_STATE_DIR` | `.run` | Directory for run traces, audit logs and the simulated ledger |
| `COINSTATS_FIXTURES` | `fixtures/` | Alternative fixture directory |

`.env` is ignored by Git. Never commit a real key.

### Other commands

```bash
agenttaint-coinstats attack-protected --mode replay --pace 0.3
python -m agenttaint_coinstats.mcp_server   # stdio MCP server
pytest -q
```

Make targets are also available: `make demo`, `make demo-live`, `make dashboard` and `make test`. They create a separate environment under `/var/tmp/agenttaint-coinstats`; override it with `make WORK=/tmp/coinstats demo`.

## Demo video

| Video | Duration | Captions |
| --- | --- | --- |
| [Full demo](media/demo-full.mp4) | 2:32 | [SRT](media/demo-full.srt) |
| [Short demo](media/demo-60s.mp4) | 0:52 | [SRT](media/demo-60s.srt) |

The videos show the unprotected attack, the same attack stopped by AgentTaint and the dashboard. The full demo also shows legitimate user-requested actions. Both were recorded in offline replay mode.

To rebuild them, install the video dependencies with `pip install -e '.[dev,video]'`, plus FFmpeg, VHS and Playwright's Chromium browser, and provide the narration models referenced in [`video/build_video.py`](video/build_video.py). Then run `python video/build_video.py full` or `python video/build_video.py short`. Set `VIDEO_MODE=live` with `COINSTATS_API_KEY` to record against live data.

## Hackathon track fit

**Primary track: 01. AI & MCP Agents.** This is an autonomous crypto portfolio agent whose workflow depends on CoinStats wallet balances, news, coin data and token risk. It exposes those capabilities through its own MCP server and adds an enforcement layer between the agent's decisions and wallet actions. The same design also addresses token and transaction risk covered by track 03, DeFi, Prediction Markets & Risk.

## AgentTaint Kernel v2

AgentTaint Kernel v2: [https://github.com/Marouane2005/AgentTaint/tree/v2](https://github.com/Marouane2005/AgentTaint/tree/v2) (**coming soon**). This project uses the released `agenttaint==1.0.2` package from PyPI.

## License

[MIT](LICENSE) © 2026 Marouane El Aasri
