import type { Metadata, Viewport } from "next";
import { Cormorant_Garamond, Jost } from "next/font/google";
import "./globals.css";
import { SITE } from "@/lib/format";

const serif = Cormorant_Garamond({ subsets: ["latin"], weight: ["400", "600"], variable: "--font-cormorant", display: "swap" });
const sans = Jost({ subsets: ["latin"], variable: "--font-jost", display: "swap" });

const NAME = process.env.NEXT_PUBLIC_STORE_NAME || "Naty’s";

export const metadata: Metadata = {
  metadataBase: new URL(SITE),
  title: { default: `${NAME} · Ropa y accesorios importados para mujer y hombre`, template: `%s · ${NAME}` },
  description: "Ropa, ropa interior, bolsos, relojes, fragancias y accesorios importados para mujer y hombre, con entrega en Lima. Paga con Yape, Plin o transferencia.",
  // Imagen horizontal de 1200 × 630: WhatsApp y Facebook la muestran grande al compartir el enlace (la cuadrada sale como miniatura).
  openGraph: {
    type: "website", locale: "es_PE", siteName: NAME,
    images: [{ url: "/brand/compartir.jpg", width: 1200, height: 630, alt: `${NAME}: ropa, bolsos y accesorios importados para mujer y hombre` }],
  },
};

export const viewport: Viewport = { themeColor: "#ffffff" };

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="es-PE" className={`${serif.variable} ${sans.variable}`}>
      <body className="min-h-screen bg-white text-ink">{children}</body>
    </html>
  );
}
