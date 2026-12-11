// Intermediario gratuito (Cloudflare Worker) entre tu panel y Yahoo Finance.
const ALLOWED = "https://c0br4h.github.io"; // solo tu página puede usarlo
const SYM = /^[A-Za-z0-9.^=\-]{1,20}$/, UA = { "User-Agent": "Mozilla/5.0" };
const RGS = new Set(["1d","5d","1mo","3mo","6mo","1y","2y","5y","max"]), IVS = new Set(["1m","2m","5m","15m","30m","60m","1d","1wk"]);
let crumb = null;
async function getCrumb() {
  if (crumb) return crumb;
  const r = await fetch("https://fc.yahoo.com", { headers: UA, redirect: "manual" });
  const cookie = (r.headers.get("set-cookie") || "").split(";")[0];
  const c = await fetch("https://query1.finance.yahoo.com/v1/test/getcrumb", { headers: { ...UA, Cookie: cookie } });
  return (crumb = { cookie, value: await c.text() });
}
export default {
  async fetch(req) {
    const u = new URL(req.url), origin = req.headers.get("Origin");
    if (u.pathname === "/") return new Response("Intermediario activo ✓");
    const H = { "Access-Control-Allow-Origin": ALLOWED, Vary: "Origin", "Content-Type": "application/json" };
    if (origin !== ALLOWED) return new Response("{}", { status: 403 });
    const s = u.searchParams.get("s") || "", q = (u.searchParams.get("q") || "").slice(0, 60);
    let url, headers = UA, ttl = 300;
    if (u.pathname === "/search")
      url = `https://query2.finance.yahoo.com/v1/finance/search?q=${encodeURIComponent(q)}&quotesCount=10&newsCount=0`;
    else if (u.pathname === "/chart" && SYM.test(s)) {
      const rg = u.searchParams.get("range") || "2y", iv = u.searchParams.get("interval") || "1d";
      if (!RGS.has(rg) || !IVS.has(iv)) return new Response("{}", { status: 400, headers: H });
      if (/m$/.test(iv)) ttl = 10; // datos de minutos: casi sin caché (tiempo real)
      url = `https://query1.finance.yahoo.com/v8/finance/chart/${encodeURIComponent(s)}?range=${rg}&interval=${iv}&events=div`;
    }
    else if (u.pathname === "/info" && SYM.test(s)) {
      try {
        const k = await getCrumb(); headers = { ...UA, Cookie: k.cookie };
        url = `https://query1.finance.yahoo.com/v10/finance/quoteSummary/${encodeURIComponent(s)}?modules=price,summaryDetail,defaultKeyStatistics,assetProfile,financialData,fundProfile&crumb=${encodeURIComponent(k.value)}`;
      } catch { return new Response("{}", { headers: H }); }
    } else return new Response("{}", { status: 404, headers: H });
    const r = await fetch(url, { headers, cf: { cacheTtl: ttl, cacheEverything: true } });
    if (!r.ok && u.pathname === "/info") crumb = null;
    return new Response(r.ok ? r.body : "{}", { status: r.ok ? 200 : r.status, headers: H });
  },
};
