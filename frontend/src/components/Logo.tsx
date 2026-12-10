/** Nombre de la marca en texto, junto al logo oficial (frontend/public/brand/logo.png). */
export function Logo({ name }: { name: string }) {
  const [first, ...rest] = name.split(" ");
  return (
    <span className="inline-flex flex-col items-center leading-none" aria-label={name}>
      <span className="font-serif text-2xl font-semibold uppercase tracking-[0.18em] sm:text-4xl">{first}</span>
      {/* El espacio no se ve (es un hijo flex), pero hace que el texto visible sea «Marle Fashion» y coincida con el
          nombre del enlace para quien navega por voz (WCAG 2.5.3). */}
      {rest.length > 0 && " "}
      {rest.length > 0 && <span className="mt-1 text-[9px] font-medium uppercase tracking-[0.5em] text-umber sm:text-[10px]">{rest.join(" ")}</span>}
    </span>
  );
}
