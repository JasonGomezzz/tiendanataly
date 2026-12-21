"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useState } from "react";
import { AddressSuggest } from "@/components/AddressSuggest";
import { Honeypot, useAntispam } from "@/components/Antispam";
import { useBeginCheckout } from "@/components/AnalyticsEvents";
import { useCart } from "@/components/CartProvider";
import { MapaRecojo } from "@/components/MapaRecojo";
import { btnPrimary, inputClass, labelClass } from "@/components/ui";
import { trackShippingInfo } from "@/lib/analytics";
import { readAttribution } from "@/lib/attribution";
import { UbigeoSelect, type UbigeoNames, type UbigeoValue } from "@/components/UbigeoSelect";
import { api, ApiError, messageFrom, sessionInfo } from "@/lib/client";
import { deliveryTime, money, whatsappLink } from "@/lib/format";
import type { Order, ShippingOption, ShippingQuote, StoreInfo } from "@/lib/types";

type Me = { nombre: string; telefono: string; email: string };

export default function CheckoutPage() {
  const router = useRouter();
  const { cart, refresh } = useCart();
  const [store, setStore] = useState<StoreInfo | null>(null);
  // Entrega: el costo lo cotiza el servidor según el distrito (ubigeo) y los productos; aquí solo se muestra.
  const [quote, setQuote] = useState<ShippingQuote | null>(null);
  const [quoteState, setQuoteState] = useState<"idle" | "loading" | "error">("idle");
  const [quoteRun, setQuoteRun] = useState(0);
  const [entrega, setEntrega] = useState<string>(""); // "envio" o "recojo-<id>"
  const [optionId, setOptionId] = useState<number | null>(null);
  const [ubi, setUbi] = useState<UbigeoValue>({ dep: "15", prov: "1501", dist: "" });
  const [ubigeoOff, setUbigeoOff] = useState(false);
  const [form, setForm] = useState({ nombre: "", telefono: "", email: "", departamento: "Lima", provincia: "Lima", distrito: "", direccion: "", referencia: "", notas: "" });
  const [privacy, setPrivacy] = useState(false);
  const [terms, setTerms] = useState(false);
  const [marketing, setMarketing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const antispam = useAntispam();
  useBeginCheckout(cart);

  useEffect(() => {
    api<StoreInfo>("/store-settings/public/").then(setStore).catch(() => undefined);
    sessionInfo().then((s) => s.authenticated ? api<Me>("/me/") : null).then((me) => me && setForm((f) => ({ ...f, nombre: me.nombre, telefono: me.telefono, email: me.email }))).catch(() => undefined);
  }, []);

  const itemsKey = JSON.stringify(cart.items.filter((i) => i.ok).map((i) => ({ variante_id: i.variante_id, cantidad: i.cantidad })));
  const ubigeo = ubigeoOff ? "" : ubi.dist;
  useEffect(() => {
    const items = JSON.parse(itemsKey) as { variante_id: number; cantidad: number }[];
    if (items.length === 0) return;
    let cancelled = false;
    setQuoteState("loading");
    api<ShippingQuote>("/shipping/quote/", { json: { ubigeo, items } })
      .then((q) => {
        if (cancelled) return;
        setQuote(q);
        setQuoteState("idle");
      })
      .catch(() => !cancelled && setQuoteState("error"));
    return () => {
      cancelled = true;
    };
  }, [ubigeo, itemsKey, quoteRun]);

  // Mientras llega la cotización del distrito nuevo no se muestran (ni se eligen) las opciones del anterior.
  const fresh = quote !== null && (quote.destino?.codigo ?? "") === ubigeo;
  const deliveries = fresh ? quote.opciones.filter((o) => o.metodo !== "recojo") : [];
  const pickups = quote?.opciones.filter((o) => o.metodo === "recojo") ?? [];
  const canShip = quote?.envio_disponible ?? true;
  const mode = entrega || (canShip ? "envio" : pickups[0] ? `recojo-${pickups[0].tarifa_id}` : "");
  const needsAddress = mode === "envio";
  const chosen: ShippingOption | null = needsAddress
    ? deliveries.find((o) => o.tarifa_id === optionId) ?? deliveries[0] ?? null
    : pickups.find((o) => `recojo-${o.tarifa_id}` === mode) ?? null;
  const shipping = Number(chosen?.costo ?? 0);
  const total = useMemo(() => Number(cart.total) + shipping, [cart.total, shipping]);
  const blocked = cart.items.length === 0 || cart.items.some((i) => !i.ok);
  const set = (k: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => setForm((f) => ({ ...f, [k]: e.target.value }));
  const costLabel = (o: ShippingOption) => (o.pago_en_destino ? "Pagas al recoger" : Number(o.costo) === 0 ? "Gratis" : money(o.costo));
  const noUbigeo = useCallback(() => setUbigeoOff(true), []);
  const waCoordinar = whatsappLink(store?.whatsapp, `Hola, quiero coordinar un envío a ${form.distrito || "mi distrito"}.`);

  function pickUbigeo(value: UbigeoValue, names: UbigeoNames) {
    setUbi(value);
    setForm((f) => ({ ...f, ...names }));
  }

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!chosen) return;
    const spam = antispam.fields(e.currentTarget as HTMLFormElement);
    setBusy(true);
    setError(null);
    try {
      const order = await api<Order>("/checkout/", {
        json: {
          nombre: form.nombre, telefono: form.telefono, email: form.email, metodo_entrega: chosen.metodo, tarifa_id: chosen.tarifa_id, notas: form.notas,
          direccion: needsAddress ? { departamento: form.departamento, provincia: form.provincia, distrito: form.distrito, direccion: form.direccion, referencia: form.referencia, ubigeo } : undefined,
          acepta_privacidad: privacy, acepta_terminos: terms, acepta_marketing: marketing,
          ...spam,
          origen: readAttribution(),
        },
      });
      trackShippingInfo(cart, chosen.metodo);
      await refresh();
      router.push(`/pedido/${order.token}`);
    } catch (err) {
      setError(err instanceof ApiError ? messageFrom(err.data) : "No pudimos crear tu pedido. Inténtalo de nuevo.");
      antispam.reset();
      if (err instanceof ApiError && err.status === 409) await refresh();
      if (err instanceof ApiError && err.data.code === "envio_no_disponible") setQuoteRun((n) => n + 1);
      window.scrollTo({ top: 0, behavior: "smooth" });
      setBusy(false);
    }
  }

  if (cart.items.length === 0 && !busy) {
    return (
      <div className="mx-auto max-w-xl px-4 py-24 text-center">
        <h1 className="font-serif text-4xl">Tu bolsa está vacía</h1>
        <Link href="/tienda" className={`${btnPrimary} mx-auto mt-8 max-w-xs`}>Ir a la tienda</Link>
      </div>
    );
  }

  return (
    <form onSubmit={submit} className="mx-auto grid max-w-6xl gap-12 px-4 py-10 sm:px-8 lg:grid-cols-[1fr_380px]">
      <Honeypot />
      <div className="space-y-10">
        <h1 className="font-serif text-4xl sm:text-5xl">Finalizar compra</h1>
        {error && <p role="alert" className="border border-rose bg-blush px-4 py-3 text-sm text-umber-dark">{error}</p>}

        <fieldset className="space-y-4">
          <legend className="mb-2 font-serif text-2xl">1. Tus datos</legend>
          <div><label className={labelClass} htmlFor="nombre">Nombre y apellido</label><input id="nombre" required autoComplete="name" value={form.nombre} onChange={set("nombre")} className={inputClass} /></div>
          <div className="grid gap-4 sm:grid-cols-2">
            <div><label className={labelClass} htmlFor="telefono">Celular (WhatsApp)</label><input id="telefono" required inputMode="tel" autoComplete="tel" value={form.telefono} onChange={set("telefono")} className={inputClass} /></div>
            <div><label className={labelClass} htmlFor="email">Correo (opcional)</label><input id="email" type="email" autoComplete="email" value={form.email} onChange={set("email")} className={inputClass} /></div>
          </div>
        </fieldset>

        <fieldset className="space-y-4">
          <legend className="mb-2 font-serif text-2xl">2. Entrega</legend>
          <div className="grid gap-3">
            {canShip && (
              <label className={`flex cursor-pointer items-center justify-between gap-3 border p-4 text-sm ${mode === "envio" ? "border-ink" : "border-stone/60"}`}>
                <span className="flex items-center gap-3">
                  <input type="radio" name="entrega" checked={mode === "envio"} onChange={() => setEntrega("envio")} />
                  <span>
                    <span className="block font-medium uppercase tracking-wide">Envío a tu dirección</span>
                    <span className="block text-xs text-umber">Delivery en Lima o courier a provincias. El costo depende de tu distrito.</span>
                  </span>
                </span>
                <span className="shrink-0">{mode === "envio" && chosen ? costLabel(chosen) : ""}</span>
              </label>
            )}
            {pickups.map((o) => (
              <label key={o.tarifa_id} className={`flex cursor-pointer items-center justify-between gap-3 border p-4 text-sm ${mode === `recojo-${o.tarifa_id}` ? "border-ink" : "border-stone/60"}`}>
                <span className="flex items-center gap-3">
                  <input type="radio" name="entrega" checked={mode === `recojo-${o.tarifa_id}`} onChange={() => setEntrega(`recojo-${o.tarifa_id}`)} />
                  <span>
                    <span className="block font-medium uppercase tracking-wide">{o.nombre}</span>
                    {o.instrucciones && <span className="block text-xs text-umber">{o.instrucciones}</span>}
                  </span>
                </span>
                <span className="shrink-0">{costLabel(o)}</span>
              </label>
            ))}
            {quote && !canShip && pickups.length === 0 && (
              <p role="status" className="border border-stone/60 p-4 text-sm text-umber">
                Por ahora coordinamos la entrega por WhatsApp.{" "}
                {waCoordinar && <a href={waCoordinar} target="_blank" rel="noopener noreferrer" className="underline underline-offset-4">Escríbenos</a>}
              </p>
            )}
          </div>
          {needsAddress && (
            <div className="space-y-4 pt-2">
              {ubigeoOff ? (
                <div className="grid gap-4 sm:grid-cols-3">
                  <div><label className={labelClass} htmlFor="dep">Departamento</label><input id="dep" required value={form.departamento} onChange={set("departamento")} className={inputClass} /></div>
                  <div><label className={labelClass} htmlFor="prov">Provincia</label><input id="prov" required value={form.provincia} onChange={set("provincia")} className={inputClass} /></div>
                  <div><label className={labelClass} htmlFor="dist">Distrito</label><input id="dist" required value={form.distrito} onChange={set("distrito")} className={inputClass} /></div>
                </div>
              ) : (
                <UbigeoSelect value={ubi} onChange={pickUbigeo} onUnavailable={noUbigeo} />
              )}
              <div>
                <label className={labelClass} htmlFor="dir">Dirección</label>
                <AddressSuggest
                  id="dir"
                  enabled={Boolean(store?.direcciones_google)}
                  value={form.direccion}
                  onChange={(direccion) => setForm((f) => ({ ...f, direccion }))}
                  onPick={(a) => {
                    setForm((f) => ({ ...f, direccion: a.direccion, distrito: a.distrito || f.distrito, provincia: a.provincia || f.provincia, departamento: a.departamento || f.departamento }));
                    if (a.ubigeo) setUbi({ dep: a.ubigeo.slice(0, 2), prov: a.ubigeo.slice(0, 4), dist: a.ubigeo });
                  }}
                />
                {store?.direcciones_google && <p className="mt-1 text-xs text-umber">Escribe tu dirección y elige una sugerencia; también puedes llenarla a mano.</p>}
              </div>
              <div><label className={labelClass} htmlFor="ref">Referencia (opcional)</label><input id="ref" value={form.referencia} onChange={set("referencia")} className={inputClass} /></div>

              <div aria-live="polite" className="space-y-3">
                {quoteState === "error" ? (
                  <p role="alert" className="border border-rose bg-blush px-4 py-3 text-sm text-umber-dark">
                    No pudimos calcular el envío.{" "}
                    <button type="button" onClick={() => setQuoteRun((n) => n + 1)} className="underline underline-offset-4">Intentar de nuevo</button>
                  </p>
                ) : !ubigeo && !ubigeoOff ? (
                  <p className="text-sm text-umber">Elige tu distrito para ver el costo y el plazo del envío.</p>
                ) : quoteState === "loading" && deliveries.length === 0 ? (
                  <p className="text-sm text-umber">Calculando el envío…</p>
                ) : deliveries.length > 0 ? (
                  <fieldset className="space-y-3">
                    <legend className={labelClass}>Opciones de envío{quote?.destino ? ` a ${quote.destino.distrito}` : ""}</legend>
                    {deliveries.map((o) => (
                      <label key={o.tarifa_id} className={`flex cursor-pointer items-center justify-between gap-3 border p-4 text-sm ${chosen?.tarifa_id === o.tarifa_id ? "border-ink" : "border-stone/60"}`}>
                        <span className="flex items-center gap-3">
                          <input type="radio" name="opcion-envio" checked={chosen?.tarifa_id === o.tarifa_id} onChange={() => setOptionId(o.tarifa_id)} />
                          <span>
                            <span className="block font-medium uppercase tracking-wide">{o.nombre}</span>
                            <span className="block text-xs text-umber">
                              {[o.courier && o.courier !== o.nombre ? `Courier: ${o.courier}` : "", deliveryTime(o.plazo_dias)].filter(Boolean).join(" · ")}
                            </span>
                            {o.gratis_desde && !o.gratis && <span className="block text-xs text-rose-text">Envío gratis desde {money(o.gratis_desde)}</span>}
                          </span>
                        </span>
                        <span className="shrink-0">{costLabel(o)}</span>
                      </label>
                    ))}
                  </fieldset>
                ) : fresh && quote.mensaje ? (
                  <p role="status" className="border border-rose bg-blush px-4 py-3 text-sm text-umber-dark">
                    {quote.mensaje}{" "}
                    {waCoordinar && <a href={waCoordinar} target="_blank" rel="noopener noreferrer" className="underline underline-offset-4">Escribir por WhatsApp</a>}
                  </p>
                ) : null}
              </div>
            </div>
          )}
          {mode.startsWith("recojo") && <MapaRecojo store={store} />}
          <div><label className={labelClass} htmlFor="notas">Notas para tu pedido (opcional)</label><textarea id="notas" rows={2} value={form.notas} onChange={set("notas")} className={inputClass} /></div>
        </fieldset>

        <fieldset className="space-y-3 text-sm">
          <legend className="mb-2 font-serif text-2xl">3. Pago</legend>
          <p className="text-umber">Al confirmar, reservamos tus productos por {store?.minutos_reserva ?? 15} minutos. En el siguiente paso eliges cómo pagar (<strong>Yape, Plin o transferencia</strong>) y subes tu captura; verificamos tu pago y te avisamos.</p>
          <label className="flex items-start gap-3"><input type="checkbox" required checked={privacy} onChange={(e) => setPrivacy(e.target.checked)} className="mt-1" /><span>Acepto la <Link href="/privacidad" target="_blank" className="underline underline-offset-4">política de privacidad</Link> y el uso de mis datos para gestionar mi pedido.</span></label>
          <label className="flex items-start gap-3"><input type="checkbox" required checked={terms} onChange={(e) => setTerms(e.target.checked)} className="mt-1" /><span>Acepto los <Link href="/terminos" target="_blank" className="underline underline-offset-4">términos y condiciones</Link>.</span></label>
          <label className="flex items-start gap-3 text-umber"><input type="checkbox" checked={marketing} onChange={(e) => setMarketing(e.target.checked)} className="mt-1" /><span>Quiero recibir novedades y ofertas por WhatsApp (opcional).</span></label>
        </fieldset>
      </div>

      <aside className="h-fit border border-stone/40 bg-paper p-6 lg:sticky lg:top-6" aria-label="Resumen del pedido">
        <h2 className="font-serif text-2xl">Resumen</h2>
        <ul className="mt-4 space-y-3 text-sm">
          {cart.items.map((i) => (
            <li key={i.id} className="flex justify-between gap-3">
              <span>{i.cantidad} × {i.nombre}{i.variante ? ` (${i.variante})` : ""}</span>
              <span className="whitespace-nowrap">{money(i.subtotal)}</span>
            </li>
          ))}
        </ul>
        <dl className="mt-5 space-y-2 border-t border-stone/40 pt-4 text-sm">
          <div className="flex justify-between"><dt>Subtotal</dt><dd>{money(cart.subtotal)}</dd></div>
          {Number(cart.descuento) > 0 && <div className="flex justify-between text-rose-text"><dt>Oferta aplicada</dt><dd>− {money(cart.descuento)}</dd></div>}
          <div className="flex justify-between"><dt>Envío</dt><dd>{quoteState === "loading" && !chosen ? "Calculando…" : chosen ? costLabel(chosen) : "—"}</dd></div>
          <div className="flex justify-between border-t border-stone/40 pt-3 text-base font-medium"><dt>Total</dt><dd>{money(total)}</dd></div>
        </dl>
        {antispam.widget && <div className="mt-6">{antispam.widget}</div>}
        <button disabled={busy || blocked || !chosen || !privacy || !terms || !antispam.ready} className={`${btnPrimary} mt-6`}>{busy ? "Creando pedido…" : "Confirmar pedido"}</button>
        <p className="mt-3 text-center text-xs text-umber">El total final lo confirma el sistema al crear tu pedido.</p>
      </aside>
    </form>
  );
}
