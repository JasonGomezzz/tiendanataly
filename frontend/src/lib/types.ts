export type Brand = { nombre: string; slug: string };

/** Marcas internas que no se muestran en la tienda: productos sin marca (ropa de baño) o con la marca por confirmar. */
const MARCAS_OCULTAS = new Set(["sin-marca", "por-confirmar"]);
export const marcaVisible = (m: Brand): string | null => (MARCAS_OCULTAS.has(m.slug) ? null : m.nombre);
export type Category = { nombre: string; slug: string };
export type Publico = "mujer" | "hombre" | "unisex";

export type ProductCard = {
  slug: string;
  nombre: string;
  marca: Brand;
  categoria: Category;
  publico: Publico;
  linea: string;
  tipo_venta: "stock_local" | "por_encargo";
  precio_venta_pen: string;
  oferta_cantidad: number | null;
  oferta_precio: string | null;
  imagen_principal: string | null;
  stock: number;
  ultimas_unidades: boolean;
  agotado: boolean;
};

export type Variant = {
  id: number;
  sku: string;
  nombre: string;
  atributo: "unico" | "color" | "fragancia" | "talla";
  disponible: number;
  agotado: boolean;
};

export type ProductImage = { url: string; alt: string; orden: number };

export type ProductDetail = ProductCard & {
  descripcion: string;
  detalles: string;
  imagenes: ProductImage[];
  variantes: Variant[];
  puntaje_promedio: number | null;
};

export type Paginated<T> = { count: number; next: string | null; previous: string | null; results: T[] };

export type BankAccount = { id: number; banco: string; etiqueta: string; numero: string; cci: string; titular: string };

export type StoreInfo = {
  nombre_tienda: string;
  whatsapp: string;
  /** Usuario de Instagram, sin @ (vacío = no se muestra). */
  instagram?: string;
  aviso_legal: string;
  costo_envio_default: string;
  pct_adelanto: string;
  minutos_reserva: number;
  yape_numero: string;
  yape_titular: string;
  plin_numero: string;
  plin_titular: string;
  payments_provider: "manual_yape_plin" | "culqi";
  culqi_public_key: string;
  cuentas: BankAccount[];
  punto_recojo_nombre: string;
  punto_recojo_direccion: string;
  mapa_embed_key: string;
  direcciones_google: boolean;
  retencion?: Retencion;
  /** false si Django no puede mandar el correo de confirmación: /cuenta no ofrece el registro con contraseña. */
  registro_con_correo?: boolean;
  /** «Continuar con Google» activo en Django (GOOGLE_OAUTH_CLIENT_ID). El botón además necesita NEXT_PUBLIC_GOOGLE_CLIENT_ID. */
  acceso_google?: boolean;
};

/** Días que se guarda cada dato antes de la limpieza diaria (RETENCION_* del backend). */
export type Retencion = {
  carritos_dias: number;
  outbox_dias: number;
  eventos_pago_dias: number;
  comprobantes_rechazados_dias: number;
  pedidos_sin_pago_dias: number;
};

export type Zone = {
  id: number;
  nombre: string;
  metodo: "delivery_lima" | "recojo" | "courier_provincia";
  costo: string;
  courier: string;
  instrucciones: string;
};

export type ShippingMethod = "delivery_lima" | "recojo" | "courier_provincia";

export type ShippingOption = {
  tarifa_id: number;
  metodo: ShippingMethod;
  nombre: string;
  courier: string;
  costo: string;
  gratis: boolean;
  gratis_desde: string | null;
  plazo_dias: number | null;
  instrucciones: string;
  /** La clienta paga el envío al recoger en la agencia: la tienda no lo cobra, pero no es gratis. */
  pago_en_destino?: boolean;
};

export type ShippingQuote = {
  destino: { codigo: string; departamento: string; provincia: string; distrito: string } | null;
  opciones: ShippingOption[];
  envio_disponible: boolean;
  peso_kg: string;
  peso_estimado: boolean;
  mensaje: string;
};

export type CartLine = {
  id: number;
  variante_id: number;
  producto_slug: string;
  nombre: string;
  variante: string;
  sku: string;
  imagen: string | null;
  precio_unitario: string;
  cantidad: number;
  subtotal: string;
  disponible: number;
  ok: boolean;
  oferta: { cantidad: number; precio: string } | null;
};

export type Cart = { items: CartLine[]; count: number; subtotal: string; descuento: string; total: string };

export type OrderState = "PENDIENTE_PAGO" | "PAGADO" | "COMPRADO" | "EN_CAMINO" | "EN_LIMA" | "ENTREGADO" | "CANCELADO" | "EXPIRADO";

export type Order = {
  numero: number;
  token: string;
  estado: OrderState;
  tipo_venta: "stock_local" | "por_encargo";
  subtotal_pen: string;
  descuento_pen: string;
  envio_pen: string;
  total_pen: string;
  adelanto_pen: string;
  saldo_pen: string;
  monto_a_cobrar: string;
  por_pagar: string;
  metodo_entrega: string;
  envio?: { nombre: string; courier: string; plazo_dias: number | null; pago_en_destino?: boolean };
  expira_en: string | null;
  creado_en: string;
  items: { nombre_snapshot: string; sku_snapshot: string; precio_unitario: string; cantidad: number; producto_slug: string; producto_nombre: string }[];
  historial: { estado_nuevo: OrderState; creado_en: string }[];
  pagos: { metodo: string; monto: string; estado: string; es_adelanto: boolean; creado_en: string }[];
  whatsapp?: { text: string; url: string | null };
  /** Id opaco del pedido para Google Analytics (no es el token ni el número). */
  ref_analitica: string;
};
