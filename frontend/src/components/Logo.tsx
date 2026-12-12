/** Nombre de la marca en texto, junto al monograma (frontend/public/brand/monograma-640.png). */
export function Logo({ name }: { name: string }) {
  const [first, ...rest] = name.split(" ");
  return (
    <span className="inline-flex flex-col items-center leading-none" aria-label={name}>
      {/* En celular, letra y espaciado menores: «NATALY» no cabe a 360–375 px junto a Buscar y Bolsa. */}
      <span className="font-serif text-[22px] font-semibold uppercase tracking-[0.1em] sm:text-4xl sm:tracking-[0.18em]">{first}</span>
      {/* El espacio no se ve (es un hijo flex), pero hace que el texto visible sea «Nataly Import» y coincida con el
          nombre del enlace para quien navega por voz (WCAG 2.5.3). */}
      {rest.length > 0 && " "}
      {rest.length > 0 && <span className="mt-1 text-[9px] font-medium uppercase tracking-[0.5em] text-umber sm:text-[10px]">{rest.join(" ")}</span>}
    </span>
  );
}
