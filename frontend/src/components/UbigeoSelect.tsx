"use client";

import { useEffect, useState } from "react";
import { api } from "@/lib/client";
import { SearchSelect, type SelectItem } from "./SearchSelect";
import { labelClass } from "./ui";

export type UbigeoValue = { dep: string; prov: string; dist: string };
export type UbigeoNames = { departamento: string; provincia: string; distrito: string };

// Las listas casi nunca cambian: se piden una vez por visita (el servidor también las guarda en caché).
const lists = new Map<string, Promise<SelectItem[]>>();
export function loadUbigeoList(path: string): Promise<SelectItem[]> {
  let promise = lists.get(path);
  if (!promise) {
    promise = api<SelectItem[]>(path).catch((err) => {
      lists.delete(path);
      throw err;
    });
    lists.set(path, promise);
  }
  return promise;
}

const name = (items: SelectItem[] | undefined, code: string) => items?.find((i) => i.codigo === code)?.nombre ?? "";

/**
 * Departamento → provincia → distrito (ubigeo del INEI), cada uno con búsqueda.
 * Si las listas no cargan, avisa con `onUnavailable` y el checkout vuelve a los campos de texto.
 */
export function UbigeoSelect({ value, onChange, onUnavailable }: {
  value: UbigeoValue;
  onChange: (value: UbigeoValue, names: UbigeoNames) => void;
  onUnavailable: () => void;
}) {
  const [data, setData] = useState<Record<string, SelectItem[]>>({});
  const depPath = "/ubigeo/departamentos/";
  const provPath = value.dep ? `/ubigeo/departamentos/${value.dep}/provincias/` : "";
  const distPath = value.prov ? `/ubigeo/provincias/${value.prov}/distritos/` : "";

  useEffect(() => {
    for (const path of [depPath, provPath, distPath]) {
      if (!path) continue;
      loadUbigeoList(path)
        .then((items) => {
          if (path === depPath && items.length === 0) onUnavailable();
          setData((d) => (d[path] === items ? d : { ...d, [path]: items }));
        })
        .catch(() => path === depPath && onUnavailable());
    }
  }, [provPath, distPath, onUnavailable]);

  const deps = data[depPath] ?? [];
  const provs = provPath ? data[provPath] : undefined;
  const dists = distPath ? data[distPath] : undefined;

  function emit(next: UbigeoValue, provItems = provs, distItems = dists) {
    onChange(next, { departamento: name(deps, next.dep), provincia: name(provItems, next.prov), distrito: name(distItems, next.dist) });
  }

  function pickDep(dep: string) {
    // Si el departamento tiene una sola provincia (Callao), se elige sola.
    emit({ dep, prov: "", dist: "" }, [], []);
    loadUbigeoList(`/ubigeo/departamentos/${dep}/provincias/`)
      .then((items) => items.length === 1 && emit({ dep, prov: items[0].codigo, dist: "" }, items, []))
      .catch(() => undefined);
  }

  return (
    <div className="grid gap-4 sm:grid-cols-3">
      <div>
        <label className={labelClass} htmlFor="dep">Departamento</label>
        <SearchSelect id="dep" required items={deps} value={value.dep} onChange={pickDep} disabled={deps.length === 0} placeholder={deps.length ? "Busca o elige" : "Cargando…"} />
      </div>
      <div>
        <label className={labelClass} htmlFor="prov">Provincia</label>
        <SearchSelect
          id="prov"
          required
          items={provs ?? []}
          value={value.prov}
          onChange={(prov) => emit({ dep: value.dep, prov, dist: "" }, provs, [])}
          disabled={!value.dep || !provs}
          placeholder={value.dep ? "Busca o elige" : "Elige el departamento"}
        />
      </div>
      <div>
        <label className={labelClass} htmlFor="dist">Distrito</label>
        <SearchSelect
          id="dist"
          required
          items={dists ?? []}
          value={value.dist}
          onChange={(dist) => emit({ ...value, dist })}
          disabled={!value.prov || !dists}
          placeholder={value.prov ? "Busca o elige" : "Elige la provincia"}
        />
      </div>
    </div>
  );
}
