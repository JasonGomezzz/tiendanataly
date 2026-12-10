"use client";

import Image from "next/image";
import { useCallback, useEffect, useRef, useState, type PointerEvent } from "react";
import type { ProductImage } from "@/lib/types";
import { ImagePlaceholder } from "./ui";

const ZOOM = 2.5;

function altText(img: ProductImage, name: string, i: number, total: number) {
  return img.alt || (total > 1 ? `${name}, foto ${i + 1} de ${total}` : name);
}

/**
 * Galería de la página de producto: carrusel de una foto grande a la vez.
 * Flechas a los lados (solo si hay más de una foto), puntos abajo, teclado (← →) y deslizar con el dedo
 * (scroll-snap nativo). La primera foto se carga con prioridad alta; las demás, cuando se acercan.
 * Al tocar una foto se abre el visor a pantalla completa con zoom; recién ahí se pide la versión grande.
 */
export function Gallery({ images, name }: { images: ProductImage[]; name: string }) {
  const track = useRef<HTMLDivElement>(null);
  const [current, setCurrent] = useState(0);
  const [open, setOpen] = useState<number | null>(null);
  const total = images.length;

  const goTo = useCallback((index: number) => {
    const el = track.current;
    if (!el) return;
    const next = (index + total) % total;
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    el.scrollTo({ left: next * el.clientWidth, behavior: reduce ? "auto" : "smooth" });
  }, [total]);

  // Mantiene el punto activo al deslizar con el dedo o la rueda.
  useEffect(() => {
    const el = track.current;
    if (!el) return;
    const onScroll = () => setCurrent(Math.round(el.scrollLeft / el.clientWidth));
    el.addEventListener("scroll", onScroll, { passive: true });
    return () => el.removeEventListener("scroll", onScroll);
  }, []);

  if (total === 0) {
    return (
      <div className="aspect-4/5 bg-paper">
        <ImagePlaceholder label={name} />
      </div>
    );
  }

  const arrow = "absolute top-[calc(50%-1.25rem)] z-10 grid h-11 w-11 -translate-y-1/2 place-items-center rounded-full border border-ink/15 bg-white/90 text-ink shadow-sm backdrop-blur transition hover:bg-white focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink";

  return (
    <div
      role="group"
      aria-roledescription="carrusel"
      aria-label={`Fotos de ${name}`}
      className="relative mx-auto w-full max-w-[640px]"
      onKeyDown={(e) => {
        if (e.key === "ArrowRight") { e.preventDefault(); goTo(current + 1); }
        if (e.key === "ArrowLeft") { e.preventDefault(); goTo(current - 1); }
      }}
    >
      <div
        ref={track}
        tabIndex={total > 1 ? 0 : undefined}
        className="flex snap-x snap-mandatory overflow-x-auto [scrollbar-width:none] [&::-webkit-scrollbar]:hidden"
      >
        {images.map((img, i) => (
          <div
            key={img.url}
            role="group"
            aria-roledescription="foto"
            aria-label={`${i + 1} de ${total}`}
            className="relative aspect-4/5 w-full shrink-0 snap-center bg-paper"
          >
            <button
              type="button"
              onClick={() => setOpen(i)}
              aria-label={`Ampliar: ${altText(img, name, i, total)}`}
              className="absolute inset-0 cursor-zoom-in focus-visible:outline focus-visible:outline-2 focus-visible:-outline-offset-4 focus-visible:outline-ink"
            >
              <Image
                src={img.url}
                alt={altText(img, name, i, total)}
                fill
                priority={i === 0}
                fetchPriority={i === 0 ? "high" : undefined}
                sizes="(min-width: 1024px) 640px, 100vw"
                className="object-cover"
              />
            </button>
          </div>
        ))}
      </div>

      {total > 1 && (
        <>
          <button type="button" aria-label="Foto anterior" onClick={() => goTo(current - 1)} className={`${arrow} left-3`}>
            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden><path d="m15 5-7 7 7 7" /></svg>
          </button>
          <button type="button" aria-label="Foto siguiente" onClick={() => goTo(current + 1)} className={`${arrow} right-3`}>
            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden><path d="m9 5 7 7-7 7" /></svg>
          </button>
          {/* El punto se ve chico, pero cada botón mide al menos 24 × 24 px para tocarlo con el dedo (WCAG 2.5.8). */}
          <div className="mt-1 flex items-center justify-center" role="tablist" aria-label="Elegir foto">
            {images.map((img, i) => (
              <button
                key={img.url}
                type="button"
                role="tab"
                aria-selected={i === current}
                aria-label={`Ver foto ${i + 1}`}
                onClick={() => goTo(i)}
                className="group flex h-6 min-w-6 items-center justify-center px-1"
              >
                <span
                  aria-hidden
                  className={`block h-2 rounded-full transition-all ${i === current ? "w-6 bg-ink" : "w-2 bg-ink/25 group-hover:bg-ink/45"}`}
                />
              </button>
            ))}
          </div>
        </>
      )}
      {open !== null && (
        <Viewer
          images={images}
          name={name}
          start={open}
          onClose={(last) => {
            setOpen(null);
            if (last !== current) goTo(last);
          }}
        />
      )}
    </div>
  );
}

/**
 * Visor a pantalla completa: flechas, teclado (← → Esc) y deslizar para cambiar de foto.
 * Un toque (o clic) amplía la foto en el punto tocado; con el mouse se recorre moviéndolo y con el dedo arrastrando.
 * Tocar fuera de la foto (el fondo blanco) cierra el visor, igual que la ×.
 * En el celular también funciona el gesto de pellizcar del navegador.
 */
function Viewer({ images, name, start, onClose }: { images: ProductImage[]; name: string; start: number; onClose: (last: number) => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const drag = useRef<{ x: number; y: number; ox: number; oy: number; moved: boolean } | null>(null);
  // Solo cierra un toque que empieza y termina en el fondo: arrastrar desde la foto hacia afuera no cierra.
  const downOnBackdrop = useRef(false);
  const [i, setI] = useState(start);
  const [zoom, setZoom] = useState<{ x: number; y: number } | null>(null);
  const total = images.length;

  useEffect(() => {
    const d = dialog.current;
    const root = document.documentElement;
    const overflow = root.style.overflow;
    root.style.overflow = "hidden";
    // Sin close() al desmontar: en desarrollo React monta dos veces y el evento close cerraría el visor recién abierto.
    // Al quitar el <dialog> del documento, el navegador lo saca solo de la capa superior.
    if (d && !d.open) d.showModal();
    return () => {
      root.style.overflow = overflow;
    };
  }, []);

  const go = (step: number) => {
    setZoom(null);
    setI((v) => (v + step + total) % total);
  };

  const point = (e: PointerEvent<HTMLDivElement>) => {
    const r = e.currentTarget.getBoundingClientRect();
    const clamp = (n: number) => Math.min(100, Math.max(0, n));
    return { x: clamp(((e.clientX - r.left) / r.width) * 100), y: clamp(((e.clientY - r.top) / r.height) * 100) };
  };

  const onPointerDown = (e: PointerEvent<HTMLDivElement>) => {
    drag.current = { x: e.clientX, y: e.clientY, ox: zoom?.x ?? 50, oy: zoom?.y ?? 50, moved: false };
  };

  const onPointerMove = (e: PointerEvent<HTMLDivElement>) => {
    if (!zoom) return;
    if (e.pointerType === "mouse") {
      setZoom(point(e));
      return;
    }
    const d = drag.current;
    if (!d) return;
    const r = e.currentTarget.getBoundingClientRect();
    const dx = e.clientX - d.x;
    const dy = e.clientY - d.y;
    if (Math.abs(dx) + Math.abs(dy) > 8) d.moved = true;
    // Arrastrar mueve la foto con el dedo: con escala Z, correr el origen 1 % mueve la foto (Z − 1) %.
    const clamp = (n: number) => Math.min(100, Math.max(0, n));
    setZoom({ x: clamp(d.ox - ((dx / r.width) * 100) / (ZOOM - 1)), y: clamp(d.oy - ((dy / r.height) * 100) / (ZOOM - 1)) });
  };

  const onPointerUp = (e: PointerEvent<HTMLDivElement>) => {
    const d = drag.current;
    drag.current = null;
    if (!d) return;
    const dx = e.clientX - d.x;
    const dy = e.clientY - d.y;
    if (!zoom && total > 1 && Math.abs(dx) > 50 && Math.abs(dx) > Math.abs(dy)) {
      go(dx < 0 ? 1 : -1);
      return;
    }
    if (d.moved || Math.abs(dx) + Math.abs(dy) > 8) return;
    setZoom(zoom ? null : point(e));
  };

  const img = images[i];
  const button = "flex size-12 items-center justify-center bg-white/90 text-2xl text-ink shadow-sm hover:bg-white";

  return (
    <dialog
      ref={dialog}
      onClose={() => onClose(i)}
      onKeyDown={(e) => {
        // El visor vive dentro del carrusel: sin esto, las flechas también moverían el carrusel de atrás.
        e.stopPropagation();
        if (e.key === "ArrowRight" && total > 1) go(1);
        if (e.key === "ArrowLeft" && total > 1) go(-1);
      }}
      aria-label={`Fotos de ${name}`}
      className="fixed inset-0 m-0 h-dvh max-h-none w-screen max-w-none bg-white p-0 backdrop:bg-ink/80"
    >
      {/* El fondo cierra; la foto vive en una caja 4:5 del tamaño de lo que se ve, así un toque en el blanco
          no cae sobre la foto y el zoom no muestra franjas vacías a los costados. */}
      <div
        className="flex h-full w-full items-center justify-center"
        onPointerDown={(e) => {
          downOnBackdrop.current = e.target === e.currentTarget;
        }}
        onClick={(e) => {
          if (downOnBackdrop.current && e.target === e.currentTarget) dialog.current?.close();
        }}
      >
        <div
          className={`relative aspect-4/5 w-[min(100vw,calc(100dvh*4/5))] select-none overflow-hidden ${zoom ? "cursor-zoom-out" : "cursor-zoom-in"}`}
          style={{ touchAction: zoom ? "none" : "pinch-zoom" }}
          onPointerDown={onPointerDown}
          onPointerMove={onPointerMove}
          onPointerUp={onPointerUp}
          onPointerCancel={() => {
            drag.current = null;
          }}
        >
          {/* 1600px: la versión más grande que guarda la tienda (images.deviceSizes en next.config.ts). Es la misma que
              ya bajó la galería en una pantalla retina, y el backend la deja convertida de antemano. */}
          <Image
            key={img.url}
            src={img.url}
            alt={altText(img, name, i, total)}
            fill
            sizes="1600px"
            draggable={false}
            className="object-contain transition-transform duration-200 ease-out motion-reduce:transition-none"
            style={zoom ? { transform: `scale(${ZOOM})`, transformOrigin: `${zoom.x}% ${zoom.y}%` } : undefined}
          />
        </div>
      </div>

      <p className="pointer-events-none absolute bottom-4 left-1/2 -translate-x-1/2 bg-white/90 px-3 py-1 text-xs text-umber" aria-live="polite">
        {total > 1 && `${i + 1} de ${total} · `}{zoom ? "Toca para alejar" : "Toca para ampliar"}
      </p>
      <button type="button" onClick={() => dialog.current?.close()} aria-label="Cerrar" className={`absolute right-3 top-3 ${button}`}>
        ×
      </button>
      {total > 1 && (
        <>
          <button type="button" onClick={() => go(-1)} aria-label="Foto anterior" className={`absolute left-3 top-1/2 -translate-y-1/2 ${button}`}>
            ‹
          </button>
          <button type="button" onClick={() => go(1)} aria-label="Foto siguiente" className={`absolute right-3 top-1/2 -translate-y-1/2 ${button}`}>
            ›
          </button>
        </>
      )}
    </dialog>
  );
}
