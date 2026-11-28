import type { Metadata } from "next";
import { permanentRedirect } from "next/navigation";
import { Catalog } from "@/components/Catalog";
import { catalogMetadata, isPublico, one, shopHref, SHOP_PARAMS, type SP } from "@/lib/catalog";

type Props = { searchParams: Promise<SP> };

export async function generateMetadata({ searchParams }: Props): Promise<Metadata> {
  return catalogMetadata(undefined, await searchParams);
}

export default async function Shop({ searchParams }: Props) {
  const sp = await searchParams;
  const publico = one(sp.publico);
  // Una sola URL por sección: /tienda?publico=hombre pasa a /tienda/hombre con el resto de filtros.
  if (isPublico(publico)) {
    permanentRedirect(shopHref(publico, Object.fromEntries(SHOP_PARAMS.map((k) => [k, one(sp[k])]))));
  }
  return <Catalog sp={sp} />;
}
