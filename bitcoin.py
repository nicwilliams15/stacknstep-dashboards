"""Bitcoin Cycle Dashboard -> docs/bitcoin.html

Data: Coin Metrics community API (PriceUSD, CapMVRVCur -> realized price = price / MVRV), alternative.me Fear & Greed.
"""
import bisect
import datetime as dt
import math

from common import (fetch, page, now_str, ms, esc, prev_snapshot, save_snapshot, changes_box, since_label,
                    positions, hold_badge)

HALVINGS = [dt.date(2012, 11, 28), dt.date(2016, 7, 9), dt.date(2020, 5, 11), dt.date(2024, 4, 20)]
NEXT_HALVING = dt.date(2028, 4, 15)   # estimate: ~every 210,000 blocks (~4 years); moves with block times
CM = ("https://community-api.coinmetrics.io/v4/timeseries/asset-metrics?assets=btc&metrics=PriceUSD,CapMVRVCur"
      "&frequency=1d&page_size=10000&start_time=2010-07-18")


def load():
    rows = fetch(CM, "cm_btc_price_mvrv")["data"]
    P, RP = [], []
    for r in rows:
        d = dt.date.fromisoformat(r["time"][:10])
        p = float(r["PriceUSD"]) if r.get("PriceUSD") else None
        m = float(r["CapMVRVCur"]) if r.get("CapMVRVCur") else None
        if p:
            P.append((d, p))
            if m:
                RP.append((d, p / m))
    fg = fetch("https://api.alternative.me/fng/?limit=0&format=json", "fear_greed")["data"]
    FG = sorted((dt.datetime.fromtimestamp(int(x["timestamp"]), dt.timezone.utc).date(), int(x["value"]),
                 x["value_classification"]) for x in fg)
    return P, RP, FG


def sma(series, n):
    out, s = [], 0.0
    for i, (d, v) in enumerate(series):
        s += v
        if i >= n:
            s -= series[i - n][1]
        if i >= n - 1:
            out.append((d, s / n))
    return out


ZONES = [(20, "Bottom zone", "#2ecc71"), (40, "Cheap", "#8fd14f"), (60, "Middle", "#ffc53d"),
         (80, "Hot", "#ff8c42"), (101, "Top zone", "#ff5a5f")]
WEIGHTS = dict(mvrv=0.35, w200=0.25, drawdown=0.20, timing=0.10, mood=0.10)
PART_NAMES = dict(mvrv="Price vs realized price", w200="Price vs 200-week avg", drawdown="Distance from ATH",
                  timing="Days since halving", mood="Fear & Greed")


def zone(score):
    return next((n, c) for lim, n, c in ZONES if score < lim)


def timing_score(days):
    """Past peaks came ~370-550 days after a halving, lows ~890-910 days after."""
    if days <= 520:
        return 30 + 70 * days / 520
    if days <= 900:
        return 100 - 100 * (days - 520) / 380
    return min(30.0, 30 * (days - 900) / 560)


def cycle_scores(P, rp_map, wma, FG):
    """Daily 0-100 cycle score. Percentiles only use history up to that day (no peeking at the future)."""
    fg_map = {d: v for d, v, _ in FG}
    wmap = dict(wma)
    mv_hist, w_hist, out, ath = [], [], [], 0.0
    for d, p in P:
        ath = max(ath, p)
        r = rp_map.get(d)
        if r:
            bisect.insort(mv_hist, p / r)
        w = wmap.get(d)
        if w:
            bisect.insort(w_hist, p / w)
        if not (r and w) or len(w_hist) < 30:
            continue
        h = max(x for x in HALVINGS if x <= d)
        parts = dict(mvrv=100 * bisect.bisect_left(mv_hist, p / r) / len(mv_hist),
                     w200=100 * bisect.bisect_left(w_hist, p / w) / len(w_hist),
                     drawdown=max(0.0, min(100.0, 100 * (1 + (p / ath - 1) / 0.85))),
                     timing=timing_score((d - h).days),
                     mood=fg_map.get(d))
        wsum = sum(WEIGHTS[k] for k, v in parts.items() if v is not None)
        score = sum(WEIGHTS[k] * v for k, v in parts.items() if v is not None) / wsum
        out.append((d, round(score), {k: None if v is None else round(v) for k, v in parts.items()}))
    return out


def gauge(score):
    cx, cy, r = 160, 150, 120
    def pt(a, rr):
        return cx + rr * math.cos(math.radians(a)), cy - rr * math.sin(math.radians(a))
    arcs, lo = "", 0
    for lim, name, col in ZONES:
        hi = min(lim, 100)
        a0, a1 = 180 - lo * 1.8, 180 - hi * 1.8
        (x0, y0), (x1, y1) = pt(a0, r), pt(a1, r)
        arcs += f'<path d="M{x0:.1f} {y0:.1f} A{r} {r} 0 0 1 {x1:.1f} {y1:.1f}" stroke="{col}" stroke-width="22" fill="none" opacity=".9"/>'
        lo = hi
    nx, ny = pt(180 - score * 1.8, r - 30)
    name, col = zone(score)
    return (f'<svg viewBox="0 0 320 200" style="width:100%;max-width:340px;display:block;margin:0 auto">{arcs}'
            f'<line x1="{cx}" y1="{cy}" x2="{nx:.1f}" y2="{ny:.1f}" stroke="#ececf0" stroke-width="4" stroke-linecap="round"/>'
            f'<circle cx="{cx}" cy="{cy}" r="8" fill="#ececf0"/>'
            f'<text x="{cx}" y="{cy + 40}" text-anchor="middle" fill="{col}" font-size="34" font-weight="800">{score}</text>'
            f'<text x="28" y="{cy + 22}" fill="#8c8c99" font-size="12">0 · lows</text>'
            f'<text x="292" y="{cy + 22}" fill="#8c8c99" font-size="12" text-anchor="end">tops · 100</text></svg>'
            f'<div style="text-align:center;font-weight:800;font-size:18px;color:{col}">{name}</div>')


def build():
    P, RP, FG = load()
    last_d, price = P[-1]
    rp_map = dict(RP)
    rp = rp_map.get(last_d) or RP[-1][1]
    wma = sma(P, 1400)
    w200 = wma[-1][1]
    ath_d, ath = max(P, key=lambda x: x[1])
    dd = price / ath - 1
    since_h = (last_d - HALVINGS[-1]).days
    fg_d, fg_v, fg_c = FG[-1]
    held = positions()
    scores = cycle_scores(P, rp_map, wma, FG)
    score, parts = scores[-1][1], scores[-1][2]
    sc_map = {d: (sc, pt) for d, sc, pt in scores}

    # ---- past cycles: peak between halvings, bottom after the peak
    bounds = HALVINGS + [last_d + dt.timedelta(days=1)]
    cycles = []
    for i in range(len(HALVINGS)):
        # bull top = highest close within ~2 years of the halving; low = lowest close after it, before the next halving
        seg = [x for x in P if bounds[i] <= x[0] < min(bounds[i + 1], HALVINGS[i] + dt.timedelta(days=730))]
        pk_d, pk = max(seg, key=lambda x: x[1])
        after = [x for x in P if pk_d <= x[0] < bounds[i + 1]]
        bt_d, bt = min(after, key=lambda x: x[1])
        cycles.append(dict(halving=HALVINGS[i], peak_d=pk_d, peak=pk, bottom_d=bt_d, bottom=bt,
                           dd=bt / pk - 1, peak_days=(pk_d - HALVINGS[i]).days, bottom_days=(bt_d - HALVINGS[i]).days,
                           bottom_after_peak=(bt_d - pk_d).days))
    cur = cycles[-1]
    days_since_peak = (last_d - cur["peak_d"]).days

    # ---- stretches below realized price
    below, start = [], None
    for d, p in P:
        r = rp_map.get(d)
        if r is None:
            continue
        if p < r and start is None:
            start = d
        elif p >= r and start is not None:
            if (d - start).days >= 14:
                below.append((start, d))
            start = None
    if start is not None:
        below.append((start, None))

    # ---- same-day-since-peak comparison (past bears)
    def dd_at(c, n):
        tgt = c["peak_d"] + dt.timedelta(days=n)
        v = next((p for d, p in P if d >= tgt), None)
        return None if v is None else v / c["peak"] - 1

    same_day = [(c["peak_d"].year, dd_at(c, days_since_peak)) for c in cycles[:-1]]

    # ---- chart data (thin the daily series for size)
    def thin(s, k):
        return [[ms(d), round(v, 2)] for i, (d, v) in enumerate(s) if i % k == 0 or i == len(s) - 1]

    overlay = []
    for c in cycles:
        base = next(p for d, p in P if d >= c["halving"])
        pts = [[(d - c["halving"]).days, round(p / base, 4)] for d, p in P if c["halving"] <= d <= c["halving"] + dt.timedelta(days=1500)]
        overlay.append(dict(name=f"{c['halving'].year} halving", pts=pts[::2] + [pts[-1]]))
    ddov = []
    for c in cycles:
        pts = [[(d - c["peak_d"]).days, round((p / c["peak"] - 1) * 100, 2)] for d, p in P
               if c["peak_d"] <= d <= c["peak_d"] + dt.timedelta(days=1100)]
        ddov.append(dict(name=f"From {c['peak_d'].strftime('%b %Y')} peak", pts=pts[::2] + [pts[-1]]))
    fg1 = [[ms(d), v] for d, v, _ in FG if d >= last_d - dt.timedelta(days=365)]

    data = dict(
        price=thin(P, 3), rp=thin(RP, 3), w200=thin(wma, 3),
        halvings=[ms(h) for h in HALVINGS], overlay=overlay, ddov=ddov, fg=fg1,
        now_day=since_h, now_peak_day=days_since_peak,
        score=[[ms(d), sc] for i, (d, sc, _) in enumerate(scores) if i % 3 == 0 or i == len(scores) - 1],
        turns=[dict(x=ms(d), label=f"{lab} {d.year}") for c in cycles for lab, d in (("top", c["peak_d"]), ("low", c["bottom_d"]))
               if d >= scores[0][0] and not (c is cur and lab == "low")],
    )

    # ---- this week's read (rules-based, same wording logic every refresh)
    bullets = []
    gap = price / rp - 1
    done = [b for b in below if b[1] is not None]
    n_below = len(done)
    yrs = sorted({b[0].year for b in done})
    yr_txt = ", ".join(str(y) for y in yrs)
    if abs(gap) < 0.01:
        bullets.append(f"<b>Right at realized price.</b> Bitcoin (${price:,.0f}) is sitting on the realized price "
                       f"(${rp:,.0f}), the average price every coin last moved at. The average holder is at break-even. "
                       f"Before now it spent 2+ weeks below it {n_below} times ({yr_txt}), all during bear-market lows.")
    elif gap < 0:
        cur_below = below[-1][0] if below and below[-1][1] is None else None
        bullets.append(f"<b>Below realized price.</b> Bitcoin (${price:,.0f}) is {abs(gap):.0%} under the realized price "
                       f"(${rp:,.0f}), the average price every coin last moved at. The average holder is underwater"
                       + (f", and has been since {cur_below.strftime('%b %-d')}" if cur_below else "")
                       + f". Before now it spent 2+ weeks below it {n_below} times ({yr_txt}), all during bear-market lows.")
    else:
        bullets.append(f"<b>Above realized price.</b> Bitcoin (${price:,.0f}) is {gap:.0%} above the realized price "
                       f"(${rp:,.0f}), the average price every coin last moved at. The average holder is in profit.")
    wgap = price / w200 - 1
    bullets.append(f"<b>200-week average:</b> ${w200:,.0f}. Bitcoin is {abs(wgap):.0%} {'above' if wgap >= 0 else 'below'} it. "
                   "Past bear markets bottomed near or under this line.")
    comp = " · ".join(f"{y}: {v:+.0%}" for y, v in same_day if v is not None)
    bullets.append(f"<b>Bear market check:</b> {days_since_peak} days after the {cur['peak_d'].strftime('%b %Y')} peak, Bitcoin is "
                   f"{dd:+.0%} off its high. Past bears at the same point: {comp}. Past full drops: "
                   + ", ".join(f"{c['dd']:.0%}" for c in cycles[:-1]) + ".")
    bot_days = [c["bottom_days"] for c in cycles[1:-1]]
    bullets.append(f"<b>Cycle timing:</b> day {since_h} after the April 2024 halving. The last two bear-market lows came "
                   f"{bot_days[0]} and {bot_days[1]} days after their halvings "
                   f"({cycles[1]['bottom_d'].strftime('%b %Y')}, {cycles[2]['bottom_d'].strftime('%b %Y')}).")
    mood = "fear" if fg_v < 45 else "greed" if fg_v > 55 else "neutral"
    bullets.append(f"<b>Mood:</b> Fear & Greed is {fg_v} ({esc(fg_c)}). "
                   + ("Extreme fear has tended to show up near lows, not highs." if fg_v <= 25 else
                      "Extreme greed has tended to show up near tops." if fg_v >= 75 else f"The crowd leans {mood}."))

    # ---- what changed since the last update (compare with the data on the previous run's date)
    prev_run, prev = prev_snapshot("bitcoin")
    prev_d = dt.date.fromisoformat(prev["date"]) if prev else last_d - dt.timedelta(days=1)
    pmap, wmap2, fgm = dict(P), dict(wma), {d: (v, c) for d, v, c in FG}
    def on(m, d):
        while d not in m and d > P[0][0]:
            d -= dt.timedelta(days=1)
        return m.get(d)
    p0, r0, w0 = on(pmap, prev_d), on(rp_map, prev_d), on(wmap2, prev_d)
    f0 = on(fgm, prev_d)
    s0 = (on(sc_map, prev_d) or (None,))[0]
    chg = []
    if p0:
        chg.append(f"Bitcoin <b class='{'up' if price >= p0 else 'dn'}'>{price / p0 - 1:+.1%}</b> (${p0:,.0f} → ${price:,.0f}).")
    def side(p_, r_):
        return "above" if p_ > r_ * 1.005 else "below" if p_ < r_ * 0.995 else "at"
    if r0 and side(p0, r0) != side(price, rp):
        chg.append({"above": "<b class='up'>Moved back above realized price.</b> The average holder is back in profit.",
                    "below": "<b class='dn'>Fell below realized price.</b> The average holder is now underwater.",
                    "at": "<b class='yl'>Now sitting right on realized price.</b> The average holder is at break-even."}[side(price, rp)])
    elif price < rp and below and below[-1][1] is None:
        chg.append(f"Day {(last_d - below[-1][0]).days + 1} below realized price (since {below[-1][0].strftime('%b %-d')}).")
    if w0 and side(p0, w0) != side(price, w200) and side(price, w200) != "at":
        chg.append("<b class='up'>Moved above the 200-week average.</b>" if side(price, w200) == "above" else "<b class='dn'>Fell below the 200-week average.</b>")
    low_d, low = min(((d, p) for d, p in P if d >= cur["peak_d"]), key=lambda x: x[1])
    if low_d > prev_d:
        chg.append(f"<b class='dn'>New low for this bear market:</b> ${low:,.0f}.")
    if s0 is not None and s0 != score:
        z0, z1 = zone(s0)[0], zone(score)[0]
        chg.append(f"Cycle score {s0} → <b>{score}</b>" + (f", moved from <b>{z0}</b> into <b>{z1}</b>." if z0 != z1 else "."))
    def fgz(v):
        return "extreme fear" if v < 25 else "fear" if v < 45 else "neutral" if v <= 55 else "greed" if v <= 75 else "extreme greed"
    if f0 and fgz(f0[0]) != fgz(fg_v):
        chg.append(f"Fear & Greed moved from {fgz(f0[0])} ({f0[0]}) to <b>{fgz(fg_v)} ({fg_v})</b>.")
    save_snapshot("bitcoin", dict(date=last_d.isoformat()))
    changes = changes_box(chg, since_label(prev_run))

    # ---- if it repeats: past bear-market drops applied to this cycle's peak
    rep = ""
    for c in cycles[:-1]:
        tgt = cur["peak"] * (1 + c["dd"])
        when = cur["peak_d"] + dt.timedelta(days=c["bottom_after_peak"])
        rep += (f"<tr><td class='l'>Like the {c['peak_d'].year} top → {c['bottom_d'].year} low</td><td class='dn hm'>{c['dd']:.0%}</td>"
                f"<td><b>${tgt:,.0f}</b></td><td class='dn'>{tgt / price - 1:+.0%}</td>"
                f"<td class='hm'>{when.strftime('%b %Y')}{' (passed)' if when < last_d else ''}</td></tr>")
    avg = sum(c["dd"] for c in cycles[:-1]) / len(cycles[:-1])
    rep += (f"<tr><td class='l'><b>Average of past bears</b></td><td class='dn hm'>{avg:.0%}</td><td><b>${cur['peak'] * (1 + avg):,.0f}</b></td>"
            f"<td class='dn'>{cur['peak'] * (1 + avg) / price - 1:+.0%}</td><td class='hm'></td></tr>")
    lv = (f"<tr><td class='l'>Lowest so far this bear ({low_d.strftime('%b %-d')})</td><td class='dn hm'>{low / cur['peak'] - 1:.0%}</td>"
          f"<td>${low:,.0f}</td><td>{low / price - 1:+.0%}</td><td class='hm'></td></tr>"
          f"<tr><td class='l'>Realized price</td><td class='hm'></td><td>${rp:,.0f}</td><td>{rp / price - 1:+.0%}</td><td class='hm'></td></tr>"
          f"<tr><td class='l'>200-week average</td><td class='hm'></td><td>${w200:,.0f}</td><td>{w200 / price - 1:+.0%}</td><td class='hm'></td></tr>")

    # ---- score parts + how it read at past turning points
    pbars = "".join(
        f"<div>{PART_NAMES[k]}</div><div class='bar'><i style='width:{v}%;background:{zone(v)[1]}'></i></div><div style='text-align:right'><b>{v}</b></div>"
        for k, v in parts.items() if v is not None)
    turns = []
    for c in cycles:
        for lab, d in (("top", c["peak_d"]), ("low", c["bottom_d"])):
            if d in sc_map and not (c is cur and lab == "low"):
                turns.append(f"{d.strftime('%b %Y')} {lab}: <b style='color:{zone(sc_map[d][0])[1]}'>{sc_map[d][0]}</b>")
    turn_txt = " · ".join(turns)

    def card(k, v, n, cls=""):
        return f'<div class="card"><div class="k">{k}</div><div class="v {cls}">{v}</div><div class="n">{n}</div></div>'

    cards = "".join([
        card("Bitcoin" + hold_badge("BTC", held), f"${price:,.0f}", f"close {last_d.strftime('%b %-d')}"),
        card("Realized price", f"${rp:,.0f}", f"price is {gap:+.1%} vs it", "up" if gap >= 0.01 else "dn" if gap <= -0.01 else "yl"),
        card("200-week average", f"${w200:,.0f}", f"price is {wgap:+.0%} vs it", "up" if wgap >= 0 else "dn"),
        card("Off all-time high", f"{dd:.0%}", f"ATH ${ath:,.0f} · {ath_d.strftime('%b %-d, %Y')}", "dn" if dd < -0.2 else ""),
        card("Fear & Greed", f"{fg_v}", esc(fg_c), "dn" if fg_v < 30 else "up" if fg_v > 70 else "yl"),
        card("Since halving", f"{since_h} days", f"next ~{NEXT_HALVING.strftime('%b %Y')} (est.)", "or"),
    ])
    cyc_rows = "".join(
        f"<tr><td>{c['halving'].strftime('%b %-d, %Y')}</td><td>{c['peak_d'].strftime('%b %Y')}</td><td>${c['peak']:,.0f}</td>"
        f"<td>{c['peak_days']}</td><td>{c['bottom_d'].strftime('%b %Y')}{' (so far)' if c is cur else ''}</td>"
        f"<td>${c['bottom']:,.0f}</td>"
        f"<td class='dn'>{c['dd']:.0%}</td><td>{c['bottom_after_peak']}{' (so far)' if c is cur else ''}</td></tr>"
        for c in cycles)
    body = f"""
{changes}
<div class="grid g6">{cards}</div>
<div class="two" style="margin-top:12px">
<div class="card"><div class="k">StacknStep cycle score</div>{gauge(score)}
<p class="n" style="text-align:center;margin:4px 0 12px">Blends 5 signals into one number. Low = conditions that showed up near past cycle lows. High = near past tops.</p>
<div class="bars">{pbars}</div>
<p class="n" style="margin:12px 0 0">How it read at past turning points: {turn_txt}.</p></div>
<div><div class="k" style="margin:4px 0 8px">If this bear market repeats a past one</div>
<div class="tbl"><table><thead><tr><th>Scenario</th><th class="hm">Drop from peak</th><th>Price</th><th>From today</th><th class="hm">Low would land</th></tr></thead>
<tbody>{rep}<tr><td colspan="5" class="l" style="color:var(--dim);font-size:11px;letter-spacing:.8px">KEY LEVELS</td></tr>{lv}</tbody></table></div>
<p class="n" style="margin-top:8px">Past drops applied to the ${cur['peak']:,.0f} peak ({cur['peak_d'].strftime('%b %Y')}). "Low would land" uses the same number of days from peak to low. Not a forecast.</p></div>
</div>
<div class="read"><div class="k">This week's read · written from the numbers, same rules every update</div><ul>{''.join(f'<li>{b}</li>' for b in bullets)}</ul></div>

<h2>Price vs realized price and the 200-week average</h2>
<p class="sub">Log scale. Realized price = the average price every bitcoin last moved at. Dashed lines = halvings.</p>
<div class="btns" id="rng"><button class="btn" data-y="0">All</button><button class="btn on" data-y="4">4Y</button><button class="btn" data-y="1">1Y</button></div>
<div class="chart" id="c1"></div><div class="legend" id="l1"></div>

<div class="two">
<div><h2>Where are we in the cycle?</h2><p class="sub">Each cycle's price divided by its price on halving day. Log scale.</p>
<div class="chart" id="c2"></div><div class="legend" id="l2"></div></div>
<div><h2>Bear markets compared</h2><p class="sub">% off each cycle's peak, by days since the peak.</p>
<div class="chart" id="c3"></div><div class="legend" id="l3"></div></div>
</div>

<h2>Past cycles</h2><p class="sub">Peak and low between each halving and the next.</p>
<p class="swipe">Swipe the table sideways →</p><div class="tbl"><table><thead><tr><th>Halving</th><th>Peak</th><th>Peak price</th><th>Days after halving</th><th>Low</th><th>Low price</th><th>Drop</th><th>Days peak → low</th></tr></thead>
<tbody>{cyc_rows}</tbody></table></div>

<h2>Cycle score history</h2><p class="sub">Dashed lines mark past cycle tops and lows. Under 20 has lined up with bear-market lows, over 80 with tops.</p>
<div class="chart" id="c5"></div>

<h2>Fear & Greed, last 12 months</h2><p class="sub">0 = extreme fear, 100 = extreme greed.</p>
<div class="chart" id="c4"></div>
<p class="sub" style="margin-top:22px">Sources: Coin Metrics Community (price, MVRV → realized price), alternative.me (Fear & Greed).
Next halving date is an estimate. Past cycles don't guarantee the next one.</p>
"""
    js = r"""
const C=['#4c9bff','#2ecc71','#c678dd','#f7931a'];const money=v=>'$'+(v>=1000?Math.round(v).toLocaleString():v.toFixed(v<1?3:2));
function drawMain(yrs){const last=DATA.price[DATA.price.length-1][0];
 lineChart($('#c1'),{log:true,yfmt:v=>v>=1000?'$'+(v/1000)+'K':'$'+v,h:420,xmin:yrs?last-yrs*3.156e10:undefined,
 series:[{name:'Bitcoin',color:'#f7931a',pts:DATA.price,w:2,fmt:money},{name:'Realized price',color:'#4c9bff',pts:DATA.rp,w:2,fmt:money},
 {name:'200-week avg',color:'#2ecc71',pts:DATA.w200,w:2,dash:'6 4',fmt:money}],
 marks:DATA.halvings.map(h=>({x:h,label:'halving'}))})}
legend($('#l1'),[{name:'Bitcoin',color:'#f7931a'},{name:'Realized price',color:'#4c9bff'},{name:'200-week average',color:'#2ecc71'}]);
drawMain(4);document.querySelectorAll('#rng .btn').forEach(b=>b.onclick=()=>{document.querySelectorAll('#rng .btn').forEach(x=>x.classList.remove('on'));b.classList.add('on');drawMain(+b.dataset.y)});
lineChart($('#c2'),{W:620,log:true,xType:'num',xlabel:'Day',h:330,yfmt:v=>v+'x',series:DATA.overlay.map((s,i)=>({name:s.name,color:C[i],pts:s.pts,w:i==3?2.6:1.6,fmt:v=>v.toFixed(2)+'x'})),
 marks:[{x:DATA.now_day,label:'today',color:'#ffffff88'}]});
legend($('#l2'),DATA.overlay.map((s,i)=>({name:s.name,color:C[i]})));
lineChart($('#c3'),{W:620,xType:'num',xlabel:'Day',h:330,yfmt:v=>v+'%',series:DATA.ddov.map((s,i)=>({name:s.name,color:C[i],pts:s.pts,w:i==3?2.6:1.6,fmt:v=>v.toFixed(0)+'%'})),
 marks:[{x:DATA.now_peak_day,label:'today',color:'#ffffff88'}]});
legend($('#l3'),DATA.ddov.map((s,i)=>({name:s.name,color:C[i]})));
lineChart($('#c4'),{h:220,ymin:0,ymax:100,yfmt:v=>v,series:[{name:'Fear & Greed',color:'#ffc53d',pts:DATA.fg,w:2}],
 hlines:[{y:25,label:'extreme fear',color:'#ff5a5f88'},{y:75,label:'extreme greed',color:'#2ecc7188'}]});
lineChart($('#c5'),{h:260,ymin:0,ymax:100,yfmt:v=>v,series:[{name:'Cycle score',color:'#f7931a',pts:DATA.score,w:1.8}],
 hlines:[{y:20,label:'bottom zone',color:'#2ecc7188'},{y:80,label:'top zone',color:'#ff5a5f88'}],
 marks:DATA.turns.map(t=>({x:t.x,label:t.label,color:t.label.startsWith('top')?'#ff5a5f99':'#2ecc7199'}))});
"""
    page("bitcoin.html", "Bitcoin Cycle Dashboard",
         "Where Bitcoin sits in its 4-year cycle: price vs the average holder's cost, past bear markets, and the crowd's mood.",
         body, data, now_str(), js)
    return dict(price=price, rp=rp, w200=w200, fg=fg_v, dd=dd, score=score, parts=parts)


if __name__ == "__main__":
    print(build())
