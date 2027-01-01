"""Stock Quality Board -> docs/stocks.html

Scores the StacknStep watchlist on growth, cash generation, valuation and balance sheet.
Fundamentals: SEC EDGAR XBRL company facts (official 10-K / 10-Q numbers). Prices: Yahoo Finance.
Score = weighted percentile rank inside this watchlist, so it says "better or worse than the other names here".
"""
import datetime as dt

from common import (fetch, yahoo, page, now_str, pct, esc, ms, SEC_UA, prev_snapshot, save_snapshot, changes_box,
                    since_label, positions, hold_badge)

WATCHLIST = [
    ("NVDA", "AI chips"), ("AVGO", "AI chips"), ("AMD", "AI chips"), ("MRVL", "AI chips"), ("MU", "Memory"),
    ("LITE", "AI networking"), ("GOOGL", "Big tech"), ("MSFT", "Big tech"), ("AMZN", "Big tech"), ("META", "Big tech"),
    ("AAPL", "Big tech"), ("NFLX", "Media"), ("TSLA", "EV / robotics"), ("PLTR", "Software"), ("CRWD", "Software"),
    ("UBER", "Internet"), ("HOOD", "Fintech"), ("COIN", "Crypto"), ("MSTR", "Bitcoin treasury"), ("V", "Payments"),
    ("MA", "Payments"), ("LLY", "Health care"), ("COST", "Retail"), ("WMT", "Retail"), ("KO", "Staples"), ("PEP", "Staples"),
]
# Share counts the SEC feed can't give us (multi-class reporting). Update once a year from the 10-K.
SHARE_OVERRIDE = {"V": (1.93e9, "Visa reports shares by class only; we use ~1.93B as-converted class A shares from its 10-K.")}
NOT_SCORED = {"MSTR": "Bitcoin treasury company: its value is the bitcoin it holds, not its cash flow.",
              "ASST": "Bitcoin treasury company: its value is the bitcoin it holds, not its cash flow."}
# Tickers members asked for (added at the monthly update). Format: ("TICKER", "Group"). No member names here.
MEMBER_REQUESTS = []
NOT_STOCKS = {"BTC", "ETH", "SOL"}   # positions.json entries that aren't stocks

REV = ["RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues", "SalesRevenueNet",
       "RevenueFromContractWithCustomerIncludingAssessedTax", "RevenuesNetOfInterestExpense"]
GP = ["GrossProfit"]
COST = ["CostOfRevenue", "CostOfGoodsAndServicesSold", "CostOfGoodsSold"]
OCF = ["NetCashProvidedByUsedInOperatingActivities", "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations"]
CAPEX = ["PaymentsToAcquirePropertyPlantAndEquipment", "PaymentsToAcquireProductiveAssets",
         "PaymentsForCapitalImprovements"]
NI = ["NetIncomeLoss", "ProfitLoss"]
CASH = ["CashAndCashEquivalentsAtCarryingValue", "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents"]
STI = ["ShortTermInvestments", "MarketableSecuritiesCurrent", "AvailableForSaleSecuritiesDebtSecuritiesCurrent"]
DEBT = ["LongTermDebt", "LongTermDebtNoncurrent"]
DEBT_CUR = ["LongTermDebtCurrent", "DebtCurrent"]
SHARES = ["WeightedAverageNumberOfDilutedSharesOutstanding"]

WEIGHTS = dict(growth=0.30, fcf_margin=0.25, fcf_yield=0.20, gross_margin=0.15, balance=0.10)


def D(s):
    return dt.date.fromisoformat(s)


def entries(facts, names, unit="USD"):
    """Pick the concept (of the candidates) with the latest data; return deduped [(start, end, val, filed)]."""
    best, best_end = None, None
    for n in names:
        f = facts.get("us-gaap", {}).get(n)
        if not f or unit not in f["units"]:
            continue
        rows = f["units"][unit]
        end = max(D(r["end"]) for r in rows)
        if best_end is None or end > best_end:
            best, best_end = rows, end
    if best is None:
        return []
    dedup = {}
    for r in best:
        if r.get("form", "").split("/")[0] not in ("10-K", "10-Q", "10-KT", "8-K", "20-F", "40-F", "6-K"):
            continue
        key = (r.get("start"), r["end"])
        if key not in dedup or r["filed"] > dedup[key][3]:
            dedup[key] = (D(r["start"]) if r.get("start") else None, D(r["end"]), float(r["val"]), r["filed"])
    return list(dedup.values())


def quarters(rows):
    """Flow concept -> [(quarter_end, value)] from 3-month values and year-to-date differences."""
    dur = [(s, e, v) for s, e, v, _ in rows if s]
    annual_ends = {e for s, e, v in dur if 350 <= (e - s).days <= 380}
    starts = {}
    for s, e, v in dur:
        starts.setdefault(s, []).append((e, v))
    fy_starts = set()
    for s, lst in starts.items():
        lens = [(e - s).days for e, _ in lst]
        if any(170 <= L <= 190 or 260 <= L <= 285 or 350 <= L <= 380 for L in lens):
            fy_starts.add(s)
        elif any(0 < (s - ae).days <= 7 for ae in annual_ends):
            fy_starts.add(s)
    q = {}
    for s in fy_starts:
        cum = sorted(starts[s])
        prev_e, prev_v = s - dt.timedelta(days=1), 0.0
        for e, v in cum:
            L = (e - prev_e).days
            if 80 <= L <= 120:             # 12-16 week quarters (COST, PEP use 16-week ones)
                q[e] = v - prev_v
            prev_e, prev_v = e, v
    for s, e, v in dur:                    # direct 3-month values fill any gaps
        if 80 <= (e - s).days <= 120 and e not in q:
            q[e] = v
    out = sorted(q.items())
    merged = []                            # drop near-duplicate quarter ends (52/53-week calendars)
    for e, v in out:
        if merged and (e - merged[-1][0]).days < 60:
            merged[-1] = (e, v)
        else:
            merged.append((e, v))
    return merged


def ttm_series(qs):
    """[(end, ttm)] wherever 4 consecutive quarters exist."""
    out = []
    for i in range(3, len(qs)):
        win = qs[i - 3:i + 1]
        if all(70 <= (win[k + 1][0] - win[k][0]).days <= 125 for k in range(3)) and (win[-1][0] - win[0][0]).days <= 300:
            out.append((win[-1][0], sum(v for _, v in win)))
    return out


def latest_instant(rows):
    inst = [(e, v, f) for s, e, v, f in rows if s is None]
    if not inst:
        return None, None
    e, v, _ = max(inst, key=lambda x: (x[0], x[2]))
    return e, v


def at(series, end, tol=20):
    for e, v in series:
        if abs((e - end).days) <= tol:
            return v
    return None


def company(tk, cik):
    facts = fetch(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json", f"sec_{tk}", ua=SEC_UA,
                  max_age_h=20)["facts"]
    rev_rows = entries(facts, REV)
    rev_q = quarters(rev_rows)
    if len(rev_q) < 8:
        return None
    filed = max(f for s, e, v, f in rev_rows if s and 80 <= (e - s).days <= 380)
    gp_rows = entries(facts, GP)
    gp_q = quarters(gp_rows) if gp_rows else []
    if not gp_q:
        cost_q = dict(quarters(entries(facts, COST)))
        gp_q = [(e, v - cost_q[e]) for e, v in rev_q if e in cost_q]
    ocf_q = dict(quarters(entries(facts, OCF)))
    cap_q = dict(quarters(entries(facts, CAPEX)))
    fcf_q = [(e, v - cap_q.get(e, 0.0)) for e, v in sorted(ocf_q.items())]
    ni_q = quarters(entries(facts, NI))
    rev_t, gp_t, fcf_t, ni_t = ttm_series(rev_q), ttm_series(gp_q), ttm_series(fcf_q), ttm_series(ni_q)
    if not rev_t or not fcf_t:
        return None
    last = rev_t[-1][0]
    rev = rev_t[-1][1]
    rev_prev = at(rev_t, last - dt.timedelta(days=365), 25)
    fcf = at(fcf_t, last, 25)
    fcf_prev = at(fcf_t, last - dt.timedelta(days=365), 25)
    gp = at(gp_t, last, 25)
    ni = at(ni_t, last, 25)
    _, cash = latest_instant(entries(facts, CASH))
    _, sti = latest_instant(entries(facts, STI))
    _, debt = latest_instant(entries(facts, DEBT))
    _, debt_c = latest_instant(entries(facts, DEBT_CUR))
    sh_rows = entries(facts, SHARES, "shares")
    sh3 = sorted((e, v) for s, e, v, _ in sh_rows if s and 80 <= (e - s).days <= 120)
    shares = max(sh3)[1] if sh3 else None
    if tk in SHARE_OVERRIDE:
        shares = SHARE_OVERRIDE[tk][0]
    if shares is None:                     # fallback: as-converted shares = net income / diluted EPS
        eps = [(e, v) for s, e, v, _ in entries(facts, ["EarningsPerShareDiluted"], "USD/shares") if s and 80 <= (e - s).days <= 120]
        niq = dict(ni_q)
        for e, v in sorted(eps, reverse=True):
            if e in niq and v > 0:
                shares = niq[e] / v
                break
    if shares is None:
        dei = facts.get("dei", {}).get("EntityCommonStockSharesOutstanding", {}).get("units", {}).get("shares", [])
        if dei:
            le = max(r["end"] for r in dei)
            shares = sum(float(r["val"]) for r in dei if r["end"] == le)
    # rolling history for the compare charts
    hist = []
    for e, v in rev_t[-12:]:
        p = at(rev_t, e - dt.timedelta(days=365), 25)
        f = at(fcf_t, e, 25)
        hist.append(dict(q=e.isoformat(), g=None if not p else round((v / p - 1) * 100, 1),
                         m=None if f is None else round(f / v * 100, 1)))
    return dict(period=last, rev=rev, rev_g=pct(rev, rev_prev), gp=gp, fcf=fcf, fcf_g=pct(fcf, fcf_prev) if fcf_prev and fcf_prev > 0 else None,
                ni=ni, cash=(cash or 0) + (sti or 0), debt=(debt or 0) + (debt_c or 0) if debt is not None else (debt_c or 0),
                shares=shares, hist=hist, filed=filed, rev_t=rev_t, fcf_t=fcf_t, sh_q=sh3)


SPLITS = [2, 3, 4, 5, 8, 10, 15, 20, 25, 40, 50]


def split_fix(sh):
    """Older filings can report pre-split share counts; scale them to today's basis."""
    if not sh:
        return []
    out, factor = [sh[-1]], 1.0
    for i in range(len(sh) - 1, 0, -1):
        r = sh[i][1] / sh[i - 1][1]
        if r > 1.6:
            factor *= min(SPLITS, key=lambda k: abs(k - r))
        elif r < 0.625:
            factor /= min(SPLITS, key=lambda k: abs(k - 1 / r))
        out.append((sh[i - 1][0], sh[i - 1][1] * factor))
    return out[::-1]


def own_history(tk, c, cur_val, use_fcf):
    """How cheap is it vs its own past? Percentile of today's FCF yield (or sales yield) in the last ~10 years."""
    try:
        px = yahoo(tk, "10y", "1wk", raw=True)
    except Exception as e:   # noqa: BLE001
        print(f"  ! {tk} price history: {e}")
        return None
    sh = split_fix(c["sh_q"])
    base = c["fcf_t"] if use_fcf else c["rev_t"]
    hist = []
    for e, v in base:
        p = next((v2 for d2, v2 in reversed(px) if d2 <= e), None)
        if tk in SHARE_OVERRIDE:
            n = SHARE_OVERRIDE[tk][0]
        else:
            n = next((v2 for d2, v2 in reversed(sh) if d2 <= e + dt.timedelta(days=10) and (e - d2).days < 200), None)
        if p and n:
            hist.append((e, v / (p * n)))
    if len(hist) < 12 or cur_val is None:
        return None
    vals = [v for _, v in hist]
    pctl = round(100 * sum(1 for v in vals if v < cur_val) / len(vals))
    return dict(metric="FCF yield" if use_fcf else "Sales yield (1 ÷ P/S)", pct=pctl, since=hist[0][0].year,
                pts=[[ms(e), round(v * 100, 2)] for e, v in hist], cur=round(cur_val * 100, 2))


def pctrank(vals, v):
    xs = [x for x in vals if x is not None]
    if v is None or not xs:
        return None
    return sum(1 for x in xs if x < v) / max(1, len(xs) - 1) if len(xs) > 1 else 0.5


def build():
    tick = fetch("https://www.sec.gov/files/company_tickers.json", "sec_tickers", ua=SEC_UA, max_age_h=72)
    cik = {r["ticker"]: int(r["cik_str"]) for r in tick.values()}
    held = positions()
    wl = list(WATCHLIST)
    have = {t for t, _ in wl}
    for t, g in MEMBER_REQUESTS:
        if t not in have:
            wl.append((t, g))
            have.add(t)
    for t in held:
        if t not in have and t not in NOT_STOCKS:
            wl.append((t, "Our position"))
            have.add(t)
    requested = {t for t, _ in MEMBER_REQUESTS}
    rows = []
    for tk, group in wl:
        try:
            px = yahoo(tk, "1y")
        except Exception as e:   # noqa: BLE001
            print(f"  ! {tk}: {e}")
            continue
        try:
            c = company(tk, cik[tk]) if tk in cik else None
        except Exception as e:   # noqa: BLE001
            print(f"  ! {tk} SEC: {e}")
            c = None
        if not c:
            if tk not in held and tk not in requested:
                print(f"  ! {tk}: not enough filings")
                continue
            NOT_SCORED.setdefault(tk, "Not enough SEC filings to score yet.")
            c = dict(period=None, rev=None, rev_g=None, gp=None, fcf=None, fcf_g=None, ni=None, cash=0, debt=0,
                     shares=None, hist=[], filed=None, rev_t=[], fcf_t=[], sh_q=[])
        price = px[-1][1]
        hi = max(v for _, v in px)
        mcap = price * c["shares"] if c["shares"] else None
        r = dict(tk=tk, group=group, price=price, off_high=price / hi - 1, ret1y=pct(price, px[0][1]), mcap=mcap, **c)
        rv = c["rev"]
        r["gm"] = c["gp"] / rv if c["gp"] and rv else None
        r["fcf_m"] = c["fcf"] / rv if c["fcf"] is not None and rv else None
        r["ni_m"] = c["ni"] / rv if c["ni"] is not None and rv else None
        r["fcf_y"] = c["fcf"] / mcap if mcap and c["fcf"] is not None else None
        r["ps"] = mcap / rv if mcap and rv else None
        r["pe"] = mcap / c["ni"] if mcap and c["ni"] and c["ni"] > 0 else None
        r["net_cash"] = c["cash"] - c["debt"] if rv else None
        r["bal"] = r["net_cash"] / mcap if mcap and r["net_cash"] is not None else None
        r["held"], r["req"] = tk in held, tk in requested
        use_fcf = len(c["fcf_t"]) >= 12 and sum(1 for _, v in c["fcf_t"] if v > 0) / len(c["fcf_t"]) >= 0.8
        r["own"] = None if tk in NOT_SCORED or not rv else own_history(
            tk, c, r["fcf_y"] if use_fcf else (1 / r["ps"] if r["ps"] else None), use_fcf)
        rows.append(r)
        print(f"  {tk}: rev {(rv or 0) / 1e9:,.1f}B ({(r['rev_g'] or 0):+.0%}) mcap {mcap / 1e9 if mcap else 0:,.0f}B "
              f"period {c['period']} own {r['own']['pct'] if r['own'] else '-'}")

    scored = [r for r in rows if r["tk"] not in NOT_SCORED]
    keys = dict(growth="rev_g", fcf_margin="fcf_m", fcf_yield="fcf_y", gross_margin="gm", balance="bal")
    for r in rows:
        if r["tk"] in NOT_SCORED:
            r["score"], r["parts"] = None, {}
            continue
        parts, tot, wsum = {}, 0.0, 0.0
        for k, field in keys.items():
            p = pctrank([x[field] for x in scored], r[field])
            parts[k] = None if p is None else round(p * 100)
            if p is not None:
                tot += WEIGHTS[k] * p
                wsum += WEIGHTS[k]
        r["parts"] = parts
        r["score"] = round(100 * tot / wsum) if wsum else None

    def verdict(r):
        if r["tk"] in NOT_SCORED:
            return ("Not scored", "#8c8c99")
        if r["fcf"] is not None and r["fcf"] < 0:
            return ("Burning cash", "#ff5a5f")
        g, y = r["rev_g"] or 0, r["fcf_y"] or 0
        if y < 0.015 and g < 0.25:
            return ("Priced for perfection", "#ffc53d")
        if y >= 0.04 and g >= 0.10:
            return ("Cheap + growing", "#2ecc71")
        if g >= 0.30 and (r["fcf_m"] or 0) >= 0.20:
            return ("Fast + profitable", "#2ecc71")
        if g < 0.03:
            return ("Slow grower", "#8c8c99")
        return ("Balanced", "#4c9bff")

    for r in rows:
        r["verdict"], r["vcol"] = verdict(r)
    rows.sort(key=lambda r: (r["score"] is None, -(r["score"] or 0)))

    def b(v):
        if v is None:
            return "—"
        a = abs(v)
        return f"{'-' if v < 0 else ''}${a / 1e12:.2f}T" if a >= 1e12 else f"{'-' if v < 0 else ''}${a / 1e9:.1f}B" if a >= 1e9 else f"{'-' if v < 0 else ''}${a / 1e6:.0f}M"

    def p1(v, sign=True):
        return "—" if v is None else (f"{v * 100:+.0f}%" if sign else f"{v * 100:.0f}%")

    def cell(v, txt, good=None, hm=False):
        cls = ("" if good is None else ("up" if good else "dn")) + (" hm" if hm else "")
        return f'<td data-v="{-1e18 if v is None else v}" class="{cls}">{txt}</td>'

    def scol(s):
        return "#2ecc71" if s >= 70 else "#4c9bff" if s >= 50 else "#ffc53d" if s >= 30 else "#ff5a5f"

    trs = ""
    for i, r in enumerate(rows, 1):
        sc = r["score"]
        bar = (f"<div style='display:flex;align-items:center;gap:8px;justify-content:flex-end'><div style='width:40px;height:7px;"
               f"background:#2a2a31;border-radius:4px'><div style='width:{sc}%;height:7px;border-radius:4px;background:{scol(sc)}'>"
               f"</div></div><b>{sc}</b></div>") if sc is not None else "—"
        own = r["own"]
        owncell = ("<td data-v='-1'>—</td>" if not own else
                   f"<td data-v='{own['pct']}' class='{'up' if own['pct'] >= 70 else 'dn' if own['pct'] <= 30 else ''}'>"
                   f"{'Cheap' if own['pct'] >= 70 else 'Pricey' if own['pct'] <= 30 else 'Normal'} {own['pct']}</td>")
        trs += (f"<tr data-tk='{r['tk']}' class='row'><td class='l' title='{esc(r['group'])}'><b>{r['tk']}</b>{hold_badge(r['tk'], held)}"
                f"{'<span class=req>MEMBER PICK</span>' if r['req'] else ''}</td>"
                f"<td data-v='{-1 if sc is None else sc}'>{bar}</td>"
                f"<td class='l'><span class='pill' style='color:{r['vcol']};border-color:{r['vcol']}55'>{r['verdict']}</span></td>"
                + cell(r["rev_g"], p1(r["rev_g"]), (r["rev_g"] or 0) > 0)
                + cell(r["gm"], p1(r["gm"], False), hm=True)
                + cell(r["fcf_m"], p1(r["fcf_m"], False), None if r["fcf_m"] is None else r["fcf_m"] > 0, hm=True)
                + cell(r["fcf_y"], "—" if r["fcf_y"] is None else f"{r['fcf_y'] * 100:.1f}%")
                + owncell
                + cell(r["ps"], "—" if r["ps"] is None else f"{r['ps']:.1f}x", hm=True)
                + cell(r["pe"], "—" if r["pe"] is None else (">200x" if r["pe"] > 200 else f"{r['pe']:.0f}x"), hm=True)
                + cell(r["net_cash"], b(r["net_cash"]), None if r["net_cash"] is None else r["net_cash"] >= 0, hm=True)
                + cell(r["mcap"], b(r["mcap"]), hm=True)
                + cell(r["off_high"], p1(r["off_high"]), None)
                + f"<td class='hm'><input type='checkbox' class='cmp' value='{r['tk']}'></td></tr>")

    # ---- read
    sc_rows = [r for r in rows if r["score"] is not None]
    top = sc_rows[:3]
    cheap = [r for r in sc_rows if r["verdict"] == "Cheap + growing"]
    rich = [r for r in sc_rows if r["verdict"] == "Priced for perfection"]
    beaten = sorted([r for r in sc_rows if r["score"] >= 60], key=lambda r: r["off_high"])[:3]
    bullets = [
        "<b>Highest scores:</b> " + ", ".join(f"{r['tk']} ({r['score']})" for r in top)
        + ". The score ranks each company against the rest of this list on growth, cash profits, price and balance sheet.",
        ("<b>Cheap + growing</b> (free-cash-flow yield 4%+ and sales growing 10%+): " + ", ".join(r["tk"] for r in cheap) + ".")
        if cheap else "<b>Cheap + growing:</b> nothing on the list clears both bars (4%+ cash yield and 10%+ growth) right now.",
        ("<b>Priced for perfection</b> (under 1.5% cash yield with sub-25% growth): " + ", ".join(r["tk"] for r in rich)
         + ". Good businesses, but the price already expects a lot.") if rich else "",
        "<b>Good businesses, beaten-down prices</b> (score 60+, furthest off their 52-week high): "
        + ", ".join(f"{r['tk']} {r['off_high'] * 100:.0f}%" for r in beaten) + ".",
    ]
    cheap_own = [r for r in sc_rows if r["own"] and r["own"]["pct"] >= 70 and r["score"] >= 50]
    bullets.append(("<b>Cheap vs their own history</b> (score 50+, cash yield higher than 70% of the past ~10 years): "
                    + ", ".join(f"{r['tk']} ({r['own']['pct']})" for r in cheap_own) + ".") if cheap_own else
                   "<b>Cheap vs their own history:</b> no 50+ score name is cheaper than 70% of its own past right now.")
    bullets = [x for x in bullets if x]

    # ---- what changed since the last update
    prev_run, prev = prev_snapshot("stocks")
    chg = []
    pr = (prev or {}).get("rows", {})
    for r in rows:
        o = pr.get(r["tk"])
        if not o:
            continue
        s0, v0, per0, px0, g0 = o
        if r["period"] and per0 and r["period"].isoformat() != per0:
            chg.append(f"<b>{r['tk']}</b> reported a new quarter: sales growth {p1(g0)} → <b>{p1(r['rev_g'])}</b>"
                       + (f", score {s0} → <b>{r['score']}</b>" if s0 is not None and r["score"] is not None else "") + ".")
        elif r["verdict"] != v0:
            chg.append(f"<b>{r['tk']}</b> verdict changed: {v0} → <b style='color:{r['vcol']}'>{r['verdict']}</b>.")
        elif s0 is not None and r["score"] is not None and abs(r["score"] - s0) >= 5:
            chg.append(f"<b>{r['tk']}</b> score {s0} → <b>{r['score']}</b> (mostly price).")
    movers = sorted([(r["tk"], r["price"] / pr[r["tk"]][3] - 1) for r in rows if r["tk"] in pr and pr[r["tk"]][3]],
                    key=lambda x: abs(x[1]), reverse=True)
    big = [m for m in movers if abs(m[1]) >= 0.07][:4]
    if big:
        chg.append("Big price moves: " + ", ".join(f"<span class='{'up' if m > 0 else 'dn'}'>{t} {m:+.0%}</span>" for t, m in big) + ".")
    if not prev:
        recent = sorted([r for r in rows if r["filed"] and (dt.date.today() - dt.date.fromisoformat(r["filed"])).days <= 14],
                        key=lambda r: r["filed"], reverse=True)
        chg = ["Tracking starts today: score, verdict and new-earnings changes show here from the next update."]
        if recent:
            chg.append("Filed in the last 2 weeks: " + ", ".join(f"{r['tk']} ({dt.date.fromisoformat(r['filed']).strftime('%b %-d')})" for r in recent) + ".")
    save_snapshot("stocks", dict(rows={r["tk"]: [r["score"], r["verdict"], r["period"].isoformat() if r["period"] else None,
                                                round(r["price"], 2), r["rev_g"]] for r in rows}))
    changes = changes_box(chg, since_label(prev_run))

    data = dict(rows=[dict(tk=r["tk"], group=r["group"], score=r["score"], parts=r["parts"], verdict=r["verdict"], own=r["own"],
                           filed=r["filed"], held=r["held"],
                           rev=r["rev"], rev_g=r["rev_g"], gm=r["gm"], fcf=r["fcf"], fcf_m=r["fcf_m"], fcf_y=r["fcf_y"],
                           ps=r["ps"], pe=r["pe"], ni_m=r["ni_m"], net_cash=r["net_cash"], mcap=r["mcap"], price=r["price"],
                           off_high=r["off_high"], ret1y=r["ret1y"], period=r["period"].isoformat() if r["period"] else None, hist=r["hist"],
                           note=NOT_SCORED.get(r["tk"], "")) for r in rows])
    wtxt = " · ".join(f"{k.replace('_', ' ')} {int(v * 100)}%" for k, v in WEIGHTS.items())
    req_txt = (f"Added from member requests: {', '.join(t for t, _ in MEMBER_REQUESTS)}. " if MEMBER_REQUESTS else "")
    body = f"""
{changes}
<div class="read"><div class="k">This week's read · written from the numbers, same rules every update</div><ul>{''.join(f'<li>{x}</li>' for x in bullets)}</ul></div>
<p class="sub" style="margin-top:12px"><b>This is not a buy list.</b> A high score means "strong business worth your research time", not "buy today".
Timing and levels live in the Stack Report.</p>

<h2>The board</h2>
<p class="sub">Click a header to sort. <b>Click a row</b> to see why it scored what it did. Tick two boxes to compare. All numbers are the last 12 months from each company's SEC filings.</p>
<p class="swipe">Phone view hides some columns. Turn sideways for all of them. Tap a row for details.</p>
<div class="tbl" style="max-height:none"><table class="sort" id="board" style="font-size:12.5px"><thead><tr><th class="l">Company</th><th>Score</th><th class="l">Verdict</th><th>Growth</th>
<th class="hm">Gross mgn</th><th class="hm">FCF mgn</th><th>FCF yld</th><th title="Today's FCF yield vs the company's own last ~10 years">Vs own past</th><th class="hm">P/S</th><th class="hm">P/E</th><th class="hm">Net cash</th><th class="hm">Mkt cap</th>
<th>Off high</th><th class="hm">Cmp</th></tr></thead><tbody>{trs}</tbody></table></div>

<div id="cmpbox" style="display:none"><h2 id="cmph">Compare</h2><p class="sub">Same data and rules as the board.</p>
<div class="two"><div class="tbl" id="cmpt"></div><div><div class="chart" id="cg"></div><div class="legend" id="lg"></div>
<div class="chart" id="cm" style="margin-top:12px"></div><div class="legend" id="lm"></div></div></div></div>

<div class="card" style="margin-top:14px"><b>Want a stock on the board?</b> Reply in the <b>Tools</b> post in the StacknStep Skool with the ticker.
We add member requests at each monthly update and tag them <span class="req">MEMBER PICK</span>. {req_txt}</div>

<h2>How the score works</h2>
<div class="card"><ul style="margin:4px 0;padding-left:18px">
<li><b>Sales growth</b>: last 12 months of revenue vs the 12 months before.</li>
<li><b>FCF margin</b>: free cash flow (cash from operations minus capital spending) as a share of sales. How much of each sales dollar turns into real cash.</li>
<li><b>FCF yield</b>: free cash flow divided by market value. Higher = cheaper for the cash it makes.</li>
<li><b>Gross margin</b>: sales minus the direct cost of what was sold. Pricing power.</li>
<li><b>Balance</b>: net cash (cash and short-term investments minus debt) as a share of market value.</li>
<li>Weights: {wtxt}. Each part is a percentile rank inside this watchlist (0 = worst here, 100 = best here).</li>
<li><b>Vs own past</b> (not part of the score): today's free-cash-flow yield ranked against the same company's last ~10 years of quarters.
90 = cheaper than 90% of its own past. Companies that often lose cash use sales yield (1 ÷ price-to-sales) instead.</li>
<li>Not scored: {'; '.join(f'{k}: {v}' for k, v in NOT_SCORED.items())}</li></ul></div>
<p class="sub" style="margin-top:22px">Sources: SEC EDGAR company facts (10-K and 10-Q filings), Yahoo Finance (prices).
Market cap uses diluted shares from the latest quarter. {' '.join(v[1] for v in SHARE_OVERRIDE.values())} Filings can be restated, and some companies label items differently,
so double-check any number before you act on it.</p>
"""
    js = r"""
const R=Object.fromEntries(DATA.rows.map(r=>[r.tk,r]));const C2=['#f7931a','#4c9bff'];
const B=v=>v==null?'—':(Math.abs(v)>=1e12?(v/1e12).toFixed(2)+'T':Math.abs(v)>=1e9?(v/1e9).toFixed(1)+'B':(v/1e6).toFixed(0)+'M').replace(/^(-?)/,'$1$');
const P=(v,s=true)=>v==null?'—':(s&&v>0?'+':'')+(v*100).toFixed(0)+'%';
function compare(a,b){const A=R[a],Bb=R[b];$('#cmpbox').style.display='block';$('#cmph').textContent=`${a} vs ${b}`;
 const rows=[['Score',x=>x.score??'—'],['Verdict',x=>x.verdict],['Sales (12 mo)',x=>B(x.rev)],['Sales growth',x=>P(x.rev_g)],['Gross margin',x=>P(x.gm,false)],
  ['Free cash flow',x=>B(x.fcf)],['FCF margin',x=>P(x.fcf_m,false)],['FCF yield',x=>x.fcf_y==null?'—':(x.fcf_y*100).toFixed(1)+'%'],
  ['Net margin',x=>P(x.ni_m,false)],['Price / sales',x=>x.ps==null?'—':x.ps.toFixed(1)+'x'],['P/E',x=>x.pe==null?'—':x.pe>200?'>200x':x.pe.toFixed(0)+'x'],
  ['Net cash',x=>B(x.net_cash)],['Market cap',x=>B(x.mcap)],['1-year return',x=>P(x.ret1y)],['Off 52-week high',x=>P(x.off_high)],
  ['Growth rank',x=>x.parts.growth??'—'],['Cash-margin rank',x=>x.parts.fcf_margin??'—'],['Value rank',x=>x.parts.fcf_yield??'—'],
  ['Latest quarter',x=>x.period]];
 $('#cmpt').innerHTML=`<table><thead><tr><th>Metric</th><th style="color:${C2[0]}">${a}</th><th style="color:${C2[1]}">${b}</th></tr></thead><tbody>`+
  rows.map(([k,f])=>`<tr><td class="l">${k}</td><td>${f(A)}</td><td>${f(Bb)}</td></tr>`).join('')+'</tbody></table>';
 const ser=(x,key,i)=>({name:x.tk,color:C2[i],w:2.4,pts:x.hist.filter(h=>h[key]!=null).map(h=>[Date.parse(h.q),h[key]]),fmt:v=>v.toFixed(1)+'%'});
 lineChart($('#cg'),{W:620,h:250,yfmt:v=>v+'%',hlines:[{y:0,color:'#ffffff44'}],series:[ser(A,'g',0),ser(Bb,'g',1)]});
 legend($('#lg'),[{name:'Sales growth (12 mo vs prior 12), by quarter',color:'#8c8c99'}]);
 lineChart($('#cm'),{W:620,h:250,yfmt:v=>v+'%',hlines:[{y:0,color:'#ffffff44'}],series:[ser(A,'m',0),ser(Bb,'m',1)]});
 legend($('#lm'),[{name:'Free-cash-flow margin (12 mo), by quarter',color:'#8c8c99'}]);}
const PN={growth:'Sales growth',fcf_margin:'Cash margin (FCF)',fcf_yield:'Value (FCF yield)',gross_margin:'Gross margin',balance:'Balance sheet'};
const zc=v=>v>=70?'#2ecc71':v>=50?'#4c9bff':v>=30?'#ffc53d':'#ff5a5f';
document.querySelectorAll('#board tbody tr.row').forEach(tr=>tr.addEventListener('click',ev=>{
 if(ev.target.closest('input'))return;const nx=tr.nextElementSibling;if(nx&&nx.classList.contains('det')){nx.remove();return}
 document.querySelectorAll('#board tr.det').forEach(x=>x.remove());const r=R[tr.dataset.tk];
 const d=document.createElement('tr');d.className='det';const n=tr.children.length;
 const bars=r.score==null?`<p class="n">${r.note||'Not scored.'}</p>`:`<div class="bars">`+Object.entries(PN).map(([k,lab])=>{const v=r.parts[k];
   return `<div>${lab}</div><div class="bar"><i style="width:${v??0}%;background:${v==null?'#444':zc(v)}"></i></div><div style="text-align:right"><b>${v??'—'}</b></div>`}).join('')+`</div>
   <p class="n" style="margin:8px 0 0">Each bar = rank inside this watchlist (100 = best here). Weights: growth 30%, cash margin 25%, value 20%, gross margin 15%, balance 10%.</p>`;
 const o=r.own;const ownTxt=o?`<b>${o.pct>=70?'Cheap':o.pct<=30?'Pricey':'Normal'} vs its own past.</b> ${o.metric} is ${o.cur.toFixed(1)}% today, higher than ${o.pct}% of quarters since ${o.since}.`:'Not enough history to compare with its own past.';
 const vw=tr.closest('.tbl').clientWidth-24;
 d.innerHTML=`<td colspan="${n}"><div class="two" style="position:sticky;left:12px;width:${vw}px"><div><div class="k" style="margin-bottom:8px">${r.tk} · why it scored ${r.score??'—'}${r.held?' <span class="hold">WE HOLD</span>':''}</div>${bars}
  <p class="n" style="margin-top:8px">${r.period?'Latest quarter '+r.period+(r.filed?' · filed '+r.filed:''):''}</p></div>
  <div><div class="k" style="margin-bottom:6px">Cheap or pricey vs its own history</div><p style="margin:0 0 6px;font-size:13.5px">${ownTxt}</p><div class="chart" id="oc"></div></div></div></td>`;
 tr.after(d);if(o)lineChart(d.querySelector('#oc'),{W:560,h:200,yfmt:v=>v+'%',hlines:[{y:o.cur,label:'today',color:'#f7931a99'}],
  series:[{name:o.metric,color:'#4c9bff',pts:o.pts,w:2,fmt:v=>v.toFixed(1)+'%'}]})}));
let picked=[];document.querySelectorAll('.cmp').forEach(cb=>cb.onchange=()=>{if(cb.checked){picked.push(cb.value);if(picked.length>2){const x=picked.shift();
 document.querySelector(`.cmp[value="${x}"]`).checked=false}}else picked=picked.filter(v=>v!==cb.value);
 if(picked.length==2){compare(picked[0],picked[1]);$('#cmpbox').scrollIntoView({behavior:'smooth'})}});
"""
    page("stocks.html", "Stock Quality Board",
         "Our watchlist scored on what the businesses actually earn: growth, real cash profits, price and balance sheet.",
         body, data, now_str(), js)
    return dict(n=len(rows), top=[(r["tk"], r["score"]) for r in rows[:5]])


if __name__ == "__main__":
    print(build())
