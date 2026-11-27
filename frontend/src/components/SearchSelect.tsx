"use client";

import { useId, useMemo, useRef, useState } from "react";
import { inputClass } from "./ui";

export type SelectItem = { codigo: string; nombre: string };

/** «Jesús María» → «jesus maria»: para buscar sin importar tildes ni mayúsculas. */
export const fold = (text: string) => text.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase().trim();

/**
 * Lista desplegable con búsqueda (patrón combobox de ARIA): se escribe para filtrar y se elige con el mouse,
 * el dedo o el teclado (flechas, Enter, Escape). Solo vale un elemento de la lista; si lo escrito no coincide,
 * al salir del campo vuelve a mostrarse lo elegido.
 */
export function SearchSelect({ id, items, value, onChange, disabled, placeholder, required, describedBy }: {
  id: string;
  items: SelectItem[];
  value: string;
  onChange: (codigo: string) => void;
  disabled?: boolean;
  placeholder?: string;
  required?: boolean;
  describedBy?: string;
}) {
  const listId = useId();
  const selected = items.find((i) => i.codigo === value) ?? null;
  const [text, setText] = useState("");
  const [typing, setTyping] = useState(false);
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const input = useRef<HTMLInputElement>(null);

  const shown = typing ? text : (selected?.nombre ?? "");
  const matches = useMemo(() => {
    const q = typing ? fold(text) : "";
    if (!q) return items;
    const found = items.filter((i) => fold(i.nombre).includes(q));
    return [...found.filter((i) => fold(i.nombre).startsWith(q)), ...found.filter((i) => !fold(i.nombre).startsWith(q))];
  }, [items, text, typing]);

  function choose(item: SelectItem) {
    setTyping(false);
    setOpen(false);
    if (item.codigo !== value) onChange(item.codigo);
  }

  function settle() {
    // Al salir: si lo escrito coincide exactamente con un elemento, se elige; si no, vuelve lo que estaba.
    if (typing) {
      const exact = items.filter((i) => fold(i.nombre) === fold(text));
      if (exact.length === 1) choose(exact[0]);
    }
    setTyping(false);
    setOpen(false);
  }

  function onKeyDown(e: React.KeyboardEvent<HTMLInputElement>) {
    if (e.key === "ArrowDown") {
      e.preventDefault();
      if (!open) {
        setOpen(true);
        setActive(Math.max(0, matches.findIndex((i) => i.codigo === value)));
      } else setActive((i) => Math.min(i + 1, matches.length - 1));
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      setActive((i) => Math.max(i - 1, 0));
    } else if (e.key === "Enter" && open && matches[active]) {
      e.preventDefault();
      choose(matches[active]);
    } else if (e.key === "Escape" && open) {
      e.preventDefault();
      setTyping(false);
      setOpen(false);
    }
  }

  const expanded = open && !disabled && matches.length > 0;

  return (
    <div className="relative">
      <input
        ref={input}
        id={id}
        role="combobox"
        aria-expanded={expanded}
        aria-controls={listId}
        aria-autocomplete="list"
        aria-activedescendant={expanded && matches[active] ? `${listId}-${active}` : undefined}
        aria-describedby={describedBy}
        autoComplete="off"
        required={required}
        disabled={disabled}
        placeholder={placeholder}
        value={shown}
        onChange={(e) => {
          setText(e.target.value);
          setTyping(true);
          setOpen(true);
          setActive(0);
        }}
        onClick={() => setOpen((o) => !o)}
        onKeyDown={onKeyDown}
        onBlur={settle}
        className={`${inputClass} pr-8 disabled:bg-paper disabled:text-umber`}
      />
      <span aria-hidden className="pointer-events-none absolute right-3 top-1/2 -translate-y-1/2 text-xs text-umber">▾</span>
      {expanded && (
        <ul id={listId} role="listbox" className="absolute z-30 mt-1 max-h-64 w-full overflow-auto border border-stone/60 bg-white shadow-lg">
          {matches.map((item, i) => (
            <li
              key={item.codigo}
              id={`${listId}-${i}`}
              role="option"
              aria-selected={item.codigo === value}
              onPointerDown={(e) => {
                e.preventDefault(); // que el campo no pierda el foco antes de elegir
                choose(item);
              }}
              className={`cursor-pointer px-4 py-3 text-sm ${i === active ? "bg-blush" : "hover:bg-paper"} ${item.codigo === value ? "font-medium" : ""}`}
            >
              {item.nombre}
            </li>
          ))}
        </ul>
      )}
      {open && typing && matches.length === 0 && (
        <p className="absolute z-30 mt-1 w-full border border-stone/60 bg-white px-4 py-3 text-sm text-umber shadow-lg" role="status">
          No encontramos «{text}».
        </p>
      )}
    </div>
  );
}
