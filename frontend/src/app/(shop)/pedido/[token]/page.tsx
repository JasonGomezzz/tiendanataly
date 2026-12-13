import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { TrackOrder } from "@/components/AnalyticsEvents";
import { MapaRecojo } from "@/components/MapaRecojo";
import { OrderLive } from "@/components/OrderClient";
import { PayMethods } from "@/components/PayMethods";
import { getOrder, getStore } from "@/lib/api";
import { STATE_LABEL, deliveryTime, money, whatsappLink } from "@/lib/format";
import type { OrderState } from "@/lib/types";

export const metadata: Metadata = { title: "Tu pedido", robots: { index: false, follow: false } };

const STEPS: OrderState[] = ["PENDIENTE_PAGO", "PAGADO", "COMPRADO", "EN_CAMINO", "EN_LIMA", "ENTREGADO"];

export default async function OrderPage({ params }: { params: Promise<{ token: string }> }) {
  const { token } = await params;
  const [order, store] = await Promise.all([getOrder(token), getStore()]);
  if (!order) notFound();

  const preorder = order.tipo_venta === "por_encargo";
  const steps = preorder ? STEPS : STEPS.filter((s) => s !== "COMPRADO" && s !== "EN_CAMINO");
  const currentIndex = steps.indexOf(order.estado);
  const closed = order.estado === "CANCELADO" || order.estado === "EXPIRADO";
  const inReview = order.pagos.some((p) => p.estado === "en_revision");
  const rejected = order.pagos.some((p) => p.estado === "rechazado") && !inReview;
  const waText = `Hola, te escribo por mi pedido #${order.numero}.`;
  const wa = order.whatsapp?.url ?? whatsappLink(store?.whatsapp, waText);
  const due = Number(order.por_pagar);
  const paidDeposit = preorder && order.estado !== "PENDIENTE_PAGO" && due > 0;
  const canPay = due > 0 && !inReview && !closed;

  return (
    <div className="mx-auto max-w-3xl px-4 py-12 sm:px-8">
      <OrderLive active={order.estado === "PENDIENTE_PAGO" || order.estado === "PAGADO"} />
      <TrackOrder order={order} />
      <p className="text-[11px] font-medium uppercase tracking-[0.22em] text-rose-text">Pedido #{order.numero}</p>
      <h1 className="mt-2 font-serif text-4xl sm:text-5xl">
        {closed ? STATE_LABEL[order.estado] : order.estado === "PENDIENTE_PAGO" ? "Falta tu pago" : paidDeposit ? "Falta pagar tu saldo" : "¡Gracias por tu compra!"}
      </h1>

      {!closed && (
        <ol className="mt-8 grid gap-2 text-xs uppercase tracking-wider" style={{ gridTemplateColumns: `repeat(${steps.length}, minmax(0, 1fr))` }} aria-label="Estado del pedido">
          {steps.map((s, i) => (
            <li key={s} aria-current={i === currentIndex ? "step" : undefined} className={`border-t-2 pt-2 ${i <= currentIndex ? "border-ink text-ink" : "border-stone/50 text-umber"}`}>
              {STATE_LABEL[s]}
            </li>
          ))}
        </ol>
      )}

      {order.estado === "EXPIRADO" && (
        <p className="mt-6 border border-stone/50 bg-paper p-4 text-sm">La reserva de tus productos venció. Si ya pagaste, escríbenos por WhatsApp con tu captura y lo resolvemos.</p>
      )}

      {canPay && (
        <section className="mt-10 border border-ink p-6" aria-labelledby="pagar">
          <h2 id="pagar" className="font-serif text-2xl">{paidDeposit ? "Paga tu saldo de" : "Paga"} {money(order.por_pagar)}</h2>
          {rejected && <p role="alert" className="mt-3 text-sm text-rose-text">Tu comprobante anterior no pudo verificarse. Sube uno nuevo o escríbenos.</p>}
          {preorder && !paidDeposit && <p className="mt-3 text-sm text-umber">Este pedido es por encargo: hoy pagas el adelanto. El saldo de {money(order.saldo_pen)} se paga cuando llegue a Lima.</p>}
          {order.expira_en && !preorder && order.estado === "PENDIENTE_PAGO" && <p className="mt-3 text-xs text-umber">Tus productos están reservados hasta las {new Date(order.expira_en).toLocaleTimeString("es-PE", { hour: "2-digit", minute: "2-digit", hour12: false, timeZone: "America/Lima" })} (hora de Lima). Sube tu captura antes.</p>}
          {store && <PayMethods token={order.token} store={store} amount={order.por_pagar} whatsappUrl={wa} />}
        </section>
      )}

      {inReview && (
        <div role="status" className="mt-8 border border-stone/50 bg-blush p-4 text-sm">
          <p>Recibimos tu comprobante. Lo estamos verificando y te avisaremos por WhatsApp.</p>
          {wa && (
            <>
              <p className="mt-2 text-umber">Para confirmarlo más rápido, envíanos el resumen de tu pedido por WhatsApp y adjunta tu captura en el chat.</p>
              <a href={wa} target="_blank" rel="noopener noreferrer" className="mt-4 inline-flex min-h-12 items-center justify-center bg-ink px-6 text-xs font-medium uppercase tracking-[0.2em] text-white hover:bg-umber-dark">Enviar mi pedido por WhatsApp</a>
            </>
          )}
        </div>
      )}

      {order.metodo_entrega === "recojo" && !closed && <div className="mt-10"><MapaRecojo store={store} /></div>}

      <section className="mt-10" aria-labelledby="detalle">
        <h2 id="detalle" className="font-serif text-2xl">Detalle</h2>
        <ul className="mt-4 divide-y divide-stone/30 text-sm">
          {order.items.map((i) => (
            <li key={i.sku_snapshot} className="flex justify-between py-3"><span>{i.cantidad} × {i.nombre_snapshot}</span><span>{money(Number(i.precio_unitario) * i.cantidad)}</span></li>
          ))}
        </ul>
        <dl className="mt-4 space-y-1 text-sm">
          {Number(order.descuento_pen) > 0 && <div className="flex justify-between text-rose-text"><dt>Oferta aplicada</dt><dd>− {money(order.descuento_pen)}</dd></div>}
          <div className="flex justify-between"><dt>Envío{order.envio?.nombre ? ` (${order.envio.nombre})` : ""}</dt><dd>{order.envio?.pago_en_destino ? "Lo pagas al recoger" : Number(order.envio_pen) === 0 ? "Gratis" : money(order.envio_pen)}</dd></div>
          {order.envio?.plazo_dias != null && order.metodo_entrega !== "recojo" && !preorder && <p className="text-xs text-umber">{deliveryTime(order.envio.plazo_dias)} desde que confirmamos tu pago.</p>}
          <div className="flex justify-between text-base font-medium"><dt>Total</dt><dd>{money(order.total_pen)}</dd></div>
        </dl>
      </section>

      <div className="mt-10 flex flex-col gap-3 sm:flex-row">
        {wa && <a href={wa} target="_blank" rel="noopener noreferrer" className="inline-flex min-h-12 items-center justify-center border border-ink px-6 text-xs font-medium uppercase tracking-[0.2em] hover:bg-ink hover:text-white">Escribir por WhatsApp</a>}
        <Link href="/tienda" className="inline-flex min-h-12 items-center justify-center px-6 text-xs uppercase tracking-[0.2em] text-umber underline underline-offset-4">Seguir comprando</Link>
      </div>
      <p className="mt-6 text-xs text-umber">Guarda este enlace: es tu seguimiento del pedido.</p>
    </div>
  );
}
