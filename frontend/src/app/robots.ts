import type { MetadataRoute } from "next";
import { SITE } from "@/lib/format";

// SITE_ENV (production | staging) se lee del entorno del contenedor al responder, no al compilar.
export const dynamic = "force-dynamic";

export default function robots(): MetadataRoute.Robots {
  // Staging nunca se indexa (Caddy además agrega X-Robots-Tag y pide contraseña).
  if (process.env.SITE_ENV === "staging") return { rules: [{ userAgent: "*", disallow: "/" }] };
  return {
    rules: [{ userAgent: "*", allow: "/", disallow: ["/checkout", "/bolsa", "/cuenta", "/restablecer", "/verificar-correo", "/pedido/", "/api/", "/admin"] }],
    sitemap: `${SITE}/sitemap.xml`,
  };
}
