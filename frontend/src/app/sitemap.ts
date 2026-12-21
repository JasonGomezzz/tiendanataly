import type { MetadataRoute } from "next";
import { getAllProducts } from "@/lib/api";
import { SITE } from "@/lib/format";

export const revalidate = 3600;

export default async function sitemap(): Promise<MetadataRoute.Sitemap> {
  const data = await getAllProducts();
  const products = (data?.results ?? []).map((p) => ({
    url: `${SITE}/producto/${p.slug}`,
    changeFrequency: "daily" as const,
    priority: 0.8,
  }));
  const pages = ["", "/tienda", "/tienda/mujer", "/tienda/hombre", "/cambios-y-devoluciones", "/terminos", "/privacidad", "/libro-de-reclamaciones"].map((path) => ({
    url: `${SITE}${path}`,
    priority: path === "" ? 1 : 0.5,
  }));
  return [...pages, ...products];
}
