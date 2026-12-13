import Link from "next/link";
import { TrackViewItemList } from "@/components/AnalyticsEvents";
import { ProductCard } from "@/components/ui";
import { getBrands, getCategories, getProducts, getProductsForVisitor } from "@/lib/api";
import { one, PUBLICOS, SHOP_PARAMS, shopHeading, shopHref, type PublicoFiltro, type ShopParams, type SP } from "@/lib/catalog";
import type { ProductCard as Card } from "@/lib/types";
import { marcaVisible } from "@/lib/types";

const PRICE_RANGES: [string, string, string][] = [
  ["Todos los precios", "", ""],
  ["Hasta S/ 100", "", "100"],
  ["S/ 100 – 200", "100", "200"],
  ["Más de S/ 200", "200", ""],
];

const forPublico = (p: Card, publico?: PublicoFiltro) => !publico || p.publico === publico || p.publico === "unisex";

/** Listado de la tienda con filtros combinables: sección (mujer/hombre), categoría, marca, precio y disponibilidad. */
export async function Catalog({ publico, sp }: { publico?: PublicoFiltro; sp: SP }) {
  const current: ShopParams = {
    q: one(sp.q), categoria: one(sp.categoria), marca: one(sp.marca), ultimas: one(sp.ultimas), disponible: one(sp.disponible),
    precio_min: one(sp.precio_min), precio_max: one(sp.precio_max), ordering: one(sp.ordering),
  };
  const { q, categoria, marca, ultimas, disponible, precio_min, precio_max, ordering } = current;

  const query = { search: q, publico, categoria, marca, ultimas, disponible, precio_min, precio_max, ordering };
  // Con búsqueda o filtros de la visitante: sin caché y con su IP, en su propio cupo (ver getProductsForVisitor).
  // Sin ellos (/tienda, /tienda/mujer, /tienda/hombre): el listado base, con caché.
  const byVisitor = SHOP_PARAMS.some((k) => current[k]);

  const [data, catalog, categories, brands] = await Promise.all([
    byVisitor ? getProductsForVisitor(query) : getProducts(query),
    getProducts({ page_size: "200" }),
    getCategories(),
    getBrands(),
  ]);
  const products = data?.results ?? [];
  // Los filtros solo ofrecen secciones, categorías y marcas con productos publicados (lo elegido se conserva siempre).
  // Dentro de Mujer u Hombre, solo las categorías y marcas que tienen productos de esa sección.
  const published = catalog?.results ?? [];
  const inSection = published.filter((p) => forPublico(p, publico));
  const withProducts = <T extends { slug: string }>(items: T[] | null | undefined, key: "categoria" | "marca", selected?: string) =>
    (items ?? []).filter((it) => it.slug === selected || inSection.some((p) => p[key].slug === it.slug));
  const sections = (Object.keys(PUBLICOS) as PublicoFiltro[]).filter((k) => k === publico || published.some((p) => forPublico(p, k)));
  const category = categories?.find((c) => c.slug === categoria);

  const href = (patch: ShopParams & { publico?: PublicoFiltro }) => {
    const { publico: nextPublico, ...rest } = patch;
    return shopHref("publico" in patch ? nextPublico : publico, { ...current, ...rest });
  };
  const chip = (active: boolean) =>
    `block py-1.5 text-sm ${active ? "font-medium text-ink underline underline-offset-4" : "text-umber hover:text-ink"}`;

  const filters = (
    <div className="space-y-8 text-sm">
      {sections.length > 0 && (
        <section aria-labelledby="f-pub">
          <h2 id="f-pub" className="mb-2 text-[11px] font-medium uppercase tracking-[0.18em]">Para</h2>
          <Link href={href({ publico: undefined })} className={chip(!publico)}>Todo</Link>
          {sections.map((k) => (
            <Link key={k} href={href({ publico: k })} className={chip(publico === k)}>{PUBLICOS[k]}</Link>
          ))}
        </section>
      )}
      <section aria-labelledby="f-cat">
        <h2 id="f-cat" className="mb-2 text-[11px] font-medium uppercase tracking-[0.18em]">Categoría</h2>
        <Link href={href({ categoria: undefined })} className={chip(!categoria)}>Todas</Link>
        {withProducts(categories, "categoria", categoria).map((c) => (
          <Link key={c.slug} href={href({ categoria: c.slug })} className={chip(categoria === c.slug)}>{c.nombre}</Link>
        ))}
      </section>
      <section aria-labelledby="f-marca">
        <h2 id="f-marca" className="mb-2 text-[11px] font-medium uppercase tracking-[0.18em]">Marca</h2>
        <Link href={href({ marca: undefined })} className={chip(!marca)}>Todas</Link>
        {withProducts(brands, "marca", marca).filter((b) => marcaVisible(b)).map((b) => (
          <Link key={b.slug} href={href({ marca: b.slug })} className={chip(marca === b.slug)}>{b.nombre}</Link>
        ))}
      </section>
      <section aria-labelledby="f-precio">
        <h2 id="f-precio" className="mb-2 text-[11px] font-medium uppercase tracking-[0.18em]">Precio</h2>
        {PRICE_RANGES.map(([label, min, max]) => (
          <Link key={label} href={href({ precio_min: min || undefined, precio_max: max || undefined })} className={chip((precio_min ?? "") === min && (precio_max ?? "") === max)}>
            {label}
          </Link>
        ))}
      </section>
      <section aria-labelledby="f-disp">
        <h2 id="f-disp" className="mb-2 text-[11px] font-medium uppercase tracking-[0.18em]">Disponibilidad</h2>
        <Link href={href({ disponible: undefined, ultimas: undefined })} className={chip(!disponible && !ultimas)}>Todo</Link>
        <Link href={href({ disponible: "true", ultimas: undefined })} className={chip(disponible === "true")}>Disponible ahora</Link>
        <Link href={href({ ultimas: "true", disponible: undefined })} className={chip(ultimas === "true")}>Últimas unidades</Link>
      </section>
    </div>
  );

  return (
    <div className="mx-auto max-w-7xl px-4 py-10 sm:px-8">
      <TrackViewItemList name={q ? "Búsqueda" : categoria ? `Categoría ${categoria}` : marca ? `Marca ${marca}` : publico ? `Tienda ${publico}` : "Tienda"} products={products} />
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="font-serif text-4xl sm:text-5xl">{q ? `Resultados para “${q}”` : shopHeading(publico, category?.nombre)}</h1>
          <p className="mt-1 text-sm text-umber">{products.length} {products.length === 1 ? "producto" : "productos"}</p>
        </div>
        <nav aria-label="Ordenar" className="flex gap-4 text-xs uppercase tracking-widest text-umber">
          <Link href={href({ ordering: undefined })} className={ordering ? "" : "text-ink underline underline-offset-4"}>Destacados</Link>
          <Link href={href({ ordering: "precio_venta_pen" })} className={ordering === "precio_venta_pen" ? "text-ink underline underline-offset-4" : ""}>Menor precio</Link>
          <Link href={href({ ordering: "-precio_venta_pen" })} className={ordering === "-precio_venta_pen" ? "text-ink underline underline-offset-4" : ""}>Mayor precio</Link>
        </nav>
      </div>

      <div className="mt-8 grid gap-10 lg:grid-cols-[220px_1fr]">
        <aside aria-label="Filtros">
          <details className="lg:hidden">
            <summary className="flex min-h-11 cursor-pointer items-center border border-stone/60 px-4 text-xs font-medium uppercase tracking-[0.18em]">Filtrar</summary>
            <div className="border border-t-0 border-stone/60 p-4">{filters}</div>
          </details>
          <div className="hidden lg:block">{filters}</div>
        </aside>

        {products.length === 0 ? (
          <div className="py-16 text-center">
            {publico && inSection.length === 0 ? (
              <>
                <p className="font-serif text-2xl">Muy pronto tendremos novedades para {publico}</p>
                <Link href="/tienda" className="mt-4 inline-block text-sm text-umber underline underline-offset-4">Ver toda la tienda</Link>
              </>
            ) : (
              <>
                <p className="font-serif text-2xl">No encontramos productos con esos filtros</p>
                <Link href={shopHref(publico)} className="mt-4 inline-block text-sm text-umber underline underline-offset-4">Quitar filtros</Link>
              </>
            )}
          </div>
        ) : (
          <ul className="grid grid-cols-2 gap-x-4 gap-y-10 sm:grid-cols-3">
            {products.map((p, i) => (
              <li key={p.slug}><ProductCard product={p} priority={i < 2} /></li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}
