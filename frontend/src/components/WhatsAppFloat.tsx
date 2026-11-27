"use client";

import { usePathname } from "next/navigation";
import { useEffect, useSyncExternalStore } from "react";
import { SITE, whatsappLink } from "@/lib/format";

// Producto que se está viendo (lo fija la página de producto con <WhatsAppTopic />) para prellenar el mensaje.
let currentProduct: string | null = null;
const listeners = new Set<() => void>();

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

function setProduct(name: string | null) {
  currentProduct = name;
  listeners.forEach((listener) => listener());
}

/** Se monta en la página de producto: mientras está visible, el botón flotante menciona ese producto. */
export function WhatsAppTopic({ product }: { product: string }) {
  useEffect(() => {
    setProduct(product);
    return () => setProduct(null);
  }, [product]);
  return null;
}

// Sin botón donde ya hay una sola acción que no debe competir: checkout y la página del pedido
// (que tiene su propio «Escribir por WhatsApp» con los datos del pedido). El panel /admin no usa este layout.
const HIDDEN = ["/checkout", "/pedido/", "/admin"];

function messageFor(pathname: string, product: string | null, store: string) {
  if (product) return `Hola, me interesa «${product}»: ${SITE}${pathname}`;
  if (pathname.startsWith("/bolsa")) return `Hola, tengo una consulta sobre los productos de mi bolsa en ${store}.`;
  if (pathname.startsWith("/tienda") || pathname.startsWith("/buscar")) return `Hola, estoy viendo la tienda de ${store} y tengo una consulta.`;
  return `Hola, vengo de la web de ${store} y tengo una consulta.`;
}

/** Botón flotante de WhatsApp de la tienda. Usa el número de Ajustes; sin número no se muestra. */
export function WhatsAppFloat({ phone, store }: { phone: string | undefined; store: string }) {
  const pathname = usePathname() ?? "/";
  const product = useSyncExternalStore(subscribe, () => currentProduct, () => null);
  const href = whatsappLink(phone, messageFor(pathname, product, store));
  if (!href || HIDDEN.some((prefix) => pathname.startsWith(prefix))) return null;

  return (
    <a
      href={href}
      target="_blank"
      rel="noopener noreferrer"
      aria-label="Escríbenos por WhatsApp (se abre en otra pestaña)"
      title="Escríbenos por WhatsApp"
      // 56 px (más que los 44 mínimos), sobre el contenido pero debajo de la bolsa abierta (z-50), por encima de
      // la barra de inicio del iPhone y del aviso de cookies si está abierto (--consent-offset; sin aviso vale 0).
      // El pie de página deja espacio para que al final no tape nada.
      className="fixed bottom-[calc(1rem+env(safe-area-inset-bottom)+var(--consent-offset,0px))] right-4 z-40 flex h-14 w-14 items-center justify-center rounded-full bg-[#128c7e] text-white shadow-lg transition-colors hover:bg-[#075e54] focus-visible:outline-offset-4 sm:right-6"
    >
      <svg aria-hidden="true" viewBox="0 0 24 24" className="h-7 w-7" fill="currentColor">
        <path d="M17.472 14.382c-.297-.149-1.758-.867-2.03-.967-.273-.099-.471-.148-.67.15-.197.297-.767.966-.94 1.164-.173.199-.347.223-.644.075-.297-.15-1.255-.463-2.39-1.475-.883-.788-1.48-1.761-1.653-2.059-.173-.297-.018-.458.13-.606.134-.133.298-.347.446-.52.149-.174.198-.298.298-.497.099-.198.05-.371-.025-.52-.075-.149-.669-1.612-.916-2.207-.242-.579-.487-.5-.669-.51-.173-.008-.371-.01-.57-.01-.198 0-.52.074-.792.372-.272.297-1.04 1.016-1.04 2.479 0 1.462 1.065 2.875 1.213 3.074.149.198 2.096 3.2 5.077 4.487.709.306 1.262.489 1.694.625.712.227 1.36.195 1.871.118.571-.085 1.758-.719 2.006-1.413.248-.694.248-1.289.173-1.413-.074-.124-.272-.198-.57-.347m-5.421 7.403h-.004a9.87 9.87 0 0 1-5.031-1.378l-.361-.214-3.741.982.998-3.648-.235-.374a9.86 9.86 0 0 1-1.51-5.26c.001-5.45 4.436-9.884 9.888-9.884 2.64 0 5.122 1.03 6.988 2.898a9.825 9.825 0 0 1 2.893 6.994c-.003 5.45-4.437 9.884-9.885 9.884m8.413-18.297A11.815 11.815 0 0 0 12.05 0C5.495 0 .16 5.335.157 11.892c0 2.096.547 4.142 1.588 5.945L.057 24l6.305-1.654a11.882 11.882 0 0 0 5.683 1.448h.005c6.554 0 11.89-5.335 11.893-11.893a11.821 11.821 0 0 0-3.48-8.413Z" />
      </svg>
    </a>
  );
}
