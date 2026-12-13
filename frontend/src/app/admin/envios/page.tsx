"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { useAdmin } from "@/components/admin/AdminShell";
import { SearchSelect, fold, type SelectItem } from "@/components/SearchSelect";
import { btnPrimary, inputClass, labelClass } from "@/components/ui";
import { loadUbigeoList } from "@/components/UbigeoSelect";
import type { ShippingRate } from "@/lib/admin";
import { api, ApiError, messageFrom } from "@/lib/client";
import { money } from "@/lib/format";

const METODOS: Record<ShippingRate["metodo"], string> = {
  delivery_lima: "Delivery en Lima",
  courier_provincia: "Courier a provincias",
  recojo: "Recojo en punto",
};

type Draft = {
  id?: number;
  nombre: string;
  metodo: ShippingRate["metodo"];
  alcance: string;
  courier: string;
  costo: string;
  peso_base_kg: string;
  costo_kg_adicional: string;
  plazo_dias: string;
  envio_gratis_desde: string;
  instrucciones: string;
  pago_en_destino: boolean;
  activa: boolean;
  orden: string;
};

const EMPTY: Draft = {
  nombre: "", metodo: "courier_provincia", alcance: "", courier: "", costo: "", peso_base_kg: "1", costo_kg_adicional: "0",
  plazo_dias: "", envio_gratis_desde: "", instrucciones: "", pago_en_destino: false, activa: true, orden: "0",
};

const toDraft = (r: ShippingRate): Draft => ({
  id: r.id, nombre: r.nombre, metodo: r.metodo, alcance: r.alcance, courier: r.courier, costo: r.costo, peso_base_kg: r.peso_base_kg,
  costo_kg_adicional: r.costo_kg_adicional, plazo_dias: r.plazo_dias == null ? "" : String(r.plazo_dias),
  envio_gratis_desde: r.envio_gratis_desde ?? "", instrucciones: r.instrucciones, pago_en_destino: r.pago_en_destino, activa: r.activa,
  orden: String(r.orden),
});

const toPayload = (d: Draft) => ({
  nombre: d.nombre, metodo: d.metodo, alcance: d.metodo === "recojo" ? "" : d.alcance, courier: d.courier, costo: d.costo || "0",
  peso_base_kg: d.peso_base_kg || "0", costo_kg_adicional: d.costo_kg_adicional || "0", plazo_dias: d.plazo_dias === "" ? null : Number(d.plazo_dias),
  envio_gratis_desde: d.envio_gratis_desde === "" ? null : d.envio_gratis_desde, instrucciones: d.instrucciones,
  pago_en_destino: d.metodo === "recojo" ? false : d.pago_en_destino, activa: d.activa, orden: Number(d.orden || 0),
});

function costSummary(r: ShippingRate) {
  if (r.pago_en_destino) return "Pago en destino: la clienta lo paga al recoger";
  const extra = Number(r.costo_kg_adicional) > 0 ? ` + ${money(r.costo_kg_adicional)} por kg adicional` : "";
  return `${Number(r.costo) === 0 ? "Gratis" : money(r.costo)}${extra ? ` hasta ${Number(r.peso_base_kg)} kg${extra}` : ""}`;
}

/** Destino de la tarifa: todo el Perú, un departamento, una provincia o un distrito (gana el más específico). */
function AlcancePicker({ value, onChange }: { value: string; onChange: (alcance: string) => void }) {
  const [lists, setLists] = useState<Record<string, SelectItem[]>>({});
  const dep = value.slice(0, 2);
  const prov = value.length >= 4 ? value.slice(0, 4) : "";
  const paths = ["/ubigeo/departamentos/", dep ? `/ubigeo/departamentos/${dep}/provincias/` : "", prov ? `/ubigeo/provincias/${prov}/distritos/` : ""];

  useEffect(() => {
    for (const path of paths) {
      if (path) loadUbigeoList(path).then((items) => setLists((l) => ({ ...l, [path]: items }))).catch(() => undefined);
    }
  }, [dep, prov]); // paths depende solo de dep y prov

  const [deps, provs, dists] = paths.map((p) => (p ? lists[p] ?? [] : []));
  return (
    <div className="space-y-2">
      <div className="grid gap-3 sm:grid-cols-3">
        <div>
          <label className={labelClass} htmlFor="al-dep">Departamento</label>
          <SearchSelect id="al-dep" items={[{ codigo: "", nombre: "Todo el Perú" }, ...deps]} value={dep} onChange={onChange} />
        </div>
        <div>
          <label className={labelClass} htmlFor="al-prov">Provincia (opcional)</label>
          <SearchSelect id="al-prov" items={dep ? [{ codigo: dep, nombre: "Todas" }, ...provs] : []} value={prov || dep} onChange={onChange} disabled={!dep} />
        </div>
        <div>
          <label className={labelClass} htmlFor="al-dist">Distrito (opcional)</label>
          <SearchSelect id="al-dist" items={prov ? [{ codigo: prov, nombre: "Todos" }, ...dists] : []} value={value.length === 6 ? value : prov} onChange={onChange} disabled={!prov} />
        </div>
      </div>
      <p className="text-xs text-umber">Código de ubigeo: <strong className="text-ink">{value || "vacío (todo el Perú)"}</strong>. Para cada destino se usa la tarifa más específica.</p>
    </div>
  );
}

function RateForm({ draft, onChange, onSave, onCancel, busy }: {
  draft: Draft;
  onChange: (d: Draft) => void;
  onSave: () => void;
  onCancel: () => void;
  busy: boolean;
}) {
  const set = (k: keyof Draft) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>) => onChange({ ...draft, [k]: e.target.value });
  const num = (k: keyof Draft) => (e: React.ChangeEvent<HTMLInputElement>) => onChange({ ...draft, [k]: e.target.value.replace(",", ".").replace(/[^\d.]/g, "") });
  return (
    <form className="space-y-4 border border-ink bg-white p-4" onSubmit={(e) => { e.preventDefault(); onSave(); }}>
      <h2 className="font-serif text-2xl">{draft.id ? "Editar tarifa" : "Nueva tarifa"}</h2>
      <div className="grid gap-3 sm:grid-cols-2">
        <div><label className={labelClass} htmlFor="t-nombre">Nombre que ve la clienta</label><input id="t-nombre" required value={draft.nombre} onChange={set("nombre")} placeholder="Ej: Shalom (recojo en agencia)" className={inputClass} /></div>
        <div><label className={labelClass} htmlFor="t-metodo">Método</label>
          <select id="t-metodo" value={draft.metodo} onChange={set("metodo")} className={inputClass}>
            {Object.entries(METODOS).map(([v, l]) => <option key={v} value={v}>{l}</option>)}
          </select></div>
      </div>
      {draft.metodo === "recojo" ? (
        <p className="text-sm text-umber">El recojo se ofrece a todas las clientas, sin importar su distrito. El mapa usa el punto de recojo de Ajustes.</p>
      ) : (
        <AlcancePicker value={draft.alcance} onChange={(alcance) => onChange({ ...draft, alcance })} />
      )}
      <div className="grid gap-3 sm:grid-cols-3">
        {draft.metodo !== "recojo" && <div><label className={labelClass} htmlFor="t-courier">Courier</label><input id="t-courier" value={draft.courier} onChange={set("courier")} placeholder="Ej: Olva, Shalom, motorizado" className={inputClass} /></div>}
        <div><label className={labelClass} htmlFor="t-costo">Costo base (S/)</label><input id="t-costo" required inputMode="decimal" value={draft.costo} onChange={num("costo")} className={inputClass} /></div>
        <div><label className={labelClass} htmlFor="t-plazo">Plazo (días hábiles)</label><input id="t-plazo" inputMode="numeric" value={draft.plazo_dias} onChange={(e) => onChange({ ...draft, plazo_dias: e.target.value.replace(/\D/g, "") })} className={inputClass} /></div>
      </div>
      {draft.metodo !== "recojo" && (
        <div className="grid gap-3 sm:grid-cols-3">
          <div><label className={labelClass} htmlFor="t-base">El costo base incluye hasta (kg)</label><input id="t-base" inputMode="decimal" value={draft.peso_base_kg} onChange={num("peso_base_kg")} className={inputClass} /></div>
          <div><label className={labelClass} htmlFor="t-kg">Por kg adicional (S/)</label><input id="t-kg" inputMode="decimal" value={draft.costo_kg_adicional} onChange={num("costo_kg_adicional")} className={inputClass} /></div>
          <div><label className={labelClass} htmlFor="t-gratis">Envío gratis desde (S/, opcional)</label><input id="t-gratis" inputMode="decimal" value={draft.envio_gratis_desde} onChange={num("envio_gratis_desde")} className={inputClass} /></div>
        </div>
      )}
      <div><label className={labelClass} htmlFor="t-inst">Indicaciones para la clienta (opcional)</label><input id="t-inst" value={draft.instrucciones} onChange={set("instrucciones")} placeholder={draft.metodo === "recojo" ? "Ej: Parque Kennedy, de lunes a sábado" : "Ej: recojo en la agencia de tu ciudad"} className={inputClass} /></div>
      {draft.metodo !== "recojo" && (
        <label className="flex items-center gap-3 text-sm"><input type="checkbox" checked={draft.pago_en_destino} onChange={(e) => onChange({ ...draft, pago_en_destino: e.target.checked })} /> Pago en destino: la clienta paga el envío al recoger en la agencia (la tienda no lo cobra)</label>
      )}
      <label className="flex items-center gap-3 text-sm"><input type="checkbox" checked={draft.activa} onChange={(e) => onChange({ ...draft, activa: e.target.checked })} /> Activa (se ofrece en la tienda)</label>
      <div className="flex gap-2">
        <button disabled={busy} className="min-h-12 flex-1 bg-ink text-xs font-medium uppercase tracking-[0.16em] text-white disabled:bg-stone">{busy ? "Guardando…" : "Guardar"}</button>
        <button type="button" onClick={onCancel} className="min-h-12 px-4 text-xs uppercase tracking-widest text-umber underline underline-offset-4">Cancelar</button>
      </div>
    </form>
  );
}

export default function ShippingRatesPage() {
  const { can } = useAdmin();
  const [rows, setRows] = useState<ShippingRate[] | null>(null);
  const [q, setQ] = useState("");
  const [metodo, setMetodo] = useState("");
  const [draft, setDraft] = useState<Draft | null>(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string; errores?: string[] } | null>(null);
  const file = useRef<HTMLInputElement>(null);

  const load = () => api<ShippingRate[]>("/admin/shipping-rates/").then(setRows).catch(() => setRows([]));
  useEffect(() => {
    void load();
  }, []);

  const visible = useMemo(() => {
    const needle = fold(q);
    return (rows ?? []).filter((r) => (!metodo || r.metodo === metodo) && (!needle || fold(`${r.nombre} ${r.courier} ${r.alcance} ${r.alcance_nombre}`).includes(needle)));
  }, [rows, q, metodo]);

  const fail = (e: unknown, fallback: string) =>
    setMsg({ ok: false, text: e instanceof ApiError ? messageFrom(e.data) || fallback : fallback, errores: e instanceof ApiError && Array.isArray(e.data.errores) ? (e.data.errores as string[]) : undefined });

  async function save() {
    if (!draft) return;
    setBusy(true);
    try {
      if (draft.id) await api(`/admin/shipping-rates/${draft.id}/`, { method: "PATCH", json: toPayload(draft) });
      else await api("/admin/shipping-rates/", { json: toPayload(draft) });
      setDraft(null);
      setMsg({ ok: true, text: "Tarifa guardada." });
      await load();
    } catch (e) {
      fail(e, "Revisa los datos de la tarifa.");
    } finally {
      setBusy(false);
    }
  }

  async function toggle(r: ShippingRate) {
    try {
      await api(`/admin/shipping-rates/${r.id}/`, { method: "PATCH", json: { activa: !r.activa } });
      await load();
    } catch (e) {
      fail(e, "No pudimos cambiar la tarifa.");
    }
  }

  async function remove(r: ShippingRate) {
    if (!confirm(`¿Eliminar «${r.nombre}»? No se puede deshacer.`)) return;
    try {
      await api(`/admin/shipping-rates/${r.id}/`, { method: "DELETE" });
      setMsg({ ok: true, text: "Tarifa eliminada." });
      await load();
    } catch (e) {
      fail(e, "No pudimos eliminar la tarifa.");
    }
  }

  async function upload(f: File) {
    const form = new FormData();
    form.append("archivo", f);
    setBusy(true);
    try {
      const r = await api<{ creadas: number; actualizadas: number }>("/admin/shipping-rates/import/", { form });
      setMsg({ ok: true, text: `Listo: ${r.creadas} tarifas nuevas y ${r.actualizadas} actualizadas.` });
      await load();
    } catch (e) {
      fail(e, "No pudimos importar el archivo.");
    } finally {
      setBusy(false);
      if (file.current) file.current.value = "";
    }
  }

  if (!can("shipping.change_shippingrate")) return <p className="text-umber">No tienes acceso a esta sección.</p>;

  return (
    <div className="space-y-6 pb-10">
      <div className="space-y-2">
        <h1 className="font-serif text-3xl sm:text-4xl">Envíos</h1>
        <p className="text-sm text-umber">
          Cada tarifa vale para todo el Perú, un departamento, una provincia o un distrito. Para cada destino la tienda usa la más específica
          (distrito, luego provincia, luego departamento). El costo base cubre hasta cierto peso y cada kg adicional o fracción suma su costo.
        </p>
      </div>

      {msg && (
        <div role={msg.ok ? "status" : "alert"} className={`border px-4 py-3 text-sm ${msg.ok ? "border-stone/50 bg-paper" : "border-rose bg-blush"}`}>
          <p>{msg.text}</p>
          {msg.errores && (
            <ul className="mt-2 list-disc space-y-1 pl-5">
              {msg.errores.map((e) => <li key={e}>{e}</li>)}
            </ul>
          )}
        </div>
      )}

      <section aria-labelledby="csv" className="space-y-3 border border-stone/40 bg-white p-4">
        <h2 id="csv" className="text-[11px] font-medium uppercase tracking-[0.16em] text-umber">Tarifario del courier (CSV)</h2>
        <p className="text-sm text-umber">
          Descarga el archivo, edítalo en Excel o Google Sheets y vuelve a subirlo. Columnas: alcance, metodo, courier, nombre, costo_base,
          incluye_kg, costo_kg_adicional, plazo_dias, gratis_desde, activa. Si una fila tiene un error no se guarda nada y te decimos cuál corregir.
        </p>
        <div className="flex flex-col gap-2 sm:flex-row">
          <a href="/api/v1/admin/shipping-rates/export/" download className="inline-flex min-h-12 flex-1 items-center justify-center border border-ink px-4 text-xs font-medium uppercase tracking-[0.16em]">Descargar CSV</a>
          <label htmlFor="csv-file" className={`inline-flex min-h-12 flex-1 cursor-pointer items-center justify-center bg-ink px-4 text-xs font-medium uppercase tracking-[0.16em] text-white ${busy ? "opacity-60" : ""}`}>
            {busy ? "Importando…" : "Subir CSV"}
          </label>
          <input id="csv-file" ref={file} type="file" accept=".csv,text/csv" className="sr-only" disabled={busy} onChange={(e) => e.target.files?.[0] && void upload(e.target.files[0])} />
        </div>
      </section>

      {draft ? (
        <RateForm draft={draft} onChange={setDraft} onSave={save} onCancel={() => setDraft(null)} busy={busy} />
      ) : (
        <button type="button" onClick={() => { setMsg(null); setDraft({ ...EMPTY }); }} className={btnPrimary}>+ Nueva tarifa</button>
      )}

      <div className="flex flex-col gap-3 sm:flex-row">
        <label className="sr-only" htmlFor="q">Buscar tarifa</label>
        <input id="q" type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Buscar por lugar, courier o código" className={inputClass} />
        <select aria-label="Filtrar por método" value={metodo} onChange={(e) => setMetodo(e.target.value)} className={`${inputClass} sm:w-64`}>
          <option value="">Todos los métodos</option>
          {Object.entries(METODOS).map(([v, l]) => <option key={v} value={v}>{l}</option>)}
        </select>
      </div>

      {rows === null ? (
        <p className="text-umber">Cargando…</p>
      ) : visible.length === 0 ? (
        <p className="border border-dashed border-stone/50 p-4 text-sm text-umber">{rows.length ? "Ninguna tarifa coincide con la búsqueda." : "Aún no hay tarifas. Sin tarifas solo se ofrece recojo."}</p>
      ) : (
        <ul className="divide-y divide-stone/30 border border-stone/40 bg-white">
          {visible.map((r) => (
            <li key={r.id} className={`p-4 text-sm ${r.activa ? "" : "bg-paper text-umber"}`}>
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="min-w-0">
                  <p className="font-medium">{r.nombre}{!r.activa && <span className="ml-2 text-[10px] uppercase tracking-widest">Inactiva</span>}</p>
                  <p className="text-xs text-umber">
                    {METODOS[r.metodo]}{r.courier ? ` · ${r.courier}` : ""} · {r.metodo === "recojo" ? "todas las clientas" : `${r.alcance_nombre}${r.alcance ? ` (${r.alcance})` : ""}`}
                  </p>
                  <p className="mt-1">{costSummary(r)}{r.plazo_dias != null ? ` · ${r.plazo_dias} ${r.plazo_dias === 1 ? "día hábil" : "días hábiles"}` : ""}{r.envio_gratis_desde ? ` · gratis desde ${money(r.envio_gratis_desde)}` : ""}</p>
                </div>
                <div className="flex shrink-0 gap-2">
                  <button type="button" onClick={() => { setMsg(null); setDraft(toDraft(r)); window.scrollTo({ top: 0, behavior: "smooth" }); }} className="min-h-11 border border-ink px-3 text-xs uppercase tracking-widest">Editar</button>
                  <button type="button" onClick={() => toggle(r)} className="min-h-11 px-2 text-xs uppercase tracking-widest text-umber underline underline-offset-4">{r.activa ? "Desactivar" : "Activar"}</button>
                  {!r.usada && <button type="button" onClick={() => remove(r)} className="min-h-11 px-2 text-xs uppercase tracking-widest text-umber underline underline-offset-4">Eliminar</button>}
                </div>
              </div>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
