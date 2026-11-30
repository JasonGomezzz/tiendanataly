import type { Metadata } from "next";
import Link from "next/link";
import { LegalPage } from "@/components/Legal";
import { getStore } from "@/lib/api";
import { whatsappLink } from "@/lib/format";
import type { Retencion } from "@/lib/types";

export const metadata: Metadata = { title: "Política de privacidad" };

// Mismos valores por defecto que RETENCION_* del backend: solo se usan si la API no responde.
const PLAZOS_POR_DEFECTO: Retencion = {
  carritos_dias: 30,
  outbox_dias: 90,
  eventos_pago_dias: 180,
  comprobantes_rechazados_dias: 90,
  pedidos_sin_pago_dias: 180,
};

const dias = (n: number) => `${n} ${n === 1 ? "día" : "días"}`;

export default async function Privacy() {
  const store = await getStore();
  const plazo = { ...PLAZOS_POR_DEFECTO, ...store?.retencion };
  const wa = whatsappLink(store?.whatsapp, "Hola, quiero ejercer mis derechos sobre mis datos personales. Mi número de pedido es: ");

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
          <li>Si entras con Google: el nombre y el correo de tu cuenta de Google (ver «Servicios de terceros»).</li>
        </ul>
        <p>No recogemos más datos de los necesarios. No aceptamos pagos con tarjeta, así que nunca te pedimos ni recibimos datos de tu tarjeta.</p>
      </section>
      <section>
        <h2>Para qué los usamos</h2>
        <ul>
          <li>Gestionar tu pedido, la entrega y la atención posventa.</li>
          <li>Avisarte por WhatsApp sobre el estado de tu pedido.</li>
          <li>Si creas una cuenta: confirmar tu correo y, si la olvidas, ayudarte a recuperar tu contraseña por correo.</li>
          <li>Enviarte novedades, solo si lo aceptaste expresamente (puedes retirarlo cuando quieras).</li>
        </ul>
      </section>
      <section>
        <h2>Servicios de terceros</h2>
        <p>El mapa del punto de recojo y las sugerencias de dirección las ofrece Google. Si usas las sugerencias, lo que escribes en el campo de dirección se envía a Google para completarlo; si prefieres no hacerlo, puedes escribir tu dirección completa a mano sin elegir ninguna sugerencia. No compartimos tus datos con Google para publicidad.</p>
        <p><strong>Continuar con Google</strong> (si la tienda lo ofrece y tú lo eliges): Google nos envía tu nombre, tu correo, si Google ya lo confirmó y un código que identifica tu cuenta de Google. Los usamos solo para crear tu cuenta o dejarte entrar a ella, y para reconocerte la próxima vez. No recibimos tu contraseña de Google, tus contactos ni nada más de tu cuenta, y no le enviamos a Google datos de tus pedidos. Si es tu primera vez, antes de crear la cuenta te pedimos aceptar esta política y los términos. El botón de Google se carga desde los servidores de Google solo en «Mi cuenta»: al mostrarlo, Google recibe tu dirección IP y datos técnicos de tu navegador, y usa sus propias cookies para tu sesión de Google. Si eliminas tu cuenta, también borramos ese código de Google.</p>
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
      <section id="conservacion" className="scroll-mt-6">
        <h2>Cuánto tiempo guardamos tus datos</h2>
        <p>Guardamos cada dato solo mientras hace falta. Todos los días una limpieza automática borra o anonimiza lo que ya venció:</p>
        <ul>
          <li><strong>Tu bolsa</strong>: se borra si pasan {dias(plazo.carritos_dias)} sin que agregues, cambies o quites productos.</li>
          <li><strong>Pedidos que no se pagaron</strong> (vencidos o cancelados sin pago): a los {dias(plazo.pedidos_sin_pago_dias)} sin movimiento borramos tu nombre, teléfono, correo, dirección exacta, referencia, notas y documento. Solo queda, sin nada que te identifique, qué se pidió, el monto y el distrito, para nuestras estadísticas de ventas.</li>
          <li><strong>Comprobantes de pago rechazados</strong>: borramos la imagen a los {dias(plazo.comprobantes_rechazados_dias)} de revisarla; queda solo el registro de que hubo un pago rechazado.</li>
          <li><strong>Pedidos pagados y sus comprobantes aprobados</strong>: los conservamos como respaldo contable de la venta durante el plazo que exigen las normas tributarias y contables: <strong>[plazo por confirmar con el contador]</strong>.</li>
          <li><strong>Tu cuenta</strong>: mientras la tengas. Puedes eliminarla cuando quieras (ver «Tus derechos y cómo pedir el borrado»).</li>
          <li><strong>Tu sesión</strong>: la cookie dura lo indicado en «Cookies y analítica»; las sesiones vencidas se borran del servidor cada día.</li>
          <li><strong>Registros técnicos</strong>: los avisos internos sobre el estado de tu pedido (por ejemplo, para escribirte por WhatsApp) se borran a los {dias(plazo.outbox_dias)} de enviados, y los avisos automáticos de una pasarela de pago, si se usa, a los {dias(plazo.eventos_pago_dias)}.</li>
          <li><strong>Libro de Reclamaciones</strong>: las hojas se conservan durante el plazo que exige la normativa de protección al consumidor.</li>
        </ul>
        <p>Las copias de respaldo de la tienda se renuevan solas: lo que borramos puede seguir en ellas hasta que esas copias venzan, y solo se usan para recuperar la tienda ante una falla.</p>
      </section>
      <section id="derechos" className="scroll-mt-6">
        <h2>Tus derechos y cómo pedir el borrado</h2>
        <p>Puedes acceder a tus datos, rectificarlos, pedir que los borremos (cancelación) u oponerte a su tratamiento.</p>
        <ul>
          <li><strong>Si tienes cuenta</strong>: entra a <Link href="/cuenta" className="underline underline-offset-4 hover:text-ink">Mi cuenta</Link> y usa «Eliminar mi cuenta y mis datos». Borramos al instante tu nombre, teléfono, correo y direcciones guardadas, y cerramos tu cuenta.</li>
          <li>
            <strong>Si compraste sin cuenta, o para cualquier otro derecho</strong>: escríbenos por{" "}
            {wa ? <a href={wa} className="underline underline-offset-4 hover:text-ink">WhatsApp</a> : "WhatsApp"} con tu número de pedido. Para proteger tus datos, te pediremos confirmar que el pedido es tuyo (por ejemplo, escribiéndonos desde el número que usaste al comprar). Te respondemos dentro del plazo que fija la ley.
          </li>
        </ul>
        <p>Los pedidos pagados no se borran porque son respaldo contable, pero del resto de tus datos borramos o anonimizamos lo que ya no haga falta. Si no estás conforme con nuestra respuesta, puedes acudir a la Autoridad Nacional de Protección de Datos Personales del Ministerio de Justicia y Derechos Humanos.</p>
      </section>
      <section>
        <h2>Seguridad</h2>
        <p>Protegemos tus datos con medidas técnicas y de acceso restringido. Los comprobantes que subes se guardan en un almacenamiento privado que solo ve el personal autorizado.</p>
      </section>
    </LegalPage>
  );
}
