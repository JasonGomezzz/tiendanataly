import type { Metadata } from "next";
import { LegalPage } from "@/components/Legal";
import { returnPolicy } from "@/lib/seo";

/** La misma política que referencian los productos por su @id, declarada en su propia página. */
const jsonLd = { "@context": "https://schema.org", ...returnPolicy };

export const metadata: Metadata = { title: "Cambios y devoluciones" };

export default function Returns() {
  return (
    <LegalPage title="Cambios y devoluciones">
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(jsonLd).replace(/</g, "\\u003c") }} />
      <section>
        <h2>Cuándo puedes pedir un cambio</h2>
        <ul>
          <li>Si el producto llegó con una falla de fábrica o distinto a lo que compraste.</li>
          <li>Dentro de los <strong>[7] días calendario</strong> desde que recibes tu pedido (plazo por confirmar).</li>
          <li>Sin uso, con sus etiquetas y empaque originales.</li>
        </ul>
      </section>
      <section>
        <h2>Fragancias y cuidado corporal</h2>
        <p>Por higiene, las fragancias y cremas solo tienen cambio si llegaron dañadas o derramadas y se reportan con fotos al recibirlas.</p>
      </section>
      <section>
        <h2>Ropa interior y ropa de baño</h2>
        <p>Por higiene, la ropa interior (bóxers, tangas, panties y medias en pack abierto) y la ropa de baño (bikinis y enterizos) no tienen cambios ni devoluciones.</p>
        <p>Si te llega con una falla de fábrica o no es lo que pediste, sí lo atendemos: esa garantía te corresponde por ley (Código de Protección y Defensa del Consumidor, Ley 29571). Escríbenos con fotos apenas la recibas.</p>
      </section>
      <section>
        <h2>Pedidos por encargo</h2>
        <p>El adelanto confirma el encargo. Si cancelas antes de que compremos el producto, devolvemos el adelanto descontando comisiones de pago. Una vez comprado, el adelanto no es reembolsable salvo falla del producto.</p>
      </section>
      <section>
        <h2>Cómo solicitarlo</h2>
        <p>Escríbenos por WhatsApp con tu número de pedido y fotos del producto. Te responderemos con los pasos a seguir. También puedes usar el Libro de reclamaciones.</p>
      </section>
    </LegalPage>
  );
}
