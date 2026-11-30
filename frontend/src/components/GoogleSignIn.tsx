"use client";

import { useEffect, useRef, useState } from "react";
import { api } from "@/lib/client";

/**
 * Botón oficial «Continuar con Google» (Google Identity Services, ventana emergente). Opcional: solo con
 * NEXT_PUBLIC_GOOGLE_CLIENT_ID al compilar y si Django lo tiene activo (acceso_google en los ajustes públicos).
 * Sin eso no se carga ningún script de Google y la CSP no lo permite (next.config.ts).
 *
 * - El script de Google se carga solo en la página que muestra el botón. No se usa One Tap ni el ingreso automático.
 * - Antes de mostrarlo se pide a Django un nonce que queda en la sesión: el ID token que devuelve Google lo lleva y
 *   solo sirve en este navegador y una vez.
 * - El ID token se pasa a `onCredential` y se manda a Django, que lo verifica (apps/accounts/google.py). No se guarda
 *   en localStorage ni en cookies.
 */
export const GOOGLE_CLIENT_ID = process.env.NEXT_PUBLIC_GOOGLE_CLIENT_ID ?? "";
const SCRIPT_SRC = "https://accounts.google.com/gsi/client";

type GoogleId = {
  initialize: (config: Record<string, unknown>) => void;
  renderButton: (el: HTMLElement, options: Record<string, unknown>) => void;
};

declare global {
  interface Window {
    google?: { accounts?: { id?: GoogleId } };
  }
}

let loader: Promise<GoogleId> | null = null;

/** Carga el script de Google una sola vez. */
function loadGoogle(): Promise<GoogleId> {
  const ready = window.google?.accounts?.id;
  if (ready) return Promise.resolve(ready);
  loader ??= new Promise<GoogleId>((resolve, reject) => {
    const script = document.createElement("script");
    script.src = SCRIPT_SRC;
    script.async = true;
    script.onload = () => {
      const id = window.google?.accounts?.id;
      if (id) resolve(id);
      else reject(new Error("Google no cargó"));
    };
    script.onerror = () => {
      loader = null; // permite reintentar al volver a montar el botón
      script.remove();
      reject(new Error("Google no cargó"));
    };
    document.head.appendChild(script);
  });
  return loader;
}

export function GoogleSignIn({ onCredential }: { onCredential: (credential: string) => void }) {
  const box = useRef<HTMLDivElement>(null);
  const report = useRef(onCredential);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    report.current = onCredential;
  });

  useEffect(() => {
    if (!GOOGLE_CLIENT_ID) return;
    let alive = true;
    Promise.all([loadGoogle(), api<{ nonce: string }>("/auth/google/nonce/")])
      .then(([gis, { nonce }]) => {
        if (!alive || !box.current) return;
        gis.initialize({
          client_id: GOOGLE_CLIENT_ID,
          nonce,
          ux_mode: "popup",
          auto_select: false,
          context: "signin",
          callback: (res: { credential?: string }) => {
            if (res.credential) report.current(res.credential);
          },
        });
        gis.renderButton(box.current, {
          type: "standard",
          theme: "outline",
          size: "large",
          text: "continue_with",
          shape: "rectangular",
          logo_alignment: "center",
          locale: "es-419",
          // Google acepta de 200 a 400 px de ancho.
          width: Math.min(400, Math.max(200, Math.floor(box.current.getBoundingClientRect().width))),
        });
      })
      .catch(() => alive && setFailed(true));
    return () => {
      alive = false;
    };
  }, []);

  if (!GOOGLE_CLIENT_ID) return null;
  return (
    <div>
      <div ref={box} className="flex min-h-11 w-full justify-center" />
      {failed && (
        <p role="alert" className="mt-2 text-sm text-umber">
          No cargó el botón de Google. Revisa tu conexión (o tu bloqueador de anuncios) y recarga la página, o ingresa con tu correo.
        </p>
      )}
    </div>
  );
}
