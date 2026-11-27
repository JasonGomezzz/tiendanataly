import type { Metadata } from "next";
import { LegalPage } from "@/components/Legal";

export const metadata: Metadata = { title: "Política de privacidad" };

export default function Privacy() {
  return (
    <LegalPage title="Política de privacidad">
      <section>
        <h2>Responsable del tratamiento</h2>
        <p>La tienda (titular: <strong>[nombre completo de la titular]</strong>, persona natural) trata tus datos personales conforme a la Ley N.° 29733, Ley de Protección de Datos Personales, y su reglamento.</p>
      </section>
      <section>
        <h2>Qué datos recogemos</h2>
        <ul>
          <li>Nombre, teléfono y, opcionalmente, correo electrónico.</li>
          <li>Dirección de entrega (solo si tu pedido se envía).</li>
          <li>Comprobantes de pago que tú subes (capturas de Yape o Plin, o constancias de transferencia).</li>
        </ul>
        <p>No recogemos más datos de los necesarios. No aceptamos pagos con tarjeta, así que nunca te pedimos ni recibimos datos de tu tarjeta.</p>
      </section>
      <section>
        <h2>Para qué los usamos</h2>
        <ul>
          <li>Gestionar tu pedido, la entrega y la atención posventa.</li>
          <li>Avisarte por WhatsApp sobre el estado de tu pedido.</li>
          <li>Enviarte novedades, solo si lo aceptaste expresamente (puedes retirarlo cuando quieras).</li>
        </ul>
      </section>
      <section>
        <h2>Servicios de terceros</h2>
        <p>El mapa del punto de recojo y las sugerencias de dirección las ofrece Google. Si usas las sugerencias, lo que escribes en el campo de dirección se envía a Google para completarlo; si prefieres no hacerlo, puedes escribir tu dirección completa a mano sin elegir ninguna sugerencia. No compartimos tus datos con Google para publicidad.</p>
      </section>
      <section id="cookies" className="scroll-mt-6">
        <h2>Cookies y analítica</h2>
        <p>Usamos pocas cookies y otros datos guardados en tu navegador. Las necesarias hacen funcionar la tienda y no requieren tu permiso; la analítica solo se activa si la aceptas en el aviso de cookies.</p>
        <p className="mt-3 font-medium text-ink">Necesarias (siempre activas)</p>
        <ul>
          <li><strong>cart_token</strong>: recuerda tu bolsa. Dura 30 días.</li>
          <li><strong>sessionid</strong>: mantiene tu sesión si ingresas a tu cuenta. Dura hasta 14 días o hasta que cierres sesión.</li>
          <li><strong>csrftoken</strong>: protege los formularios contra envíos falsos. Dura 1 año.</li>
          <li><strong>mf_consent</strong>: guarda tu elección sobre las cookies (sin datos tuyos). Dura 6 meses; luego te volvemos a preguntar.</li>
          <li><strong>mf_origen</strong> (almacenamiento de la pestaña, no es cookie): de qué enlace o web llegaste (por ejemplo, Instagram) y la primera página que viste. Se borra al cerrar la pestaña. Si haces un pedido, se guarda con él solo para saber qué canales nos traen ventas; nunca lo compartimos con terceros.</li>
        </ul>
        <p className="mt-3 font-medium text-ink">Analítica (solo si la aceptas)</p>
        <ul>
          <li><strong>_ga</strong> y <strong>_ga_…</strong>: Google Analytics 4, para contar visitas y saber qué páginas y productos interesan más, de forma estadística. Duran 13 meses.</li>
          <li><strong>mf_ga_compras</strong> (almacenamiento del navegador): evita contar dos veces la misma compra en Analytics. Guarda solo códigos internos de pedido, que no permiten ver el pedido.</li>
        </ul>
        <p>A Google Analytics le enviamos las páginas que visitas (sin códigos de seguimiento de pedidos ni lo que escribes en formularios o en el buscador), los productos que ves o añades a la bolsa y el monto de tus compras con un código interno que no te identifica. <strong>Nunca</strong> le enviamos tu nombre, teléfono, correo, DNI ni dirección. Google, como encargado, recibe tu dirección IP para calcular una ubicación aproximada (ciudad) y procesa los datos en servidores fuera del Perú (flujo transfronterizo). Desactivamos las funciones de publicidad y personalización de anuncios de Google. Mientras no aceptes, no se carga ningún código de Google Analytics.</p>
        <p>Puedes aceptar, rechazar o cambiar tu elección en cualquier momento desde <strong>«Preferencias de cookies»</strong>, al pie de cada página. Si retiras tu consentimiento, dejamos de enviar datos y borramos las cookies de Google Analytics de tu navegador. También puedes borrar las cookies desde la configuración de tu navegador.</p>
      </section>
      <section>
        <h2>Tus derechos</h2>
        <p>Puedes acceder, rectificar, cancelar u oponerte al tratamiento de tus datos. Desde tu cuenta puedes eliminar tus datos personales; tus pedidos se conservan de forma anónima por obligaciones contables. También puedes escribirnos por WhatsApp.</p>
      </section>
      <section>
        <h2>Seguridad y conservación</h2>
        <p>Protegemos tus datos con medidas técnicas y de acceso restringido. Los conservamos mientras sean necesarios para las finalidades indicadas y las obligaciones legales.</p>
      </section>
    </LegalPage>
  );
}
