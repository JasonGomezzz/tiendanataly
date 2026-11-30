import type { Metadata, Viewport } from "next";
import { Cormorant_Garamond, Jost } from "next/font/google";
import "./globals.css";
import { SITE } from "@/lib/format";

const serif = Cormorant_Garamond({ subsets: ["latin"], weight: ["400", "600"], variable: "--font-cormorant", display: "swap" });
const sans = Jost({ subsets: ["latin"], variable: "--font-jost", display: "swap" });

const NAME = process.env.NEXT_PUBLIC_STORE_NAME || "Marle Fashion";

export const metadata: Metadata = {
  metadataBase: new URL(SITE),
  title: { default: `${NAME} · Ropa y accesorios importados para mujer y hombre`, template: `%s · ${NAME}` },
  description: "Ropa, ropa interior, bolsos, relojes, fragancias y accesorios importados para mujer y hombre, con entrega en Lima. Paga con Yape, Plin o transferencia.",
  openGraph: { type: "website", locale: "es_PE", siteName: NAME, images: [{ url: "/brand/logo.png", width: 1254, height: 1254, alt: NAME }] },
};

export const viewport: Viewport = { themeColor: "#ffffff" };

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="es-PE" className={`${serif.variable} ${sans.variable}`}>
      <body className="min-h-screen bg-white text-ink">{children}</body>
    </html>
  );
}
