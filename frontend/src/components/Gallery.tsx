"use client";

import Image from "next/image";
import { useEffect, useRef, useState, type PointerEvent } from "react";
import type { ProductImage } from "@/lib/types";
import { ImagePlaceholder } from "./ui";

const ZOOM = 2.5;

function altText(img: ProductImage, name: string, i: number, total: number) {
  return img.alt || (total > 1 ? `${name}, foto ${i + 1} de ${total}` : name);
}

/**
 * Galería de la página de producto.
 * Escritorio: 2 fotos grandes arriba + miniaturas en 3 columnas (como la referencia).
 * Móvil: carrusel horizontal con scroll-snap.
 * Es un solo bloque de fotos para los dos tamaños: así la foto principal se descarga una sola vez y con prioridad alta.
 * Al tocar una foto se abre el visor a pantalla completa; recién ahí se pide la versión grande.
 */
export function Gallery({ images, name }: { images: ProductImage[]; name: string }) {
  const [open, setOpen] = useState<number | null>(null);

  if (images.length === 0) {
    return (
      <div className="aspect-4/5 bg-paper">
        <ImagePlaceholder label={name} />
      </div>
    );
  }

  const span = (i: number) => (i >= 2 ? "lg:col-span-2" : images.length === 1 ? "lg:col-span-6" : "lg:col-span-3");

  return (
    <>
      <div
        role="group"
        aria-label={`Fotos de ${name}`}
        className="flex snap-x snap-mandatory gap-2 overflow-x-auto lg:grid lg:grid-cols-6 lg:snap-none lg:overflow-visible"
      >
        {images.map((img, i) => (
          <button
            type="button"
            key={img.url}
            onClick={() => setOpen(i)}
            aria-label={`Ampliar: ${altText(img, name, i, images.length)}`}
            className={`relative aspect-4/5 shrink-0 cursor-zoom-in snap-center bg-paper lg:w-auto lg:shrink ${images.length === 1 ? "w-full" : "w-[88%]"} ${span(i)}`}
          >
            <Image
              src={img.url}
              alt={altText(img, name, i, images.length)}
              fill
              priority={i === 0}
              fetchPriority={i === 0 ? "high" : undefined}
              sizes={i < 2 ? "(min-width: 1280px) 400px, (min-width: 1024px) 33vw, 88vw" : "(min-width: 1024px) 260px, 88vw"}
              className="object-cover"
            />
          </button>
        ))}
      </div>
      {open !== null && <Viewer images={images} name={name} start={open} onClose={() => setOpen(null)} />}
    </>
  );
}

/**
 * Visor a pantalla completa: flechas, teclado (← → Esc) y deslizar para cambiar de foto.
 * Un toque (o clic) amplía la foto en el punto tocado; con el mouse se recorre moviéndolo y con el dedo arrastrando.
 * En el celular también funciona el gesto de pellizcar del navegador.
 */
function Viewer({ images, name, start, onClose }: { images: ProductImage[]; name: string; start: number; onClose: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const drag = useRef<{ x: number; y: number; ox: number; oy: number; moved: boolean } | null>(null);
  const [i, setI] = useState(start);
  const [zoom, setZoom] = useState<{ x: number; y: number } | null>(null);
  const total = images.length;

  useEffect(() => {
    const d = dialog.current;
    const root = document.documentElement;
    const overflow = root.style.overflow;
    root.style.overflow = "hidden";
    d?.showModal();
    return () => {
      root.style.overflow = overflow;
      if (d?.open) d.close();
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
      onClose={onClose}
      onKeyDown={(e) => {
        if (e.key === "ArrowRight" && total > 1) go(1);
        if (e.key === "ArrowLeft" && total > 1) go(-1);
      }}
      aria-label={`Fotos de ${name}`}
      className="fixed inset-0 m-0 h-dvh max-h-none w-screen max-w-none bg-white p-0 backdrop:bg-ink/80"
    >
      <div
        className={`relative h-full w-full select-none overflow-hidden ${zoom ? "cursor-zoom-out" : "cursor-zoom-in"}`}
        style={{ touchAction: zoom ? "none" : "pinch-zoom" }}
        onPointerDown={onPointerDown}
        onPointerMove={onPointerMove}
        onPointerUp={onPointerUp}
        onPointerCancel={() => {
          drag.current = null;
        }}
      >
        <Image
          key={img.url}
          src={img.url}
          alt={altText(img, name, i, total)}
          fill
          sizes="200vw"
          draggable={false}
          className="object-contain transition-transform duration-200 ease-out motion-reduce:transition-none"
          style={zoom ? { transform: `scale(${ZOOM})`, transformOrigin: `${zoom.x}% ${zoom.y}%` } : undefined}
        />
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
