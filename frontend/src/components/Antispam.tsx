"use client";

import { useEffect, useRef, useState } from "react";

/**
 * Antispam de los formularios públicos (checkout, registro, recuperar contraseña, comprobante y Libro de
 * Reclamaciones). Django hace la validación de verdad (apps/core/antispam.py); aquí solo se arma lo que envía.
 *
 * - Honeypot: un campo que las personas no ven. Si un bot lo llena, Django responde «todo bien» y no crea nada.
 * - Cloudflare Turnstile: solo con NEXT_PUBLIC_TURNSTILE_SITE_KEY. Sin llave no se carga ningún script de terceros.
 */
export const TURNSTILE_SITE_KEY = process.env.NEXT_PUBLIC_TURNSTILE_SITE_KEY ?? "";
export const HONEYPOT_FIELD = "sitio_web";
const SCRIPT_SRC = "https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit";

type TurnstileApi = {
  render: (el: HTMLElement, options: Record<string, unknown>) => string;
  reset: (widgetId: string) => void;
  remove: (widgetId: string) => void;
};

declare global {
  interface Window {
    turnstile?: TurnstileApi;
  }
}

let loader: Promise<TurnstileApi> | null = null;

/** Carga el script de Turnstile una sola vez y solo en las páginas que muestran el widget. */
function loadTurnstile(): Promise<TurnstileApi> {
  if (window.turnstile) return Promise.resolve(window.turnstile);
  loader ??= new Promise<TurnstileApi>((resolve, reject) => {
    const script = document.createElement("script");
    script.src = SCRIPT_SRC;
    script.async = true;
    script.onload = () => (window.turnstile ? resolve(window.turnstile) : reject(new Error("Turnstile no cargó")));
    script.onerror = () => {
      loader = null; // permite reintentar al volver a montar el formulario
      script.remove();
      reject(new Error("Turnstile no cargó"));
    };
    document.head.appendChild(script);
  });
  return loader;
}

/** Campo trampa: fuera de la pantalla, sin foco con Tab y oculto a lectores de pantalla. */
export function Honeypot() {
  return (
    <div aria-hidden="true" className="absolute -left-[9999px] h-px w-px overflow-hidden">
      <label>
        Deja este campo vacío
        <input type="text" name={HONEYPOT_FIELD} tabIndex={-1} autoComplete="off" defaultValue="" />
      </label>
    </div>
  );
}

function Turnstile({ onToken, resetKey }: { onToken: (token: string) => void; resetKey: number }) {
  const box = useRef<HTMLDivElement>(null);
  const widget = useRef<string | null>(null);
  const report = useRef(onToken);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    report.current = onToken;
  });

  useEffect(() => {
    if (!TURNSTILE_SITE_KEY) return;
    let alive = true;
    loadTurnstile()
      .then((turnstile) => {
        if (!alive || !box.current) return;
        widget.current = turnstile.render(box.current, {
          sitekey: TURNSTILE_SITE_KEY,
          theme: "light",
          size: "flexible",
          callback: (token: string) => report.current(token),
          "expired-callback": () => report.current(""),
          "error-callback": () => report.current(""),
        });
      })
      .catch(() => alive && setFailed(true));
    return () => {
      alive = false;
      if (widget.current) window.turnstile?.remove(widget.current);
      widget.current = null;
    };
  }, []);

  // Cada token sirve una sola vez: tras un envío fallido se pide uno nuevo.
  useEffect(() => {
    if (resetKey > 0 && widget.current) window.turnstile?.reset(widget.current);
  }, [resetKey]);

  return (
    <div>
      <div ref={box} className="min-h-16" />
      {failed && (
        <p role="alert" className="text-sm text-rose-text">
          No cargó la verificación de seguridad. Revisa tu conexión (o tu bloqueador de anuncios) y recarga la página.
        </p>
      )}
    </div>
  );
}

/**
 * Estado antispam de un formulario: `widget` va junto al botón de enviar, `fields(form)` se suma a lo que se
 * envía a Django, `ready` dice si ya hay token (o si no hace falta) y `reset()` se llama si el envío falla.
 */
export function useAntispam() {
  const [token, setToken] = useState("");
  const [resetKey, setResetKey] = useState(0);
  return {
    ready: !TURNSTILE_SITE_KEY || token !== "",
    widget: TURNSTILE_SITE_KEY ? <Turnstile onToken={setToken} resetKey={resetKey} /> : null,
    fields: (form: HTMLFormElement | null) => ({
      [HONEYPOT_FIELD]: form ? String(new FormData(form).get(HONEYPOT_FIELD) ?? "") : "",
      ...(token ? { turnstile_token: token } : {}),
    }),
    reset: () => {
      if (!TURNSTILE_SITE_KEY) return;
      setToken("");
      setResetKey((n) => n + 1);
    },
  };
}
