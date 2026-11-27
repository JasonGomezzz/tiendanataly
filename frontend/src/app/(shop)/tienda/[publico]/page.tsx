import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { Catalog } from "@/components/Catalog";
import { catalogMetadata, isPublico, type SP } from "@/lib/catalog";

type Props = { params: Promise<{ publico: string }>; searchParams: Promise<SP> };

/** /tienda/mujer y /tienda/hombre: la misma tienda filtrada por sección (lo unisex sale en las dos). */
export async function generateMetadata({ params, searchParams }: Props): Promise<Metadata> {
  const { publico } = await params;
  if (!isPublico(publico)) return { title: "Página no encontrada", robots: { index: false } };
  return catalogMetadata(publico, await searchParams);
}

export default async function ShopSection({ params, searchParams }: Props) {
  const { publico } = await params;
  if (!isPublico(publico)) notFound();
  return <Catalog publico={publico} sp={await searchParams} />;
}
