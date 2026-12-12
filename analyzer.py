"""Analizador de mercado automatizado. Uso: python analyzer.py [--demo]
Descarga cotizaciones, puntua cada activo, avisa de oportunidades y genera docs/index.html"""
import sys, os, shutil, json, html, datetime as dt, urllib.request, urllib.parse
import numpy as np, pandas as pd
from zoneinfo import ZoneInfo

WATCHLIST = {  # nombre: (ticker Yahoo, divisa nativa o None)
    "Índices": {"S&P 500": ("^GSPC", None), "Nasdaq 100": ("^NDX", None), "IBEX 35": ("^IBEX", None),
                "Euro Stoxx 50": ("^STOXX50E", None), "DAX": ("^GDAXI", None), "Nikkei 225": ("^N225", None)},
    "Acciones": {"Apple": ("AAPL", "USD"), "Microsoft": ("MSFT", "USD"), "Nvidia": ("NVDA", "USD"),
                 "Inditex": ("ITX.MC", "EUR"), "Santander": ("SAN.MC", "EUR"),
                 "Iberdrola": ("IBE.MC", "EUR"), "Telefónica": ("TEF.MC", "EUR")},
    "ETFs / fondos": {"Vanguard FTSE All-World (VWCE)": ("VWCE.DE", "EUR"), "iShares MSCI World (IWDA)": ("IWDA.AS", "EUR"),
                      "iShares S&P 500 (CSPX)": ("SXR8.DE", "EUR"), "Vanguard S&P 500 (VOO)": ("VOO", "USD")},
    "Criptomonedas": {"Bitcoin": ("BTC-USD", "USD"), "Ethereum": ("ETH-USD", "USD"), "Solana": ("SOL-USD", "USD"),
                      "XRP": ("XRP-USD", "USD"), "BNB": ("BNB-USD", "USD"), "Cardano": ("ADA-USD", "USD"),
                      "Chainlink": ("LINK-USD", "USD"), "Avalanche": ("AVAX-USD", "USD")},
    "Meme coins": {"Dogecoin": ("DOGE-USD", "USD"), "Shiba Inu": ("SHIB-USD", "USD"), "Pepe": ("PEPE24478-USD", "USD"),
                   "Bonk": ("BONK-USD", "USD"), "dogwifhat": ("WIF-USD", "USD"), "Floki": ("FLOKI-USD", "USD")},
    "Materias primas": {"Oro": ("GC=F", "USD"), "Plata": ("SI=F", "USD"),
                        "Petróleo Brent": ("BZ=F", "USD"), "Gas natural": ("NG=F", "USD")},
    "Divisas": {"EUR/USD": ("EURUSD=X", None), "EUR/GBP": ("EURGBP=X", None), "USD/JPY": ("JPY=X", None)},
}
CURRENCIES = ["EUR", "USD", "GBP", "JPY", "CHF"]
WATCHLIST["Acciones"].update({"Amazon": ("AMZN", "USD"), "Alphabet": ("GOOGL", "USD"), "Meta": ("META", "USD"), "Tesla": ("TSLA", "USD"),
    "JPMorgan": ("JPM", "USD"), "Visa": ("V", "USD"), "Walmart": ("WMT", "USD"), "Coca-Cola": ("KO", "USD"), "Netflix": ("NFLX", "USD"),
    "AMD": ("AMD", "USD"), "BBVA": ("BBVA.MC", "EUR"), "Repsol": ("REP.MC", "EUR"), "Amadeus": ("AMS.MC", "EUR"), "CaixaBank": ("CABK.MC", "EUR")})
WATCHLIST["ETFs / fondos"].update({"Invesco Nasdaq 100 (QQQ)": ("QQQ", "USD"), "iShares Core MSCI World (EUNL)": ("EUNL.DE", "EUR")})
HORIZON = 20
FUND_CATS = ("Acciones", "ETFs / fondos", "Criptomonedas", "Meme coins", "Mis activos")
# Coste anual (TER) manual por ticker si Yahoo no lo tiene. Ejemplo: {"VWCE.DE": 0.0019}. Verifica en el KID del fondo.
TER_MANUAL = {}

def rsi(c, n=14):
    d = c.diff()
    up = d.clip(lower=0).ewm(alpha=1/n, adjust=False).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1/n, adjust=False).mean()
    return 100 - 100 / (1 + up / dn)

def analyze(c):
    c = c.dropna()
    if len(c) < 200:
        return None
    sma50, sma200 = c.rolling(50).mean().iloc[-1], c.rolling(200).mean().iloc[-1]
    macd = c.ewm(span=12, adjust=False).mean() - c.ewm(span=26, adjust=False).mean()
    hist = (macd - macd.ewm(span=9, adjust=False).mean()).iloc[-1]
    r = rsi(c).iloc[-1]
    last = c.iloc[-1]
    mom = last / c.iloc[-21] - 1
    ret = np.log(c).diff().dropna()
    vol = ret.tail(30).std() * np.sqrt(252)
    dd = last / c.tail(252).max() - 1
    # Puntuación técnica
    s, why = 0, []
    if last > sma50: s += 1; why.append("sobre media 50")
    else: s -= 1; why.append("bajo media 50")
    if sma50 > sma200: s += 1; why.append("tendencia alcista largo plazo")
    else: s -= 1; why.append("tendencia bajista largo plazo")
    if hist > 0: s += 1; why.append("MACD positivo")
    else: s -= 1; why.append("MACD negativo")
    if r > 70: s -= 1; why.append(f"sobrecompra (RSI {r:.0f})")
    elif r < 30: why.append(f"sobreventa (RSI {r:.0f}), posible rebote")
    if mom > 0.03: s += 1; why.append("buen momentum 1m")
    elif mom < -0.03: s -= 1; why.append("momentum 1m débil")
    if vol > 0.6: why.append("volatilidad muy alta")
    label = "Interesante" if s >= 3 else "Evitar" if s <= -2 else "Vigilar"
    # Escenario estadístico: tendencia log-lineal 60d con banda del 80 %
    y = np.log(c.tail(60).values); x = np.arange(60)
    slope, icpt = np.polyfit(x, y, 1)
    centre = icpt + slope * (59 + HORIZON)
    band = 1.28 * ret.tail(60).std() * np.sqrt(HORIZON)
    return dict(price=last, mom=mom, rsi=r, vol=vol, dd=dd, score=s, label=label, why=", ".join(why),
                f_mid=np.exp(centre) / last - 1, f_lo=np.exp(centre - band) / last - 1,
                f_hi=np.exp(centre + band) / last - 1)

def load(tickers, demo):
    """Devuelve {ticker: DataFrame Open/High/Low/Close}."""
    if demo:
        rng = np.random.default_rng(1); idx = pd.bdate_range(end=dt.date.today(), periods=300); out = {}
        for t in tickers:
            c = pd.Series(100 * np.exp(np.cumsum(rng.normal(0.0003, 0.02, 300))), index=idx)
            out[t] = pd.DataFrame({"Open": c.shift(1).fillna(c), "High": c * 1.01, "Low": c * 0.99, "Close": c})
        return out
    import yfinance as yf
    df = yf.download(tickers, period="2y", auto_adjust=True, group_by="ticker", progress=False)
    if not isinstance(df.columns, pd.MultiIndex): df = pd.concat({tickers[0]: df}, axis=1)
    out = {}
    for t in tickers:
        try:
            x = df[t][["Open", "High", "Low", "Close"]].dropna()
            if len(x): out[t] = x
        except Exception: pass
    return out

def hist(x):
    x = x.tail(520); idx = pd.DatetimeIndex(x.index)
    if idx.tz is not None: idx = idx.tz_localize(None)
    r = lambda col: [float(f"{v:.6g}") for v in x[col]]
    return {"d": [int(v) for v in (idx.normalize() - pd.Timestamp("1970-01-01")).days],
            "o": r("Open"), "h": r("High"), "l": r("Low"), "c": r("Close")}

def extras(demo):
    """Activos propios desde mis_activos.txt (TICKER o TICKER;Nombre)."""
    out = {}
    if not os.path.exists("mis_activos.txt"): return out
    for line in open("mis_activos.txt", encoding="utf-8"):
        parts = [x.strip() for x in line.split("#")[0].split(";")]
        if not parts[0]: continue
        t = parts[0].upper(); name = parts[1] if len(parts) > 1 and parts[1] else t; cur = "USD" if demo else None
        if not demo:
            try:
                import yfinance as yf
                c = yf.Ticker(t).fast_info.get("currency"); cur = c if c in CURRENCIES else None
            except Exception: pass
        out[name] = (t, cur)
    return out

def pct(v): return f"{v*100:+.1f}%"

def fund(t, price, demo=False):
    """Dividendos, PER, capitalizacion y coste anual (si Yahoo los tiene)."""
    if demo:
        return {"div_rate": 1.2, "yield": 1.2 / float(price), "payout": 0.4, "pe": 18.5, "mcap": 5e10,
                "beta": 1.1, "ex_date": "2027-01-15", "ter": TER_MANUAL.get(t, 0.002)}
    import yfinance as yf
    try: i = yf.Ticker(t).info
    except Exception: return None
    fl = lambda x: float(x) if isinstance(x, (int, float)) else None
    rate = next((i[k] for k in ("dividendRate", "trailingAnnualDividendRate") if i.get(k)), None)
    yld = rate / float(price) if rate else i.get("yield")
    ter = i["netExpenseRatio"] / 100 if i.get("netExpenseRatio") is not None else i.get("annualReportExpenseRatio")
    ex = i.get("exDividendDate")
    return {"div_rate": fl(rate), "yield": fl(yld), "payout": fl(i.get("payoutRatio")), "pe": fl(i.get("trailingPE")),
            "mcap": fl(i.get("marketCap")), "beta": fl(i.get("beta")), "ter": fl(TER_MANUAL.get(t, ter)),
            "ex_date": dt.datetime.fromtimestamp(ex).date().isoformat() if isinstance(ex, (int, float)) else None}

def notify(msg):
    """Aviso push: ntfy.sh (NTFY_TOPIC) y/o Telegram (TELEGRAM_TOKEN + TELEGRAM_CHAT_ID)."""
    sent = False
    topic = os.getenv("NTFY_TOPIC")
    if topic:
        req = urllib.request.Request(f"https://ntfy.sh/{topic}", data=msg.encode("utf-8"),
                                     headers={"Title": "Alerta de mercado", "Tags": "chart_with_upwards_trend"})
        urllib.request.urlopen(req, timeout=15); sent = True
    tok, chat = os.getenv("TELEGRAM_TOKEN"), os.getenv("TELEGRAM_CHAT_ID")
    if tok and chat:
        body = urllib.parse.urlencode({"chat_id": chat, "text": msg}).encode()
        try:
            r = urllib.request.urlopen(f"https://api.telegram.org/bot{tok}/sendMessage", data=body, timeout=15)
            print("Telegram respondió:", r.status); sent = True
        except urllib.error.HTTPError as e:
            print("Telegram rechazó el mensaje:", e.code, e.read().decode("utf-8", "ignore")[:300]); raise
    return sent

def get_fx(demo):
    """Valor en USD de 1 unidad de cada divisa."""
    fx = {"USD": 1.0, "EUR": 1.08, "GBP": 1.27, "JPY": 1 / 150, "CHF": 1.12}
    if demo: return fx
    try:
        d = load(["EURUSD=X", "GBPUSD=X", "JPY=X", "CHF=X"], False)
        last = lambda t: float(d[t]["Close"].dropna().iloc[-1])
        fx.update(EUR=last("EURUSD=X"), GBP=last("GBPUSD=X"), JPY=1 / last("JPY=X"), CHF=1 / last("CHF=X"))
    except Exception as e:
        print("No pude obtener divisas, uso valores aproximados:", e)
    return fx

CRYPTO = ("Criptomonedas", "Meme coins")
# Resúmenes: (clave, título, zona horaria, hora, minuto). Se envían en la primera ejecución dentro de la hora siguiente.
SUMMARIES = [("eu_open", "Apertura de Europa", "Europe/Madrid", 9, 0), ("eu_close", "Cierre de Europa", "Europe/Madrid", 17, 30),
             ("us_open", "Apertura de EE. UU.", "America/New_York", 9, 30), ("us_close", "Cierre de EE. UU.", "America/New_York", 16, 0)]
CRYPTO_WEEKEND = [("cr_am", "Criptomonedas · mañana", "Europe/Madrid", 9, 0), ("cr_pm", "Criptomonedas · noche", "Europe/Madrid", 22, 0)]
# Umbrales de aviso inmediato en % (movimiento en 1 hora, movimiento en el día)
TH = {"Índices": (0.7, 2), "Acciones": (2, 5), "ETFs / fondos": (1, 3), "Criptomonedas": (3, 7), "Meme coins": (6, 15),
      "Materias primas": (1.5, 4), "Divisas": (0.5, 1.5), "Mis activos": (2, 5)}

def due_summaries(now, sent):
    out = []
    for weekend, lst in ((False, SUMMARIES), (True, CRYPTO_WEEKEND)):
        for key, title, tz, h, m in lst:
            loc = now.astimezone(ZoneInfo(tz))
            if (loc.weekday() >= 5) != weekend: continue
            start = loc.replace(hour=h, minute=m, second=0, microsecond=0); k = f"{loc.date()}:{key}"
            if 0 <= (loc - start).total_seconds() < 3600 and k not in sent: out.append((k, title, weekend))
    return out

def load_state():
    try: s = json.load(open("state.json"))
    except Exception: s = {}
    if "labels" not in s: s = {"labels": {k: v for k, v in s.items() if not k.startswith("_") and isinstance(v, str)}}
    s.setdefault("sent", []); s.setdefault("cool", {}); return s

def load_intraday(tickers, demo):
    """Series de cierres cada 5 minutos del día (para detectar movimientos)."""
    if demo:
        idx = pd.date_range(end=pd.Timestamp.now(tz="UTC").floor("5min"), periods=60, freq="5min"); out = {}
        for i, t in enumerate(tickers):
            sr = pd.Series(100.0, index=idx)
            if i % 10 == 0: sr.iloc[-8:] *= 1.08
            out[t] = sr
        return out
    import yfinance as yf
    df = yf.download(tickers, period="1d", interval="5m", group_by="ticker", progress=False)
    if not isinstance(df.columns, pd.MultiIndex): df = pd.concat({tickers[0]: df}, axis=1)
    out = {}
    for t in tickers:
        try:
            sr = df[t]["Close"].dropna()
            if len(sr) > 2: out[t] = sr
        except Exception: pass
    return out

def moves(rows, intra, now, cool, scale=1.0):
    out = []; fresh = 0
    for r in rows:
        sr = intra.get(r["ticker"])
        if sr is None: continue
        ts = sr.index[-1]
        if ts.tzinfo is None: ts = ts.tz_localize("UTC")
        if (now - ts.to_pydatetime()).total_seconds() > 1500: continue  # sin datos recientes: mercado cerrado
        fresh += 1
        ref = sr[sr.index <= sr.index[-1] - pd.Timedelta(minutes=60)]
        if ref.empty: continue
        price = float(sr.iloc[-1]); h1 = price / float(ref.iloc[-1]) - 1
        hc = r["h"]["c"]; day = price / hc[-2] - 1 if len(hc) > 1 else 0
        t1, td = (x / 100 * scale for x in TH.get(r["cat"], (2, 5)))
        if abs(h1) >= t1 or abs(day) >= td:
            d = "up" if (h1 if abs(h1) >= t1 else day) > 0 else "down"; key = f"mov:{r['name']}:{d}"
            if now.timestamp() - cool.get(key, 0) < 4 * 3600: continue  # no repetir el mismo aviso en 4 horas
            cool[key] = now.timestamp()
            out.append(f"{'🚀' if d == 'up' else '🔻'} {r['name']}: {pct(h1)} en 1 h, {pct(day)} hoy")
    return out, fresh

def summary_text(title, rows, weekend, now):
    rr = [r for r in rows if r["cat"] in CRYPTO] if weekend else rows
    day = lambda r: r["h"]["c"][-1] / r["h"]["c"][-2] - 1 if len(r["h"]["c"]) > 1 else 0
    top = sorted(rr, key=day, reverse=True)
    fmt = lambda lst: ", ".join(f"{r['name']} {pct(day(r))}" for r in lst) or "ninguno"
    return (f"📊 {title} · {now.astimezone(ZoneInfo('Europe/Madrid')):%d/%m %H:%M}\n"
            f"Interesantes: {fmt([r for r in rr if r['label'] == 'Interesante'][:6])}\n"
            f"A evitar: {fmt([r for r in rr if r['label'] == 'Evitar'][:6])}\n"
            f"Mayores subidas (1 día): {fmt(top[:3])}\nMayores bajadas (1 día): {fmt(top[-3:][::-1])}")

def send(msg, demo):
    print(msg)
    if demo: return False
    try: ok = bool(notify(msg))
    except Exception as e: print("Error enviando:", e); return False
    if not ok: print("(Sin canal de aviso configurado: define NTFY_TOPIC o TELEGRAM_*)")
    return ok

if __name__ == "__main__":
    demo = "--demo" in sys.argv
    TEST = "--test-moves" in sys.argv
    event, src = os.getenv("GITHUB_EVENT_NAME", ""), os.getenv("RUN_SOURCE", "")
    print("Origen de la ejecución:", event or "local", "| source =", src or "-")
    if "--test-alert" in sys.argv:
        ok = notify("Prueba: tu bot de mercado funciona correctamente.")
        print("Aviso de prueba enviado." if ok else "No hay canal configurado (NTFY_TOPIC o TELEGRAM_*).")
        sys.exit()
    now = dt.datetime.now(dt.timezone.utc); st = load_state()
    auto = event == "schedule" or src == "cron"
    due = due_summaries(now, st["sent"]) if auto else []
    full = demo or (not auto and not TEST) or bool(due)  # modo completo: regenera el panel; si no, vigilancia rápida
    print("Modo:", "completo" if full else "vigilancia rápida", "| resúmenes pendientes:", [d[1] for d in due])
    rows = []
    wl = dict(WATCHLIST); ex = extras(demo)
    if ex: wl["Mis activos"] = ex
    for cat, items in wl.items():
        data = load([t for t, _ in items.values()], demo)
        for name, (t, cur) in items.items():
            a = analyze(data[t]["Close"]) if t in data else None
            if a: rows.append({"cat": cat, "name": name, "cur": cur, "ticker": t, "h": hist(data[t]),
                               "fund": fund(t, a["price"], demo) if (full and cat in FUND_CATS) else None,
                               **{k: (float(v) if not isinstance(v, str) else v) for k, v in a.items()}})
            else: print(f"Sin datos suficientes: {name} ({t})")
    if full:
        os.makedirs("docs", exist_ok=True)
        shutil.copy("template.html", "docs/index.html")
        with open("docs/data.json", "w", encoding="utf-8") as fh:
            json.dump({"updated": now.strftime("%Y-%m-%d %H:%M UTC"), "fx": get_fx(demo), "cur": CURRENCIES, "assets": rows},
                      fh, ensure_ascii=False, separators=(",", ":"))
        print("Panel generado en docs/ (", len(rows), "activos )")
    try: intra = load_intraday([r["ticker"] for r in rows], demo)
    except Exception as e: print("No pude cargar datos de minutos:", e); intra = {}
    mv, fresh = moves(rows, intra, now, {} if TEST else st["cool"], 0.02 if TEST else 1.0)
    print(f"Vigilancia: {len(rows)} activos · {fresh} con precios recientes · movimientos para avisar: {len(mv)}")
    if mv: send(("🧪 PRUEBA (umbrales mínimos) · " if TEST else "") + "⚡ Movimientos ahora mismo:\n" + "\n".join(mv[:12]) + "\nNo es asesoramiento financiero.", demo)
    new = [r for r in rows if r["label"] == "Interesante" and st["labels"].get(r["name"]) != "Interesante"
           and now.timestamp() - st["cool"].get("lab:" + r["name"], 0) > 12 * 3600]
    if new:
        for r in new: st["cool"]["lab:" + r["name"]] = now.timestamp()
        send("🔔 Nuevas oportunidades técnicas:\n" + "\n".join(f"• {r['name']} ({r['cat']}): 1m {pct(r['mom'])}, RSI {r['rsi']:.0f}. {r['why']}" for r in new)
             + "\nNo es asesoramiento financiero.", demo)
    for k, title, weekend in due:
        ok = send(summary_text(title, rows, weekend, now), demo)
        print(f"Resumen «{title}»:", "enviado" if ok else "NO enviado (se reintentará en la siguiente ejecución)")
        if ok: st["sent"].append(k)
    if not auto and not TEST: send(summary_text("Resumen manual", rows, False, now), demo)
    st["labels"] = {r["name"]: r["label"] for r in rows}
    keep = (now - dt.timedelta(days=3)).date().isoformat()
    st["sent"] = [k for k in st["sent"] if k[:10] >= keep]
    st["cool"] = {k: v for k, v in st["cool"].items() if now.timestamp() - v < 2 * 86400}
    if not demo: json.dump(st, open("state.json", "w"), ensure_ascii=False)
