/**
 * Google Analytics 4 con Consent Mode v2 en modo básico (ver docs/analitica.md).
 *
 * - Sin NEXT_PUBLIC_GA_ID no se carga nada y todas las funciones no hacen nada.
 * - Por defecto todo está denegado y gtag.js NO se descarga: hasta que la visitante acepta la analítica,
 *   el navegador no hace ninguna petición a Google. Las señales de anuncios quedan siempre denegadas.
 * - Nunca se envían datos personales: las URLs se limpian (sin el token de /pedido/… ni parámetros de
 *   formularios) y el pedido se identifica con un id opaco que calcula el servidor (ref_analitica).
 */
import type { Cart, CartLine, Order, ProductCard } from "./types";
import { marcaVisible } from "./types";

const RAW_ID = process.env.NEXT_PUBLIC_GA_ID ?? "";
export const GA_ID = /^G-[A-Z0-9]{4,20}$/.test(RAW_ID) ? RAW_ID : "";
export const analyticsEnabled = GA_ID !== "";

export const CONSENT_COOKIE = "mf_consent";
export const CONSENT_DAYS = 180;
/** Avisa a la tienda que la elección cambió (la escucha el componente Analytics). */
export const CONSENT_EVENT = "mf:consent-change";
/** Pide abrir el aviso de cookies (lo usa «Preferencias de cookies» del pie de página). */
export const CONSENT_OPEN_EVENT = "mf:consent-open";

const CURRENCY = "PEN";
const GA_COOKIE_SECONDS = 395 * 24 * 60 * 60; // 13 meses en vez de los 2 años por defecto
const PURCHASES_KEY = "mf_ga_compras";
const PAID: Order["estado"][] = ["PAGADO", "COMPRADO", "EN_CAMINO", "EN_LIMA", "ENTREGADO"];
// Solo estos parámetros de la URL llegan a Analytics: campañas y filtros del catálogo. Nada de búsquedas ni tokens.
const KEEP_PARAMS = new Set(["utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content", "categoria", "marca", "ordering", "ultimas", "disponible", "precio_min", "precio_max"]);

type Dict = Record<string, unknown>;
type Win = Window & { dataLayer?: unknown[]; gtag?: (...args: unknown[]) => void } & Record<string, unknown>;
const win = () => window as unknown as Win;

// --- Consentimiento (cookie propia, sin datos personales: «v1.a1.20261127») -------------------------

export type Consent = { analytics: boolean; date: string };

export function readConsent(): Consent | null {
  if (typeof document === "undefined") return null;
  const match = document.cookie.match(/(?:^|;\s*)mf_consent=([^;]*)/);
  if (!match) return null;
  const [version, choice, date] = decodeURIComponent(match[1]).split(".");
  if (version !== "v1" || (choice !== "a1" && choice !== "a0")) return null; // otro formato: se vuelve a preguntar
  return { analytics: choice === "a1", date: date ?? "" };
}

export function saveConsent(analytics: boolean) {
  const day = new Date().toISOString().slice(0, 10).replace(/-/g, "");
  const secure = window.location.protocol === "https:" ? "; Secure" : "";
  document.cookie = `${CONSENT_COOKIE}=v1.${analytics ? "a1" : "a0"}.${day}; Max-Age=${CONSENT_DAYS * 86400}; Path=/; SameSite=Lax${secure}`;
  if (!analytics) forgetAnalytics();
  window.dispatchEvent(new Event(CONSENT_EVENT));
}

/** Al retirar el consentimiento se borran las cookies de Google Analytics y la marca de compras contadas. */
function forgetAnalytics() {
  const names = document.cookie
    .split(";")
    .map((c) => c.trim().split("=")[0])
    .filter((n) => n === "_ga" || n.startsWith("_ga_") || n === "_gid");
  const parts = window.location.hostname.split(".");
  const domains = [""];
  for (let i = 0; i < parts.length - 1; i++) domains.push(`; Domain=.${parts.slice(i).join(".")}`);
  for (const name of names) for (const domain of domains) document.cookie = `${name}=; Max-Age=0; Path=/${domain}`;
  try {
    localStorage.removeItem(PURCHASES_KEY);
  } catch {
    /* almacenamiento bloqueado: no había nada guardado */
  }
}

// --- gtag ---------------------------------------------------------------------------------------

let booted = false;
let loaded = false;
let lastPage = "";

function gtag(..._args: unknown[]) {
  const w = win();
  w.dataLayer = w.dataLayer || [];
  // gtag.js necesita el objeto `arguments`, no un arreglo.
  w.dataLayer.push(arguments);
}

/** Consent Mode v2: todo denegado antes de cualquier otra orden (gtag.js aún no se descarga). */
function boot() {
  if (booted) return;
  booted = true;
  win().gtag = gtag;
  gtag("consent", "default", { ad_storage: "denied", ad_user_data: "denied", ad_personalization: "denied", analytics_storage: "denied" });
  gtag("set", "ads_data_redaction", true);
}

/** Aplica la elección guardada: carga gtag.js la primera vez que hay permiso y lo apaga si se retira. */
function sync(): boolean {
  if (!GA_ID || typeof window === "undefined") return false;
  boot();
  const granted = readConsent()?.analytics === true;
  const w = win();
  if (granted && (!loaded || w[`ga-disable-${GA_ID}`])) {
    w[`ga-disable-${GA_ID}`] = false;
    gtag("consent", "update", { analytics_storage: "granted" });
    if (!loaded) {
      loaded = true;
      gtag("js", new Date());
      gtag("config", GA_ID, {
        send_page_view: false, // las vistas las mandamos nosotras con la URL limpia
        allow_google_signals: false,
        allow_ad_personalization_signals: false,
        cookie_expires: GA_COOKIE_SECONDS,
        page_location: cleanUrl(window.location.href),
        page_referrer: cleanUrl(document.referrer),
      });
      const script = document.createElement("script");
      script.async = true;
      script.src = `https://www.googletagmanager.com/gtag/js?id=${GA_ID}`;
      document.head.appendChild(script);
    }
  } else if (!granted && loaded && !w[`ga-disable-${GA_ID}`]) {
    gtag("consent", "update", { analytics_storage: "denied" });
    w[`ga-disable-${GA_ID}`] = true; // apagado documentado de gtag: no se envía nada más
    lastPage = "";
  }
  return granted;
}

// --- URLs sin datos personales ------------------------------------------------------------------

/** Ruta sin secretos: /pedido/<token> pasa a /pedido/[token]. */
export function cleanPath(pathname: string): string {
  return pathname.replace(/^\/pedido\/[^/]+/, "/pedido/[token]");
}

/** URL para Analytics: misma web → ruta limpia y solo parámetros permitidos; otra web → solo su dominio. */
export function cleanUrl(href: string): string {
  if (!href) return "";
  try {
    const url = new URL(href, window.location.origin);
    if (url.origin !== window.location.origin) return `${url.origin}/`;
    const params = new URLSearchParams();
    url.searchParams.forEach((value, key) => {
      if (KEEP_PARAMS.has(key)) params.set(key, value.slice(0, 100));
    });
    const qs = params.toString();
    return `${url.origin}${cleanPath(url.pathname)}${qs ? `?${qs}` : ""}`;
  } catch {
    return "";
  }
}

function send(name: string, params: Dict) {
  if (!sync()) return;
  gtag("event", name, { ...params, page_location: cleanUrl(window.location.href) });
}

/** Vista de página (también tras navegar sin recargar). La llama el componente Analytics. */
export function trackPageView() {
  if (!sync()) return;
  const page = cleanUrl(window.location.href);
  if (page === lastPage) return;
  const referrer = lastPage || cleanUrl(document.referrer);
  lastPage = page;
  gtag("set", { page_location: page, page_referrer: referrer });
  gtag("event", "page_view", { page_location: page, page_referrer: referrer, page_title: document.title });
}

// --- Ecommerce ----------------------------------------------------------------------------------

type Item = { item_id: string; item_name: string; item_brand?: string; item_category?: string; item_variant?: string; price?: number; quantity?: number; index?: number };

const num = (v: string | number) => Math.round(Number(v) * 100) / 100;

export const itemFromProduct = (p: Pick<ProductCard, "slug" | "nombre" | "marca" | "categoria" | "precio_venta_pen">, index?: number): Item => ({
  item_id: p.slug,
  item_name: p.nombre,
  item_brand: marcaVisible(p.marca) ?? undefined,
  item_category: p.categoria.nombre,
  price: num(p.precio_venta_pen),
  ...(index === undefined ? {} : { index }),
});

const itemFromLine = (l: CartLine, quantity = l.cantidad): Item => ({
  item_id: l.producto_slug,
  item_name: l.nombre,
  ...(l.variante ? { item_variant: l.variante } : {}),
  price: num(l.precio_unitario),
  quantity,
});

const itemsFromOrder = (o: Order): Item[] =>
  o.items.map((i) => {
    const variant = i.producto_nombre && i.nombre_snapshot.startsWith(`${i.producto_nombre} — `) ? i.nombre_snapshot.slice(i.producto_nombre.length + 3) : "";
    return { item_id: i.producto_slug || i.sku_snapshot, item_name: i.producto_nombre || i.nombre_snapshot, ...(variant ? { item_variant: variant } : {}), price: num(i.precio_unitario), quantity: i.cantidad };
  });

export function trackViewItemList(listName: string, products: Pick<ProductCard, "slug" | "nombre" | "marca" | "categoria" | "precio_venta_pen">[]) {
  if (products.length === 0) return;
  send("view_item_list", { item_list_name: listName, items: products.slice(0, 50).map((p, i) => itemFromProduct(p, i)) });
}

export function trackViewItem(p: Pick<ProductCard, "slug" | "nombre" | "marca" | "categoria" | "precio_venta_pen">) {
  send("view_item", { currency: CURRENCY, value: num(p.precio_venta_pen), items: [itemFromProduct(p)] });
}

export function trackAddToCart(line: CartLine, quantity: number) {
  send("add_to_cart", { currency: CURRENCY, value: num(Number(line.precio_unitario) * quantity), items: [itemFromLine(line, quantity)] });
}

export function trackBeginCheckout(cart: Cart) {
  send("begin_checkout", { currency: CURRENCY, value: num(cart.total), items: cart.items.map((l) => itemFromLine(l)) });
}

/** shipping_tier es el método (delivery_lima, recojo, courier_provincia): nunca la dirección. */
export function trackShippingInfo(cart: Cart, shippingTier: string) {
  send("add_shipping_info", { currency: CURRENCY, value: num(cart.total), shipping_tier: shippingTier, items: cart.items.map((l) => itemFromLine(l)) });
}

// El pedido que se está mirando en /pedido/[token], para add_payment_info (una vez por medio y por visita).
let currentOrder: Order | null = null;
const paymentsSent = new Set<string>();

export function setOrderContext(order: Order | null) {
  currentOrder = order;
}

export function trackPaymentInfo(kind: string) {
  const order = currentOrder;
  if (!order) return;
  const paymentType = kind === "yape" || kind === "plin" || kind === "tarjeta" ? kind : "transferencia";
  const key = `${order.ref_analitica}:${paymentType}`;
  if (paymentsSent.has(key)) return;
  paymentsSent.add(key);
  send("add_payment_info", { currency: CURRENCY, value: num(order.por_pagar), payment_type: paymentType, items: itemsFromOrder(order) });
}

/**
 * purchase se envía cuando el pedido YA está pagado (la administradora aprobó el comprobante) y la clienta
 * ve su seguimiento, una sola vez por pedido: lo recuerda este navegador y GA4 además deduplica por transaction_id.
 */
export function trackPurchase(order: Order) {
  if (!order.ref_analitica || !PAID.includes(order.estado) || !sync()) return;
  let sent: string[] = [];
  try {
    sent = JSON.parse(localStorage.getItem(PURCHASES_KEY) ?? "[]") as string[];
  } catch {
    sent = [];
  }
  if (sent.includes(order.ref_analitica)) return;
  send("purchase", {
    transaction_id: order.ref_analitica,
    currency: CURRENCY,
    value: num(order.total_pen),
    shipping: num(order.envio_pen),
    items: itemsFromOrder(order),
  });
  try {
    localStorage.setItem(PURCHASES_KEY, JSON.stringify([...sent, order.ref_analitica].slice(-20)));
  } catch {
    /* sin almacenamiento: GA4 igual deduplica por transaction_id */
  }
}
