"""Market Map -> docs/market.html

Sector and theme ETFs vs the S&P 500 (SPY): rotation map (relative strength vs momentum), weekly heat map,
returns table. Data: Yahoo Finance daily closes (dividend-adjusted).
"""
import datetime as dt

from common import (yahoo, page, now_str, ms, pct, esc, ago, ytd_base, prev_snapshot, save_snapshot, changes_box,
                    since_label, positions, hold_badge)

SECTORS = [("XLK", "Tech"), ("XLC", "Communications"), ("XLY", "Consumer Disc."), ("XLF", "Financials"),
           ("XLV", "Health Care"), ("XLI", "Industrials"), ("XLE", "Energy"), ("XLB", "Materials"),
           ("XLP", "Staples"), ("XLU", "Utilities"), ("XLRE", "Real Estate")]
THEMES = [("SMH", "Semiconductors"), ("IGV", "Software"), ("XBI", "Biotech"), ("GDX", "Gold miners"),
          ("ITA", "Aerospace & defense"), ("URA", "Uranium"), ("KRE", "Regional banks"), ("XHB", "Homebuilders"),
          ("TAN", "Solar"), ("ARKK", "Innovation (ARK)"), ("IBIT", "Bitcoin ETF"), ("WGMI", "Bitcoin miners"),
          ("IWM", "Small caps"), ("QQQ", "Nasdaq 100")]
MACRO = [("^VIX", "VIX"), ("^TNX", "10-yr yield"), ("DX-Y.NYB", "US dollar"), ("GC=F", "Gold"), ("BTC-USD", "Bitcoin")]
# Largest holdings per ETF (approximate, refresh a couple of times a year). Used for "names to look at" in
# groups that are leading or turning up. IBIT / IWM are skipped (single asset / too broad).
HOLDINGS = {
    "XLK": "NVDA AAPL MSFT AVGO ORCL CRM CSCO AMD PLTR IBM", "XLC": "META GOOGL NFLX TMUS DIS T VZ CMCSA EA TTWO",
    "XLY": "AMZN TSLA HD MCD BKNG TJX LOW SBUX NKE ORLY", "XLF": "BRK-B JPM V MA BAC WFC GS MS AXP SCHW",
    "XLV": "LLY JNJ ABBV UNH MRK ABT TMO ISRG AMGN BSX", "XLI": "GE CAT RTX UBER GEV BA HON UNP ETN DE",
    "XLE": "XOM CVX COP WMB EOG KMI SLB PSX MPC OKE", "XLB": "LIN SHW ECL APD NEM FCX CTVA MLM VMC NUE",
    "XLP": "COST WMT PG KO PM PEP MDLZ MO CL TGT", "XLU": "NEE SO CEG DUK VST AEP SRE D EXC XEL",
    "XLRE": "PLD AMT WELL EQIX SPG O DLR PSA CCI CBRE", "SMH": "NVDA TSM AVGO AMD ASML MU QCOM AMAT LRCX KLAC",
    "IGV": "ORCL MSFT CRM PLTR INTU NOW ADBE PANW CRWD APP", "XBI": "EXAS INSM ALNY SRPT VRTX NTRA UTHR BMRN IONS NBIX",
    "GDX": "NEM AEM WPM B FNV GFI KGC AU RGLD PAAS", "ITA": "GE RTX BA HWM LMT TDG GD NOC AXON LHX",
    "URA": "CCJ NXE UEC DNN LEU UUUU SMR", "KRE": "CFG HBAN RF TFC MTB FHN EWBC WBS ZION WAL",
    "XHB": "DHI LEN PHM NVR TOL BLDR LII TT JCI MAS", "TAN": "FSLR ENPH NXT RUN SEDG ARRY CSIQ SHLS",
    "ARKK": "TSLA COIN ROKU HOOD PLTR CRSP SHOP RBLX TEM AMD", "WGMI": "IREN CIFR MARA RIOT CLSK WULF HUT CORZ BTDR",
    "QQQ": "NVDA MSFT AAPL AMZN AVGO META GOOGL TSLA NFLX COST",
}
OFFENSE = ["XLK", "XLY", "XLC", "SMH", "IGV", "ARKK"]
DEFENSE = ["XLP", "XLU", "XLV", "XLRE"]
QUAD = {"Leading": "#2ecc71", "Weakening": "#ffc53d", "Lagging": "#ff5a5f", "Improving": "#4c9bff"}


def align(a, b):
    bm = dict(b)
    return [(d, v, bm[d]) for d, v in a if d in bm]


def sma_list(vals, n):
    out, s = [None] * len(vals), 0.0
    for i, v in enumerate(vals):
        s += v
        if i >= n:
            s -= vals[i - n]
        if i >= n - 1:
            out[i] = s / n
    return out


def weekly(series):
    wk = {}
    for d, v in series:
        wk[d.isocalendar()[:2]] = (d, v)
    return [wk[k] for k in sorted(wk)]


def rotation(rows):
    """rows [(d, close, spy)] -> list of (d, rs_ratio, rs_mom) using a JdK-style normalisation."""
    rel = [c / s for _, c, s in rows]
    base = sma_list(rel, 50)
    ratio = [None if b is None else 100 * r / b for r, b in zip(rel, base)]
    sm = [None] * len(ratio)
    for i in range(len(ratio)):            # 5-day smoothing so the map isn't jumpy
        w = [x for x in ratio[max(0, i - 4):i + 1] if x is not None]
        sm[i] = sum(w) / len(w) if len(w) == 5 else None
    out = []
    for i in range(len(sm)):
        if sm[i] is None or i < 10 or sm[i - 10] is None:
            continue
        out.append((rows[i][0], sm[i], 100 * sm[i] / sm[i - 10]))
    return out


def quad(x, y):
    return ("Leading" if y >= 100 else "Weakening") if x >= 100 else ("Improving" if y >= 100 else "Lagging")


def build():
    spy = yahoo("SPY")
    last = spy[-1][0]
    allt = SECTORS + THEMES
    rows, rrg, heat, rel_lines, rots, sers = [], [], [], {}, {}, {}
    held = positions()
    spy_w = weekly(spy)
    wk_ends = [d for d, _ in spy_w][-9:]
    for tk, name in allt:
        try:
            s = yahoo(tk)
        except Exception as e:   # noqa: BLE001
            print(f"  ! skip {tk}: {e}")
            continue
        al = align(s, spy)
        if len(al) < 120:
            continue
        ser = [(d, c) for d, c, _ in al]
        sp = [(d, x) for d, _, x in al]
        r = {}
        for lab, days in (("1W", 7), ("1M", 30), ("3M", 91), ("1Y", 365)):
            a, b = pct(ser[-1][1], ago(ser, days)), pct(sp[-1][1], ago(sp, days))
            r[lab] = a
            r[lab + "rel"] = None if a is None or b is None else a - b
        r["YTD"] = pct(ser[-1][1], ytd_base(ser))
        vals = [c for _, c in ser]
        m50, m200 = sma_list(vals, 50)[-1], sma_list(vals, 200)[-1]
        rot = rotation(al)
        rots[tk], sers[tk] = rot, al
        x, y = rot[-1][1], rot[-1][2]
        q = quad(x, y)
        q_prev = quad(rot[-6][1], rot[-6][2])
        trail = [[round(rot[i][1], 2), round(rot[i][2], 2)] for i in range(len(rot) - 21, len(rot), 5)]
        group = "Sector" if (tk, name) in SECTORS else "Theme"
        rows.append(dict(tk=tk, name=name, group=group, price=ser[-1][1], q=q, q_prev=q_prev, above50=ser[-1][1] > m50,
                         above200=m200 is not None and ser[-1][1] > m200, **r))
        rrg.append(dict(tk=tk, name=name, group=group, x=round(x, 2), y=round(y, 2), q=q, trail=trail))
        # weekly relative returns (last 8 complete-or-current weeks)
        wm, sm_ = dict(weekly(ser)), dict(spy_w)
        sw = weekly(ser)
        cells = []
        for i in range(1, len(wk_ends)):
            d0, d1 = wk_ends[i - 1], wk_ends[i]
            a0 = next((v for d, v in reversed(sw) if d <= d0), None)
            a1 = next((v for d, v in reversed(sw) if d <= d1), None)
            s0, s1 = sm_.get(d0), sm_.get(d1)
            cells.append(None if None in (a0, a1, s0, s1) else round(((a1 / a0) - (s1 / s0)) * 100, 2))
        heat.append(dict(tk=tk, name=name, group=group, cells=cells))
        one_y = [(d, c / x_) for d, c, x_ in al if d >= last - dt.timedelta(days=365)]
        b0 = one_y[0][1]
        rel_lines[tk] = [[ms(d), round((v / b0 - 1) * 100, 2)] for d, v in one_y[::2]] + [[ms(one_y[-1][0]), round((one_y[-1][1] / b0 - 1) * 100, 2)]]
    del wm

    macro = []
    for tk, name in MACRO:
        try:
            s = yahoo(tk, "1y")
            macro.append(dict(tk=tk, name=name, v=s[-1][1], w=pct(s[-1][1], ago(s, 7)), m=pct(s[-1][1], ago(s, 30))))
        except Exception as e:   # noqa: BLE001
            print(f"  ! macro {tk}: {e}")
    spy_vals = [c for _, c in spy]
    spy_200 = sma_list(spy_vals, 200)[-1]
    spy_card = dict(v=spy[-1][1], w=pct(spy[-1][1], ago(spy, 7)), m=pct(spy[-1][1], ago(spy, 30)),
                    ytd=pct(spy[-1][1], ytd_base(spy)), above200=spy[-1][1] > spy_200, gap200=spy[-1][1] / spy_200 - 1)

    # ---------------------------------------------------------------- read
    sec = [r for r in rows if r["group"] == "Sector"]
    thm = [r for r in rows if r["group"] == "Theme"]
    bullets = []
    bullets.append(f"<b>The S&P 500 (SPY)</b> is {spy_card['w']:+.1%} this week and {spy_card['m']:+.1%} over the past month, "
                   f"{abs(spy_card['gap200']):.0%} {'above' if spy_card['above200'] else 'below'} its 200-day average.")
    best = sorted(sec, key=lambda r: r["1Mrel"], reverse=True)
    bullets.append(f"<b>Leading sectors (1 month vs SPY):</b> " + ", ".join(f"{r['name']} {r['1Mrel'] * 100:+.1f} pts" for r in best[:3])
                   + f". <b>Lagging:</b> " + ", ".join(f"{r['name']} {r['1Mrel'] * 100:+.1f} pts" for r in best[-3:][::-1]) + ".")
    moved = [r for r in rows if r["q"] != r["q_prev"]]
    into_lead = [r["name"] for r in moved if r["q"] == "Leading"]
    into_lag = [r["name"] for r in moved if r["q"] == "Lagging"]
    into_imp = [r["name"] for r in moved if r["q"] == "Improving"]
    parts = []
    if into_lead:
        parts.append("moved into <span class='up'>Leading</span>: " + ", ".join(into_lead))
    if into_imp:
        parts.append("turning up (<span class='bl'>Improving</span>): " + ", ".join(into_imp))
    if into_lag:
        parts.append("slipped into <span class='dn'>Lagging</span>: " + ", ".join(into_lag))
    bullets.append("<b>Rotation this week:</b> " + ("; ".join(parts) if parts else "no group changed quadrant.") + ".")
    tb = sorted(thm, key=lambda r: r["1Mrel"], reverse=True)
    bullets.append(f"<b>Themes:</b> strongest {tb[0]['name']} ({tb[0]['1Mrel'] * 100:+.1f} pts vs SPY in a month) and "
                   f"{tb[1]['name']} ({tb[1]['1Mrel'] * 100:+.1f}); weakest {tb[-1]['name']} ({tb[-1]['1Mrel'] * 100:+.1f}).")
    up50 = sum(r["above50"] for r in sec)
    bullets.append(f"<b>Breadth:</b> {up50} of {len(sec)} sectors are above their 50-day average.")
    vix = next((m for m in macro if m["tk"] == "^VIX"), None)
    if vix:
        regime = "calm" if vix["v"] < 16 else "normal" if vix["v"] < 22 else "stressed" if vix["v"] < 30 else "panicked"
        bullets.append(f"<b>Volatility:</b> VIX at {vix['v']:.1f} ({regime}).")

    # ---- plain English, 3 lines
    def avg_rel(tks):
        xs = [r["1Mrel"] for r in rows if r["tk"] in tks and r["1Mrel"] is not None]
        return sum(xs) / len(xs) if xs else 0
    tone = ("Stocks are in an uptrend" if spy_card["above200"] and up50 >= 6 else
            "Stocks are in an uptrend, but fewer groups are joining in" if spy_card["above200"] else
            "Stocks are in a downtrend" if up50 <= 3 else "Stocks are below their long-term trend")
    line1 = (f"{tone}: the S&P 500 is {abs(spy_card['gap200']):.0%} {'above' if spy_card['above200'] else 'below'} its 200-day average "
             f"and {up50} of 11 sectors are above their 50-day.")
    off, dfn = avg_rel(OFFENSE), avg_rel(DEFENSE)
    if off - dfn > 0.015:
        line2 = "Investors are taking risk: growth groups (tech, semis, software) are beating the safe ones (staples, utilities, health care) this month."
    elif dfn - off > 0.015:
        line2 = "Money is hiding in safety: staples, utilities and health care are beating tech and growth this month."
    else:
        line2 = "No clear risk-on or risk-off tilt this month: growth and safe groups are moving about the same."
    imp = sorted([r for r in rows if r["q"] == "Improving"], key=lambda r: r["1Wrel"] or -9, reverse=True)
    lead = sorted([r for r in rows if r["q"] == "Leading"], key=lambda r: r["1Mrel"] or -9, reverse=True)
    if imp:
        line3 = (f"Watch {imp[0]['name']}" + (f" and {imp[1]['name']}" if len(imp) > 1 else "")
                 + ": starting to beat the market after lagging." + (f" Still leading: {', '.join(r['name'] for r in lead[:3])}." if lead else ""))
    else:
        line3 = ("Leaders right now: " + ", ".join(r["name"] for r in lead[:3]) + ".") if lead else "No group is clearly leading the market right now."
    plain = f'<div class="plain"><p>① {line1}</p><p>② {line2}</p><p>③ {line3}</p></div>'

    # ---- what changed since the last update
    prev_run, prev = prev_snapshot("market")
    last_d = spy[-1][0]
    prev_d = dt.date.fromisoformat(prev["date"]) if prev else spy[-2][0]
    def at_or_before(seq, d, idx=0):
        best = None
        for item in seq:
            if item[0] <= d:
                best = item
            else:
                break
        return best
    chg, moves = [], []
    names = {t: n for t, n in SECTORS + THEMES}
    for tk, rot in rots.items():
        old = at_or_before(rot, prev_d)
        if old and old[0] < rot[-1][0]:
            q0, q1 = quad(old[1], old[2]), quad(rot[-1][1], rot[-1][2])
            if q0 != q1:
                chg.append(f"<b>{names[tk]}</b> ({tk}) moved from {q0} into <b style='color:{QUAD[q1]}'>{q1}</b>.")
        o = at_or_before(sers[tk], prev_d)
        if o and o[0] < sers[tk][-1][0]:
            c1, s1 = sers[tk][-1][1], sers[tk][-1][2]
            moves.append((tk, (c1 / o[1] - 1) - (s1 / o[2] - 1)))
    sp0 = at_or_before(spy, prev_d)
    if sp0 and sp0[0] < last_d:
        chg.insert(0, f"S&P 500 <b class='{'up' if spy[-1][1] >= sp0[1] else 'dn'}'>{spy[-1][1] / sp0[1] - 1:+.1%}</b> since then.")
        old200 = sma_list([c for d, c in spy if d <= sp0[0]], 200)[-1]
        if (sp0[1] > old200) != spy_card["above200"]:
            chg.insert(1, "<b class='up'>S&P 500 moved back above its 200-day average.</b>" if spy_card["above200"]
                       else "<b class='dn'>S&P 500 fell below its 200-day average.</b>")
    if moves:
        moves.sort(key=lambda x: x[1])
        chg.append("Best vs the S&P since then: " + ", ".join(f"{names[t]} {m * 100:+.1f} pts" for t, m in moves[::-1][:2])
                   + ". Worst: " + ", ".join(f"{names[t]} {m * 100:+.1f} pts" for t, m in moves[:2]) + ".")
    if vix:
        vx = yahoo("^VIX", "1y")
        v0 = at_or_before(vx, prev_d)
        if v0 and (v0[1] < 20) != (vix["v"] < 20):
            chg.append(f"VIX {'rose above' if vix['v'] >= 20 else 'fell below'} 20 ({v0[1]:.1f} → {vix['v']:.1f}).")
    save_snapshot("market", dict(date=last_d.isoformat()))
    changes = changes_box(chg, since_label(prev_run))

    # ---- names to look at inside groups that are leading or turning up
    look = ""
    for r in sorted([r for r in rows if r["q"] in ("Leading", "Improving")], key=lambda r: (r["q"] != "Leading", -(r["1Mrel"] or 0))):
        hs = HOLDINGS.get(r["tk"])
        if not hs:
            continue
        perf = []
        for h in hs.split():
            try:
                hp = yahoo(h, "3mo")
                perf.append((h, pct(hp[-1][1], ago(hp, 30))))
            except Exception as e:   # noqa: BLE001
                print(f"  ! holding {h}: {e}")
        perf = [x for x in perf if x[1] is not None]
        perf.sort(key=lambda x: x[1], reverse=True)
        mine = [x for x in perf if x[0] in held and x not in perf[:3]]
        items = "".join(f"<div style='display:flex;justify-content:space-between'><span><b>{h}</b>{hold_badge(h, held)}</span>"
                        f"<span class='{'up' if v >= 0 else 'dn'}'>{v:+.1%}</span></div>" for h, v in perf[:3] + mine)
        look += (f"<div class='card'><div class='k' style='color:{QUAD[r['q']]}'>{r['q']}</div>"
                 f"<div style='font-weight:800;font-size:16px;margin:2px 0 8px'>{esc(r['name'])} <span style='color:var(--dim);font-weight:600'>{r['tk']}</span>{hold_badge(r['tk'], held)}</div>"
                 f"{items}<div class='n' style='margin-top:6px'>Best 1-month moves among its biggest holdings</div></div>")
    qlist = "".join(
        f"<div><div class='k' style='color:{QUAD[q]}'>{q}</div><div style='font-size:13.5px;margin-top:4px'>"
        + (", ".join(f"{r['name']}" for r in rows if r["q"] == q) or "—") + "</div></div>"
        for q in ("Leading", "Improving", "Weakening", "Lagging"))

    def fp(v, rel=False, hm=False):
        if v is None:
            return f'<td data-v="-999" class="{"hm" if hm else ""}">—</td>'
        x = v * 100
        cls = ("up" if x > 0 else "dn" if x < 0 else "") + (" hm" if hm else "")
        return f'<td data-v="{x:.2f}" class="{cls}">{x:+.1f}{" pts" if rel else "%"}</td>'

    trs = "".join(
        f"<tr data-tk='{r['tk']}'><td class='l'><b>{r['tk']}</b>{hold_badge(r['tk'], held)} <span style='color:var(--dim)'>{esc(r['name'])}</span></td>"
        f"<td class='l hm'>{r['group']}</td><td class='l' data-v='{['Leading','Improving','Weakening','Lagging'].index(r['q'])}'>"
        f"<span class='pill' style='color:{QUAD[r['q']]};border-color:{QUAD[r['q']]}55'>{r['q']}</span></td>"
        + fp(r["1W"], hm=True) + fp(r["1Wrel"], True) + fp(r["1M"], hm=True) + fp(r["1Mrel"], True) + fp(r["3M"], hm=True) + fp(r["3Mrel"], True)
        + fp(r["YTD"], hm=True) + fp(r["1Y"], hm=True) + f"<td class='hm'>{'✓' if r['above50'] else '·'}</td><td class='hm'>{'✓' if r['above200'] else '·'}</td></tr>"
        for r in sorted(rows, key=lambda r: r["1Mrel"] or -9, reverse=True))

    def hcell(v):
        if v is None:
            return "<td>—</td>"
        a = min(1, abs(v) / 5)
        col = f"rgba(76,155,255,{0.15 + 0.6 * a:.2f})" if v > 0 else f"rgba(255,90,95,{0.15 + 0.6 * a:.2f})"
        return f"<td style='background:{col};text-align:center'>{v:+.1f}</td>"

    wk_labels = "".join(f"<th style='text-align:center'>{'This week' if i == 0 else 'wk to ' + d.strftime('%b %-d')}</th>"
                        for i, d in enumerate(wk_ends[1:][::-1]))   # newest week first
    hrows = "".join(f"<tr><td class='l'><b>{h['tk']}</b> <span style='color:var(--dim)'>{esc(h['name'])}</span></td>"
                    + "".join(hcell(v) for v in h["cells"][::-1]) + "</tr>"
                    for h in sorted(heat, key=lambda h: (h["group"] != "Sector", -(h["cells"][-1] or -99))))

    def card(k, v, n, cls=""):
        return f'<div class="card"><div class="k">{k}</div><div class="v {cls}">{v}</div><div class="n">{n}</div></div>'

    cards = card("S&P 500 (SPY)", f"{spy_card['w']:+.1%}", f"this week · {spy_card['m']:+.1%} 1M · {spy_card['ytd']:+.1%} YTD",
                 "up" if spy_card["w"] >= 0 else "dn")
    for m in macro:
        v = f"{m['v']:.2f}%" if m["tk"] == "^TNX" else f"${m['v']:,.0f}" if m["tk"] in ("GC=F", "BTC-USD") else f"{m['v']:.1f}"
        cards += card(m["name"], v, f"{m['w']:+.1%} this week · {m['m']:+.1%} 1M" if m["w"] is not None else "")

    data = dict(rrg=rrg, rel=rel_lines, quad=QUAD)
    body = f"""
{plain}
{changes}
<div class="grid g6">{cards}</div>
<div class="read"><div class="k">This week's read · written from the numbers, same rules every update</div><ul>{''.join(f'<li>{b}</li>' for b in bullets)}</ul></div>

<h2>Rotation map</h2>
<p class="sub">Right of center = beating the S&P over the past ~10 weeks. Above center = that lead is growing. Tails show the last 4 weeks.
Groups tend to rotate clockwise: Improving → Leading → Weakening → Lagging.</p>
<div class="btns" id="grp"><button class="btn on" data-g="Sector">Sectors</button><button class="btn" data-g="Theme">Themes</button><button class="btn" data-g="All">All</button></div>
<div class="chart" id="rrg"></div>
<div class="card" style="margin-top:10px"><div class="grid" style="grid-template-columns:repeat(auto-fit,minmax(200px,1fr))">{qlist}</div></div>

<h2>Names to look at</h2>
<p class="sub">Inside each group that's leading or turning up: the best 1-month performers among its biggest holdings. A starting list for research, not picks.</p>
<div class="grid g3">{look or '<div class="card">No group is leading or turning up right now.</div>'}</div>

<h2>Weekly scorecard vs the S&P</h2>
<p class="sub">Newest week on the left. Each cell = that week's return minus SPY's, in percentage points. Blue = beat the market, red = lagged.</p>
<p class="swipe">Swipe the table sideways →</p><div class="tbl"><table><thead><tr><th>Group</th>{wk_labels}</tr></thead><tbody>{hrows}</tbody></table></div>

<h2>Every group</h2>
<p class="sub">Click a header to sort. Click a row to chart it against the S&P. "pts" = percentage points ahead of or behind SPY.</p>
<p class="swipe">Phone view hides some columns. Turn sideways for all of them.</p><div class="tbl"><table class="sort" id="tbl"><thead><tr><th>Group</th><th class="l hm">Type</th><th class="l">Quadrant</th><th class="hm">1W</th><th>1W vs SPY</th><th class="hm">1M</th><th>1M vs SPY</th>
<th class="hm">3M</th><th>3M vs SPY</th><th class="hm">YTD</th><th class="hm">1Y</th><th class="hm">&gt;50d</th><th class="hm">&gt;200d</th></tr></thead><tbody>{trs}</tbody></table></div>
<h2 id="relh">Relative to the S&P, last 12 months</h2><p class="sub" id="rels">Pick a row above. Line going up = beating SPY.</p>
<div class="chart" id="relc"></div>
<p class="sub" style="margin-top:22px">Sources: Yahoo Finance (dividend-adjusted daily closes). ETFs stand in for each group:
{', '.join(f'{t} = {n}' for t, n in SECTORS + THEMES)}.</p>
"""
    js = r"""
function rrgChart(host,pts){host.innerHTML='';const cw=host.clientWidth-24,W=cw>0?Math.max(320,Math.min(1000,cw)):1000,
 H=W<640?Math.round(W*0.95):Math.round(W*0.56),L=W<640?26:40,R=20,T=20,B=36,DR=W<640?6:7,FS=W<640?11:13;
 const svg=svgEl('svg',{viewBox:`0 0 ${W} ${H}`},host);const all=pts.flatMap(p=>[[p.x,p.y],...p.trail]);
 let dx=Math.max(1.5,...all.map(a=>Math.abs(a[0]-100)))*1.12,dy=Math.max(1.5,...all.map(a=>Math.abs(a[1]-100)))*1.12;
 const X=x=>L+(W-L-R)*(x-(100-dx))/(2*dx),Y=y=>T+(H-T-B)*(1-(y-(100-dy))/(2*dy));
 const q=[['Improving',L,T,X(100),Y(100),DATA.quad.Improving],['Leading',X(100),T,W-R,Y(100),DATA.quad.Leading],
  ['Lagging',L,Y(100),X(100),H-B,DATA.quad.Lagging],['Weakening',X(100),Y(100),W-R,H-B,DATA.quad.Weakening]];
 q.forEach(([n,x0,y0,x1,y1,c])=>{svgEl('rect',{x:x0,y:y0,width:x1-x0,height:y1-y0,fill:c,opacity:.06},svg);
  const t=svgEl('text',{x:n=='Improving'||n=='Lagging'?x0+10:x1-10,y:n=='Improving'||n=='Leading'?y0+20:y1-10,fill:c,'font-size':14,'font-weight':700,
  'text-anchor':n=='Improving'||n=='Lagging'?'start':'end',opacity:.9},svg);t.textContent=n.toUpperCase()});
 svgEl('line',{x1:X(100),x2:X(100),y1:T,y2:H-B,stroke:'#ffffff33'},svg);svgEl('line',{x1:L,x2:W-R,y1:Y(100),y2:Y(100),stroke:'#ffffff33'},svg);
 const lx=svgEl('text',{x:W-R,y:H-10,fill:'#8c8c99','font-size':12,'text-anchor':'end'},svg);lx.textContent='relative strength vs SPY →';
 const ly=svgEl('text',{x:L-26,y:T+120,fill:'#8c8c99','font-size':12,transform:`rotate(-90 ${L-26} ${T+120})`},svg);ly.textContent='momentum →';
 const tip=document.createElement('div');tip.className='tip';host.appendChild(tip);
 pts.forEach(p=>{const c=DATA.quad[p.q];const tr=[...p.trail];
  svgEl('path',{d:tr.map((a,i)=>(i?'L':'M')+X(a[0])+' '+Y(a[1])).join(''),fill:'none',stroke:c,'stroke-width':1.6,opacity:.55},svg);
  tr.slice(0,-1).forEach(a=>svgEl('circle',{cx:X(a[0]),cy:Y(a[1]),r:2.5,fill:c,opacity:.5},svg));
  const dot=svgEl('circle',{cx:X(p.x),cy:Y(p.y),r:DR,fill:c,stroke:'#000',"stroke-width":1.5},svg);
  const t=svgEl('text',{x:X(p.x)+10,y:Y(p.y)+4,fill:'#ececf0','font-size':FS,'font-weight':600},svg);t.textContent=p.tk;
  const show=ev=>{const r=host.getBoundingClientRect();tip.innerHTML=`<b>${p.tk}</b> ${p.name}<br><span style="color:${c}">${p.q}</span>`;
   tip.style.display='block';tip.style.left=(ev.clientX-r.left+14)+'px';tip.style.top=(ev.clientY-r.top-10)+'px'};
  dot.addEventListener('mousemove',show);dot.addEventListener('click',show);dot.addEventListener('mouseleave',()=>tip.style.display='none')});}
function drawRRG(g){rrgChart($('#rrg'),DATA.rrg.filter(p=>g=='All'||p.group==g))}
drawRRG('Sector');document.querySelectorAll('#grp .btn').forEach(b=>b.onclick=()=>{document.querySelectorAll('#grp .btn').forEach(x=>x.classList.remove('on'));b.classList.add('on');drawRRG(b.dataset.g)});
function drawRel(tk){const row=DATA.rrg.find(p=>p.tk==tk);$('#relh').textContent=`${tk} (${row.name}) relative to the S&P, last 12 months`;
 lineChart($('#relc'),{h:300,yfmt:v=>(v>0?'+':'')+v+'%',hlines:[{y:0,color:'#ffffff55'}],series:[{name:tk+' vs SPY',color:DATA.quad[row.q],pts:DATA.rel[tk],w:2.2,fmt:v=>(v>0?'+':'')+v.toFixed(1)+'%'}]})}
document.querySelectorAll('#tbl tbody tr').forEach(tr=>{tr.style.cursor='pointer';tr.onclick=()=>drawRel(tr.dataset.tk)});
drawRel(document.querySelector('#tbl tbody tr').dataset.tk);
"""
    page("market.html", "Market Map",
         "Where money is rotating: every sector and theme measured against the S&P 500, updated every weekday.",
         body, data, now_str(), js)
    return dict(n=len(rows), leading=[r["tk"] for r in rows if r["q"] == "Leading"])


if __name__ == "__main__":
    print(build())
