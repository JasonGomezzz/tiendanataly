/**
 * Origen de la visita para el reporte «Ventas»: utm_source, utm_medium, utm_campaign y la página de llegada.
 *
 * Es analítica propia y mínima (ver docs/analitica.md): se guarda en sessionStorage (no es cookie, no viaja
 * en cada petición y se borra al cerrar la pestaña), no se comparte con terceros y solo llega a nuestro
 * servidor junto con el pedido, cuando la clienta acepta la política de privacidad al comprar. Por eso no
 * depende del aviso de cookies. Si el enlace no trae UTM pero viene de otra web, se usa su dominio como
 * fuente (instagram, facebook, google…), igual que hace Google Analytics.
 */
import { cleanPath } from "./analytics";

const KEY = "mf_origen";

export type Origin = { utm_source: string; utm_medium: string; utm_campaign: string; pagina_llegada: string };

const KNOWN: [RegExp, string, string][] = [
  [/(^|\.)instagram\.com$/, "instagram", "social"],
  [/(^|\.)(facebook\.com|fb\.com|messenger\.com)$/, "facebook", "social"],
  [/(^|\.)tiktok\.com$/, "tiktok", "social"],
  [/(^|\.)(whatsapp\.com|wa\.me)$/, "whatsapp", "social"],
  [/(^|\.)(t\.co|x\.com|twitter\.com)$/, "x", "social"],
  [/(^|\.)pinterest\./, "pinterest", "social"],
  [/(^|\.)youtube\.com$/, "youtube", "social"],
  [/(^|\.)google\./, "google", "organic"],
  [/(^|\.)bing\.com$/, "bing", "organic"],
  [/(^|\.)(search\.)?yahoo\.com$/, "yahoo", "organic"],
  [/(^|\.)duckduckgo\.com$/, "duckduckgo", "organic"],
];

const clip = (value: string | null, max = 100) => (value ?? "").trim().toLowerCase().slice(0, max);

/** Fuente y medio a partir del sitio de donde vino la visita (solo el dominio). */
function fromReferrer(): { source: string; medium: string } | null {
  try {
    if (!document.referrer) return null;
    const ref = new URL(document.referrer);
    if (ref.host === window.location.host) return null;
    const host = ref.hostname.toLowerCase().replace(/^www\./, "");
    for (const [pattern, source, medium] of KNOWN) if (pattern.test(host)) return { source, medium };
    return { source: host.slice(0, 100), medium: "referral" };
  } catch {
    return null;
  }
}

/** Se llama en cada página de la tienda: guarda la llegada de la visita o la reemplaza si llega un enlace con UTM. */
export function captureAttribution() {
  try {
    const params = new URLSearchParams(window.location.search);
    const utm = { source: clip(params.get("utm_source")), medium: clip(params.get("utm_medium")), campaign: clip(params.get("utm_campaign")) };
    const tagged = Boolean(utm.source || utm.medium || utm.campaign);
    if (!tagged && sessionStorage.getItem(KEY)) return; // la llegada de esta visita ya está registrada
    const ref = tagged ? null : fromReferrer();
    const origin: Origin = {
      utm_source: tagged ? utm.source : ref?.source ?? "",
      utm_medium: tagged ? utm.medium : ref?.medium ?? "",
      utm_campaign: tagged ? utm.campaign : "",
      pagina_llegada: cleanPath(window.location.pathname).slice(0, 200),
    };
    sessionStorage.setItem(KEY, JSON.stringify(origin));
  } catch {
    /* sin sessionStorage (modo privado estricto): la tienda funciona igual, el pedido queda como «directo» */
  }
}

/** Lo que se manda con el pedido. El servidor vuelve a validar y recortar todo. */
export function readAttribution(): Origin | undefined {
  try {
    const raw = sessionStorage.getItem(KEY);
    return raw ? (JSON.parse(raw) as Origin) : undefined;
  } catch {
    return undefined;
  }
}
