"use client";

import { usePathname, useSearchParams } from "next/navigation";
import { Suspense, useEffect } from "react";
import { CONSENT_EVENT, trackPageView } from "@/lib/analytics";
import { captureAttribution } from "@/lib/attribution";

function Tracker() {
  const pathname = usePathname();
  const search = useSearchParams().toString();

  // Origen de la visita (propio, sin terceros) y vista de página en GA4 si hay consentimiento.
  useEffect(() => {
    captureAttribution();
    trackPageView();
  }, [pathname, search]);

  // Al aceptar se cuenta la página actual; al rechazar, gtag queda apagado.
  useEffect(() => {
    const onChange = () => trackPageView();
    window.addEventListener(CONSENT_EVENT, onChange);
    return () => window.removeEventListener(CONSENT_EVENT, onChange);
  }, []);

  return null;
}

/** Va solo en el layout de la tienda: el panel /admin no carga analítica. */
export function Analytics() {
  return (
    <Suspense fallback={null}>
      <Tracker />
    </Suspense>
  );
}
