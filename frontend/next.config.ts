import path from "node:path";
import type { NextConfig } from "next";

const API = process.env.API_INTERNAL_URL ?? "http://localhost:8000";
const isProd = process.env.NODE_ENV === "production";
// Culqi (tarjeta) está en pausa: sus dominios solo quedan en la CSP si el build se hace con
// NEXT_PUBLIC_CARD_PAYMENTS=true (ver docs/pagos-culqi.md). Sin eso se quitan de todas las directivas.
const cardPayments = process.env.NEXT_PUBLIC_CARD_PAYMENTS === "true";
const withoutCulqi = (directive: string) => (cardPayments ? directive : directive.replace(/ https:\/\/[\w*.-]*culqi\.com/g, ""));

// CSP solo en producción (el modo desarrollo de Next necesita eval). Culqi Checkout y su API se permiten
// por dominio; 'unsafe-inline' es necesario para los scripts en línea de Next sin nonces.
const csp = [
  "default-src 'self'",
  "img-src 'self' data: blob: https://res.cloudinary.com https://*.culqi.com",
  "script-src 'self' 'unsafe-inline' https://checkout.culqi.com https://*.culqi.com",
  "style-src 'self' 'unsafe-inline' https://*.culqi.com",
  "font-src 'self' data: https://*.culqi.com",
  "connect-src 'self' https://*.culqi.com",
  // El mapa del punto de recojo es un iframe de Google Maps (Maps Embed API).
  "frame-src https://*.culqi.com https://www.google.com",
  "frame-ancestors 'none'",
  "base-uri 'self'",
  "form-action 'self'",
  "object-src 'none'",
]
  .map(withoutCulqi)
  .join("; ");

/** Suma un origen a directivas de la CSP base (para bloques opcionales que no tocan la lista de arriba). */
function allowOrigin(policy: string, directives: string[], origin: string) {
  const parts = policy.split("; ");
  for (const name of directives) {
    const i = parts.findIndex((p) => p.split(" ")[0] === name);
    if (i >= 0) parts[i] = `${parts[i]} ${origin}`;
    else parts.push(`${name} 'self' ${origin}`);
  }
  return parts.join("; ");
}

// Antispam con Cloudflare Turnstile (script e iframe): solo si hay llave pública. Sin llave la CSP no cambia.
const cspWithTurnstile = process.env.NEXT_PUBLIC_TURNSTILE_SITE_KEY
  ? allowOrigin(csp, ["script-src", "frame-src"], "https://challenges.cloudflare.com")
  : csp;

// «Continuar con Google» (opcional, ver docs/acceso-con-google.md): Google Identity Services trae su script, su hoja
// de estilos y el botón (iframe) desde accounts.google.com/gsi, como indica su guía de CSP. Solo si existe
// NEXT_PUBLIC_GOOGLE_CLIENT_ID al compilar; sin la variable la CSP no cambia.
const GOOGLE_SIGN_IN_CSP: [string, string][] = process.env.NEXT_PUBLIC_GOOGLE_CLIENT_ID
  ? [
      ["script-src", "https://accounts.google.com/gsi/client"],
      ["style-src", "https://accounts.google.com/gsi/style"],
      ["frame-src", "https://accounts.google.com/gsi/"],
      ["connect-src", "https://accounts.google.com/gsi/"],
    ]
  : [];
const withGoogleSignIn = (policy: string) => GOOGLE_SIGN_IN_CSP.reduce((p, [directive, source]) => allowOrigin(p, [directive], source), policy);

// Google Analytics 4 (opcional, ver docs/analitica.md): sus dominios entran a la CSP solo si NEXT_PUBLIC_GA_ID
// existe al compilar. Se agregan a las directivas de arriba sin reescribirlas.
const GA_CSP: Record<string, string> = process.env.NEXT_PUBLIC_GA_ID
  ? {
      "script-src": "https://*.googletagmanager.com",
      "img-src": "https://*.google-analytics.com https://*.googletagmanager.com",
      "connect-src": "https://*.google-analytics.com https://*.analytics.google.com https://*.googletagmanager.com",
    }
  : {};
const withGa = (policy: string) =>
  policy
    .split("; ")
    .map((directive) => (GA_CSP[directive.split(" ")[0]] ? `${directive} ${GA_CSP[directive.split(" ")[0]]}` : directive))
    .join("; ");

// Almacenamiento S3 compatible (opcional, MEDIA_STORAGE=s3; hoy no se usa): solo si existen las variables al compilar.
// Fotos: URL pública del bucket. Comprobantes: el panel recibe una redirección a una URL firmada del endpoint S3.
const mediaPublic = process.env.MEDIA_PUBLIC_BASE_URL ? new URL(process.env.MEDIA_PUBLIC_BASE_URL) : null;
const mediaSigned = process.env.MEDIA_S3_ENDPOINT_URL ? new URL(process.env.MEDIA_S3_ENDPOINT_URL) : null;
const storageOrigins = [...new Set([mediaPublic, mediaSigned].filter((u) => u !== null).map((u) => u.origin))];
const storageImagePatterns = mediaPublic
  ? [{ protocol: "https" as const, hostname: mediaPublic.hostname, pathname: `${mediaPublic.pathname.replace(/\/$/, "")}/**` }]
  : [];

/** Suma los orígenes del almacenamiento S3 a img-src (sin variables, la CSP queda igual). */
function withStorageImages(policy: string): string {
  if (!storageOrigins.length) return policy;
  return policy
    .split("; ")
    .map((directive) => (directive.startsWith("img-src ") ? `${directive} ${storageOrigins.join(" ")}` : directive))
    .join("; ");
}

const securityHeaders = [
  { key: "X-Content-Type-Options", value: "nosniff" },
  { key: "X-Frame-Options", value: "DENY" },
  { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
  { key: "Permissions-Policy", value: "camera=(self), microphone=(), geolocation=(), payment=()" },
  { key: "Strict-Transport-Security", value: "max-age=31536000; includeSubDomains" },
  ...(isProd ? [{ key: "Content-Security-Policy", value: withStorageImages(withGa(withGoogleSignIn(cspWithTurnstile))) }] : []),
];

const nextConfig: NextConfig = {
  poweredByHeader: false,
  output: "standalone",
  outputFileTracingRoot: path.join(__dirname),
  // Django exige la barra final en sus URLs; sin esto Next la quita y se forma un bucle de redirecciones.
  skipTrailingSlashRedirect: true,
  images: {
    // Las fotos viven en el backend (/media) y se piden a través de Next.
    localPatterns: [{ pathname: "/media/**" }, { pathname: "/brand/**" }],
    remotePatterns: [{ protocol: "https", hostname: "res.cloudinary.com" }, ...storageImagePatterns],
    formats: ["image/avif", "image/webp"],
    qualities: [60, 75],
    // Anchos que se piden al servidor. Las fotos miden como máximo 1600 px de ancho (docs/guia-fotos.md), así que
    // 1920, 2048 y 3840 daban la misma foto y obligaban a convertirla otra vez (1 a 2 s cada una en el servidor).
    // Si cambias esta lista, cambia también FOTOS_ANCHOS en backend/config/settings/base.py (lo vigila una prueba).
    deviceSizes: [640, 828, 1080, 1600],
    // 30 días: una foto que cambia se guarda con otro nombre (uuid), así que nunca se ve una versión vieja.
    // Ojo con /brand: si cambias el logo, cámbiale también el nombre al archivo.
    minimumCacheTTL: 2592000,
  },
  // En desarrollo el navegador habla solo con Next y este lo reenvía a Django (cookies same-site).
  // En producción Caddy enruta /api, /media y /static directo al backend.
  async rewrites() {
    return [
      // Con barra final (Django la exige) y sin ella.
      { source: "/api/v1/:path*/", destination: `${API}/api/v1/:path*/` },
      { source: "/api/v1/:path*", destination: `${API}/api/v1/:path*` },
      { source: "/media/:path*", destination: `${API}/media/:path*` },
    ];
  },
  async headers() {
    return [{ source: "/:path*", headers: securityHeaders }];
  },
};

export default nextConfig;
