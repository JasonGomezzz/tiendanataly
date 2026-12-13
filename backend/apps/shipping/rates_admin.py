"""Tarifas de envío en el panel /admin: validación, importar y exportar CSV (el tarifario del courier).

Toda la autorización vive en las vistas (apps/shipping/admin_api.py); aquí solo se valida y se escribe.
"""
import csv
import io
import re
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.db.models.functions import Lower
from rest_framework import serializers

from apps.orders.models import Order

from . import ubigeo as ubigeos
from .models import ShippingRate

M = ShippingRate.Metodo

# Columnas del CSV, en orden. «lugar» solo se exporta para leer el código con su nombre; al importar se ignora.
COLUMNS = [
    "id", "alcance", "lugar", "metodo", "courier", "nombre", "costo_base", "incluye_kg", "costo_kg_adicional",
    "plazo_dias", "gratis_desde", "activa", "instrucciones",
]
REQUIRED = {"alcance", "metodo", "nombre", "costo_base"}
CSV_TO_FIELD = {
    "alcance": "alcance", "metodo": "metodo", "courier": "courier", "nombre": "nombre", "costo_base": "costo",
    "incluye_kg": "peso_base_kg", "costo_kg_adicional": "costo_kg_adicional", "plazo_dias": "plazo_dias",
    "gratis_desde": "envio_gratis_desde", "activa": "activa", "instrucciones": "instrucciones",
}
FIELD_TO_CSV = {v: k for k, v in CSV_TO_FIELD.items()}
MAX_BYTES = 1024 * 1024
MAX_ROWS = 5000
METODOS = {
    "delivery_lima": M.DELIVERY_LIMA, "delivery": M.DELIVERY_LIMA, "delivery en lima": M.DELIVERY_LIMA,
    "recojo": M.RECOJO, "recojo en punto": M.RECOJO,
    "courier_provincia": M.COURIER_PROVINCIA, "courier": M.COURIER_PROVINCIA, "courier a provincias": M.COURIER_PROVINCIA,
}
SI = {"", "si", "sí", "s", "true", "1", "x", "yes", "activa", "activo"}
NO = {"no", "n", "false", "0", "inactiva", "inactivo"}


def clean_alcance(value):
    """Quita espacios y recupera el cero inicial que Excel borra («4» → «04», «40101» → «040101»)."""
    value = re.sub(r"\s", "", str(value or ""))
    if value.isdigit() and len(value) in (1, 3, 5):
        value = value.zfill(len(value) + 1)
    return value


class RateSerializer(serializers.ModelSerializer):
    alcance = serializers.CharField(max_length=8, required=False, allow_blank=True, default="")
    alcance_nombre = serializers.SerializerMethodField()
    usada = serializers.SerializerMethodField()

    class Meta:
        model = ShippingRate
        fields = (
            "id", "nombre", "metodo", "alcance", "alcance_nombre", "courier", "costo", "peso_base_kg", "costo_kg_adicional",
            "plazo_dias", "envio_gratis_desde", "instrucciones", "cobertura", "activa", "orden", "usada", "pago_en_destino",
        )
        extra_kwargs = {
            "costo": {"min_value": 0, "max_value": 10000},
            "peso_base_kg": {"min_value": 0, "max_value": 1000},
            "costo_kg_adicional": {"min_value": 0, "max_value": 10000},
            "envio_gratis_desde": {"min_value": 0, "max_value": 100000},
            "plazo_dias": {"max_value": 90},
        }

    def get_alcance_nombre(self, obj):
        names = self.context.setdefault("_nombres", ubigeos.prefix_names()) if isinstance(self.context, dict) else None
        return ubigeos.prefix_name(obj.alcance, names) or "Código no encontrado"

    def get_usada(self, obj):
        used = self.context.get("usadas")
        return obj.pk in used if used is not None else Order.objects.filter(zona_envio=obj).exists()

    def validate_nombre(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError("Escribe el nombre que verá la clienta.")
        return value

    def validate_courier(self, value):
        return value.strip()

    def validate_alcance(self, value):
        value = clean_alcance(value)
        if not re.fullmatch(r"(\d{2}|\d{4}|\d{6})?", value):
            raise serializers.ValidationError("Usa un ubigeo de 2 dígitos (departamento), 4 (provincia) o 6 (distrito), o déjalo vacío para todo el Perú.")
        if ubigeos.loaded() and not ubigeos.prefix_exists(value):
            raise serializers.ValidationError(f"No existe un departamento, provincia o distrito con el código {value}.")
        return value

    def validate(self, attrs):
        current = self.instance
        metodo = attrs.get("metodo", getattr(current, "metodo", None))
        alcance = attrs.get("alcance", getattr(current, "alcance", ""))
        if metodo == M.RECOJO and alcance:
            raise serializers.ValidationError({"alcance": "El recojo no depende del destino: deja el alcance vacío."})
        if self.context.get("check_duplicates", True):
            activa = attrs.get("activa", getattr(current, "activa", True))
            courier = attrs.get("courier", getattr(current, "courier", ""))
            if activa and metodo != M.RECOJO:
                other = duplicates(metodo, alcance, courier).exclude(pk=getattr(current, "pk", None)).first()
                if other:
                    raise serializers.ValidationError(
                        {"alcance": f"Ya hay una tarifa activa para ese destino, método y courier («{other.nombre}»). Edítala o desactívala."}
                    )
        return attrs


def duplicates(metodo, alcance, courier):
    return ShippingRate.objects.annotate(c=Lower("courier")).filter(activa=True, metodo=metodo, alcance=alcance, c=(courier or "").strip().lower())


def used_ids():
    return set(Order.objects.exclude(zona_envio=None).values_list("zona_envio_id", flat=True).distinct())


# --- Exportar -------------------------------------------------------------------------

def _safe(value):
    """Evita que Excel interprete un texto como fórmula al abrir el CSV."""
    text = "" if value is None else str(value)
    return f"'{text}" if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


def export_csv(rates):
    out = io.StringIO()
    out.write("﻿")  # BOM: Excel abre bien las tildes
    writer = csv.writer(out, lineterminator="\r\n")
    writer.writerow(COLUMNS)
    names = ubigeos.prefix_names()
    for r in rates:
        writer.writerow([
            r.pk, r.alcance, ubigeos.prefix_name(r.alcance, names) or "", r.metodo, _safe(r.courier), _safe(r.nombre), r.costo, r.peso_base_kg,
            r.costo_kg_adicional, "" if r.plazo_dias is None else r.plazo_dias, "" if r.envio_gratis_desde is None else r.envio_gratis_desde,
            "si" if r.activa else "no", _safe(r.instrucciones),
        ])
    return out.getvalue()


# --- Importar -------------------------------------------------------------------------

class CsvImportError(Exception):
    def __init__(self, errors):
        super().__init__("; ".join(errors))
        self.errors = errors


def _decode(raw):
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise CsvImportError(["No pudimos leer el archivo. Guárdalo como «CSV UTF-8» y vuelve a subirlo."])


def _number(value):
    text = str(value or "").replace("S/", "").replace(" ", "").strip()
    if not text:
        return None
    if "," in text and "." in text:
        text = text.replace(",", "")
    text = text.replace(",", ".")
    try:
        return Decimal(text)
    except InvalidOperation:
        return text  # el serializer lo marca como inválido


def _text(value):
    text = str(value or "").strip()
    return text[1:] if text.startswith("'") else text


def parse_rows(raw):
    """Lee el CSV y devuelve [(n.º de fila, {campo: valor}), …] o lanza CsvImportError con todos los errores."""
    if len(raw) > MAX_BYTES:
        raise CsvImportError(["El archivo pesa más de 1 MB."])
    text = _decode(raw)
    first = text.splitlines()[0] if text.strip() else ""
    delimiter = ";" if first.count(";") > first.count(",") else ","
    reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)
    header = [(h or "").strip().lower() for h in (reader.fieldnames or [])]
    reader.fieldnames = header
    missing = sorted(REQUIRED - set(header))
    unknown = [h for h in header if h and h not in COLUMNS]
    errors = []
    if missing:
        errors.append(f"Faltan columnas: {', '.join(missing)}.")
    if unknown:
        errors.append(f"Columnas que no reconocemos: {', '.join(unknown)}. Usa: {', '.join(COLUMNS)}.")
    if errors:
        raise CsvImportError(errors)

    rows = []
    for n, row in enumerate(reader, start=2):
        if not any((v or "").strip() for k, v in row.items() if k):
            continue  # fila vacía
        if len(rows) >= MAX_ROWS:
            raise CsvImportError([f"El archivo tiene más de {MAX_ROWS} filas."])
        data, row_errors = {}, []
        metodo = _text(row.get("metodo")).lower()
        data["metodo"] = METODOS.get(metodo, metodo)
        data["alcance"] = clean_alcance(row.get("alcance"))
        data["nombre"] = _text(row.get("nombre"))
        for col in ("courier", "instrucciones"):
            if col in header:
                data[CSV_TO_FIELD[col]] = _text(row.get(col))
        for col in ("costo_base", "incluye_kg", "costo_kg_adicional", "gratis_desde"):
            if col in header:
                value = _number(row.get(col))
                if value is None and col != "gratis_desde":
                    if col == "costo_base":
                        row_errors.append("costo_base: escribe el costo (0 si es gratis).")
                    continue
                data[CSV_TO_FIELD[col]] = value
        if "plazo_dias" in header:
            plazo = _text(row.get("plazo_dias"))
            data["plazo_dias"] = int(plazo) if plazo.isdigit() else (None if not plazo else plazo)
        if "activa" in header:
            activa = _text(row.get("activa")).lower()
            if activa in SI:
                data["activa"] = True
            elif activa in NO:
                data["activa"] = False
            else:
                row_errors.append("activa: escribe «si» o «no».")
        row_id = _text(row.get("id")) if "id" in header else ""
        if row_id and not row_id.isdigit():
            row_errors.append("id: debe ser un número (o vacío para una tarifa nueva).")
        rows.append((n, int(row_id) if row_id.isdigit() else None, data, row_errors))
    if not rows:
        raise CsvImportError(["El archivo no tiene tarifas."])
    return rows


def _key(data):
    if data.get("metodo") == M.RECOJO:
        return (M.RECOJO, "", "", data.get("nombre", "").lower())
    return (data.get("metodo"), data.get("alcance", ""), data.get("courier", "").lower(), "")


def _flatten(n, errors):
    out = []
    for field, messages in errors.items():
        column = FIELD_TO_CSV.get(field, field)
        for message in messages if isinstance(messages, list) else [messages]:
            out.append(f"Fila {n}, {column}: {message}" if column != "non_field_errors" else f"Fila {n}: {message}")
    return out


@transaction.atomic
def import_rates(raw):
    """Crea o actualiza tarifas desde el CSV. Todo o nada: si una fila tiene errores, no se guarda ninguna.

    Cada fila actualiza la tarifa de su `id`; sin id, la que tenga el mismo destino, método y courier
    (en recojo, el mismo nombre); si no existe, se crea.
    """
    rows = parse_rows(raw)
    errors, plan, seen, seen_ids = [], [], {}, {}
    for n, row_id, data, row_errors in rows:
        errors += [f"Fila {n}, {e}" for e in row_errors]
        instance = None
        if row_id:
            instance = ShippingRate.objects.filter(pk=row_id).first()
            if instance is None:
                errors.append(f"Fila {n}, id: no existe la tarifa {row_id}. Déjalo vacío para crear una nueva.")
                continue
        else:
            qs = ShippingRate.objects.filter(metodo=data.get("metodo"))
            if data.get("metodo") == M.RECOJO:
                qs = qs.filter(nombre__iexact=data.get("nombre", ""))
            else:
                qs = qs.annotate(c=Lower("courier")).filter(alcance=data.get("alcance", ""), c=data.get("courier", "").lower())
            instance = qs.order_by("-activa", "id").first()
        if instance is not None:
            if instance.pk in seen_ids:
                errors.append(f"Fila {n}: cambia la misma tarifa que la fila {seen_ids[instance.pk]}.")
            seen_ids[instance.pk] = n
        key = _key({**({"metodo": instance.metodo, "alcance": instance.alcance, "courier": instance.courier, "nombre": instance.nombre} if instance else {}), **data})
        if key in seen:
            errors.append(f"Fila {n}: repite el destino, método y courier de la fila {seen[key]}.")
        seen[key] = n
        s = RateSerializer(instance, data=data, partial=instance is not None, context={"check_duplicates": False})
        if not s.is_valid():
            errors += _flatten(n, s.errors)
            continue
        plan.append((n, s))
    if errors:
        raise CsvImportError(errors)

    created = updated = 0
    for _, s in plan:
        is_new = s.instance is None
        s.save()
        created += is_new
        updated += not is_new
    # Una edición por id podría chocar con otra tarifa activa que no venía en el archivo.
    for n, s in plan:
        rate = s.instance
        if rate.activa and rate.metodo != M.RECOJO and duplicates(rate.metodo, rate.alcance, rate.courier).exclude(pk=rate.pk).exists():
            errors.append(f"Fila {n}: ya hay otra tarifa activa con el mismo destino, método y courier. Desactiva una de las dos.")
    if errors:
        raise CsvImportError(errors)
    return {"creadas": created, "actualizadas": updated}
