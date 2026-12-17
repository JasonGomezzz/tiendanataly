import { SITE } from "@/lib/format";

/**
 * Política de cambios y devoluciones para Google (Fichas de comerciantes).
 * Se declara una sola vez en la tienda (OnlineStore del inicio) y cada producto la referencia por su @id.
 * Solo apunta a la página: las reglas y el plazo los lee Google de /cambios-y-devoluciones,
 * así no se repiten aquí datos que todavía están por confirmar.
 */
export const RETURN_POLICY_ID = `${SITE}/cambios-y-devoluciones#politica`;

export const returnPolicy = {
  "@type": "MerchantReturnPolicy",
  "@id": RETURN_POLICY_ID,
  merchantReturnLink: `${SITE}/cambios-y-devoluciones`,
} as const;
