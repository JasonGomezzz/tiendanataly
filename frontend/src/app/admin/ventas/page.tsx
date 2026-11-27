"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { useAdmin } from "@/components/admin/AdminShell";
import { inputClass, labelClass } from "@/components/ui";
import type { SalesReport, SalesRow } from "@/lib/admin";
import { api, ApiError, messageFrom } from "@/lib/client";
import { money } from "@/lib/format";

/** Hoy en Lima como AAAA-MM-DD. */
function limaToday(): string {
  return new Intl.DateTimeFormat("en-CA", { timeZone: "America/Lima", year: "numeric", month: "2-digit", day: "2-digit" }).format(new Date());
}

function shift(iso: string, days: number): string {
  const d = new Date(`${iso}T12:00:00Z`);
  d.setUTCDate(d.getUTCDate() + days);
  return d.toISOString().slice(0, 10);
}

const PRESETS: { label: string; range: (today: string) => [string, string] }[] = [
  { label: "7 días", range: (t) => [shift(t, -6), t] },
  { label: "30 días", range: (t) => [shift(t, -29), t] },
  { label: "Este mes", range: (t) => [`${t.slice(0, 8)}01`, t] },
  {
    label: "Mes pasado",
    range: (t) => {
      const end = shift(`${t.slice(0, 8)}01`, -1);
      return [`${end.slice(0, 8)}01`, end];
    },
  },
  { label: "Este año", range: (t) => [`${t.slice(0, 4)}-01-01`, t] },
];

const pct = (v: string | null) => (v === null ? "—" : `${v.replace(/\.0$/, "")} %`);
const day = (iso: string) => new Date(`${iso}T12:00:00Z`).toLocaleDateString("es-PE", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });
const plural = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;
const sectionTitle = "mb-3 text-[11px] font-medium uppercase tracking-[0.16em] text-umber";

function Card({ title, value, hint }: { title: string; value: React.ReactNode; hint?: string }) {
  return (
    <div className="h-full border border-stone/40 bg-white p-4">
      <p className="text-[11px] uppercase tracking-[0.16em] text-umber">{title}</p>
      <p className="mt-2 font-serif text-3xl">{value}</p>
      {hint && <p className="mt-1 text-xs text-umber">{hint}</p>}
    </div>
  );
}

type Bar = { key: string; label: React.ReactNode; detail: string; value: number };

/** Lista con barras proporcionales al valor (ingresos o unidades). */
function Bars({ rows, empty }: { rows: Bar[]; empty: string }) {
  if (rows.length === 0) return <p className="border border-dashed border-stone/50 bg-white p-4 text-sm text-umber">{empty}</p>;
  const max = Math.max(1, ...rows.map((r) => r.value));
  return (
    <ul className="divide-y divide-stone/30 border border-stone/40 bg-white">
      {rows.map((r) => (
        <li key={r.key} className="px-4 py-3 text-sm">
          <div className="flex items-baseline justify-between gap-3">
            <span className="min-w-0">{r.label}</span>
            <span className="shrink-0 tabular-nums">{r.detail}</span>
          </div>
          <span aria-hidden className="mt-2 block h-1.5 bg-rose" style={{ width: `${Math.max(2, (r.value / max) * 100)}%` }} />
        </li>
      ))}
    </ul>
  );
}

function ChannelTable({ caption, first, rows, empty }: { caption: string; first: string; rows: (SalesRow & { key: string; label: React.ReactNode })[]; empty: string }) {
  if (rows.length === 0) return <p className="border border-dashed border-stone/50 bg-white p-4 text-sm text-umber">{empty}</p>;
  return (
    <div className="overflow-x-auto border border-stone/40 bg-white">
      <table className="w-full min-w-[30rem] text-sm">
        <caption className="sr-only">{caption}</caption>
        <thead>
          <tr className="border-b border-stone/40 text-left text-[11px] uppercase tracking-[0.12em] text-umber">
            <th scope="col" className="px-4 py-2 font-medium">{first}</th>
            <th scope="col" className="px-3 py-2 text-right font-medium">Creados</th>
            <th scope="col" className="px-3 py-2 text-right font-medium">Pagados</th>
            <th scope="col" className="px-3 py-2 text-right font-medium">Conversión</th>
            <th scope="col" className="px-4 py-2 text-right font-medium">Ingresos</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-stone/30">
          {rows.map((r) => (
            <tr key={r.key}>
              <th scope="row" className="px-4 py-3 text-left font-normal">{r.label}</th>
              <td className="px-3 py-3 text-right tabular-nums">{r.creados}</td>
              <td className="px-3 py-3 text-right tabular-nums">{r.pagados}</td>
              <td className="px-3 py-3 text-right tabular-nums">{pct(r.conversion_pct)}</td>
              <td className="px-4 py-3 text-right tabular-nums">{money(r.ingresos)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export default function SalesPage() {
  const { can } = useAdmin();
  const [range, setRange] = useState<[string, string]>(() => PRESETS[1].range(limaToday()));
  const [data, setData] = useState<SalesReport | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const allowed = can("catalog.ver_finanzas");

  useEffect(() => {
    if (!allowed) return;
    const [desde, hasta] = range;
    if (!desde || !hasta) return;
    setLoading(true);
    const t = setTimeout(() => {
      api<SalesReport>(`/admin/sales/?${new URLSearchParams({ desde, hasta })}`)
        .then((d) => {
          setData(d);
          setError(null);
        })
        .catch((e) => setError(e instanceof ApiError ? (e.status === 403 ? "Solo la administradora puede ver las ventas." : messageFrom(e.data)) : "No pudimos cargar el reporte."))
        .finally(() => setLoading(false));
    }, 300);
    return () => clearTimeout(t);
  }, [range, allowed]);

  if (!allowed) return <p className="text-umber">No tienes acceso a esta sección.</p>;

  const today = limaToday();
  const r = data?.resumen;

  return (
    <div className="space-y-8 pb-10">
      <div>
        <h1 className="font-serif text-3xl sm:text-4xl">Ventas</h1>
        <p className="text-sm text-umber">De dónde compran, qué se vende y por qué canal llegan.</p>
      </div>

      <section aria-labelledby="rango" className="space-y-3 border border-stone/40 bg-white p-4">
        <h2 id="rango" className="sr-only">Rango de fechas</h2>
        <div className="flex flex-wrap gap-2" role="group" aria-label="Rangos rápidos">
          {PRESETS.map((p) => {
            const [d, h] = p.range(today);
            const active = range[0] === d && range[1] === h;
            return (
              <button
                key={p.label}
                type="button"
                aria-pressed={active}
                onClick={() => setRange([d, h])}
                className={`min-h-11 border px-3 text-[11px] uppercase tracking-[0.14em] ${active ? "border-ink bg-ink text-white" : "border-stone/60 text-umber hover:border-ink"}`}
              >
                {p.label}
              </button>
            );
          })}
        </div>
        <div className="grid grid-cols-2 gap-3 sm:max-w-md">
          <div>
            <label htmlFor="desde" className={labelClass}>Desde</label>
            <input id="desde" type="date" value={range[0]} max={range[1] || today} onChange={(e) => setRange([e.target.value, range[1]])} className={inputClass} />
          </div>
          <div>
            <label htmlFor="hasta" className={labelClass}>Hasta</label>
            <input id="hasta" type="date" value={range[1]} min={range[0]} max={today} onChange={(e) => setRange([range[0], e.target.value])} className={inputClass} />
          </div>
        </div>
        <p className="text-xs text-umber" aria-live="polite">
          {loading ? "Actualizando…" : data ? `Pedidos creados del ${day(data.desde)} al ${day(data.hasta)} (hora de Lima).` : ""}
        </p>
      </section>

      {error && <p role="alert" className="border border-rose bg-blush px-4 py-3 text-sm">{error}</p>}

      {!data || !r ? (
        !error && <p className="text-umber">Cargando…</p>
      ) : (
        <>
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            <Card title="Ingresos" value={money(r.ingresos)} hint="Pedidos pagados, con envío" />
            <Card title="Pedidos pagados" value={r.pedidos_pagados} hint={plural(r.unidades, "unidad vendida", "unidades vendidas")} />
            <Card title="Ticket promedio" value={money(r.ticket_promedio)} />
            <Card title="Conversión" value={pct(r.conversion_pct)} hint={`${r.pedidos_pagados} de ${plural(r.pedidos_creados, "pedido creado", "pedidos creados")}`} />
          </div>

          <section aria-labelledby="embudo">
            <h2 id="embudo" className={sectionTitle}>De pedido creado a pagado</h2>
            <ul className="grid grid-cols-2 gap-2 text-sm sm:grid-cols-5">
              {[
                ["Creados", r.pedidos_creados],
                ["Pagados", r.pedidos_pagados],
                ["Esperando pago", r.por_estado.PENDIENTE_PAGO ?? 0],
                ["Expirados", r.por_estado.EXPIRADO ?? 0],
                ["Cancelados", r.por_estado.CANCELADO ?? 0],
              ].map(([label, n]) => (
                <li key={label} className="flex justify-between border border-stone/40 bg-white px-3 py-3">
                  <span>{label}</span>
                  <strong className="tabular-nums">{n}</strong>
                </li>
              ))}
            </ul>
          </section>

          <div className="grid gap-8 lg:grid-cols-2">
            <section aria-labelledby="dep">
              <h2 id="dep" className={sectionTitle}>Por departamento</h2>
              <Bars
                empty="Aún no hay ventas en estas fechas."
                rows={data.departamentos.map((d) => ({
                  key: d.nombre || "-",
                  label: d.sin_direccion ? <span className="text-umber">Recojo (sin dirección)</span> : d.nombre,
                  detail: `${plural(d.pedidos, "pedido", "pedidos")} · ${money(d.ingresos)}`,
                  value: Number(d.ingresos),
                }))}
              />
            </section>
            <section aria-labelledby="dist">
              <h2 id="dist" className={sectionTitle}>Distritos con más ventas</h2>
              <Bars
                empty="Aún no hay entregas a domicilio en estas fechas."
                rows={data.distritos.map((d) => ({
                  key: `${d.departamento}|${d.provincia}|${d.distrito}`,
                  label: (
                    <>
                      {d.distrito}
                      <span className="block text-xs text-umber">{d.provincia === d.departamento ? d.departamento : `${d.provincia}, ${d.departamento}`}</span>
                    </>
                  ),
                  detail: `${plural(d.pedidos, "pedido", "pedidos")} · ${money(d.ingresos)}`,
                  value: Number(d.ingresos),
                }))}
              />
            </section>
          </div>

          <section aria-labelledby="prod">
            <h2 id="prod" className={sectionTitle}>Productos más vendidos</h2>
            <Bars
              empty="Aún no hay productos vendidos en estas fechas."
              rows={data.productos.map((p) => ({
                key: String(p.id),
                label: <Link href={`/admin/productos/${p.id}`} className="underline-offset-4 hover:underline">{p.nombre}</Link>,
                detail: `${plural(p.unidades, "unidad", "unidades")} · ${money(p.ingresos)}`,
                value: p.unidades,
              }))}
            />
          </section>

          <section aria-labelledby="canal" className="space-y-3">
            <h2 id="canal" className={sectionTitle}>Pedidos por canal</h2>
            <ChannelTable
              caption="Pedidos por fuente y medio"
              first="Fuente / medio"
              empty="Aún no hay pedidos en estas fechas."
              rows={data.canales.map((c) => ({
                ...c,
                key: `${c.fuente}|${c.medio}`,
                label: c.fuente ? `${c.fuente}${c.medio ? ` / ${c.medio}` : ""}` : <span className="text-umber">Directo o sin etiqueta</span>,
              }))}
            />
          </section>

          <section aria-labelledby="camp" className="space-y-3">
            <h2 id="camp" className={sectionTitle}>Campañas</h2>
            <ChannelTable
              caption="Pedidos por campaña"
              first="Campaña"
              empty="Ningún pedido llegó desde un enlace con campaña (utm_campaign) en estas fechas."
              rows={data.campanas.map((c) => ({ ...c, key: c.campana, label: c.campana }))}
            />
          </section>

          <details className="border border-stone/40 bg-white p-4 text-sm text-umber">
            <summary className="cursor-pointer text-xs uppercase tracking-[0.16em]">Cómo se calcula</summary>
            <ul className="mt-3 list-disc space-y-1 pl-5">
              <li>Se cuentan los pedidos <strong>creados</strong> en las fechas elegidas (hora de Lima).</li>
              <li><strong>Pagado</strong>: pagado, comprado, en camino, en Lima o entregado. Un pedido cancelado no cuenta como venta.</li>
              <li><strong>Ingresos</strong>: total del pedido con envío y ofertas. En un encargo cuenta el total, aunque falte el saldo.</li>
              <li>Por producto se usa el precio de lista; las ofertas «N por S/ X» se descuentan en el total del pedido.</li>
              <li>Departamento y distrito salen de la dirección de entrega; los pedidos de recojo no tienen dirección.</li>
              <li>El canal sale de los enlaces con UTM (por ejemplo, el de tu bio de Instagram) o de la web desde donde llegó la clienta. Ver <code>docs/analitica.md</code>.</li>
            </ul>
          </details>
        </>
      )}
    </div>
  );
}
