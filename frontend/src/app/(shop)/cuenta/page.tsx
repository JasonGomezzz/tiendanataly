"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { Honeypot, useAntispam } from "@/components/Antispam";
import { useCart } from "@/components/CartProvider";
import { GOOGLE_CLIENT_ID, GoogleSignIn } from "@/components/GoogleSignIn";
import { btnOutline, btnPrimary, inputClass, labelClass } from "@/components/ui";
import { api, ApiError, messageFrom, resetCsrf, sessionInfo } from "@/lib/client";
import { STATE_LABEL, money } from "@/lib/format";
import type { Order, Paginated, StoreInfo } from "@/lib/types";

type Me = { nombre: string; telefono: string; email: string };
/** Registro con verificación de correo activa: la cuenta queda creada, pero sin sesión hasta confirmar el enlace. */
type Pending = { email: string; message: string };
type RegisterResult = { verificacion_pendiente?: boolean; email?: string; detail?: string };
type Consents = { privacy: boolean; terms: boolean; marketing: boolean };
/** Cuenta nueva con Google: falta que acepte las casillas. El token queda solo en memoria, para reenviarlo una vez. */
type GooglePending = { credential: string; email: string; nombre: string };

const SIN_CUENTA = "No necesitas una cuenta para comprar: al terminar tu pedido te damos un enlace para seguirlo.";

/** Mensaje para la clienta: nunca un código de error. */
function friendly(err: unknown, fallback: string): string {
  if (!(err instanceof ApiError)) return "No pudimos conectar. Inténtalo de nuevo.";
  if (err.status === 429) return "Demasiados intentos. Espera unos minutos.";
  return messageFrom(err.data) || fallback;
}

/** Casillas de privacidad y términos (obligatorias) y novedades (opcional): las usan el registro y Google. */
function ConsentBoxes({ value, onChange }: { value: Consents; onChange: (v: Consents) => void }) {
  return (
    <div className="space-y-2 text-sm">
      <label className="flex items-start gap-3"><input type="checkbox" required checked={value.privacy} onChange={(e) => onChange({ ...value, privacy: e.target.checked })} className="mt-1" /><span>Acepto la <Link href="/privacidad" target="_blank" className="underline underline-offset-4">política de privacidad</Link>.</span></label>
      <label className="flex items-start gap-3"><input type="checkbox" required checked={value.terms} onChange={(e) => onChange({ ...value, terms: e.target.checked })} className="mt-1" /><span>Acepto los <Link href="/terminos" target="_blank" className="underline underline-offset-4">términos y condiciones</Link>.</span></label>
      <label className="flex items-start gap-3 text-umber"><input type="checkbox" checked={value.marketing} onChange={(e) => onChange({ ...value, marketing: e.target.checked })} className="mt-1" /><span>Quiero recibir novedades (opcional).</span></label>
    </div>
  );
}

/** Aviso de «revisa tu correo» con la opción de pedir otro enlace (Django limita los reenvíos y no revela si la cuenta existe). */
function VerifyNotice({ pending, canResend }: { pending: Pending; canResend: boolean }) {
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<string | null>(null);

  async function resend() {
    setBusy(true);
    setNote(null);
    try {
      setNote((await api<{ detail: string }>("/auth/email/resend/", { json: { email: pending.email } })).detail);
    } catch (err) {
      const status = err instanceof ApiError ? err.status : 0;
      setNote(status === 429 ? "Ya pediste varios enlaces. Espera un rato antes de pedir otro." : "No pudimos reenviar el enlace. Inténtalo de nuevo.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div role="status" className="mt-8 border border-stone/50 bg-blush p-4 text-sm">
      <p className="font-medium text-ink">Revisa tu correo</p>
      <p className="mt-1">{pending.message}</p>
      {canResend ? (
        <>
          <p className="mt-2 text-umber">
            Lo enviamos a <span className="break-all text-ink">{pending.email}</span>. Si no lo ves, revisa la carpeta de spam o de promociones.
          </p>
          <button type="button" onClick={resend} disabled={busy} className="mt-3 min-h-11 text-xs uppercase tracking-[0.18em] text-ink underline underline-offset-4 disabled:text-umber">
            {busy ? "Enviando…" : "Reenviar enlace"}
          </button>
          {note && <p className="mt-1 text-umber">{note}</p>}
        </>
      ) : (
        <p className="mt-2 text-umber">Por ahora no podemos reenviarte el enlace. Mientras tanto, puedes comprar sin cuenta.</p>
      )}
    </div>
  );
}

export default function AccountPage() {
  const { refresh } = useCart();
  const [me, setMe] = useState<Me | null | undefined>(undefined);
  const [orders, setOrders] = useState<Order[]>([]);
  const [mode, setMode] = useState<"login" | "register">("login");
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState<Pending | null>(null);
  const [busy, setBusy] = useState(false);
  const [f, setF] = useState({ email: "", password: "", nombre: "", telefono: "", privacy: false, terms: false, marketing: false });
  const [store, setStore] = useState<StoreInfo | null>(null);
  // Django respondió que el registro con correo no está disponible (aunque la página aún no lo supiera): su mensaje.
  const [registroCerrado, setRegistroCerrado] = useState<string | null>(null);
  const [googlePending, setGooglePending] = useState<GooglePending | null>(null);
  const [googleError, setGoogleError] = useState<string | null>(null);
  const [gc, setGc] = useState<Consents>({ privacy: false, terms: false, marketing: false });
  const antispam = useAntispam();
  // Sin correo configurado Django no ofrece el registro con contraseña; mientras no se sepa, se ofrece como siempre.
  const registroDisponible = !registroCerrado && store?.registro_con_correo !== false;
  const googleActivo = GOOGLE_CLIENT_ID !== "" && store?.acceso_google === true;
  const modo = registroDisponible ? mode : "login";

  const load = useCallback(async () => {
    try {
      if (!(await sessionInfo()).authenticated) {
        setMe(null);
        return;
      }
      setMe(await api<Me>("/me/"));
      setOrders((await api<Paginated<Order>>("/me/orders/")).results);
    } catch {
      setMe(null);
    }
  }, []);

  useEffect(() => {
    void load();
    api<StoreInfo>("/store-settings/public/").then(setStore).catch(() => undefined);
  }, [load]);

  async function afterLogin() {
    resetCsrf(); // Django rota el token CSRF al iniciar sesión
    await api("/cart/merge/", { method: "POST", json: {} }).catch(() => undefined);
    await refresh();
    await load();
  }

  /** Manda el ID token de Google a Django, que lo verifica. Si la cuenta es nueva, primero se piden las casillas. */
  async function continueWithGoogle(credential: string, consents?: Consents) {
    setBusy(true);
    setError(null);
    setGoogleError(null);
    setPending(null);
    try {
      const extra = consents ? { acepta_privacidad: consents.privacy, acepta_terminos: consents.terms, acepta_marketing: consents.marketing } : {};
      await api("/auth/google/", { json: { credential, ...extra } });
      setGooglePending(null);
      await afterLogin();
    } catch (err) {
      if (!consents && err instanceof ApiError && err.data.requiere_consentimiento) {
        setGooglePending({ credential, email: String(err.data.email ?? ""), nombre: String(err.data.nombre ?? "") });
        return;
      }
      setGooglePending(null);
      setGoogleError(friendly(err, "No pudimos ingresar con tu cuenta de Google. Inténtalo de nuevo."));
    } finally {
      setBusy(false);
    }
  }

  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const spam = antispam.fields(e.currentTarget);
    setBusy(true);
    setError(null);
    setGoogleError(null);
    setPending(null);
    try {
      if (modo === "login") {
        await api("/auth/login/", { json: { email: f.email, password: f.password } });
      } else {
        const r = await api<RegisterResult>("/auth/register/", { json: { email: f.email, password: f.password, nombre: f.nombre, telefono: f.telefono, acepta_privacidad: f.privacy, acepta_terminos: f.terms, acepta_marketing: f.marketing, ...spam } });
        if (r.verificacion_pendiente) {
          // Sin sesión todavía: se confirma el correo y luego se ingresa con el formulario de siempre.
          setPending({ email: r.email || f.email, message: r.detail ?? "" });
          setMode("login");
          setF((s) => ({ ...s, password: "" }));
          return;
        }
      }
      await afterLogin();
    } catch (err) {
      if (err instanceof ApiError && err.data.email_no_verificado) {
        setPending({ email: f.email.trim().toLowerCase(), message: messageFrom(err.data) });
        return;
      }
      if (err instanceof ApiError && err.data.registro_no_disponible) {
        // No se creó nada: se ofrece comprar sin cuenta (y Google, si está activo).
        setRegistroCerrado(messageFrom(err.data) || SIN_CUENTA);
        setMode("login");
        setF((s) => ({ ...s, password: "" }));
        return;
      }
      if (modo === "register" && err instanceof ApiError && err.status >= 500) {
        // Por ejemplo, el correo de confirmación no salió: no quedó una cuenta a medias.
        setError(`${messageFrom(err.data) || "No pudimos crear tu cuenta en este momento. Inténtalo de nuevo en unos minutos."} Mientras tanto, puedes comprar sin cuenta.`);
      } else {
        setError(friendly(err, modo === "login" ? "No pudimos ingresar. Inténtalo de nuevo." : "No pudimos crear tu cuenta. Revisa los datos e inténtalo de nuevo."));
      }
      antispam.reset();
    } finally {
      setBusy(false);
    }
  }

  async function logout() {
    await api("/auth/logout/", { method: "POST", json: {} }).catch(() => undefined);
    resetCsrf();
    setMe(null);
    setOrders([]);
    await refresh();
  }

  async function deleteAccount() {
    if (!confirm("Se borrarán tus datos personales y no podrás volver a entrar con esta cuenta. Tus pedidos se conservan de forma anónima. ¿Continuar?")) return;
    await api("/me/", { method: "DELETE" });
    resetCsrf();
    setMe(null);
    setOrders([]);
  }

  if (me === undefined) return <div className="mx-auto max-w-md px-4 py-24 text-center text-umber">Cargando…</div>;

  if (me) {
    return (
      <div className="mx-auto max-w-3xl px-4 py-12 sm:px-8">
        <h1 className="font-serif text-4xl sm:text-5xl">Hola, {me.nombre.split(" ")[0]}</h1>
        <p className="mt-1 text-sm text-umber">{me.email}</p>
        <h2 className="mt-10 font-serif text-2xl">Mis pedidos</h2>
        {orders.length === 0 ? (
          <p className="mt-4 text-sm text-umber">Aún no tienes pedidos. <Link href="/tienda" className="underline underline-offset-4">Ir a la tienda</Link></p>
        ) : (
          <ul className="mt-4 divide-y divide-stone/30">
            {orders.map((o) => (
              <li key={o.token}>
                <Link href={`/pedido/${o.token}`} className="flex items-center justify-between py-4 text-sm hover:bg-paper">
                  <span>#{o.numero} · {new Date(o.creado_en).toLocaleDateString("es-PE")}</span>
                  <span className="text-umber">{STATE_LABEL[o.estado]}</span>
                  <span>{money(o.total_pen)}</span>
                </Link>
              </li>
            ))}
          </ul>
        )}
        <div className="mt-12 flex flex-col gap-3 sm:flex-row">
          <button onClick={logout} className={`${btnOutline} sm:w-auto`}>Cerrar sesión</button>
          <button onClick={deleteAccount} className="min-h-12 px-6 text-xs uppercase tracking-[0.18em] text-umber underline underline-offset-4">Eliminar mi cuenta y mis datos</button>
        </div>
      </div>
    );
  }

  if (googlePending) {
    return (
      <div className="mx-auto max-w-md px-4 py-12">
        <h1 className="font-serif text-4xl sm:text-5xl">Crea tu cuenta</h1>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            void continueWithGoogle(googlePending.credential, gc);
          }}
          className="mt-8 space-y-4"
        >
          <p className="text-sm">
            Usaremos {googlePending.nombre ? <>el nombre <span className="font-medium text-ink">{googlePending.nombre}</span> y </> : null}el correo{" "}
            <span className="break-words font-medium text-ink">{googlePending.email}</span> de tu cuenta de Google. Tu celular te lo pedimos al comprar.
          </p>
          <ConsentBoxes value={gc} onChange={setGc} />
          {googleError && <p role="alert" className="text-sm text-rose-text">{googleError}</p>}
          <button disabled={busy} className={btnPrimary}>{busy ? "Un momento…" : "Crear mi cuenta"}</button>
        </form>
        <button onClick={() => { setGooglePending(null); setGoogleError(null); }} className="mt-6 w-full text-center text-xs uppercase tracking-[0.18em] text-umber underline underline-offset-4">
          Cancelar
        </button>
      </div>
    );
  }

  const set = (k: "email" | "password" | "nombre" | "telefono") => (e: React.ChangeEvent<HTMLInputElement>) => setF((s) => ({ ...s, [k]: e.target.value }));

  return (
    <div className="mx-auto max-w-md px-4 py-12">
      <h1 className="font-serif text-4xl sm:text-5xl">{modo === "login" ? "Ingresar" : "Crear cuenta"}</h1>
      {pending && <VerifyNotice key={pending.email} pending={pending} canResend={registroDisponible} />}
      {googleActivo && (
        <div className="mt-8">
          <GoogleSignIn onCredential={(credential) => void continueWithGoogle(credential)} />
          {googleError && <p role="alert" className="mt-3 text-center text-sm text-rose-text">{googleError}</p>}
          <p className="mt-2 text-center text-xs text-umber">Si es tu primera vez, creamos tu cuenta con tu nombre y tu correo de Google.</p>
          <div className="mt-6 flex items-center gap-3 text-[11px] uppercase tracking-[0.16em] text-umber">
            <span className="h-px flex-1 bg-stone/50" />o con tu correo<span className="h-px flex-1 bg-stone/50" />
          </div>
        </div>
      )}
      <form onSubmit={submit} className={`${googleActivo ? "mt-6" : "mt-8"} space-y-4`}>
        {modo === "register" && (
          <>
            <div><label htmlFor="n" className={labelClass}>Nombre y apellido</label><input id="n" required autoComplete="name" value={f.nombre} onChange={set("nombre")} className={inputClass} /></div>
            <div><label htmlFor="t" className={labelClass}>Celular</label><input id="t" required inputMode="tel" autoComplete="tel" value={f.telefono} onChange={set("telefono")} className={inputClass} /></div>
          </>
        )}
        <div><label htmlFor="e" className={labelClass}>Correo</label><input id="e" type="email" required autoComplete="email" value={f.email} onChange={set("email")} className={inputClass} /></div>
        <div><label htmlFor="p" className={labelClass}>Contraseña</label><input id="p" type="password" required minLength={modo === "register" ? 10 : 1} autoComplete={modo === "login" ? "current-password" : "new-password"} value={f.password} onChange={set("password")} className={inputClass} />{modo === "register" && <p className="mt-1 text-xs text-umber">Mínimo 10 caracteres.</p>}</div>
        {modo === "register" && <ConsentBoxes value={f} onChange={(v) => setF((s) => ({ ...s, ...v }))} />}
        {modo === "register" && <Honeypot />}
        {modo === "register" && antispam.widget}
        {error && <p role="alert" className="text-sm text-rose-text">{error}</p>}
        <button disabled={busy || (modo === "register" && !antispam.ready)} className={btnPrimary}>{busy ? "Un momento…" : modo === "login" ? "Ingresar" : "Crear cuenta"}</button>
      </form>
      {modo === "login" && store?.registro_con_correo !== false && <Link href="/restablecer" className="mt-4 block text-center text-xs uppercase tracking-[0.18em] text-umber underline underline-offset-4">¿Olvidaste tu contraseña?</Link>}
      {registroDisponible ? (
        <>
          <button onClick={() => { setMode(modo === "login" ? "register" : "login"); setError(null); setGoogleError(null); setPending(null); }} className="mt-6 w-full text-center text-xs uppercase tracking-[0.18em] text-umber underline underline-offset-4">
            {modo === "login" ? "¿Primera vez? Crear cuenta" : "Ya tengo cuenta"}
          </button>
          <p className="mt-6 text-center text-xs text-umber">También puedes comprar sin cuenta: te damos un enlace para seguir tu pedido.</p>
        </>
      ) : (
        <div role="status" className="mt-8 border border-stone/50 bg-blush p-4 text-sm">
          <p className="font-medium text-ink">¿Primera vez?</p>
          <p className="mt-1">{googleActivo ? "Crea tu cuenta con el botón de Google, o compra sin cuenta: al terminar tu pedido te damos un enlace para seguirlo." : (registroCerrado ?? SIN_CUENTA)}</p>
          <Link href="/tienda" className={`${btnOutline} mt-4`}>Ir a la tienda</Link>
        </div>
      )}
    </div>
  );
}
