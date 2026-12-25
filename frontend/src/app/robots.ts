import type { MetadataRoute } from "next";
import { SITE } from "@/lib/format";

// SITE_ENV (production | staging) se lee del entorno del contenedor al responder, no al compilar.
export const dynamic = "force-dynamic";

// Orden, precio y disponibilidad repiten los mismos productos en cientos de direcciones: Google gasta ahí sus visitas en
// vez de ver productos nuevos. Categoría y marca sí se recorren, y la búsqueda (?q=) ya lleva noindex: si se bloquea aquí,
// Google no podría leerlo.
const FILTROS = ["ordering", "precio_min", "precio_max", "disponible", "ultimas"].map((p) => `/*?*${p}=`);

export default function robots(): MetadataRoute.Robots {
  // Staging nunca se indexa (Caddy además agrega X-Robots-Tag y pide contraseña).
  if (process.env.SITE_ENV === "staging") return { rules: [{ userAgent: "*", disallow: "/" }] };
  return {
    rules: [{ userAgent: "*", allow: "/", disallow: ["/checkout", "/bolsa", "/cuenta", "/restablecer", "/verificar-correo", "/pedido/", "/api/", "/admin", ...FILTROS] }],
    sitemap: `${SITE}/sitemap.xml`,
  };
}
