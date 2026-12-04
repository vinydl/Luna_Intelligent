
Intraday paper and real execution now share the same long/short policy. See [broker contracts, setup requirements and execution lifecycle](docs/BROKER_INTRADAY_EXECUTION.md).

## Strategy Map From The Article

Luna uses the article as a strategy-design reference, not as a promise of returns. The current fit is deliberately narrow:

| Strategy | Luna status | Boundary |
| --- | --- | --- |
| Trend following | Implemented as audit context and selectable historical backtest | Uses price versus EMA20, EMA20 versus SMA50, and EMA20 slope. It is not a standalone buy gate. |
| Mean reversion | Implemented as audit context and selectable historical backtest | Uses RSI14 and 20-day z-score. It is research-only and can fail badly during persistent trends. |
| Market timing | Upstox index regime plus universe breadth producer | The producer measures Nifty 50/500, Midcap 150, Smallcap 250, India VIX, and 20/50/200-DMA universe breadth. Policy, liquidity, regulatory, and forward-earnings evidence remain separate gates. |
| Breakout | Existing Luna baseline | Darvas/VCP breakout logic remains the primary swing-trading workflow. |
| VWAP/ORB/Intraday RS | Implemented for Intraday paper decisions | Session VWAP, configurable 5/15/30-minute opening range, and benchmark-relative session strength are setup gates; TWAP/order slicing remains out of scope. |
| Arbitrage and index rebalancing | Not implemented | They require synchronized venue/index data, calendars, low-latency execution, and transaction-cost modeling. |
| ML or mathematical prediction | Not implemented | No predictive or black-box claim is made; any future model needs out-of-sample tests, explainability, drift monitoring, and compliance review. |

The backtest selector supports `breakout`, `trend_following`, and `mean_reversion`. Results are historical research only and currently do not model brokerage, exchange taxes, slippage, impact cost, partial fills, or live execution latency. Any strategy comparison must include multiple market regimes, out-of-sample validation, drawdown limits, and monitoring for performance drift before it is considered for paper operation.
# Luna AI Trader MVP

Luna is a paper-first FastAPI service for Indian-market swing-trade research. This first vertical slice keeps external services behind the `BrokerProvider` contract and provider factory, so Upstox can be replaced without changing scanner, ranking, risk, or paper-trading logic. It implements Darvas box, VCP, Weinstein Stage 2 filtering, weighted opportunity ranking, risk-based position sizing, Upstox access, Telegram alerts, and a SQLite paper ledger.

The complete implementation and developer manual is maintained in [agents/Agent-Master_instructions.md](agents/Agent-Master_instructions.md), including setup, API usage, provider extension, modification workflow, safety rules, and roadmap.

## Safety Defaults

### Production Release Gate

Luna must not be labeled institutional-ready or enabled for autonomous real orders until every item below is complete and verified:

- [x] Universal macro gate enforced at every entry boundary
- [x] Universal forward-earnings gate enforced at every entry boundary
- [x] Context freshness and TTL enforced
- [x] Regulatory risk persisted and ingested end to end
- [x] Durable order-rate enforcement implemented
- [x] Portfolio stale-context protection implemented

The green test suite is necessary but does not by itself satisfy this release gate.

- Set `API_AUTH_TOKEN` for every non-local deployment. Production mode rejects control-plane requests when the token is absent and requires either `Authorization: Bearer <token>` or `X-Luna-API-Key`.
- `REAL_TRADING_ENABLED=false` by default.
- No broker order is sent by `/execute-trade` unless the live-trading flag, the compliance-control checklist, a per-order acknowledgement, a fresh broker account snapshot, verified daily/weekly P&L, and protective-stop support all pass. The default remains blocked.
- Paper trading is persisted to `PAPER_DATABASE_PATH` and is the default execution path.
- Paper trading is simulation only. It does not register an algo, prove broker or exchange compliance, or authorize live API trading.
- The SEBI circular dated February 4, 2025 requires the applicable broker and exchange controls for retail API algo trading, including broker-approved access, OAuth and two-factor authentication, client-specific API access, static-IP whitelisting, order identification, and the applicable registration or exemption process. Luna cannot verify broker or exchange records, so it fails closed until the operator explicitly records those controls.
- The scanner does not invent fundamental, news, sector, institutional, or macro scores. Automatic-universe ranking measures universe-relative strength and an NSE-universe breadth proxy in addition to pattern and volume evidence. Nifty-relative, sector-relative, and institutional activity evidence is only used when its configured feed is fresh and source-backed; missing components remain unavailable and reduce coverage. Position and Swing auto-entry fail closed unless a verified market regime and explicit 18/24-month earnings estimates are available; Bear/Panic macro regimes and negative forward growth are rejected regardless of valuation.
- `ALLOW_UNVERIFIED_REGIME_FALLBACK=true` is an explicit scan-only diagnostic mode for partial-feed testing. It may expose technical BUY/SHORT candidates, but those rows remain `capital_authorized=false`; the universal pre-trade guard still requires fresh verified macro and forward-earnings evidence. A missing forward estimate may also expose a labeled `HISTORICAL_EPS_PROXY` for analysis, never as forward evidence or entry authorization.
- Risk defaults to 1% per trade, 30% maximum exposure, and 6% maximum aggregate open risk. Paper entries are rejected when the new trade would exceed the aggregate risk limit.
- This software is an engineering MVP, not investment advice. Validate signals in paper trading before considering live execution.
- Live short orders are disabled until borrow, margin, cover, and settlement semantics are verified. A missing or stale broker snapshot fails closed.
- Live requests require a unique `client_order_id`; Luna persists the intent and refuses to submit the same id twice after a timeout or retry.

## Setup

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Set the credentials for the selected broker in `.env`. `UPSTOX_INSTRUMENT_KEYS` should contain comma-separated Upstox instrument keys, for example `NSE_EQ|INE467B01029`. Broker credentials can also be entered in the Settings workspace and are encrypted in the SQLite credential store.

The autonomous scheduler is enabled by default through `AUTONOMOUS_SCHEDULER_ENABLED=true`. It refreshes shared context and breadth, dispatches the feature outbox, and queues the canonical NSE roster for staged Operations processing. Operations bulk fetches quotes, persists raw quote and company evidence plus newly acquired candles in batches, publishes a durable batch event, and evaluates Position, Swing, and Intraday Audit from persisted evidence. Dirty evaluations survive restarts. Qualified, authorization blocked, and breakout candidates enter ahead of ranked symbols, followed by the remaining universe. Audit pages read persisted decisions without requesting a new provider evaluation and refresh while open. Set the scheduler flag to `false` only for an intentionally manual deployment.

Upstox exposes bulk quotes and news requests (the news endpoint accepts at most 30 instrument keys). Its fundamentals and historical endpoints are per instrument, so Operations bounds concurrent requests and applies backoff when the provider fails. The target of completing all 2,328 symbols in minutes depends on provider availability, rate limits, and existing historical cache depth; monitor `/operations/throughput` for acquired, persisted, evaluated, and pending counts.

Market data defaults to `MARKET_DATA_PROVIDERS=upstox,yahoo_public`. Upstox remains preferred; the read-only Yahoo adapter is a fallback for explicitly mapped instruments and the configured market indices when Upstox is unavailable. It never provides broker execution or capital authorization. A provider failure remains visible so the decision cannot be based on stale or mismatched data. HTTP clients use the Windows trust store by default; set `CA_BUNDLE_PATH` only when your organization provides a separate CA bundle.

### Broker and Data Source Settings

Open the `Settings` tab in the dashboard to configure broker credentials without placing them in `.env`. Luna stores Upstox, Kite, and Angel One credentials encrypted in the SQLite database configured by `BROKER_CREDENTIALS_DATABASE_PATH`; the local Fernet key is stored beside that database unless `BROKER_CREDENTIAL_KEY` is supplied. Protect both files. Existing provider environment variables remain supported as a migration fallback, but persisted Settings values take precedence.

Use `BROKER_PROVIDER=upstox`, `BROKER_PROVIDER=kite`, or `BROKER_PROVIDER=angelone`. Upstox uses OAuth authorization-code exchange and refresh tokens. Kite uses the login request token and the documented SHA-256 checksum of API key, request token, and API secret; Kite access tokens must be recreated for a new session. Angel One supports SmartAPI client-code/password/TOTP login and publisher callback JWT/feed tokens. SmartAPI currently requires an HTTPS Redirect URL; its support forum says HTTP, localhost, and IP-address redirects are rejected. For publisher login, use a public HTTPS URL that forwards to Luna's `/oauth/angelone/callback`, then enter that exact URL in the SmartAPI app and Luna's Publisher Redirect URL setting (or `ANGELONE_REDIRECT_URI`). A stable Cloudflare Tunnel needs a Cloudflare account and a domain on that account. If you need publisher callbacks, run Cloudflare Tunnel separately on Windows and route its hostname to `http://127.0.0.1:8000`; register `https://<your-hostname>/oauth/angelone/callback` in SmartAPI and save that same URL in Luna. Configure the tunnel to start with Windows if required. The computer, Luna process, tunnel, and internet connection must remain available for callbacks to work. A local Quick Tunnel is free for temporary testing, but its hostname changes and it is not the stable daily setup. Leave Post back URL blank unless you separately implement an order-status webhook. The Primary Static IP is the public outbound IP of the Luna runtime, not the callback URL; register that IP with SmartAPI and set `ANGELONE_CLIENT_PUBLIC_IP` to the same value. The Settings page's **Login with TOTP** flow uses client code, PIN/password, and the current TOTP directly, so it does not follow the publisher redirect; SmartAPI app registration may still require a valid HTTPS Redirect URL. The relevant variables are `UPSTOX_*`, `KITE_*`, and `ANGELONE_*` in `.env.example`.

  For repeated local Angel One logins, save a freshly issued Base32 authenticator setup key in Angel One Settings; Luna stores it encrypted and generates the six-digit code at login. You can also leave the setup key out of Luna and enter a current authenticator code manually.

  The Settings workspace exposes connected-provider status, connect flows, read-only API diagnostics, and the federation policy. `GET /settings/providers` reports masked configuration state; `PUT /settings/brokers/{provider}` persists provider credentials; and `GET /settings/brokers/{provider}/diagnostics` tests auth, positions, holdings, orders, and optionally one quote. `GET /broker-portfolio/{provider}` returns normalized positions, holdings, and orders for read-only import into the Trades workspace; it never mutates the paper ledger or submits an order. Control-plane routes require `API_AUTH_TOKEN` in production.

Broker-backed market data can be selected from the Settings provider catalog or with `PUT /settings/market-data` and `{"providers":["upstox"]}`. Luna does not offer a public-data candle fallback.

The registered REST adapters cover all three providers. Each normalizes profile, account funds, positions, holdings, orders, quotes, historical candles, and order lifecycle responses into Luna models while retaining raw provider payloads. Kite additionally exposes instrument master, order history/trades, margin, and charges methods; Angel One additionally exposes instrument master and scrip search. `GET /settings/providers` reports the provider-specific capability list, and `GET /settings/brokers/{provider}/connect`, `/refresh`, and the provider callback routes manage authentication. The federation boundary is in `app/broker`: quotes use the first successful registered provider, historical data selects the fullest successful candle set, and account payloads are normalized to Luna models before they reach portfolio workflows.

The Upstox adapter includes an active-by-default, session-gated V3 WebSocket quote path. Set `UPSTOX_QUOTE_STREAM_ENABLED=false` only to disable it. When `UPSTOX_INSTRUMENT_KEYS` is empty, Luna discovers NSE equity keys from the Upstox instrument master, ranks them with the intraday historical plus current-session momentum selector, subscribes the top `INTRADAY_STREAM_TOP_N` candidates (default 2,500, the full configured universe), refreshing that subscription every `INTRADAY_STREAM_REFRESH_SECONDS` seconds. The first 1,500 keys go on the Full feed and the remainder on LTPC over the same WebSocket, within the documented per-category limits. Upstox always carries the full universe; Angel One priority transport no longer reduces it to a redundant subset. Explicit `UPSTOX_INSTRUMENT_KEYS` remains an override for a fixed watchlist. The raw V3 client follows the authorized redirect, sends the subscription as a binary JSON frame, decodes binary Protobuf feed messages, and keeps the WebSocket alive with ping/pong settings. The stream writes raw `PRICE`/`QUOTE_VOLUME` and derived VWAP/RVOL/ORB/momentum features to `FEATURE_STORE_DATABASE_PATH` and publishes them through the event bus. It remains stopped during weekends, holidays, and outside the NSE session. Install the SDK example's generated `MarketDataFeedV3_pb2` module alongside Luna for live Protobuf decoding. GTT and provider-specific advanced order products remain unsupported. REST order placement is still subject to Luna's paper-first defaults and compliance gates; configuring a broker never enables live trading. The dashboard's **Enable real trading** button calls `PUT /settings/real-trading` and requires the exact confirmation phrase `ENABLE REAL TRADING`; it only enables the current process after every declared control passes. Disabling it immediately restores paper mode, and a process restart returns to the configured default, which is paper mode.

If Upstox diagnostics return `UDAPI1221` or `BROKER_RESTRICTED`, the OAuth token is not enough by itself: Upstox is refusing the API request because Luna's outbound public IP is not registered for the API app. Give Luna a stable public IP, add that exact IP in the Upstox developer console, confirm the callback URL matches exactly, reconnect, and test again. Do not solve this by repeatedly replacing the access token.

Start the API:

```powershell
python main.py
```

`python main.py` runs a small supervisor around the web worker. Use **Settings → Restart Luna** to stop the current worker cleanly, release port 8000, and launch a fresh process that reloads code changes. The dashboard reconnects when the new worker is ready. Restarting can interrupt in-flight requests, while saved settings and persisted data remain on disk. Luna runs natively through Python and Uvicorn; Docker is not required. See [native runtime operations](docs/native_runtime.md) for launch, shutdown, and restart details.

Open `http://localhost:8000/` for the ranked Luna table. It shows the top five historical candidates in differentiated score order, readable NSE trading symbols, pattern evidence, paper risk levels, confidence, weighted point contributions, and measured-data coverage. The expanded table view shows all selected candidates only; rejected discovery symbols are not technical shortlist rows. The preferred lifecycle is `ACCUMULATION` below the pivot, `TRIGGER_READY` through 2% above it, `BREAKOUT` through 8%, `HOLDING` through 15%, and `EXTENDED` above 15%; failed breakouts are `FAILED`. Buy quality is graded as `A+ BUY`, `A BUY`, `B BUY`, `C BUY`, `WAIT`, or `AVOID`, with blockers and confirmation checks shown per row. Only risk-approved trigger, breakout, or holding states can remain actionable. The Paper portfolio & trades view displays the live-trading compliance warning. Use the `Live paper calls` tab for current BUY/SELL decisions. The raw API remains available at `http://localhost:8000/docs`.

## SEBI Retail Algo Controls

Luna is paper-first and is not a broker, exchange, legal adviser, or compliance certifier. The February 4, 2025 SEBI circular states that its provisions apply from August 1, 2025. Before enabling any live API order path, confirm the current broker and exchange implementation rather than relying on this application alone.

The circular's operational controls include:

- The broker is the principal for API algo trading; an algo provider or fintech vendor acts as the broker's agent.
- API algo orders require the exchange-provided unique identifier and an auditable order trail.
- Brokers must not provide open APIs and must use client-specific access, static-IP whitelisting, OAuth, two-factor authentication, and empaneled algo providers.
- A retail investor's self-developed algo is registered through the broker when it crosses the applicable order-per-second threshold; the registered algo may be used for the investor's defined family members only.
- Each algo requires the broker's required exchange permission; changes to an approved algo may require reapproval.
- White-box or execution logic is disclosed and replicable. Black-box logic is not known or replicable to the user; providers of black-box algos have additional Research Analyst reporting and registration obligations.

Luna exposes `GET /compliance-status` and requires these declarations before real orders: `REAL_TRADING_COMPLIANCE_ACKNOWLEDGED`, `REAL_TRADING_STATIC_IP_CONFIGURED`, `REAL_TRADING_OAUTH_2FA_CONFIGURED`, `REAL_TRADING_BROKER_APPROVED`, `REAL_TRADING_ALGO_REGISTRATION_STATUS`, and `REAL_TRADING_ALGO_ID`, in addition to `REAL_TRADING_ENABLED=true` and a broker access token. These declarations are operator attestations, not proof supplied by SEBI, an exchange, or a broker. The `/execute` and `/execute-trade` endpoints also require `compliance_acknowledged=true` on every request.

The dashboard now has six independently triggered workflows. `Profiling` requests the discovered-universe measurements only when its start button is clicked. `Universe + patterns` runs candidate selection and progressive technical analysis. `Stock analysis` accepts one instrument key and returns every measurable rule with characteristics, threshold/use, and explicit `UNAVAILABLE` or `INSUFFICIENT_DATA` states. `Live monitoring` discovers the full NSE equity universe, profiles it with the rules-based selector, shortlists up to 500 symbols, and streams a live decision for every shortlisted symbol; it never executes orders. `Portfolio & trades` shows the paper ledger and provides explicit paper buy/sell controls. `Backtesting` runs the transparent historical breakout baseline for one instrument and keeps those results separate from current signals.

## Automatic Stock Discovery

You do not need to provide a stock symbol. When `instrument_keys` is omitted and `UPSTOX_INSTRUMENT_KEYS` is empty, Luna downloads the public Upstox instrument master, filters it to NSE equity instruments, scans the configured universe, and returns the highest-ranked opportunities.

```powershell
Invoke-RestMethod "http://localhost:8000/top-trades?limit=5"
```

For progressive dashboard-style results, use `GET /top-trades/stream`. It emits Server-Sent Events while the scan is running: each profiling completion is reported first, followed by each completed technical analysis. The browser dashboard uses this stream and re-sorts the visible rows after every analysis, so ranks can move as stronger or weaker stocks arrive. The final event marks the scan complete.

The dedicated workflow endpoints are `GET /profiling/stream`, `GET /universe-analysis/stream`, `GET /stock-analysis?instrument_key=...`, `GET /live-monitor/instruments?universe_limit=0&shortlist_limit=500`, and `GET /live-monitor/stream?instrument_keys=key1,key2`. The instruments endpoint profiles the complete discovered NSE universe before returning the ranked shortlist. The monitoring stream then evaluates every requested symbol, including `NO TRADE` decisions, so provider failures and stale or incomplete data remain visible instead of disappearing from the result. `LIVE_MONITOR_SHORTLIST_LIMIT` changes the default shortlist size; the maximum is 1,000.

To receive every symbol in the selected universe, including rejected symbols and the reason each one was excluded, call:

```powershell
Invoke-RestMethod "http://localhost:8000/top-trades?limit=200&include_rejected=true&universe_limit=200"
```

To inspect the canonical decision distribution for the complete scan, call `GET /decision-distribution`. The response always includes `BUY`, `SHORT`, `SELL`, `HOLD`, `WAIT`, and `AVOID` in `counts`, including states with zero rows:

```powershell
Invoke-RestMethod "http://localhost:8000/decision-distribution?universe_limit=0&profile=POSITION"
```

Results remain sorted by score descending. Recommended candidates appear first; `NOT_RECOMMENDED` rows appear after them with `score: 0` and a concrete `reasoning` field.

The browser table is the readable version of this response. It resolves each Upstox instrument key against the public instrument master so the table can show the trading symbol and company name while keeping the provider key available for paper workflows. The visible rank is score descending with a stable symbol tie-break; progressive arrival order does not become final rank order.

The default `SCAN_UNIVERSE_LIMIT=0` profiles and sends every discovered NSE equity through technical pattern detection. Set a positive value to use a ranked candidate limit; this is not a raw first-N slice because Luna profiles the discovered universe first, then applies price (default ₹20), average traded value (default ₹5 crore), cross-sectional 30/60/90-day relative strength, and volume-expansion ranking before selecting the shortlist. The Universe Analysis dashboard retains rejected and unavailable rows, so its decision-coverage summary accounts for every evaluated symbol instead of showing only qualifying setups. `WAIT` means evidence is incomplete or the final entry gate is not active; `AVOID` means a new entry is explicitly blocked; `SELL` is a measured exit condition. Position and Swing scans are long-entry workflows, so `SHORT` is not expected there; Intraday Live is the profile that can emit short entries. `HOLD` requires an existing position and is produced by portfolio or continuation review, not by a universe scan with no position state. When `SELECTION_BENCHMARK_INSTRUMENT_KEY` or `INTRADAY_BENCHMARK_INSTRUMENT_KEY` is configured, the RS percentile uses the same-date stock return minus Nifty return for all three horizons; symbols without complete overlap are excluded from that measured RS pool rather than mixed with raw returns. Selected opportunities include universe RS percentile, benchmark-relative excess returns and as-of date, an NSE-universe market-breadth proxy, 20/50/200-DMA breadth, pre-breakout volume dry-up and contraction, VCP quality, close-location value, breakout distance from pivot, 52-week leadership distance, and measured liquidity. Pattern points expose Darvas, VCP, Stage, contraction-quality, and breakout-quality contributions. Sector-relative RS is consumed from the fresh sector context feed when a verified sector classification is available; missing context remains unavailable and reduces measured coverage. Full profiling and pattern scans take longer and may encounter provider rate limits; Luna reuses the selected historical candles for pattern detection, paces Upstox requests at `UPSTOX_REQUESTS_PER_SECOND=10` by default, and applies a shared cooldown after HTTP 429 responses. `UPSTOX_MAX_RETRIES=0` is the default for responsive scans: throttled market-data requests fail over immediately to the configured fallback provider. Increase it only when controlled retry latency is acceptable.

Selection thresholds can be tuned with `SELECTION_MIN_PRICE`, `SELECTION_MIN_AVG_TRADED_VALUE`, `SELECTION_MIN_RELATIVE_STRENGTH_PERCENTILE`, `SELECTION_MIN_VOLUME_RATIO`, and `SELECTION_REQUIRE_VOLUME_EXPANSION`. Set `SELECTION_BENCHMARK_INSTRUMENT_KEY` to the provider key for the Nifty benchmark used by historical selection. Volume expansion is a ranking input by default because a hard latest-day volume gate would discard otherwise liquid leaders between breakouts; enable the final setting when that strict filter is desired.

### Market Regime Producer

Each full-universe preparation cycle derives shared market evidence before symbol decisions. Four Upstox index histories are scored independently using close versus EMA20, SMA50, and SMA200:

```text
index_trend_score = 20*I(close >= EMA20) + 30*I(close >= SMA50) + 50*I(close >= SMA200)
trend_score = mean(Nifty 50, Nifty 500, Midcap 150, Smallcap 250 index scores)
breadth_score = 0.25*above_20DMA + 0.45*above_50DMA + 0.30*above_200DMA
vix_score = 100                     when India VIX <= 15
			100*(30 - VIX) / 15     when 15 < India VIX < 30
			0                       when India VIX >= 30
regime_score = 0.45*trend_score + 0.35*breadth_score + 0.20*vix_score
```

The composite maps to `BULL` at `>=65`, `CORRECTION` at `45-64.99`, `BEAR` at `25-44.99`, and `PANIC` below `25`. Confidence is the percentage of the three required groups available: all four index trends, valid universe breadth, and India VIX. Confidence below 80% returns `UNAVAILABLE` and retains the confidence diagnostic without classifying the market. The row is persisted under the canonical `NIFTY` context key with its source timestamp, trend coverage, breadth coverage, VIX score, and composite score. Less than 200 daily candles for an index, missing VIX, or breadth coverage below 80% therefore fails closed rather than fabricating an estimate. A `AVAILABLE` regime snapshot is still insufficient for Position/Swing entry until separate policy, liquidity, regulatory, and forward-earnings feeds make the systemic entry context complete.

The default instrument keys are `NSE_INDEX|Nifty 50`, `NSE_INDEX|Nifty 500`, `NSE_INDEX|Nifty Midcap 150`, `NSE_INDEX|Nifty Smallcap 250`, and `NSE_INDEX|India VIX`. Override them with `NIFTY_BENCHMARK_INSTRUMENT_KEY`, `NIFTY_500_INSTRUMENT_KEY`, `NIFTY_MIDCAP_150_INSTRUMENT_KEY`, `NIFTY_SMALLCAP_250_INSTRUMENT_KEY`, and `INDIA_VIX_INSTRUMENT_KEY`. A fresh complete external market feed is not overwritten by the scan-time proxy.

Verified sector classifications can be supplied through the existing `SECTOR_REGISTRY_JSON` setting or a CSV at `SECTOR_MASTER_PATH` (default `data/sector_master.csv`). The CSV must contain `symbol,sector` and may include `sector_index_id,industry,sub_industry,theme,correlation_group,effective_from,effective_to,source`. When at least two verified sector mappings include real provider `sector_index_id` values and a benchmark is configured, the scanner fetches their daily histories, calculates 90-day excess return versus the benchmark, percentile-ranks the sectors, and stores the fresh result in the context cache. The calculation is unavailable when those inputs are missing, stale, or insufficient; it never substitutes stock-level relative strength. Rows outside their effective dates are ignored. Do not populate this file from price behavior or symbol naming; unverified classifications remain unavailable for sector risk and leadership decisions.

When `BROKER_PROVIDER=upstox` or the configured market-data router includes Upstox with a valid access token, the scanner also fetches the documented Upstox `/v2/market/fii` and `/v2/market/dii` daily `NSE_EQ|CASH` activity. It scores the latest measured FII/DII net flow as market-wide institutional context and includes it in the institutional context factor and opportunity score. The result is labeled `UPSTOX_FII_DII`, expires with the institutional context TTL, and remains `PARTIAL` when only one flow series is available. This is market-wide evidence, not stock-specific ownership or deal data. Angel One's supplied Market Data API provides symbol quotes, volume, open interest, and order-book depth but does not provide FII/DII activity; Luna leaves institutional flow unavailable for Angel One unless a separate authoritative feed is configured.

## Paper Workflow

1. Use `/screener` to fetch ranked Stage 2 breakout opportunities.
2. Use `/paper-buy` with the returned trade levels, or call `/scan` with `auto_execute: true` for explicit automated paper execution.
3. Use `/portfolio` and `/paper-trades` to inspect state.
4. Use `/paper-sell` to close a position and trigger a Telegram alert.
5. Use `/backtest?instrument_key=...` for the transparent baseline breakout backtest.

## Live Paper Demo

### RVOL Data Contract

Luna keeps RVOL comparisons at the same aggregation level. Position and Swing use current daily volume divided by the preceding 20 complete daily candles. Intraday audit uses the previous completed session against the 20-day daily baseline for candidate scoring only. Intraday Live Monitor uses cumulative current-session volume through time `T` divided by average cumulative volume through the same time `T` across the preceding 20 sessions. A 5-minute bar is never compared with a daily average, and a daily volume total is never compared with one intraday candle.

Universe profiling is persisted in the local SQLite database configured by `UNIVERSE_PROFILE_DATABASE_PATH` and reused while the profile is within `UNIVERSE_PROFILE_MAX_AGE_HOURS`. Universe selection and Swing/Position technical pattern scans consume the stored completed daily candles and metrics. When a profile is missing or stale, Luna fetches and stores a fresh profile before selection. Stock Analysis and Live Monitor remain live-data workflows and do not use the universe profile cache for their current quote or live decision.

RVOL is `UNAVAILABLE` when volume is missing, negative, zero-baseline, or lacks the required comparison window. Same-time Intraday RVOL is preferred; the full-session fallback is labeled `APPROXIMATE_RVOL`. Average traded value below the configured liquidity threshold produces `LOW_CONFIDENCE`, a largest candle above 40% of cumulative session volume produces `RVOL_SPIKE_WARNING`, and incompatible corporate-action history requires `ADJUSTMENT_REQUIRED`. No invalid ratio is displayed as numeric zero.

### Intraday Entry Contract

### Six-State Final Decision Contract

Every scanned opportunity now publishes one authoritative `final_decision`: `BUY`, `SHORT`, `SELL`, `HOLD`, `WAIT`, or `AVOID`. The legacy `recommendation` and profile-specific classification remain available for compatibility, but they do not replace the final decision.

| Final decision | Formula | Required interpretation |
| --- | --- | --- |
| `BUY` | Long-side setup passes the profile's technical gates, current price is inside the trigger zone, a positive-quantity risk plan exists, and risk/reward is at least `1.5`. Context and capital authorization are reported separately; a technical `BUY` can remain capital-blocked. | New long entry candidate. |
| `SHORT` | Short-side setup passes the same plan, trigger-zone, risk/reward, liquidity, RVOL, and relative-strength gates with `side=SHORT`. The standard Intraday and Intraday Live profiles can produce this state; Position and Swing are long-entry workflows. | New short entry candidate. |
| `SELL` | An existing exit condition is present, such as a failed breakout: price traded above measured resistance and then closed/currently trades back below it. Explicit live position stop, target, trend, momentum, or end-of-day exits also map here. | Exit an existing long; it is not a short-entry alias. |
| `HOLD` | A portfolio or continuation review has an actual existing position, current price is valid, the protective stop and trend remain intact, and no exit, reduce, protect, or stale-review condition has priority. A technical `HOLDING` lifecycle without an owned position is not enough. | Manage an existing position without opening a new one. |
| `WAIT` | Evidence is incomplete or a confirmation gate is not active, but no hard block has fired: setup forming, trigger not reached, live RVOL/RS unavailable, liquidity not yet measured, or risk plan/ATR is incomplete. | Keep under observation; do not enter. |
| `AVOID` | A hard block or invalid state is present: unavailable/rejected symbol, failed eligibility or liquidity, hostile context, negative news, wrong-side RS, weak RVOL, invalid risk/reward, or another explicit no-entry rule. A normal extension, chase, or retest is transitional timing evidence and maps to `WAIT`. | Do not open a new position. |

Pattern and profile calculations feeding those states:

| Profile / pattern | Score and confirmation inputs | State mapping |
| --- | --- | --- |
| Position: Darvas + VCP + Stage 2 | `pattern_score = (35*strongest(Darvas,VCP) + 25*Stage + 10*weekly Stage + 10*VCP quality + 15*breakout quality + 5*tight-close + 5*ADR contraction + 2.5*MA alignment + 2.5*base duration) / 110`. Breakout quality combines close location, pivot retention, volume, and extension. | Confirmed risk-approved breakout -> `BUY`; failed breakout -> `SELL`; extended/chase/retest -> canonical `WAIT`; remaining incomplete setup -> `WAIT`. A score is never converted to `BUY` without a plan and entry gates. |
| Swing: Darvas/VCP | `technical_score = 0.30*pattern + 0.30*volume + 0.20*trend + 0.20*execution timing`. VCP contributes to ranking and quality, but the current executable plan gate specifically requires Darvas confirmation, volume at least `1.5x`, `breakout_close > pivot`, reference price at/above breakout, a risk plan, and R/R at least `1.5`. | Valid fresh breakout with plan -> `BUY`; failed breakout / exit-if-held -> `SELL`; extension, chase, or retest -> canonical `WAIT`; setup or confirmation incomplete -> `WAIT`. No generic `SHORT` is generated by Swing. |
| Intraday Audit | Opportunity surface: liquidity `10`, RVOL strength `15`, range expansion `10`, closing strength `10`, RVOL acceleration `5`, leadership `10`. Probability surface: trend `10`, benchmark RS20 `10`, sector strength `5`, gap sustainability `5`, reversal risk `5`, exhaustion risk `5`. The score is coverage-adjusted, then current validation and quality penalties are applied. | Audit is not an executable entry. `AVOID` is emitted for failed eligibility, operator risk, hard liquidity failure, or tradability below `45`; `WATCHLIST` and higher audit classifications remain `WAIT` until live confirmation. |
| Intraday: ORB/VWAP/EMA/RVOL/RS | Long gate: close above opening-range high, price at/above VWAP, EMA5 > EMA15, RVOL at least `1.5x`, and live-gate liquidity/positive RS when enforced. Short gate: close below opening-range low, price below VWAP, EMA5 < EMA15, RVOL at least `1.5x`, and live-gate liquidity/negative RS. | Long gate -> `BUY`; short gate -> `SHORT`; above VWAP without confirmation -> `WAIT`; below VWAP without a validated short gate -> `AVOID`. |
| Intraday Live: current-session discovery | Uses session VWAP, configurable ORB, EMA alignment, same-time RVOL, benchmark-relative session RS, directional stop, positive quantity, liquidity, trigger-zone, and risk/reward gates. | Valid long -> `BUY`; valid short -> `SHORT`; missing or incomplete live confirmation -> `WAIT`; hostile context, invalid risk, wrong-side RS/RVOL, or hard liquidity failure -> `AVOID`. Position exits are `SELL` only when an existing position state supplies the exit condition. |

The Position formula now normalizes its nine original coefficients by `110`, so the effective weights sum to exactly `1.00`: `31.82%`, `22.73%`, `9.09%`, `9.09%`, `13.64%`, `4.55%`, `4.55%`, `2.27%`, and `2.27%`. The final six-state decision does not rely on the score alone.

### Complete Pattern Algorithms and Formulas

The pattern detectors produce evidence scores from `0` to `100`. A pattern score is not itself a trade decision. The decision engine applies data, risk, timing, liquidity, context, and portfolio gates after pattern scoring.

#### Darvas Box

The detector confirms a top pivot and bottom pivot using lookback/lookahead candles, then validates the box:

```text
box_width = (resistance - support) / resistance
box_valid = width_valid AND height_valid AND duration_valid AND closes_contained
```

The default requirements are 3-20 box bars, minimum 2% height, volatility-adjusted maximum width, contained closes, breakout close above resistance, and breakout volume at least `1.5x` the preceding 20-bar average.

```text
formation_score = pivot evidence + duration + width + height + containment
breakout_volume_score = clamp(volume_ratio / 1.5 * 100, 0, 100)
breakout_score = close_above_resistance * 40
		     + breakout_volume_score * 0.40
		     + close_location_value * 0.20
darvas_score = formation_score * 0.60 + breakout_score * 0.40
```

The box-width ceiling is volatility normalized:

```text
box_width_threshold = clamp(20-day ADR * 7.5, 6%, 35%)
```

Darvas confirmation supports `BUY` only when the profile's remaining gates also pass. A confirmed breakout that later closes back below resistance is `SELL` for an existing holder and never a new `BUY`.

#### VCP

The VCP detector divides the prior history into four five-bar contraction segments. Each segment is measured as:

```text
segment_range = (segment_high - segment_low) / segment_high
```

The volatility-adjusted thresholds are based on 20-day ADR:

```text
thresholds = ADR20 * (5.0, 3.5, 2.5, 1.5)
thresholds are bounded between 2% and 30%
```

VCP detection requires decreasing or equal contractions, every contraction within its threshold, monotonically declining segment volume, positive volume dry-up, a tight final contraction, breakout close above the prior high, and breakout volume at least `1.5x`.

```text
VCP score = 25 if contractions contract
	    + 25 if all thresholds pass
	    + 15 if volume dry-up is valid
	    + 10 if final contraction is tight
	    + 15 if breakout close is valid
	    + min(10, volume_ratio * 3.33)
```

VCP quality is calculated from harmonic segment quality, worst-segment quality, monotonicity, and average quality. VCP can materially improve ranking, but the current Swing executable plan still requires Darvas confirmation.

#### Weinstein Stage

Stage analysis uses a 30-bar moving average, with a partial price proxy when a full slope history is unavailable.

```text
price_vs_MA_pct = (close / moving_average - 1) * 100
MA_slope_pct = (current_MA / prior_MA - 1) * 100
```

Stage 2 requires price above the moving average, a rising moving average, and higher highs plus higher lows:

```text
stage2_score = 55
		  + min(20, price_vs_MA_pct * 2)
		  + min(15, MA_slope_pct * 4)
		  + 10 if higher_structure
```

Stage 4 receives score `0`. Stage 1 represents base building and Stage 3 represents topping/distribution. Accumulation and distribution days over the recent volume window provide additional confirmation but do not independently create a trade.

#### Volume and RVOL

Daily RVOL is always daily-to-daily:

```text
daily_RVOL = current_daily_volume / mean(previous_20_complete_daily_volumes)
```

Intraday RVOL is same-time cumulative volume divided by the average cumulative volume at the same time across the prior 20 sessions:

```text
intraday_RVOL(T) = current_session_volume_through_T
			 / mean(prior_session_volume_through_T)
```

If same-time history is unavailable, the full-session fallback is explicitly labeled `APPROXIMATE_RVOL`. Missing or invalid volume remains `UNAVAILABLE` in the public analysis. For entry gates, RVOL below `1.0` is a hard `AVOID`; RVOL between `1.0` and `1.5` is not enough for a new entry and produces `WAIT`.

Supporting volume formulas:

```text
dry_up_pct = (1 - short_volume_average / long_volume_average) * 100
pocket_pivot = close > prior_close AND volume > maximum_relevant_down_day_volume
```

#### Tight Close, ADR, Moving Averages, and Leadership

```text
tight_close_range_pct = (max(last_5_closes) - min(last_5_closes)) / min(last_5_closes) * 100
tight_close_score = 100 when range <= 2%; then linearly decreases toward 0 by 8%

ADR_pct = (high - low) / close * 100
ADR_contraction_score = clamp(50 + 2 * ADR_contraction_pct, 0, 100)

MA_alignment_score = passed_MA_conditions / 4 * 100
```

The four moving-average conditions are price above EMA20, EMA20 above SMA50, SMA50 above SMA150, and SMA150 above SMA200. Leadership is based on distance from the 52-week high:

```text
leadership_score = clamp(100 - 5 * distance_from_52_week_high_pct, 0, 100)
```

#### Relative Strength

For each horizon:

```text
RS_horizon = stock_return_horizon - benchmark_return_horizon
```

The long-term composite is:

```text
RS = 0.50 * RS_30d + 0.30 * RS_60d + 0.20 * RS_90d
```

Positive RS supports long entries. Negative RS supports short entries and blocks a long entry when supplied to the final decision gate.

### Profile Scoring and Decision Algorithms

#### Position

Position uses the normalized nine-factor pattern formula above. Its execution-readiness score is:

```text
execution = 0.30*Stage
	    + 0.25*breakout_confirmation
	    + 0.20*volume
	    + 0.15*pivot_distance
	    + 0.10*risk_approved
```

Position management uses 1% risk per trade, 30% maximum exposure, 6% maximum portfolio risk, and 1R/2R/3R target multiples. Position is long-only for new entries.

#### Swing

```text
technical_score = 0.30*max(Darvas_score, VCP_score)
		    + 0.30*volume_score
		    + 0.20*trend_score
		    + 0.20*timing_score
```

The current executable Swing plan requires:

```text
breakout_valid
AND Darvas.detected
AND volume_ratio >= 1.5
AND reference_price >= breakout_close
AND support < latest_close
AND risk_plan exists
AND plan.risk_reward >= 1.5
```

Therefore VCP can raise the technical score and ranking but cannot currently authorize a Swing `BUY` without Darvas confirmation. Swing uses 1% risk per trade, 25% maximum exposure, 4% maximum portfolio risk, and 2R/3R/4R targets.

#### Intraday Audit

The raw audit score is divided into two independent surfaces:

```text
Opportunity / 60 = liquidity 10 + RVOL 15 + range 10
		     + closing strength 10 + RVOL acceleration 5 + leadership 10

Probability / 40 = trend 10 + benchmark RS20 10 + sector strength 5
		     + gap sustainability 5 + reversal risk 5 + exhaustion risk 5
```

Unavailable factors are removed from the denominator:

```text
normalized_score = raw_score / available_factor_weight * 100
confidence_factor = available_factor_weight / 100
tradability = normalized_score * confidence_factor
		  + current_validation_score
		  - quality_penalties
```

Quality penalties are liquidity `-10` or `-20`, exhaustion `-15`, and upper wick above 50% `-10`. Classification is `ELITE` at 85, `HIGH PRIORITY` at 75, `ACTIONABLE` at 65, `CANDIDATE` at 55, `WATCHLIST` at 45, and `AVOID` below 45 or on a hard eligibility/operator-risk failure. Audit output is a next-session candidate, not an executable entry; canonical `final_decision` remains `WAIT` unless a separate live gate produces a trade decision.

#### Intraday ORB/VWAP

```text
score = 0.40*bounded_RVOL
	+ 0.30*momentum
	+ 0.20*VWAP_position
	+ 0.10*volatility
```

Long entry requires a close above ORB high, price at/above VWAP, EMA5 above EMA15, RVOL at least `1.5x`, and positive RS/liquidity when live enforcement is enabled. Short entry requires the inverse conditions below ORB low, below VWAP, EMA5 below EMA15, RVOL at least `1.5x`, and negative RS/liquidity.

```text
long gate  = ORB_breakout AND above_VWAP AND EMA5>EMA15 AND RVOL>=1.5 AND long_RS
short gate = ORB_breakdown AND below_VWAP AND EMA5<EMA15 AND RVOL>=1.5 AND short_RS
```

Intraday uses 0.5% risk per trade, 25% maximum exposure, 2% maximum portfolio risk, 1.5R/2.5R/3.5R targets, and mandatory end-of-day exit.

#### Intraday Live Discovery

Live discovery combines two coverage-aware scores:

```text
live_score = 0.20*price_momentum
	     + 0.15*relative_strength
	     + 0.25*same_time_RVOL
	     + 0.15*VWAP_trend
	     + 0.15*EMA_trend
	     + 0.10*breakout_quality

historical_score = 0.45*historical_quality
		     + 0.20*historical_volume
		     + 0.20*historical_RS
		     + 0.15*historical_liquidity
```

Live/historical mixing is 70/30 during opening, 60/40 during live trading, and 50/50 after close. A live decision additionally requires current-session VWAP, ORB, EMA alignment, same-time RVOL, benchmark-relative session RS, liquidity, directional stop, positive quantity, trigger-zone validity, and R/R.

### Shared Risk and Capital Gates

Position quantity is risk-based:

```text
risk_amount = equity * profile_risk_per_trade
quantity = floor(risk_amount / abs(entry - stop))
```

The central decision engine then applies current price, ATR, liquidity, R/R, exposure, sector, correlation, RVOL, RS, technical score, and confidence gates in order. Missing evidence produces `WAIT`; explicit failure produces `AVOID`.

Capital authorization is separate from technical eligibility:

```text
conviction = (market/100) * (sector/100) * (leadership/100)
		 * (institutional/100) * (earnings/100)
```

Authorization requires conviction above `0.45`, coverage above `85%`, market/sector/institutional/earnings at least `60`, and leadership at least `70`. A technical `BUY` or `SHORT` can therefore be visible while capital authorization remains blocked.

Intraday Live Monitor uses only current-session live conditions. Session VWAP is cumulative from market open through the current completed data, with Typical Price `((High + Low + Close) / 3)` weighted by volume. The live price must be on the correct side of VWAP and within 5% of it; an overextended long is `WAIT FOR PULLBACK` rather than `BUY`. The opening range is configurable with `INTRADAY_ORB_MINUTES=5`, `15`, or `30` and is measured from completed 5-minute candles. Long confirmation requires a completed candle close strictly above ORB High; short confirmation requires a completed candle close strictly below ORB Low. Intraday RS is stock return since the session open minus benchmark return since the session open: `((StockNow - StockOpen) / StockOpen * 100) - ((BenchmarkNow - BenchmarkOpen) / BenchmarkOpen * 100)`. Positive RS is required for long entries and negative RS for short entries.

Set `INTRADAY_BENCHMARK_INSTRUMENT_KEY` to a provider instrument key such as the configured Nifty 50 index key. If benchmark data is missing or stale, RS is `UNAVAILABLE` and Luna returns `WAIT`. A `BUY` or `SHORT` also requires valid same-time RVOL at or above `1.5x`, configured liquidity, a directional stop, positive quantity, and Intraday risk/reward of at least `1.5`.

Use one instrument at a time with `GET /live-paper-demo?instrument_key=...`. The route fetches the current provider quote and profile-appropriate live candles, then returns a live paper decision such as `BUY`, `SHORT`, `SELL`, `COVER`, `WATCH`, or `NO TRADE`. Intraday audit results from `/top-trades?profile=INTRADAY` are separate: they use completed daily candles and return `ELITE`, `HIGH PRIORITY`, `ACTIONABLE`, `CANDIDATE`, `WATCHLIST`, or `AVOID` for the next session.

Intraday audit ranking is independent of Swing/Position pattern weighting. The score has two explicit surfaces: Opportunity 60 points (liquidity 10, RVOL strength 15, range expansion 10, closing strength 10, RVOL acceleration 5, leadership 10) and Probability 40 points (trend quality 10, benchmark-relative RS20 10, sector-relative strength 5, gap sustainability 5, reversal risk 5, exhaustion risk 5). The displayed score is coverage-adjusted: raw points are divided by the available factor weight and multiplied by 100; unavailable context is excluded from the denominator rather than treated as weak evidence, while measured zero remains available and contributes zero points. Confidence is available weight as a percentage and reduces Tradability through `normalized score * confidence`. The audit then adds a current-quote validation score for today follow-through, gap retention, and post-breakout hold, and subtracts only quality penalties: liquidity weakness below 5 points (-10) or below 3 points (-20), exhaustion (-15), and upper wick above 50% (-10). Missing RS20 and sector RS reduce coverage and confidence rather than applying fixed score penalties. Current classification uses eligibility/operator-risk plus Tradability: ELITE is at least 85, HIGH PRIORITY is 75-84.99, ACTIONABLE is 65-74.99, CANDIDATE is 55-64.99, WATCHLIST is 45-54.99, and scores below 45 are AVOID. The current classifier reports trend, RS20, and liquidity details and uses them in ranking/evidence, but its hard classification thresholds are the eligibility/operator-risk and Tradability rules above. Ranking is classification-first, then Tradability, RS20, RVOL, liquidity, and range expansion. Historical setup evidence also reports RVOL grades (A >5x, B 3-5x, C 2-3x) and ATR expansion grades (A >4 ATR, B 2-4 ATR, C 1.5-2 ATR). Generic pattern and breakout-quality factors are not used for audit ranking.

- `BUY` or `SHORT` requires a fresh quote, current-session opening range, VWAP, EMA5/EMA15 alignment, valid live RVOL, a directional stop, and a risk-approved position plan.
- `SELL` or `COVER` is emitted only for an existing paper position when the profile state machine reaches its stop, target, momentum, trend, or end-of-day exit.
- `NO TRADE` is returned for stale/missing quote data, missing volume, no validated setup, a failed breakout that falls back below resistance, or an open position without an exit condition.
- Swing BUY NOW is fail-closed: Darvas confirmation, volume confirmation, `breakout_close > pivot`, reference price at or above the breakout, a risk-approved plan, and R/R >= 1.5 are required. Invalid breakout ordering produces a wait/setup state and cannot create a BUY.
- The GET route is read-only. Use `POST /live-paper-demo` with `{"instrument_key":"...","execute":true}` only when you want the validated signal entered/exited in the paper ledger.
- Prices come from the provider response. The demo does not invent a current price. Targets use explicit 2R/3R/4R multiples of the measured entry-to-support risk distance.

Example:

```powershell
Invoke-RestMethod "http://localhost:8000/live-paper-demo?instrument_key=NSE_EQ%7CINE467B01029"
```

For a live paper watchlist without providing a stock:

```powershell
Invoke-RestMethod "http://localhost:8000/live-paper-top-trades?limit=5"
```

This discovers the configured NSE universe, evaluates fresh live data with bounded concurrency, checks profile-specific entry and exit state, and returns only actionable live paper decisions. An empty list means providers responded but no setup passed the rules. HTTP 502 means live providers could not supply data for the scan.

## Live Page Test

```powershell
python scripts/live_page_smoke.py
```

The scraper requires the Luna server to be running at `http://127.0.0.1:8000` (or set `LUNA_BASE_URL`). It verifies the served Audit page contract, disabled-audit fetch gating, Live Monitor default enablement, and observable live stream events. Set `LUNA_LIVE_INSTRUMENT` to override the instrument used by the live stream check.

## Project Status

The MVP intentionally does not claim full production readiness. PostgreSQL/TimescaleDB, Celery scheduling, deeper fundamentals, sector rotation, news sentiment expansion, broker switching, and multi-year batch backtesting are the next integration phases. Institutional MVP support now covers source-backed ownership, deal, delivery, accumulation, RS evidence, and Upstox FII/DII market flow, but it still requires broader authoritative feeds, freshness monitoring, and walk-forward validation before any live-trading use. The interfaces in `app/broker`, `app/market_data`, `app/alerts`, and the pure signal services are designed so those additions do not require rewriting paper-trading behavior.
