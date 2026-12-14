// GET /scout?pid=35212.1916: one parcel's assessed values from the county's SCOUT
// page, for the Development Atlas card on a lot with a building (issue 320, step F).
// The county's map services carry only the land value; SCOUT's "Assessed Value"
// table has the market total and the "Dwelling/Structure" value too (or the total less the land).
// Public and read-only, one parcel per request, as a person looking it up would
// ask; Cloudflare keeps each answer for a week. The table is read the same way as
// parcel_facts.parse_values does for project pages.

const SCOUT = "https://cp.spokanecounty.org/scout/propertyinformation/Summary.aspx";
const UA = "Mozilla/5.0 (compatible; SpokaneInProgress/1.0; +https://projects.spokanerising.com/about)";
const PID = /^\d{5}\.\d{4}$/;

const json = (body, status = 200, cache = "no-store") =>
  new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json; charset=utf-8", "cache-control": cache } });

const text = (s) => s.replace(/<[^>]+>/g, "").replace(/&nbsp;/g, " ").replace(/&amp;/g, "&").replace(/\s+/g, " ").trim();
const cells = (row, tag) => [...row.matchAll(new RegExp(`<${tag}\\b[^>]*>([\\s\\S]*?)</${tag}>`, "gi"))].map((m) => text(m[1]));
const num = (s) => { const t = (s || "").replace(/[,$]/g, "").trim(); return /^\d+(\.\d+)?$/.test(t) ? Math.round(Number(t)) : null; };

// [{year, total, land, bldg}], newest first, from the page's Assessed Value table; [] if there is none.
export function parseValues(page) {
  const m = /<table\b[^>]*id="[^"]*AssessedValue[^"]*"[^>]*>([\s\S]*?)<\/table>/i.exec(page || "");
  if (!m) return [];
  const rows = [...m[1].matchAll(/<tr\b[^>]*>([\s\S]*?)<\/tr>/gi)].map((r) => r[1]);
  const head = (rows.find((r) => /<th/i.test(r)) && cells(rows.find((r) => /<th/i.test(r)), "th")) || [];
  const col = Object.fromEntries(head.map((h, i) => [h.toLowerCase(), i]));
  const at = { year: col["tax year"], total: col["market total"], land: col.land, bldg: col["dwelling/structure"] };
  if (at.year == null || at.total == null) return [];
  const out = [];
  for (const r of rows) {
    const c = cells(r, "td");
    if (!c.length) continue;
    const year = num(c[at.year]), total = num(c[at.total]), land = at.land == null ? null : num(c[at.land]), bldg = at.bldg == null ? null : num(c[at.bldg]);
    if (year > 1990 && year < 2100 && total != null) out.push({ year, total, land, bldg });
  }
  return out.sort((a, b) => b.year - a.year);
}

export async function onRequestGet({ request }) {
  const pid = new URL(request.url).searchParams.get("pid") || "";
  if (!PID.test(pid)) return json({ error: "pid must look like 35212.1916" }, 400);
  let page;
  try {
    const res = await fetch(`${SCOUT}?PID=${pid}`, { headers: { "user-agent": UA }, signal: AbortSignal.timeout(8000), cf: { cacheTtl: 604800, cacheEverything: true } });
    if (!res.ok) return json({ error: `SCOUT answered ${res.status}` }, 502);
    page = await res.text();
  } catch {
    return json({ error: "SCOUT didn't answer" }, 502);
  }
  const v = parseValues(page)[0];
  if (!v) return json({ pid, found: false }, 200, "public, max-age=86400");
  return json({ pid, found: true, year: v.year, total: v.total, land: v.land, building: v.bldg != null ? v.bldg : v.land == null ? null : Math.max(0, v.total - v.land) }, 200, "public, max-age=604800");
}
