"use client";

import Image from "next/image";
import { useCallback, useEffect, useRef, useState } from "react";
import type { ProductImage } from "@/lib/types";
import { ImagePlaceholder } from "./ui";

/**
 * Galería de la página de producto: carrusel de una foto grande a la vez.
 * Flechas a los lados (solo si hay más de una foto), puntos abajo, teclado (← →) y deslizar con el dedo
 * (scroll-snap nativo). La primera foto se carga con prioridad alta; las demás, cuando se acercan.
 */
export function Gallery({ images, name }: { images: ProductImage[]; name: string }) {
  const track = useRef<HTMLDivElement>(null);
  const [current, setCurrent] = useState(0);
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
            <Image
              src={img.url}
              alt={img.alt || (total > 1 ? `${name}, foto ${i + 1} de ${total}` : name)}
              fill
              priority={i === 0}
              fetchPriority={i === 0 ? "high" : undefined}
              sizes="(min-width: 1024px) 640px, 100vw"
              className="object-cover"
            />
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
          <div className="mt-3 flex items-center justify-center gap-2" role="tablist" aria-label="Elegir foto">
            {images.map((img, i) => (
              <button
                key={img.url}
                type="button"
                role="tab"
                aria-selected={i === current}
                aria-label={`Ver foto ${i + 1}`}
                onClick={() => goTo(i)}
                className={`h-2 rounded-full transition-all ${i === current ? "w-6 bg-ink" : "w-2 bg-ink/25 hover:bg-ink/45"}`}
              />
            ))}
          </div>
        </>
      )}
    </div>
  );
}
