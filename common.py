"""Shared helpers for the StacknStep dashboards: cached HTTP fetches, Yahoo prices, and the HTML page shell.

Standard library only (certifi used if installed), so it runs anywhere Python 3.9+ runs.
"""
import datetime as dt
import html
import json
import os
import ssl
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(HERE, "data")
DOCS = os.path.join(HERE, "docs")
os.makedirs(CACHE, exist_ok=True)
os.makedirs(DOCS, exist_ok=True)

UA = "Mozilla/5.0"
SEC_UA = "Mozilla/5.0 research-client admin@example.com"   # SEC asks automated clients for a contact string

try:
    import certifi
    _CTX = ssl.create_default_context(cafile=certifi.where())
except ImportError:
    _CTX = ssl.create_default_context()

OFFLINE = os.environ.get("DASH_OFFLINE") == "1"   # rebuild pages from cached data only


def fetch(url, name, ua=UA, max_age_h=6, tries=3):
    """GET url as JSON, cached in data/<name>.json. Falls back to the cache if the network fails."""
    path = os.path.join(CACHE, name + ".json")
    fresh = os.path.exists(path) and time.time() - os.path.getmtime(path) < max_age_h * 3600
    if OFFLINE or fresh:
        with open(path) as f:
            return json.load(f)
    err = None
    for k in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": ua, "Accept": "application/json"})
            raw = urllib.request.urlopen(req, context=_CTX, timeout=40).read()
            data = json.loads(raw)
            with open(path, "w") as f:
                json.dump(data, f)
            return data
        except Exception as e:   # noqa: BLE001
            err = e
            time.sleep(1.5 * (k + 1))
    if os.path.exists(path):
        print(f"  ! {name}: network failed ({err}); using cached copy")
        with open(path) as f:
            return json.load(f)
    raise RuntimeError(f"{name}: {err}")


def yahoo(ticker, rng="2y", interval="1d", raw=False):
    """Daily closes [(date, close)] from Yahoo's chart API (split/dividend adjusted when available)."""
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{ticker}?range={rng}&interval={interval}&events=div,split"
    d = fetch(url, f"yahoo_{ticker}_{rng}_{interval}".replace("^", "_"))
    r = d["chart"]["result"][0]
    ts = r.get("timestamp") or []
    q = r["indicators"]
    closes = q["quote"][0]["close"] if raw else ((q.get("adjclose") or [{}])[0].get("adjclose") or q["quote"][0]["close"])
    out = []
    for t, c in zip(ts, closes):
        if c is None:
            continue
        day = dt.datetime.fromtimestamp(t, dt.timezone.utc).date()
        if out and out[-1][0] == day:
            out[-1] = (day, c)
        else:
            out.append((day, c))
    return out


def pct(a, b):
    return None if (a is None or b in (None, 0)) else a / b - 1


def ago(series, days):
    """Value of a [(date, v)] series on/just before (last date - days)."""
    target = series[-1][0] - dt.timedelta(days=days)
    best = None
    for d, v in series:
        if d <= target:
            best = v
        else:
            break
    return best


def ytd_base(series):
    y = series[-1][0].year
    base = None
    for d, v in series:
        if d.year < y:
            base = v
    return base


def esc(s):
    return html.escape(str(s))


# ---------------------------------------------------------------------------------------------- page shell
CSS = """
:root{--bg:#0b0b0d;--panel:#141417;--panel2:#1b1b20;--line:#2a2a31;--text:#ececf0;--dim:#8c8c99;--orange:#f7931a;
--green:#2ecc71;--red:#ff5a5f;--blue:#4c9bff;--yellow:#ffc53d}
*{box-sizing:border-box}html,body{margin:0;background:var(--bg);color:var(--text);
font:15px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",Inter,Roboto,Helvetica,Arial,sans-serif}
a{color:var(--orange);text-decoration:none}a:hover{text-decoration:underline}
.wrap{max-width:1180px;margin:0 auto;padding:22px 18px 60px}
header.top{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;
border-bottom:1px solid var(--line);padding-bottom:14px;margin-bottom:22px}
.brand{font-weight:800;letter-spacing:.3px;font-size:18px}.brand b{color:var(--orange)}
nav.tabs a{color:var(--dim);margin-left:16px;font-weight:600;font-size:14px}nav.tabs a.on{color:var(--text)}
h1{font-size:30px;line-height:1.15;margin:4px 0 6px}h2{font-size:19px;margin:34px 0 4px}
.sub{color:var(--dim);font-size:14px;margin:0 0 14px}
.stamp{display:inline-block;font-size:12px;color:var(--dim);border:1px solid var(--line);border-radius:20px;padding:3px 10px}
.grid{display:grid;gap:12px}.g6{grid-template-columns:repeat(auto-fit,minmax(165px,1fr))}.g3{grid-template-columns:repeat(auto-fit,minmax(280px,1fr))}
.card{background:var(--panel);border:1px solid var(--line);border-radius:14px;padding:14px 16px}
.k{font-size:11px;letter-spacing:.9px;text-transform:uppercase;color:var(--dim);font-weight:700}
.v{font-size:26px;font-weight:800;margin-top:2px}.n{font-size:13px;color:var(--dim)}
.up{color:var(--green)}.dn{color:var(--red)}.or{color:var(--orange)}.yl{color:var(--yellow)}.bl{color:var(--blue)}
.read{background:var(--panel);border:1px solid var(--line);border-left:3px solid var(--orange);border-radius:12px;padding:12px 18px;margin-top:14px}
.read li{margin:6px 0}.read ul{margin:6px 0;padding-left:18px}
.chart{background:var(--panel);border:1px solid var(--line);border-radius:14px;padding:10px 12px 6px;position:relative}
.chart svg{display:block;width:100%;height:auto}
.legend{display:flex;gap:14px;flex-wrap:wrap;font-size:12.5px;color:var(--dim);margin:6px 4px}
.legend i{display:inline-block;width:14px;height:3px;border-radius:2px;margin-right:6px;vertical-align:middle}
.btns{display:flex;gap:6px;flex-wrap:wrap;margin:8px 0}
.btn{background:var(--panel2);border:1px solid var(--line);color:var(--text);border-radius:8px;padding:5px 11px;font-size:13px;cursor:pointer}
.btn.on{border-color:var(--orange);color:var(--orange)}
.tip{position:absolute;pointer-events:none;background:#000d;border:1px solid var(--line);border-radius:8px;
padding:7px 10px;font-size:12.5px;white-space:nowrap;display:none;z-index:5}
table{width:100%;border-collapse:collapse;font-size:13.5px}th,td{padding:7px 8px;border-bottom:1px solid var(--line);text-align:right;white-space:nowrap}
th{color:var(--dim);font-size:11px;text-transform:uppercase;letter-spacing:.4px;cursor:pointer;user-select:none;position:sticky;top:0;background:var(--panel)}
th:first-child,td:first-child,th.l,td.l{text-align:left}
.tbl{background:var(--panel);border:1px solid var(--line);border-radius:14px;overflow:auto;max-height:720px}
tr:hover td{background:#ffffff08}
.pill{display:inline-block;font-size:11.5px;font-weight:700;border-radius:20px;padding:2px 9px;border:1px solid}
.two{display:grid;grid-template-columns:1fr 1fr;gap:12px}.two>*,.grid>*{min-width:0}@media(max-width:820px){.two{grid-template-columns:1fr}h1{font-size:24px}}
footer{color:var(--dim);font-size:12.5px;margin-top:40px;border-top:1px solid var(--line);padding-top:14px}
.chg{background:linear-gradient(90deg,#f7931a14,transparent);border:1px solid #f7931a44;border-radius:12px;padding:10px 16px;margin:14px 0}
.chg .k{color:var(--orange)}.chg ul{margin:6px 0 2px;padding-left:18px}.chg li{margin:4px 0}
.hold{display:inline-block;font-size:10px;font-weight:800;letter-spacing:.5px;color:#000;background:var(--orange);border-radius:5px;padding:1px 5px;margin-left:6px;vertical-align:2px}
.req{display:inline-block;font-size:10px;font-weight:800;letter-spacing:.5px;color:var(--blue);border:1px solid var(--blue);border-radius:5px;padding:0 4px;margin-left:6px;vertical-align:2px}
.plain{font-size:17px;line-height:1.55;margin:14px 0 4px}.plain p{margin:4px 0}
.swipe{display:none;color:var(--dim);font-size:12px;margin:0 0 6px}
.bars{display:grid;grid-template-columns:130px 1fr 38px;gap:6px 10px;align-items:center;font-size:13px}
.bar{height:8px;background:#2a2a31;border-radius:4px}.bar i{display:block;height:8px;border-radius:4px}
tr.det td{background:var(--panel2);white-space:normal;text-align:left}
@media(max-width:640px){
 .wrap{padding:14px 12px 50px}h1{font-size:22px}h2{font-size:17px;margin-top:28px}
 nav.tabs a{margin:0 12px 0 0;font-size:13px}header.top{margin-bottom:14px}
 .g6{grid-template-columns:repeat(2,1fr)}.v{font-size:20px}.card{padding:11px 12px}
 table{font-size:12.5px}th,td{padding:6px 7px}
 td:first-child{position:sticky;left:0;background:var(--panel);z-index:1}th:first-child{left:0;z-index:3}
 .tbl{max-height:none}.hm{display:none}.swipe{display:block}.plain{font-size:15.5px}
 .bars{grid-template-columns:100px 1fr 32px}
}
"""

JS = r"""
const $=s=>document.querySelector(s);
const fmtD=t=>{const d=new Date(t);return d.toLocaleDateString('en-US',{month:'short',day:'numeric',year:'numeric'})};
function svgEl(tag,attrs,parent){const e=document.createElementNS('http://www.w3.org/2000/svg',tag);
 for(const k in attrs)e.setAttribute(k,attrs[k]);if(parent)parent.appendChild(e);return e}
/* lineChart(host,{series:[{name,color,pts:[[x,y]],w,dash,fmt}],log,xType:'time'|'num',yfmt,xfmt,marks:[{x,label}],
   hlines:[{y,label,color}],h,ymin,ymax,xmin,xmax}) */
function lineChart(host,o){
 host.innerHTML='';const W0=o.W||1000,cw=host.clientWidth-24,W=cw>0?Math.max(320,Math.min(W0,cw)):W0,
  H=Math.round(Math.max(Math.min(o.h||380,230),(o.h||380)*W/W0)),L=10,R=W<500?58:74,T=14,B=30;
 const svg=svgEl('svg',{viewBox:`0 0 ${W} ${H}`},host);const tip=document.createElement('div');tip.className='tip';host.appendChild(tip);
 let xs=[],ys=[];o.series.forEach(s=>s.pts.forEach(p=>{if(p[1]!=null&&(!o.log||p[1]>0)){xs.push(p[0]);ys.push(p[1])}}));
 if(!xs.length)return;
 let x0=o.xmin??Math.min(...xs),x1=o.xmax??Math.max(...xs);
 const vis=[];o.series.forEach(s=>s.pts.forEach(p=>{if(p[0]>=x0&&p[0]<=x1&&p[1]!=null&&(!o.log||p[1]>0))vis.push(p[1])}));
 (o.hlines||[]).forEach(h=>vis.push(h.y));
 let y0=o.ymin??Math.min(...vis),y1=o.ymax??Math.max(...vis);
 const f=o.log?Math.log10:(v=>v);let a=f(y0),b=f(y1);const pad=(b-a)*0.06||1;a-=pad;b+=pad;
 const X=x=>L+(W-L-R)*(x-x0)/(x1-x0),Y=y=>T+(H-T-B)*(1-(f(y)-a)/(b-a));
 const g=svgEl('g',{},svg);
 // y grid
 let ticks=[];if(o.log){for(let e=Math.floor(a);e<=Math.ceil(b);e++)[1,2,5].forEach(m=>{const v=m*10**e;if(f(v)>=a&&f(v)<=b)ticks.push(v)})}
 else{const span=b-a,st=10**Math.floor(Math.log10(span/5)),m=[1,2,2.5,5,10].find(m=>span/(m*st)<=6)*st;for(let v=Math.ceil(a/m)*m;v<=b;v+=m)ticks.push(+v.toFixed(10))}
 if(o.log&&ticks.length>7)ticks=ticks.filter(v=>/^1|^5/.test(v.toExponential()));
 const yf=o.yfmt||(v=>v.toLocaleString());
 ticks.forEach(v=>{svgEl('line',{x1:L,x2:W-R,y1:Y(v),y2:Y(v),stroke:'#ffffff14'},g);
  const t=svgEl('text',{x:W-R+8,y:Y(v)+4,fill:'#8c8c99','font-size':12},g);t.textContent=yf(v)});
 // x ticks
 const xf=o.xfmt||(o.xType==='num'?(v=>v):(t=>new Date(t).getUTCFullYear()));
 const xt=[];if(o.xType==='num'){const span=x1-x0,st=10**Math.floor(Math.log10(span/6)),m=[1,2,2.5,5,10].find(m=>span/(m*st)<=8)*st;for(let v=Math.ceil(x0/m)*m;v<=x1;v+=m)xt.push(v)}
 else{const yrs=(x1-x0)/3.156e10;const d0=new Date(x0),d1=new Date(x1);
  if(yrs>2){const step=yrs>9?2:1;for(let y=d0.getUTCFullYear()+1;y<=d1.getUTCFullYear();y+=step)xt.push(Date.UTC(y,0,1))}
  else{const step=yrs>1?3:1;let d=new Date(Date.UTC(d0.getUTCFullYear(),d0.getUTCMonth()+1,1));while(d<=d1){xt.push(+d);d=new Date(Date.UTC(d.getUTCFullYear(),d.getUTCMonth()+step,1))}
   if(!o.xfmt)o.xfmtTick=t=>new Date(t).toLocaleDateString('en-US',{month:'short',timeZone:'UTC'})+(new Date(t).getUTCMonth()==0?" '"+String(new Date(t).getUTCFullYear()).slice(2):'')}}
 xt.filter(v=>X(v)>L+22&&X(v)<W-R-10).forEach(v=>{const t=svgEl('text',{x:X(v),y:H-8,fill:'#8c8c99','font-size':12,'text-anchor':'middle'},g);t.textContent=(o.xfmtTick||xf)(v)});
 (o.hlines||[]).forEach(h=>{svgEl('line',{x1:L,x2:W-R,y1:Y(h.y),y2:Y(h.y),stroke:h.color||'#ffffff55','stroke-dasharray':'5 5'},g);
  if(h.label){const t=svgEl('text',{x:L+6,y:Y(h.y)-6,fill:h.color||'#aaa','font-size':12},g);t.textContent=h.label}});
 (o.marks||[]).forEach(m=>{if(m.x<x0||m.x>x1)return;svgEl('line',{x1:X(m.x),x2:X(m.x),y1:T,y2:H-B,stroke:m.color||'#f7931a66','stroke-dasharray':'3 4'},g);
  const t=svgEl('text',{x:X(m.x)+4,y:T+12,fill:m.color||'#f7931a','font-size':11.5},g);t.textContent=m.label});
 o.series.forEach(s=>{let d='',pen=false;s.pts.forEach(p=>{if(p[0]<x0||p[0]>x1||p[1]==null||(o.log&&p[1]<=0)){pen=false;return}
  d+=(pen?'L':'M')+X(p[0]).toFixed(1)+' '+Y(p[1]).toFixed(1);pen=true});
  svgEl('path',{d,fill:'none',stroke:s.color,'stroke-width':s.w||2,'stroke-dasharray':s.dash||'','stroke-linejoin':'round',opacity:s.op||1},g)});
 const cross=svgEl('line',{y1:T,y2:H-B,stroke:'#ffffff40',display:'none'},svg);
 const dots=o.series.map(s=>svgEl('circle',{r:4,fill:s.color,display:'none'},svg));
 svg.addEventListener('mousemove',ev=>{const r=svg.getBoundingClientRect(),px=(ev.clientX-r.left)*W/r.width;
  const xv=x0+(px-L)/(W-L-R)*(x1-x0);if(xv<x0||xv>x1){tip.style.display='none';return}
  let rows=[];o.series.forEach((s,i)=>{let best=null,bd=Infinity;for(const p of s.pts){const dd=Math.abs(p[0]-xv);if(dd<bd&&p[1]!=null){bd=dd;best=p}}
   if(best&&bd<(x1-x0)*0.02&&best[0]>=x0&&best[0]<=x1){dots[i].setAttribute('cx',X(best[0]));dots[i].setAttribute('cy',Y(best[1]));dots[i].setAttribute('display','');
    rows.push(`<span style="color:${s.color}">●</span> ${s.name}: <b>${(s.fmt||yf)(best[1])}</b>`)}else dots[i].setAttribute('display','none')});
  cross.setAttribute('x1',px);cross.setAttribute('x2',px);cross.setAttribute('display','');
  tip.innerHTML=`<div style="color:#8c8c99">${o.xType==='num'?(o.xlabel||'')+' '+Math.round(xv):fmtD(xv)}</div>`+rows.join('<br>');
  tip.style.display='block';const hx=(px/W)*r.width;tip.style.left=(hx>r.width*0.6?hx-tip.offsetWidth-14:hx+14)+'px';tip.style.top='10px'});
 svg.addEventListener('mouseleave',()=>{tip.style.display='none';cross.setAttribute('display','none');dots.forEach(d=>d.setAttribute('display','none'))});
}
const isPhone=()=>window.innerWidth<=640;
function legend(host,items){host.innerHTML=items.map(i=>`<span><i style="background:${i.color}"></i>${i.name}</span>`).join('')}
/* sortable tables: <table class="sort"> with numeric data-v on cells */
function sortable(tbl){tbl.querySelectorAll('th').forEach((th,i)=>th.addEventListener('click',()=>{
 const body=tbl.tBodies[0],rows=[...body.rows],dir=th.dataset.dir=th.dataset.dir==='d'?'a':'d';
 rows.sort((r1,r2)=>{const a=r1.cells[i].dataset.v??r1.cells[i].textContent,b=r2.cells[i].dataset.v??r2.cells[i].textContent;
  const na=parseFloat(a),nb=parseFloat(b);const c=(!isNaN(na)&&!isNaN(nb))?na-nb:String(a).localeCompare(String(b));return dir==='d'?-c:c});
 body.querySelectorAll('tr.det').forEach(r=>r.remove());rows.filter(r=>!r.classList.contains('det')).forEach(r=>body.appendChild(r))}))}
document.addEventListener('DOMContentLoaded',()=>document.querySelectorAll('table.sort').forEach(sortable));
"""

PAGES = [("bitcoin.html", "Bitcoin Cycle"), ("market.html", "Market Map"), ("stocks.html", "Stock Quality")]


def page(fname, title, subtitle, body, data, updated, extra_js=""):
    tabs = "".join(f'<a href="{f}" class="{"on" if f == fname else ""}">{esc(t)}</a>' for f, t in PAGES)
    doc = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(title)} · StacknStep</title><meta name="robots" content="noindex">
<style>{CSS}</style></head><body><div class="wrap">
<header class="top"><div class="brand">Stack<b>n</b>Step <span style="color:var(--dim);font-weight:600">Dashboards</span></div>
<nav class="tabs">{tabs}</nav></header>
<span class="stamp">Updated {esc(updated)}</span>
<h1>{esc(title)}</h1><p class="sub">{subtitle}</p>
{body}
<footer>Built by StacknStep for members. Educational only, not financial advice. Data can be delayed or wrong;
check it before you act. Sources are listed on each page.</footer>
</div>
<script>const DATA={json.dumps(data, separators=(",", ":"))};</script>
<script>{JS}</script>
<script>{extra_js}</script>
</body></html>"""
    with open(os.path.join(DOCS, fname), "w") as f:
        f.write(doc)
    print(f"  wrote docs/{fname} ({len(doc) / 1024:.0f} KB)")


try:
    from zoneinfo import ZoneInfo
    ET = ZoneInfo("America/New_York")
except Exception:   # noqa: BLE001
    ET = dt.timezone(dt.timedelta(hours=-5))


def now_et():
    return dt.datetime.now(ET)


def now_str():
    return now_et().strftime("%b %-d, %Y · %-I:%M %p ET")


# ---------------------------------------------------------------------------------------------- what changed
STATE = os.path.join(HERE, "state", "history.json")   # committed, so each run can compare with the last one


def _state():
    try:
        with open(STATE) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def prev_snapshot(name):
    """Latest saved snapshot for this page from an EARLIER day than today (ET): (run_date, snap) or (None, None)."""
    today = now_et().date().isoformat()
    runs = [r for r in _state().get(name, []) if r["date"] < today]
    return (runs[-1]["date"], runs[-1]["snap"]) if runs else (None, None)


def save_snapshot(name, snap, keep=60):
    st = _state()
    today = now_et().date().isoformat()
    runs = [r for r in st.get(name, []) if r["date"] != today] + [dict(date=today, snap=snap)]
    st[name] = runs[-keep:]
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    with open(STATE, "w") as f:
        json.dump(st, f, indent=0, separators=(",", ":"))


def changes_box(items, since):
    if not items:
        items = ["Nothing major moved since the last update."]
    return (f'<div class="chg"><div class="k">What changed since {esc(since)}</div><ul>'
            + "".join(f"<li>{x}</li>" for x in items[:7]) + "</ul></div>")


def since_label(run_date):
    if not run_date:
        return "yesterday"
    d = dt.date.fromisoformat(run_date)
    return "the last update (" + d.strftime("%a %b %-d") + ")"


# ---------------------------------------------------------------------------------------------- our positions
def positions():
    """{ticker: note} from positions.json (edit that file when we open or close a position)."""
    try:
        with open(os.path.join(HERE, "positions.json")) as f:
            return {p["ticker"].upper(): p.get("note", "") for p in json.load(f)["positions"]}
    except (OSError, ValueError, KeyError):
        return {}


def hold_badge(tk, held):
    return f'<span class="hold" title="StacknStep holds this: see the Scorecard">WE HOLD</span>' if tk.upper() in held else ""


def ms(d):
    """date -> JS epoch ms (UTC midnight)."""
    return int(dt.datetime(d.year, d.month, d.day, tzinfo=dt.timezone.utc).timestamp() * 1000)
