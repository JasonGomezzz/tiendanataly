"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { CONSENT_OPEN_EVENT, analyticsEnabled, readConsent, saveConsent } from "@/lib/analytics";

// En el checkout y el seguimiento del pedido el aviso no aparece solo: ahí no debe tapar el botón de pagar.
const QUIET_PATHS = [/^\/checkout/, /^\/pedido\//];

const btn =
  "inline-flex min-h-11 items-center justify-center border border-ink px-4 text-[11px] font-medium uppercase tracking-[0.18em] transition-colors hover:bg-ink hover:text-white";

/**
 * Aviso de cookies propio y liviano. Solo existe si hay algo opcional que aceptar (hoy, Google Analytics con
 * NEXT_PUBLIC_GA_ID). No es modal: la página se puede usar sin responder y, mientras tanto, todo sigue denegado.
 */
export function ConsentBanner() {
  const pathname = usePathname();
  const [open, setOpen] = useState(false);
  const [details, setDetails] = useState(false);
  const [analytics, setAnalytics] = useState(false);
  const [height, setHeight] = useState(0);
  const box = useRef<HTMLDivElement>(null);
  const title = useRef<HTMLParagraphElement>(null);
  const returnFocus = useRef<HTMLElement | null>(null);

  // Primera visita: se muestra si aún no hay elección (salvo en checkout y pedido).
  useEffect(() => {
    if (!analyticsEnabled || readConsent()) return;
    setOpen(!QUIET_PATHS.some((p) => p.test(pathname)));
  }, [pathname]);

  // «Preferencias de cookies» del pie de página lo vuelve a abrir con el detalle a la vista.
  useEffect(() => {
    if (!analyticsEnabled) return;
    const onOpen = () => {
      returnFocus.current = document.activeElement as HTMLElement | null;
      setAnalytics(readConsent()?.analytics ?? false);
      setDetails(true);
      setOpen(true);
      requestAnimationFrame(() => title.current?.focus());
    };
    window.addEventListener(CONSENT_OPEN_EVENT, onOpen);
    return () => window.removeEventListener(CONSENT_OPEN_EVENT, onOpen);
  }, []);

  // Mientras está abierto, la página reserva su alto abajo (nada queda escondido debajo) y otros botones
  // flotantes pueden subir usando la variable CSS --consent-offset.
  useEffect(() => {
    const el = box.current;
    if (!open || !el) {
      setHeight(0);
      document.documentElement.style.removeProperty("--consent-offset");
      return;
    }
    const measure = () => {
      setHeight(el.offsetHeight);
      document.documentElement.style.setProperty("--consent-offset", `${el.offsetHeight}px`);
    };
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(el);
    return () => {
      observer.disconnect();
      document.documentElement.style.removeProperty("--consent-offset");
    };
  }, [open, details]);

  function decide(value: boolean) {
    saveConsent(value);
    setOpen(false);
    setDetails(false);
    returnFocus.current?.focus?.();
    returnFocus.current = null;
  }

  function onKeyDown(e: React.KeyboardEvent) {
    // Esc cierra sin cambiar nada solo si ya había una elección guardada.
    if (e.key === "Escape" && readConsent()) {
      setOpen(false);
      returnFocus.current?.focus?.();
    }
  }

  if (!analyticsEnabled || !open) return null;

  return (
    <>
      <div aria-hidden style={{ height }} />
      <div
        ref={box}
        role="region"
        aria-labelledby="aviso-cookies"
        onKeyDown={onKeyDown}
        className="fixed inset-x-0 bottom-0 z-40 max-h-[70vh] overflow-y-auto border-t border-stone/40 bg-white px-4 pb-[max(1rem,env(safe-area-inset-bottom))] pt-4 shadow-[0_-6px_20px_rgba(28,20,16,0.08)] sm:px-8"
      >
        <div className="mx-auto max-w-5xl gap-6 sm:flex sm:items-end sm:justify-between">
          <div className="max-w-2xl">
            <p id="aviso-cookies" ref={title} tabIndex={-1} className="text-[11px] font-medium uppercase tracking-[0.18em] text-ink outline-none">
              Cookies
            </p>
            <p className="mt-1 text-xs leading-relaxed text-umber">
              Usamos cookies necesarias para tu bolsa y tu sesión. Si aceptas, también usamos Google Analytics para saber qué productos interesan
              más; nunca le enviamos tu nombre, teléfono ni dirección.{" "}
              <Link href="/privacidad#cookies" className="underline underline-offset-4 hover:text-ink">Más información</Link>
            </p>

            {details && (
              <fieldset className="mt-3 space-y-2 text-xs text-umber">
                <legend className="sr-only">Elige qué cookies aceptas</legend>
                <label className="flex items-start gap-3">
                  <input type="checkbox" checked disabled className="mt-0.5 h-4 w-4" />
                  <span><strong className="font-medium text-ink">Necesarias</strong> · siempre activas: bolsa, sesión, seguridad y esta elección.</span>
                </label>
                <label className="flex items-start gap-3">
                  <input type="checkbox" checked={analytics} onChange={(e) => setAnalytics(e.target.checked)} className="mt-0.5 h-4 w-4 accent-ink" />
                  <span><strong className="font-medium text-ink">Analítica</strong> · Google Analytics: páginas y productos que ves, de forma estadística. Duran hasta 13 meses.</span>
                </label>
              </fieldset>
            )}
          </div>

          <div className="mt-3 grid shrink-0 grid-cols-2 gap-2 sm:mt-0 sm:flex">
            {details ? (
              <button type="button" onClick={() => decide(analytics)} className={`${btn} col-span-2 bg-ink text-white hover:bg-umber-dark`}>
                Guardar mi elección
              </button>
            ) : (
              <>
                <button type="button" onClick={() => decide(false)} className={btn}>Rechazar</button>
                <button type="button" onClick={() => decide(true)} className={btn}>Aceptar</button>
                <button type="button" onClick={() => setDetails(true)} className="col-span-2 min-h-11 text-[11px] uppercase tracking-[0.18em] text-umber underline underline-offset-4 hover:text-ink sm:px-2">
                  Configurar
                </button>
              </>
            )}
          </div>
        </div>
      </div>
    </>
  );
}

/** Botón del pie de página para cambiar o retirar el consentimiento en cualquier momento. */
export function CookieSettingsButton({ className = "" }: { className?: string }) {
  if (!analyticsEnabled) return null;
  return (
    <button type="button" onClick={() => window.dispatchEvent(new Event(CONSENT_OPEN_EVENT))} className={`text-left uppercase tracking-[0.14em] ${className}`}>
      Preferencias de cookies
    </button>
  );
}
