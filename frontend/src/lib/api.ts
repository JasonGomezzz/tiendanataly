import { headers as requestHeaders } from "next/headers";
import type { Brand, Category, Order, Paginated, ProductCard, ProductDetail, StoreInfo, Zone } from "./types";

const API = process.env.API_INTERNAL_URL ?? "http://localhost:8000";

type Opts = { tags?: string[]; revalidate?: number | false; noStore?: boolean };

/**
 * Cabeceras de las llamadas internas a Django. Este archivo solo corre en el servidor (usa next/headers).
 *
 * Next llama a Django directo, sin pasar por Caddy: Django vería a todas las visitantes con la IP de este
 * contenedor (un solo cupo de peticiones y un solo bloqueo por intentos). Con INTERNAL_API_SECRET:
 * - Sin caché (por visitante: el seguimiento de un pedido, la búsqueda y los filtros de /tienda): la IP real de la
 *   visitante en X-Visitor-Ip. Sale de X-Forwarded-For, que pone Caddy; se usa la última, como en Django.
 * - Con caché de datos (catálogo base, fichas de producto, ajustes): solo el secreto. La respuesta se comparte entre todas las visitantes:
 *   Next incluye las cabeceras en la llave del caché, así que la IP crearía una entrada por IP, y leerla volvería
 *   dinámicas las páginas estáticas. Django cuenta estas peticiones aparte, con su propio cupo (THROTTLE_SSR).
 * El secreto no lleva NEXT_PUBLIC_: nunca llega al navegador. Sin él, todo queda como antes.
 */
async function internalHeaders(perVisitor: boolean): Promise<Record<string, string>> {
  // El header evita la redirección a HTTPS de Django (el TLS lo termina Caddy).
  const headers: Record<string, string> = { "X-Forwarded-Proto": "https" };
  const secret = process.env.INTERNAL_API_SECRET;
  if (!secret) return headers;
  headers["X-Internal-Api-Secret"] = secret;
  if (perVisitor) {
    const ip = (await requestHeaders()).get("x-forwarded-for")?.split(",").pop()?.trim();
    if (ip) headers["X-Visitor-Ip"] = ip;
  }
  return headers;
}

/** Lectura desde el servidor de Next. Si el backend no responde, devuelve null y la página se muestra igual. */
async function get<T>(path: string, { tags = [], revalidate = 300, noStore = false }: Opts = {}): Promise<T | null> {
  // Fuera del try: si Next corta el render estático al leer las cabeceras de la visita, su aviso no se pierde.
  const headers = await internalHeaders(noStore);
  try {
    const res = await fetch(`${API}/api/v1${path}`, noStore ? { cache: "no-store", headers } : { headers, next: { tags, revalidate } });
    return res.ok ? ((await res.json()) as T) : null;
  } catch {
    return null;
  }
}

export const getStore = () => get<StoreInfo>("/store-settings/public/", { tags: ["store"] });
export const getZones = () => get<Zone[]>("/shipping/zones/", { tags: ["store"] });
export const getCategories = () => get<Category[]>("/categories/", { tags: ["catalog"] });
export const getBrands = () => get<Brand[]>("/brands/", { tags: ["catalog"] });

type ProductParams = Record<string, string | undefined>;

function productsPath(params: ProductParams) {
  const qs = new URLSearchParams(Object.entries(params).filter(([, v]) => v) as [string, string][]).toString();
  return `/products/${qs ? `?${qs}` : ""}`;
}

/** Listados que arma el código (home, sitemap, catálogo base): con caché, compartidos por todas las visitantes. */
export const getProducts = (params: ProductParams = {}) =>
  get<Paginated<ProductCard>>(productsPath(params), { tags: ["catalog"], revalidate: 120 });

/**
 * El listado entero, página por página. La API entrega 24 productos si no se pide más y nunca más de 200 de una vez:
 * sin esto, la tienda se quedaba en los primeros 24 y el resto no se podía ver. Si falla una página, devuelve null
 * (mejor nada que un catálogo a medias que parece completo).
 */
async function everyPage(params: ProductParams, read: (params: ProductParams) => ReturnType<typeof getProducts>) {
  const results: ProductCard[] = [];
  for (let page = 1; ; page++) {
    const list = await read({ ...params, page_size: "200", page: page > 1 ? String(page) : undefined });
    if (!list) return null;
    results.push(...list.results);
    if (!list.next) return { ...list, next: null, results };
  }
}

export const getAllProducts = (params: ProductParams = {}) => everyPage(params, getProducts);
export const getAllProductsForVisitor = (params: ProductParams) => everyPage(params, getProductsForVisitor);

/**
 * Listado con la búsqueda o los filtros que eligió la visitante (q, categoría, marca, precio, disponibilidad, orden).
 * Sin caché y con su IP: cada combinación es casi única, así que el caché no ayuda, y por el cupo compartido del
 * servidor (THROTTLE_SSR) cualquiera podría agotarlo con búsquedas al azar y dejar la tienda vacía para todas.
 * Así cada visitante gasta su propio cupo. Solo en páginas dinámicas: lee las cabeceras de la visita.
 */
export const getProductsForVisitor = (params: ProductParams) => get<Paginated<ProductCard>>(productsPath(params), { noStore: true });

// Mismo formato que el SlugField de Django (hasta 160 caracteres en Product).
const PRODUCT_SLUG = /^[-a-zA-Z0-9_]{1,160}$/;

/**
 * ¿Vale la pena pedirle a Django esta ficha? Solo si el slug está en el listado publicado, que ya está en caché (la
 * misma consulta de generateStaticParams, el sitemap y la tienda). Una ficha inventada (/producto/<cualquier-cosa>)
 * responde 404 sin consultar a Django: Django no guarda en caché sus 404, y cada una gastaría el cupo del servidor
 * (THROTTLE_SSR). Un producto recién publicado: al guardarlo, Django pide la revalidación (REVALIDATE_SECRET) y el
 * listado se renueva al momento; si esa llamada falla, a lo más en 2 minutos (el revalidate del listado).
 * Sin listado (Django no respondió) se pregunta a Django, como antes.
 */
export async function isPublishedProduct(slug: string): Promise<boolean> {
  if (!PRODUCT_SLUG.test(slug)) return false;
  const list = await getAllProducts();
  if (!list) return true;
  return list.results.some((p) => p.slug === slug);
}

export const getProduct = (slug: string) => get<ProductDetail>(`/products/${encodeURIComponent(slug)}/`, { tags: ["catalog"], revalidate: 120 });
export const getRelated = (slug: string) => get<ProductCard[]>(`/products/${encodeURIComponent(slug)}/related/`, { tags: ["catalog"], revalidate: 120 });
export const getOrder = (token: string) => get<Order>(`/orders/track/${encodeURIComponent(token)}/`, { noStore: true });
