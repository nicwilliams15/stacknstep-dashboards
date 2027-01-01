# StacknStep Dashboards

Three member dashboards, rebuilt every weekday at 10:00 am ET and served by GitHub Pages from `docs/`.

| Page | What it shows | Data |
|---|---|---|
| `docs/bitcoin.html` | Bitcoin cycle: realized price, 200-week average, drawdown and cycle overlays, Fear & Greed | Coin Metrics community API, alternative.me |
| `docs/market.html` | Sector and theme ETFs vs SPY: rotation map, weekly scorecard, returns table | Yahoo Finance |
| `docs/stocks.html` | Watchlist quality score: growth, FCF margin, FCF yield, gross margin, net cash | SEC EDGAR company facts, Yahoo Finance |

## Run it

```
python3 build.py                 # fetch fresh data, rebuild every page
DASH_OFFLINE=1 python3 build.py  # rebuild from cached data only
```

Python 3.9+ standard library only (uses `certifi` if it's installed). Data is cached in `data/`, which is not committed.
If one source fails, that page keeps its last good version and `build.py` exits 1.

## Change things

- **Our positions:** edit `positions.json` when we open or close a trade. Those tickers get a WE HOLD badge everywhere,
  and held stocks not on the watchlist are added to the Stock Quality board automatically.
- **Member requests:** add `("TICKER", "Group")` to `MEMBER_REQUESTS` in `stocks.py` at the monthly update.
- **What changed banners:** each run saves a small snapshot to `state/history.json` (committed) and compares with the last one.
  The scheduled task must commit `docs/` **and** `state/`.

- Watchlist: `WATCHLIST` in `stocks.py`. Score weights: `WEIGHTS`.
- ETFs: `SECTORS` / `THEMES` in `market.py`.
- Next halving date: `NEXT_HALVING` in `bitcoin.py`.

Educational only, not financial advice.
