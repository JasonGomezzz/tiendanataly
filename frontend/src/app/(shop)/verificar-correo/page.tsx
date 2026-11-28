"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useRef, useState } from "react";
import { btnPrimary, inputClass, labelClass } from "@/components/ui";
import { api, ApiError, messageFrom } from "@/lib/client";

/**
 * Destino del enlace del correo de confirmación. El token se envía a Django con POST (no basta con abrir el
 * enlace, así los antivirus y las vistas previas del correo no lo confirman solos). Confirmar no inicia sesión:
 * después se ingresa en /cuenta con la contraseña.
 */
type State = "checking" | "ok" | "error";

function Resend() {
  const [email, setEmail] = useState("");
  const [busy, setBusy] = useState(false);
  const [sent, setSent] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      setSent((await api<{ detail: string }>("/auth/email/resend/", { json: { email } })).detail);
    } catch (err) {
      const status = err instanceof ApiError ? err.status : 0;
      setError(status === 429 ? "Ya pediste varios enlaces. Espera un rato antes de pedir otro." : err instanceof ApiError ? messageFrom(err.data) : "No pudimos conectar. Inténtalo de nuevo.");
    } finally {
      setBusy(false);
    }
  }

  if (sent) return <p role="status" className="mt-6 text-umber">{sent} Revisa también tu carpeta de spam.</p>;

  return (
    <form onSubmit={submit} className="mt-6 space-y-4">
      <div><label htmlFor="e" className={labelClass}>Tu correo</label><input id="e" type="email" required autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} className={inputClass} /></div>
      {error && <p role="alert" className="text-sm text-rose-text">{error}</p>}
      <button disabled={busy} className={btnPrimary}>{busy ? "Un momento…" : "Enviar enlace nuevo"}</button>
    </form>
  );
}

function Verify() {
  const params = useSearchParams();
  const token = params.get("token");
  const [state, setState] = useState<State>(token ? "checking" : "error");
  const [message, setMessage] = useState(token ? "" : "Este enlace está incompleto. Ábrelo de nuevo desde el correo o pide uno nuevo.");
  const sent = useRef(false);

  useEffect(() => {
    if (!token || sent.current) return;
    sent.current = true; // una sola vez, aunque React monte el componente dos veces en desarrollo
    api<{ detail: string }>("/auth/email/verify/", { json: { token } })
      .then((r) => {
        setMessage(r.detail);
        setState("ok");
      })
      .catch((err) => {
        const data = err instanceof ApiError ? err.data : {};
        setMessage(messageFrom(data) || "No pudimos conectar. Vuelve a abrir el enlace del correo en unos minutos.");
        setState("error"); // vencido o alterado: Django ya manda el mensaje que corresponde
      });
  }, [token]);

  if (state === "checking") return <p className="mt-8 text-umber">Confirmando tu correo…</p>;
  if (state === "ok")
    return (
      <div className="mt-8">
        <p role="status">{message}</p>
        <Link href="/cuenta" className={`${btnPrimary} mt-6`}>Ingresar</Link>
      </div>
    );
  return (
    <div className="mt-8">
      <p role="alert" className="text-rose-text">{message}</p>
      <p className="mt-6 text-sm text-umber">Escribe el correo con el que creaste tu cuenta y te mandamos un enlace nuevo.</p>
      <Resend />
    </div>
  );
}

export default function VerifyEmailPage() {
  return (
    <div className="mx-auto max-w-md px-4 py-16">
      <h1 className="font-serif text-4xl">Confirma tu correo</h1>
      <Suspense fallback={null}><Verify /></Suspense>
    </div>
  );
}
