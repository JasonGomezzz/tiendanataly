"use client";

import { useEffect, useRef } from "react";
import { setOrderContext, trackBeginCheckout, trackPurchase, trackViewItem, trackViewItemList } from "@/lib/analytics";
import type { Cart, Order, ProductCard } from "@/lib/types";

type ProductInfo = Pick<ProductCard, "slug" | "nombre" | "marca" | "categoria" | "precio_venta_pen">;

/** view_item_list en /tienda (el nombre de la lista nunca lleva lo que se escribió en el buscador). */
export function TrackViewItemList({ name, products }: { name: string; products: ProductInfo[] }) {
  const key = `${name}|${products.map((p) => p.slug).join(",")}`;
  useEffect(() => {
    trackViewItemList(name, products);
  }, [key]); // solo cuando cambia la lista que se ve
  return null;
}

/** view_item en la página de producto. */
export function TrackViewItem({ product }: { product: ProductInfo }) {
  useEffect(() => {
    trackViewItem(product);
  }, [product.slug]);
  return null;
}

/** En /pedido/[token]: deja el pedido listo para add_payment_info y manda purchase cuando ya está pagado. */
export function TrackOrder({ order }: { order: Order }) {
  useEffect(() => {
    setOrderContext(order);
    trackPurchase(order);
    return () => setOrderContext(null);
  }, [order.ref_analitica, order.estado, order.por_pagar]);
  return null;
}

/** begin_checkout una vez por visita al checkout, cuando la bolsa ya cargó. */
export function useBeginCheckout(cart: Cart) {
  const sent = useRef(false);
  useEffect(() => {
    if (sent.current || cart.items.length === 0) return;
    sent.current = true;
    trackBeginCheckout(cart);
  }, [cart]);
}
