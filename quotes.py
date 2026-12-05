#!/usr/bin/env python3
"""Kursy dla Księgowego JDG: Yahoo chart v8 (serwerowo) + NBP (kursy walut).
Tylko biblioteka standardowa. Wynik: quotes.json (< 200 KB). Watchlista nie zawiera ilości ani wartości."""
import json, time, urllib.request, urllib.parse, datetime as dt, sys, math, re

UA = {'User-Agent': 'Mozilla/5.0 (ksiegowy-jdg quotes bot)'}
SYM_RE = re.compile(r'^[A-Z0-9.^-]{1,20}$')

def get(url, tries=3):
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=20) as r:
                return json.loads(r.read().decode('utf-8'))
        except Exception as e:
            if i == tries - 1:
                print('ERR', url, e, file=sys.stderr); return None
            time.sleep(2 + 3 * i)

def fin(x):
    return x is not None and isinstance(x, (int, float)) and math.isfinite(x) and 0 < x < 1e6

def yahoo(sym, rng, interval):
    j = get('https://query1.finance.yahoo.com/v8/finance/chart/%s?range=%s&interval=%s' % (urllib.parse.quote(sym), rng, interval))
    try:
        res = j['chart']['result'][0]
        ts = res['timestamp']; cl = res['indicators']['quote'][0]['close']; meta = res['meta']
    except Exception:
        return None
    ccy = meta.get('currency') or ''
    div = 100.0 if ccy in ('GBp', 'GBX') else 1.0
    if div != 1.0: ccy = 'GBP'
    pts = [(dt.datetime.utcfromtimestamp(t).date(), (c / div) if fin(c) else None) for t, c in zip(ts, cl)]
    last = meta.get('regularMarketPrice')
    return {'ccy': ccy.upper(), 'ex': meta.get('exchangeName', ''), 'pts': pts,
            'last': (last / div) if fin(last) else None,
            'lastD': dt.datetime.utcfromtimestamp(meta.get('regularMarketTime', ts[-1])).date().isoformat()}

def weekly(pts, since):
    """Zamknięcia piątkowe (krok 7 dni od pierwszego piątku >= since), luki = None."""
    d0 = since + dt.timedelta(days=(4 - since.weekday()) % 7)
    byd = {d: c for d, c in pts if c is not None}
    out, d, last = [], d0, None
    today = dt.date.today()
    keys = sorted(byd)
    j = 0
    while d <= today:
        while j < len(keys) and keys[j] <= d:
            last = byd[keys[j]]; j += 1
        out.append(round(last, 4) if last is not None else None)
        d += dt.timedelta(days=7)
    return d0.isoformat(), out

def nbp_hist(ccy, since):
    out = {}
    start = since
    while start <= dt.date.today():
        end = min(start + dt.timedelta(days=92), dt.date.today())
        j = get('https://api.nbp.pl/api/exchangerates/rates/a/%s/%s/%s/?format=json' % (ccy.lower(), start, end))
        for r in (j or {}).get('rates', []):
            out[dt.date.fromisoformat(r['effectiveDate'])] = r['mid']
        start = end + dt.timedelta(days=1); time.sleep(0.3)
    return out

def main():
    wl = json.load(open('watchlist.json'))
    since = dt.date.fromisoformat(wl.get('histFrom', '2020-01-01'))
    q = {}
    for it in wl.get('items', [])[:40]:
        sym = str(it.get('sym', '')).upper()
        if not SYM_RE.match(sym): continue
        w = yahoo(sym, '10y', '1wk'); time.sleep(0.6)
        d = yahoo(sym, '3mo', '1d'); time.sleep(0.6)
        if not w or not d or not fin(d['last']):
            print('skip', sym, file=sys.stderr); continue
        mp = {k: c for k, c in w['pts'] if c is not None}
        mp.update({k: c for k, c in d['pts'] if c is not None})
        allpts = sorted(mp.items())
        w0, ws = weekly(allpts, since)
        dd = [c for _, c in d['pts']][-30:]
        closes = [(dd_, c) for dd_, c in d['pts'] if c is not None]
        prev = closes[-2][1] if len(closes) >= 2 else None
        today = dt.date.today()
        m0 = next((c for dd_, c in reversed(closes) if dd_ < today.replace(day=1)), None)
        y0 = next((c for dd_, c in reversed(allpts) if dd_ < today.replace(month=1, day=1)), None)
        q[sym] = {'isin': it.get('isin', ''), 'name': str(it.get('name', sym))[:60], 'ccy': d['ccy'] or w['ccy'], 'ex': d['ex'][:20],
                  'last': round(d['last'], 4), 'd': d['lastD'], 'prev': prev and round(prev, 4), 'm0': m0 and round(m0, 4), 'y0': y0 and round(y0, 4),
                  'dd': [round(c, 4) if c is not None else None for c in dd], 'w0': w0, 'w': ws, 'src': 'yahoo'}
    fx = {}
    for c in wl.get('fx', []):
        h = nbp_hist(c, since)
        if not h: continue
        w0, ws = weekly(sorted(h.items()), since)
        last = max(h)
        fx[c.upper()] = {'d': last.isoformat(), 'r': h[last], 'w0': w0, 'w': [round(x, 4) if x else None for x in ws]}
    if not q:
        print('no quotes fetched — keeping old file', file=sys.stderr); sys.exit(0)
    try:
        old = json.load(open('quotes.json'))
        for k, v in old.get('q', {}).items():
            if k not in q: q[k] = v  # nie gubimy tickerów przy chwilowym błędzie
    except Exception:
        pass
    out = {'v': 1, 'updated': dt.datetime.utcnow().strftime('%Y-%m-%dT%H:%MZ'), 'q': q, 'fx': fx}
    s = json.dumps(out, separators=(',', ':'))
    if len(s) > 190000:
        for v in list(out['q'].values()) + list(out['fx'].values()):
            n = len(v['w'])
            if n > 260:
                v['w0'] = (dt.date.fromisoformat(v['w0']) + dt.timedelta(days=7 * (n - 260))).isoformat(); v['w'] = v['w'][-260:]
        s = json.dumps(out, separators=(',', ':'))
    open('quotes.json', 'w').write(s)
    print('ok', len(q), 'tickers', len(s), 'bytes')

if __name__ == '__main__':
    main()
