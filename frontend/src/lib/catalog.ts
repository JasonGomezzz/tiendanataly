import type { Metadata } from "next";
import { getBrands, getCategories } from "./api";

export type SP = Record<string, string | string[] | undefined>;
export const one = (v: string | string[] | undefined) => (Array.isArray(v) ? v[0] : v);

/** Secciones de la tienda. Un producto unisex aparece en las dos (lo resuelve la API con ?publico=). */
export const PUBLICOS = { mujer: "Mujer", hombre: "Hombre" } as const;
export type PublicoFiltro = keyof typeof PUBLICOS;
export const isPublico = (v: string | undefined): v is PublicoFiltro => v === "mujer" || v === "hombre";

// Orden fijo de los parámetros: la misma combinación de filtros siempre da la misma URL.
export const SHOP_PARAMS = ["q", "categoria", "marca", "ultimas", "disponible", "precio_min", "precio_max", "ordering"] as const;
export type ShopParams = Partial<Record<(typeof SHOP_PARAMS)[number], string>>;

/** /tienda, /tienda/mujer o /tienda/hombre, con los filtros como query. */
export function shopHref(publico: PublicoFiltro | undefined, params: ShopParams = {}) {
  const qs = new URLSearchParams(SHOP_PARAMS.flatMap((k) => (params[k] ? [[k, params[k]] as [string, string]] : []))).toString();
  return `${publico ? `/tienda/${publico}` : "/tienda"}${qs ? `?${qs}` : ""}`;
}

/** "Polos para hombre", "Mujer", "Calzado" o "Tienda". */
export function shopHeading(publico: PublicoFiltro | undefined, categoria?: string) {
  if (categoria) return publico ? `${categoria} para ${publico}` : categoria;
  return publico ? PUBLICOS[publico] : "Tienda";
}

/** Título y URL canónica: solo cuentan la sección, la categoría y la marca; el orden, el precio y la búsqueda no. */
export async function catalogMetadata(publico: PublicoFiltro | undefined, sp: SP): Promise<Metadata> {
  const [categories, brands] = await Promise.all([getCategories(), getBrands()]);
  const cat = categories?.find((c) => c.slug === one(sp.categoria));
  const brand = brands?.find((b) => b.slug === one(sp.marca));
  const title = `${shopHeading(publico, cat?.nombre)}${brand ? ` · ${brand.nombre}` : ""}`;
  const description = publico
    ? `Ropa, bolsos y accesorios importados para ${publico}, con entrega en Lima.`
    : "Ropa, bolsos, relojes, fragancias y accesorios importados para mujer y hombre, con entrega en Lima.";
  return {
    title,
    description,
    alternates: { canonical: shopHref(publico, { categoria: cat?.slug, marca: brand?.slug }) },
    ...(one(sp.q) ? { robots: { index: false, follow: true } } : {}),
  };
}
