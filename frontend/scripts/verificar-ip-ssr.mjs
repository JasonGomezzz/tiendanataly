#!/usr/bin/env node
// Verifica que la IP real de la visitante y el secreto interno (INTERNAL_API_SECRET) solo los agrega el servidor de
// Next, solo en las peticiones sin caché, y que nunca llegan al navegador. Ver src/lib/api.ts y docs/despliegue.md.
//
//   cd frontend && node scripts/verificar-ip-ssr.mjs
//
// Compila la tienda (next build) contra un Django simulado que anota las cabeceras que recibe, levanta el servidor
// standalone (como en producción) y revisa lo que llega. No usa la base ni el backend real. Puertos: 8120 (Django
// simulado) y 3120 (Next); se cambian con FAKE_API_PORT y NEXT_PORT. Deja .next compilado contra el simulado:
// vuelve a correr `npm run build` antes de usarlo para otra cosa.
import { spawn } from "node:child_process";
import { randomBytes, randomUUID } from "node:crypto";
import { readdirSync, readFileSync, statSync } from "node:fs";
import http from "node:http";
import path from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const FAKE_PORT = Number(process.env.FAKE_API_PORT ?? 8120);
const NEXT_PORT = Number(process.env.NEXT_PORT ?? 3120);
const SECRET = `ssr-${randomBytes(24).toString("hex")}`;
const REVALIDATE_SECRET = `rev-${randomBytes(24).toString("hex")}`;
const API = `http://127.0.0.1:${FAKE_PORT}`;
const SITE = `http://127.0.0.1:${NEXT_PORT}`;

const received = []; // { phase, url, headers }
let phase = "build";
const failures = [];
const check = (ok, message) => {
  console.log(`${ok ? "OK   " : "FALLA"} ${message}`);
  if (!ok) failures.push(message);
};

// --- Django simulado: responde lo mínimo para que las páginas se muestren y anota cada petición. -------------
const published = new Set(["bolso-publicado"]); // listado publicado; el script «publica» uno más a mitad de camino
const product = (slug) => ({
  slug, nombre: `Producto ${slug}`, marca: { nombre: "Marca", slug: "marca" }, categoria: { nombre: "Bolsos", slug: "bolsos" },
  publico: "mujer", linea: "", tipo_venta: "stock_local", precio_venta_pen: "100.00", oferta_cantidad: null, oferta_precio: null,
  imagen_principal: null, stock: 1, ultimas_unidades: false, agotado: false, descripcion: "", detalles: "", imagenes: [],
  variantes: [{ id: 1, sku: `${slug}-0`, nombre: "Única", atributo: "unico", disponible: 1, agotado: false }], puntaje_promedio: null,
});
const fake = http.createServer((req, res) => {
  received.push({ phase, url: req.url, headers: req.headers });
  const pathname = new URL(req.url, API).pathname;
  const json = (status, body) => {
    res.writeHead(status, { "Content-Type": "application/json" });
    res.end(JSON.stringify(body));
  };
  if (pathname === "/api/v1/products/") {
    const results = [...published].map(product);
    return json(200, { count: results.length, next: null, previous: null, results });
  }
  const detail = pathname.match(/^\/api\/v1\/products\/([^/]+)\/(related\/)?$/);
  if (detail && published.has(detail[1])) return json(200, detail[2] ? [] : product(detail[1]));
  if (["/api/v1/categories/", "/api/v1/brands/", "/api/v1/shipping/zones/"].includes(pathname)) return json(200, []);
  return json(404, { detail: "No encontrado." });
});

function run(cmd, args, env, opts = {}) {
  return spawn(cmd, args, { cwd: ROOT, env: { ...process.env, NEXT_TELEMETRY_DISABLED: "1", ...env }, ...opts });
}

function waitExit(child) {
  return new Promise((resolve) => child.on("exit", (code) => resolve(code)));
}

async function waitForServer(url, ms = 30000) {
  const end = Date.now() + ms;
  while (Date.now() < end) {
    try {
      const r = await fetch(url);
      if (r.status < 500) return;
    } catch {}
    await new Promise((r) => setTimeout(r, 300));
  }
  throw new Error(`El servidor de Next no respondió en ${url}`);
}

function filesUnder(dir) {
  return readdirSync(dir).flatMap((name) => {
    const full = path.join(dir, name);
    return statSync(full).isDirectory() ? filesUnder(full) : [full];
  });
}

const contains = (dir, needle) =>
  filesUnder(dir).filter((f) => readFileSync(f, "latin1").toLowerCase().includes(needle.toLowerCase()));

const visit = (pathname, headers = {}) => fetch(`${SITE}${pathname}`, { headers, redirect: "manual" });
const requestsTo = (prefix, from = "run") => received.filter((r) => r.phase === from && r.url.startsWith(prefix));

let server;
try {
  await new Promise((resolve) => fake.listen(FAKE_PORT, "127.0.0.1", resolve));

  // 1. Compilar con el secreto en el entorno (como en desarrollo, donde el contenedor lee todo el .env).
  console.log(`Compilando la tienda contra el Django simulado (${API})…`);
  const build = run("node", ["node_modules/next/dist/bin/next", "build"], { API_INTERNAL_URL: API, INTERNAL_API_SECRET: SECRET }, { stdio: ["ignore", "pipe", "pipe"] });
  let buildLog = "";
  build.stdout.on("data", (d) => (buildLog += d));
  build.stderr.on("data", (d) => (buildLog += d));
  if ((await waitExit(build)) !== 0) {
    console.error(buildLog);
    throw new Error("next build falló");
  }

  // Ninguna página estática o ISR pasa a dinámica por leer la visita.
  const routes = {};
  let parent = null;
  for (const line of buildLog.split("\n")) {
    const top = line.match(/^[┌├└]\s+(?:(\S)\s+)?(\/\S*)/);
    if (top) [parent, routes[top[2]]] = [top[2], top[1]];
    // Con rutas precompiladas (generateStaticParams), Next pone la marca en cada hija: «│ └ ● /producto/x».
    const child = line.match(/^│\s+[├└]\s+(\S)\s+\//);
    if (child && parent && !routes[parent]) routes[parent] = child[1];
  }
  const expected = { "/": "○", "/privacidad": "○", "/sitemap.xml": "○", "/producto/[slug]": "●", "/tienda": "ƒ", "/tienda/[publico]": "ƒ", "/pedido/[token]": "ƒ" };
  for (const [route, kind] of Object.entries(expected)) check(routes[route] === kind, `al compilar, ${route} queda como ${kind} (antes de este cambio también)`);
  if (Object.entries(expected).some(([route, kind]) => routes[route] !== kind)) console.log(buildLog.slice(buildLog.indexOf("Route (app)")));

  const staticDir = path.join(ROOT, ".next", "static");
  check(contains(staticDir, SECRET).length === 0, "el secreto no aparece en el JavaScript del navegador (.next/static)");
  for (const needle of ["x-internal-api-secret", "x-visitor-ip", "INTERNAL_API_SECRET"]) {
    check(contains(staticDir, needle).length === 0, `«${needle}» no aparece en el JavaScript del navegador`);
  }
  check(contains(path.join(ROOT, ".next", "server"), "x-visitor-ip").length > 0, "la cabecera sí está en el código del servidor (la búsqueda anterior no es vacía)");
  check(received.filter((r) => r.phase === "build").every((r) => !r.headers["x-visitor-ip"]), "al compilar no se manda IP de visitante (no hay visita)");

  // 2. Servidor standalone, como en la imagen de producción.
  phase = "run";
  server = run("node", ["server.js"], { PORT: String(NEXT_PORT), HOSTNAME: "127.0.0.1", NODE_ENV: "production", API_INTERNAL_URL: API, INTERNAL_API_SECRET: SECRET, REVALIDATE_SECRET }, {
    cwd: path.join(ROOT, ".next", "standalone"),
    stdio: "ignore",
  });
  await waitForServer(`${SITE}/robots.txt`);

  // Seguimiento de pedido: sin caché y por visitante → secreto + IP (la última de X-Forwarded-For, la que puso Caddy).
  const token = randomUUID();
  await visit(`/pedido/${token}`, { "X-Forwarded-For": "198.51.100.23" });
  const track = requestsTo(`/api/v1/orders/track/${token}/`);
  check(track.length === 1, "la página del pedido consulta a Django en cada visita");
  check(track[0]?.headers["x-internal-api-secret"] === SECRET, "esa consulta lleva el secreto interno");
  check(track[0]?.headers["x-visitor-ip"] === "198.51.100.23", "y la IP real de la visitante");

  const token2 = randomUUID();
  await visit(`/pedido/${token2}`, { "X-Forwarded-For": "1.2.3.4, 198.51.100.24" });
  check(requestsTo(`/api/v1/orders/track/${token2}/`)[0]?.headers["x-visitor-ip"] === "198.51.100.24", "con varias IP se usa la última (lo de la izquierda lo puede inventar el cliente)");

  // Catálogo base (sin búsqueda ni filtros): caché compartida → solo el secreto, una entrada para todas las visitantes.
  for (const [page, api] of [["/tienda", "/api/v1/products/"], ["/tienda/mujer", "/api/v1/products/?publico=mujer"]]) {
    const first = await visit(page, { "X-Forwarded-For": "203.0.113.1" });
    await visit(page, { "X-Forwarded-For": "203.0.113.2" });
    const base = received.filter((r) => r.phase === "run" && r.url === api);
    check(first.status === 200, `${page} responde`);
    check(base.length === 1, `${page}: dos visitantes con distinta IP comparten la misma entrada del caché (una sola consulta a Django)`);
    check(base.every((r) => r.headers["x-internal-api-secret"] === SECRET && !r.headers["x-visitor-ip"]), `${page}: la consulta con caché lleva el secreto pero no la IP`);
  }

  // Búsqueda y filtros de la visitante: sin caché y con su IP, para que cada una gaste su propio cupo en Django.
  const q = `zz${randomBytes(4).toString("hex")}`;
  await visit(`/tienda?q=${q}`, { "X-Forwarded-For": "203.0.113.1" });
  await visit(`/tienda?q=${q}`, { "X-Forwarded-For": "203.0.113.2" });
  const search = requestsTo(`/api/v1/products/?search=${q}`);
  check(search.length === 2, "la búsqueda no usa el caché: cada visita consulta a Django");
  check(search.every((r) => r.headers["x-internal-api-secret"] === SECRET), "la búsqueda lleva el secreto");
  check(search.map((r) => r.headers["x-visitor-ip"]).join(" ") === "203.0.113.1 203.0.113.2", "y la IP de cada visitante");
  const marca = `m${randomBytes(4).toString("hex")}`;
  await visit(`/tienda/hombre?marca=${marca}&ordering=precio_venta_pen`, { "X-Forwarded-For": "203.0.113.3" });
  const filtered = received.filter((r) => r.phase === "run" && r.url.startsWith("/api/v1/products/?") && r.url.includes(`marca=${marca}`));
  check(filtered.length === 1 && filtered[0].headers["x-visitor-ip"] === "203.0.113.3", "los filtros de una sección también van con la IP de la visitante");

  // Lo que manda el navegador por el rewrite /api/v1 (desarrollo) pasa tal cual: Next nunca le agrega el secreto real.
  await visit("/api/v1/categories/", { "X-Internal-Api-Secret": "inventado", "X-Visitor-Ip": "6.6.6.6" });
  await visit("/api/v1/brands/");
  const rewritten = requestsTo("/api/v1/categories/").concat(requestsTo("/api/v1/brands/")).filter((r) => r.headers["x-forwarded-proto"] !== "https");
  check(rewritten.length === 2, "el navegador llega a Django por el rewrite /api/v1");
  check(rewritten.every((r) => r.headers["x-internal-api-secret"] !== SECRET), "el rewrite nunca agrega el secreto real (Django ignora el inventado; Caddy además lo borra)");

  // Fichas: un slug que no está en el listado publicado (en caché) es 404 sin consultar a Django (no gasta THROTTLE_SSR).
  const detailRequests = (slug) => requestsTo(`/api/v1/products/${slug}/`);
  check((await visit("/producto/bolso-publicado")).status === 200, "una ficha publicada abre");
  const listRequests = () => requestsTo("/api/v1/products/?page_size=200").length;
  const listBefore = listRequests();
  const invented = Array.from({ length: 3 }, () => `zz-${randomBytes(4).toString("hex")}`);
  const statuses = [];
  for (const slug of invented) statuses.push((await visit(`/producto/${slug}`)).status);
  check(statuses.every((st) => st === 404), "una ficha inventada responde 404");
  check(invented.every((slug) => detailRequests(slug).length === 0), "sin consultar a Django su detalle ni sus relacionados");
  check(listRequests() === listBefore, "y el listado publicado sale del caché (ninguna consulta nueva a Django)");
  check((await visit("/producto/no.vale")).status === 404 && detailRequests("no.vale").length === 0, "un slug con formato inválido también es 404 sin consultar");

  // Recién publicado: Django pide la revalidación al guardarlo y la ficha abre sin esperar a otro build.
  const nuevo = `nuevo-${randomBytes(3).toString("hex")}`;
  check((await visit(`/producto/${nuevo}`)).status === 404 && detailRequests(nuevo).length === 0, "un producto aún sin publicar es 404 sin consultar a Django");
  published.add(nuevo);
  const reval = await fetch(`${SITE}/api/revalidate`, { method: "POST", headers: { "X-Revalidate-Secret": REVALIDATE_SECRET } });
  check(reval.ok, "la revalidación on-demand (la que pide Django al publicar) responde");
  let tries = 0;
  let status = 0;
  while (tries < 5 && status !== 200) {
    if (tries++) await new Promise((r) => setTimeout(r, 500));
    status = (await visit(`/producto/${nuevo}`)).status;
  }
  check(status === 200 && tries === 1, `el recién publicado abre en la primera visita tras la revalidación (visitas: ${tries}, estado: ${status})`);

  const perVisitor = (r) => r.url.startsWith("/api/v1/orders/track/") || r.url.includes(`search=${q}`) || r.url.includes(`marca=${marca}`);
  check(received.filter((r) => r.headers["x-visitor-ip"] && r.headers["x-internal-api-secret"] === SECRET && !perVisitor(r)).length === 0, "ninguna otra consulta del servidor lleva la IP de la visitante");

  const html = await (await visit("/")).text();
  check(!html.includes(SECRET), "el secreto no aparece en el HTML");
} catch (error) {
  failures.push(String(error));
  console.error(error);
} finally {
  server?.kill();
  fake.close();
}

if (failures.length) {
  console.error(`\n${failures.length} comprobación(es) fallaron.`);
  process.exit(1);
}
console.log("\nTodo bien: la IP y el secreto solo viajan del servidor de Next a Django.");
process.exit(0);
