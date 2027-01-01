"""Build every StacknStep dashboard into docs/ (served by GitHub Pages).

    python3 build.py            # fetch fresh data and rebuild all pages
    DASH_OFFLINE=1 python3 build.py   # rebuild from cached data only

Each dashboard builds on its own: if one data source is down, that page keeps its last good version
and the others still update. Exit code is 1 if any page failed, so the scheduled task can report it.
"""
import sys
import traceback

import bitcoin
import market
import stocks
from common import page, now_str

DASHES = [
    ("bitcoin.html", "Bitcoin Cycle", "Where bitcoin sits in its 4-year cycle: realized price, 200-week average, drawdown vs past cycles, mood.", bitcoin),
    ("market.html", "Market Map", "Which sectors and themes are beating the S&P 500, and where money is rotating.", market),
    ("stocks.html", "Stock Quality", "Our watchlist scored on growth, real cash profits, price and balance sheet, from SEC filings.", stocks),
]


def main():
    ok, failed = [], []
    for fname, title, _, mod in DASHES:
        print(f"== {title}")
        try:
            print("  ", mod.build())
            ok.append(title)
        except Exception:   # noqa: BLE001
            traceback.print_exc()
            failed.append(title)
    cards = "".join(
        f'<a class="card" href="{f}" style="text-decoration:none;color:inherit;display:block">'
        f'<div class="v" style="font-size:22px">{t}</div><div class="n" style="margin-top:8px;font-size:14px">{d}</div></a>'
        for f, t, d, _ in DASHES)
    page("index.html", "StacknStep Dashboards", "Member tools, refreshed every weekday morning at 10am ET.",
         f'<div class="grid g3">{cards}</div>', {}, now_str())
    print(f"\nOK: {', '.join(ok) or 'none'}" + (f"\nFAILED: {', '.join(failed)}" if failed else ""))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
