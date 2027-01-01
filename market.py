"""Market Map -> docs/market.html

Sector and theme ETFs vs the S&P 500 (SPY): rotation map (relative strength vs momentum), weekly heat map,
returns table. Data: Yahoo Finance daily closes (dividend-adjusted).
"""
import datetime as dt

from common import yahoo, page, now_str, ms, pct, esc

SECTORS = [("XLK", "Tech"), ("XLC", "Communications"), ("XLY", "Consumer Disc."), ("XLF", "Financials"),
           ("XLV", "Health Care"), ("XLI", "Industrials"), ("XLE", "Energy"), ("XLB", "Materials"),
           ("XLP", "Staples"), ("XLU", "Utilities"), ("XLRE", "Real Estate")]
THEMES = [("SMH", "Semiconductors"), ("IGV", "Software"), ("XBI", "Biotech"), ("GDX", "Gold miners"),
          ("ITA", "Aerospace & defense"), ("URA", "Uranium"), ("KRE", "Regional banks"), ("XHB", "Homebuilders"),
          ("TAN", "Solar"), ("ARKK", "Innovation (ARK)"), ("IBIT", "Bitcoin ETF"), ("WGMI", "Bitcoin miners"),
          ("IWM", "Small caps"), ("QQQ", "Nasdaq 100")]
MACRO = [("^VIX", "VIX"), ("^TNX", "10-yr yield"), ("DX-Y.NYB", "US dollar"), ("GC=F", "Gold"), ("BTC-USD", "Bitcoin")]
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
    rows, rrg, heat, rel_lines = [], [], [], {}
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
            from common import ago
            a, b = pct(ser[-1][1], ago(ser, days)), pct(sp[-1][1], ago(sp, days))
            r[lab] = a
            r[lab + "rel"] = None if a is None or b is None else a - b
        from common import ytd_base
        r["YTD"] = pct(ser[-1][1], ytd_base(ser))
        vals = [c for _, c in ser]
        m50, m200 = sma_list(vals, 50)[-1], sma_list(vals, 200)[-1]
        rot = rotation(al)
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
            from common import ago
            macro.append(dict(tk=tk, name=name, v=s[-1][1], w=pct(s[-1][1], ago(s, 7)), m=pct(s[-1][1], ago(s, 30))))
        except Exception as e:   # noqa: BLE001
            print(f"  ! macro {tk}: {e}")
    from common import ago, ytd_base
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

    def fp(v, rel=False):
        if v is None:
            return '<td data-v="-999">—</td>'
        x = v * 100
        cls = "up" if x > 0 else "dn" if x < 0 else ""
        return f'<td data-v="{x:.2f}" class="{cls}">{x:+.1f}{" pts" if rel else "%"}</td>'

    trs = "".join(
        f"<tr data-tk='{r['tk']}'><td class='l'><b>{r['tk']}</b> <span style='color:var(--dim)'>{esc(r['name'])}</span></td>"
        f"<td class='l'>{r['group']}</td><td class='l' data-v='{['Leading','Improving','Weakening','Lagging'].index(r['q'])}'>"
        f"<span class='pill' style='color:{QUAD[r['q']]};border-color:{QUAD[r['q']]}55'>{r['q']}</span></td>"
        + fp(r["1W"]) + fp(r["1Wrel"], True) + fp(r["1M"]) + fp(r["1Mrel"], True) + fp(r["3M"]) + fp(r["3Mrel"], True)
        + fp(r["YTD"]) + fp(r["1Y"]) + f"<td>{'✓' if r['above50'] else '·'}</td><td>{'✓' if r['above200'] else '·'}</td></tr>"
        for r in sorted(rows, key=lambda r: r["1Mrel"] or -9, reverse=True))

    def hcell(v):
        if v is None:
            return "<td>—</td>"
        a = min(1, abs(v) / 5)
        col = f"rgba(76,155,255,{0.15 + 0.6 * a:.2f})" if v > 0 else f"rgba(255,90,95,{0.15 + 0.6 * a:.2f})"
        return f"<td style='background:{col};text-align:center'>{v:+.1f}</td>"

    wk_labels = "".join(f"<th style='text-align:center'>wk to {d.strftime('%b %-d')}</th>" for d in wk_ends[1:])
    hrows = "".join(f"<tr><td class='l'><b>{h['tk']}</b> <span style='color:var(--dim)'>{esc(h['name'])}</span></td>"
                    + "".join(hcell(v) for v in h["cells"]) + "</tr>"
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
<div class="grid g6">{cards}</div>
<div class="read"><div class="k">This week's read · written from the numbers, same rules every update</div><ul>{''.join(f'<li>{b}</li>' for b in bullets)}</ul></div>

<h2>Rotation map</h2>
<p class="sub">Right of center = beating the S&P over the past ~10 weeks. Above center = that lead is growing. Tails show the last 4 weeks.
Groups tend to rotate clockwise: Improving → Leading → Weakening → Lagging.</p>
<div class="btns" id="grp"><button class="btn on" data-g="Sector">Sectors</button><button class="btn" data-g="Theme">Themes</button><button class="btn" data-g="All">All</button></div>
<div class="chart" id="rrg"></div>

<h2>Weekly scorecard vs the S&P</h2>
<p class="sub">Each cell = that week's return minus SPY's, in percentage points. Blue = beat the market, red = lagged.</p>
<div class="tbl"><table><thead><tr><th>Group</th>{wk_labels}</tr></thead><tbody>{hrows}</tbody></table></div>

<h2>Every group</h2>
<p class="sub">Click a header to sort. Click a row to chart it against the S&P. "pts" = percentage points ahead of or behind SPY.</p>
<div class="tbl"><table class="sort" id="tbl"><thead><tr><th>Group</th><th class="l">Type</th><th class="l">Quadrant</th><th>1W</th><th>1W vs SPY</th><th>1M</th><th>1M vs SPY</th>
<th>3M</th><th>3M vs SPY</th><th>YTD</th><th>1Y</th><th>&gt;50d</th><th>&gt;200d</th></tr></thead><tbody>{trs}</tbody></table></div>
<h2 id="relh">Relative to the S&P, last 12 months</h2><p class="sub" id="rels">Pick a row above. Line going up = beating SPY.</p>
<div class="chart" id="relc"></div>
<p class="sub" style="margin-top:22px">Sources: Yahoo Finance (dividend-adjusted daily closes). ETFs stand in for each group:
{', '.join(f'{t} = {n}' for t, n in SECTORS + THEMES)}.</p>
"""
    js = r"""
function rrgChart(host,pts){host.innerHTML='';const W=1000,H=560,L=40,R=20,T=20,B=36;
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
  const dot=svgEl('circle',{cx:X(p.x),cy:Y(p.y),r:7,fill:c,stroke:'#000',"stroke-width":1.5},svg);
  const t=svgEl('text',{x:X(p.x)+10,y:Y(p.y)+4,fill:'#ececf0','font-size':13,'font-weight':600},svg);t.textContent=p.tk;
  dot.addEventListener('mousemove',ev=>{const r=host.getBoundingClientRect();tip.innerHTML=`<b>${p.tk}</b> ${p.name}<br><span style="color:${c}">${p.q}</span>`;
   tip.style.display='block';tip.style.left=(ev.clientX-r.left+14)+'px';tip.style.top=(ev.clientY-r.top-10)+'px'});
  dot.addEventListener('mouseleave',()=>tip.style.display='none')});}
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
