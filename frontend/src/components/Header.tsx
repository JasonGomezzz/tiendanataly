"use client";

import Image from "next/image";
import Link from "next/link";
import { useEffect, useRef } from "react";
import { Logo } from "./Logo";
import { useCart } from "./CartProvider";

// Las categorías (polos, bolsos, calzado…) se eligen dentro de cada sección, en los filtros de /tienda.
const NAV = [
  { label: "Mujer", href: "/tienda/mujer" },
  { label: "Hombre", href: "/tienda/hombre" },
  { label: "Todo", href: "/tienda" },
  { label: "Últimas unidades", href: "/tienda?ultimas=true" },
];

const linkClass = "text-[11px] font-medium uppercase tracking-[0.18em] text-umber hover:text-ink";

export function Header({ name }: { name: string }) {
  const { cart, setOpen } = useCart();
  const menu = useRef<HTMLDetailsElement>(null);
  const closeMenu = () => {
    if (menu.current) menu.current.open = false;
  };

  // El menú del celular es un <details>: no se cierra solo al navegar. Se cierra al elegir una opción,
  // al tocar fuera o con Escape, para que nunca quede tapando la página.
  useEffect(() => {
    const onPointer = (e: PointerEvent) => {
      if (menu.current?.open && !menu.current.contains(e.target as Node)) menu.current.open = false;
    };
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && closeMenu();
    document.addEventListener("pointerdown", onPointer);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("pointerdown", onPointer);
      document.removeEventListener("keydown", onKey);
    };
  }, []);

  return (
    <header className="border-b border-stone/30 bg-white">
      <div className="mx-auto grid max-w-7xl grid-cols-[1fr_auto_1fr] items-center px-4 py-3 sm:px-8 sm:py-4">
        <nav aria-label="Categorías" className="hidden gap-6 xl:flex">
          {NAV.map((item) => (
            <Link key={item.href} href={item.href} className={linkClass}>
              {item.label}
            </Link>
          ))}
        </nav>
        <details ref={menu} className="relative xl:hidden">
          <summary className="flex h-11 w-11 cursor-pointer list-none items-center justify-center text-xl" aria-label="Menú">
            ☰
          </summary>
          <nav aria-label="Categorías" className="absolute left-0 top-11 z-40 flex w-56 flex-col gap-1 border border-stone/30 bg-white p-3 shadow-lg">
            {NAV.map((item) => (
              <Link key={item.href} href={item.href} onClick={closeMenu} className="py-3 text-xs font-medium uppercase tracking-[0.18em]">
                {item.label}
              </Link>
            ))}
          </nav>
        </details>
        <Link href="/" className="col-start-2 flex items-center gap-2 px-1 sm:gap-3 sm:px-2" aria-label={`${name}, ir al inicio`}>
          {/* Prioridad baja y sin precarga (React precarga solo las imágenes que no son "low"): el ancho de banda
              inicial queda para la foto principal de cada página, que es la que mide el LCP. */}
          <Image src="/brand/monograma-640.png" alt="" width={56} height={56} loading="eager" fetchPriority="low" className="h-10 w-10 rounded-full sm:h-14 sm:w-14" />
          <Logo name={name} />
        </Link>
        <div className="col-start-3 flex items-center justify-end gap-1 sm:gap-5">
          <Link href="/buscar" className={`${linkClass} flex h-11 items-center px-2`}>
            Buscar
          </Link>
          <Link href="/cuenta" className={`${linkClass} hidden h-11 items-center px-2 sm:flex`}>
            Cuenta
          </Link>
          <button type="button" onClick={() => setOpen(true)} className={`${linkClass} flex h-11 items-center px-2`} aria-label={`Abrir bolsa, ${cart.count} productos`}>
            Bolsa{cart.count > 0 && <span className="ml-1.5 inline-flex h-5 min-w-5 items-center justify-center rounded-full bg-ink px-1 text-[10px] text-white">{cart.count}</span>}
          </button>
        </div>
      </div>
    </header>
  );
}
