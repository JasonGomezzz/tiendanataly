import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { TrackViewItem } from "@/components/AnalyticsEvents";
import { Gallery } from "@/components/Gallery";
import { ProductBuy } from "@/components/ProductBuy";
import { WhatsAppTopic } from "@/components/WhatsAppFloat";
import { Accordion, PayBadges, ProductCard, StockBadge, offerText } from "@/components/ui";
import { getProduct, getProducts, getRelated, getStore, isPublishedProduct } from "@/lib/api";
import { absolute, money } from "@/lib/format";
import { RETURN_POLICY_ID } from "@/lib/seo";
import { marcaVisible } from "@/lib/types";

type Params = { params: Promise<{ slug: string }> };

export const revalidate = 120;

// Categoría sin cambios ni devoluciones por higiene (ver /cambios-y-devoluciones). Se identifica por su slug.
// Sin cambios por higiene (ver /cambios-y-devoluciones).
const HYGIENE_CATEGORIES = new Set(["ropa-interior", "ropa-de-bano"]);

// Los productos existentes se generan al compilar; los nuevos, bajo demanda (ISR) y se regeneran al editar.
export async function generateStaticParams() {
  const data = await getProducts({ page_size: "200" });
  return (data?.results ?? []).map((p) => ({ slug: p.slug }));
}

export async function generateMetadata({ params }: Params): Promise<Metadata> {
  const { slug } = await params;
  const p = (await isPublishedProduct(slug)) ? await getProduct(slug) : null;
  if (!p) return { title: "Producto no encontrado", robots: { index: false } };
  const description = (p.descripcion || [p.nombre, marcaVisible(p.marca)].filter(Boolean).join(" de ")).slice(0, 160);
  const image = p.imagenes[0]?.url;
  const title = `${p.nombre} · ${money(p.precio_venta_pen)}`;
  return {
    title,
    description,
    alternates: { canonical: `/producto/${p.slug}` },
    openGraph: { title, description, type: "website", url: `/producto/${p.slug}`, images: image ? [{ url: absolute(image), alt: p.nombre }] : undefined },
    twitter: { card: image ? "summary_large_image" : "summary", title, description, images: image ? [absolute(image)] : undefined },
  };
}

export default async function ProductPage({ params }: Params) {
  const { slug } = await params;
  // Un slug que no está en el listado publicado (en caché) es 404 sin preguntarle a Django.
  if (!(await isPublishedProduct(slug))) notFound();
  const [product, related, store] = await Promise.all([getProduct(slug), getRelated(slug), getStore()]);
  if (!product) notFound();

  const preorder = product.tipo_venta === "por_encargo";
  const waNumber = (store?.whatsapp ?? "").replace(/\D/g, "");
  const jsonLd = {
    "@context": "https://schema.org",
    "@type": "Product",
    name: product.nombre,
    description: product.descripcion,
    image: product.imagenes.map((i) => absolute(i.url)),
    sku: product.variantes[0]?.sku,
    ...(marcaVisible(product.marca) && { brand: { "@type": "Brand", name: marcaVisible(product.marca) } }),
    offers: {
      "@type": "Offer",
      url: absolute(`/producto/${product.slug}`),
      priceCurrency: "PEN",
      price: product.precio_venta_pen,
      availability: product.agotado ? "https://schema.org/OutOfStock" : preorder ? "https://schema.org/PreOrder" : "https://schema.org/InStock",
      // La política de la tienda (declarada en el inicio); Google la toma por su @id.
      hasMerchantReturnPolicy: { "@id": RETURN_POLICY_ID },
    },
  };

  return (
    <div className="mx-auto max-w-7xl px-4 py-6 sm:px-8 sm:py-10">
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(jsonLd).replace(/</g, "\\u003c") }} />
      <WhatsAppTopic product={product.nombre} />
      <TrackViewItem product={{ slug: product.slug, nombre: product.nombre, marca: product.marca, categoria: product.categoria, precio_venta_pen: product.precio_venta_pen }} />
      <nav aria-label="Ruta" className="mb-6 text-[11px] uppercase tracking-[0.16em] text-umber">
        <Link href="/tienda" className="hover:text-ink">Tienda</Link> / <Link href={`/tienda?categoria=${product.categoria.slug}`} className="hover:text-ink">{product.categoria.nombre}</Link>
      </nav>

      <div className="grid gap-8 lg:grid-cols-[1.45fr_1fr] lg:gap-12">
        <Gallery images={product.imagenes} name={product.nombre} />

        <div className="lg:sticky lg:top-6 lg:self-start">
          <p className="text-[11px] font-medium uppercase tracking-[0.22em] text-rose-text">
            {product.agotado ? "Agotado" : product.ultimas_unidades ? "Últimas unidades" : preorder ? "Por encargo" : "Nueva llegada"}
          </p>
          <h1 className="mt-2 text-2xl font-semibold uppercase leading-snug tracking-wide">{product.nombre}</h1>
          <p className="mt-1 text-xs uppercase tracking-[0.16em] text-umber">{[marcaVisible(product.marca), product.linea].filter(Boolean).join(" · ")}</p>
          <p className="mt-4 text-2xl">{money(product.precio_venta_pen)}</p>
          {offerText(product) && (
            <p className="mt-2 inline-block bg-blush px-3 py-1.5 text-xs font-medium uppercase tracking-[0.14em] text-rose-text">
              Oferta: {offerText(product)}{product.variantes.length > 1 ? " · puedes combinar opciones" : ""}
            </p>
          )}
          <div className="mt-3 flex flex-wrap items-center gap-3">
            <span className="text-xs text-umber">Paga con</span>
            <PayBadges card={store?.payments_provider === "culqi"} />
          </div>

          <ProductBuy
            slug={product.slug}
            productName={product.nombre}
            preorder={preorder}
            initial={product.variantes}
            whatsappUrl={waNumber ? `https://wa.me/${waNumber}?text=` : null}
            advancePct={store?.pct_adelanto ?? "50"}
          />
          {HYGIENE_CATEGORIES.has(product.categoria.slug) && (
            <p className="mt-3 text-xs text-umber">
              {product.categoria.nombre}: sin cambios ni devoluciones por higiene, salvo falla de fábrica o si no es lo que pediste.{" "}
              <Link href="/cambios-y-devoluciones" className="underline underline-offset-4 hover:text-ink">Ver política</Link>
            </p>
          )}

          <ul className="mt-6 space-y-2 border-t border-stone/40 pt-5 text-xs text-umber">
            <li>Entrega en Lima por delivery en motorizado. Envíos a provincias por Shalom: pagas el envío al recoger en la agencia.</li>
            <li>Tu pedido se reserva {store?.minutos_reserva ?? 15} minutos mientras pagas.</li>
          </ul>

          <div className="mt-6 border-t border-stone/40">
            <Accordion title="Descripción" open>
              <p>{product.descripcion || "Pronto agregaremos más detalles de este producto."}</p>
            </Accordion>
            {product.detalles && (
              <Accordion title="Detalles del producto">
                <p className="whitespace-pre-line">{product.detalles}</p>
              </Accordion>
            )}
            <Accordion title="Nuestro compromiso">
              <p>Productos importados y seleccionados uno por uno. Revisa nuestra política de <Link href="/cambios-y-devoluciones" className="underline underline-offset-4">cambios y devoluciones</Link>.</p>
              <p className="mt-2">{store?.aviso_legal}</p>
            </Accordion>
          </div>
          <p className="mt-4"><StockBadge agotado={false} ultimas={false} /></p>
        </div>
      </div>

      {related && related.length > 0 && (
        <section className="mt-20" aria-labelledby="look">
          <h2 id="look" className="font-serif text-3xl">Completa tu look</h2>
          <ul className="mt-8 grid grid-cols-2 gap-x-4 gap-y-10 lg:grid-cols-4">
            {related.map((p) => (
              <li key={p.slug}><ProductCard product={p} /></li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}
