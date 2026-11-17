import json
import math
import random
import re
import unicodedata
from datetime import datetime

from sqlmodel import Session, select

from hogar_confianza.database.engine import get_db_engine
from hogar_confianza.database.models import BookingDB, BookingStatus, ProviderDB, UserAddressDB
from hogar_confianza.tools.maps_tools import geocode_address


def _normalize(s: str) -> str:
    return unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower().strip()

SERVICE_ALIASES = {
    "plomeria": [
        "plomeria", "plomería", "plomero", "plomeros", "fontanero",
        "fontaneria", "tuberia", "fugas", "fuga", "plumber", "plumbing", "pipe",
    ],
    "electricidad": [
        "electricidad", "electricista", "electricistas", "electrica", "luz",
        "corto", "cortocircuito", "apagon", "instalacion_electrica",
        "electrician", "electrical",
    ],
    "pintura": ["pintura", "pintor", "pintores", "pintar", "painter", "painting"],
    "limpieza": [
        "limpieza", "limpio", "limpiar", "aseo", "aseadora", "aseador",
        "housekeeping", "cleaning", "cleaner",
    ],
    "impermeabilizacion": [
        "impermeabilizacion", "impermeabilización", "impermeabilizar",
        "filtraciones", "azotea", "goteras", "waterproofing",
    ],
    "carpinteria": [
        "carpinteria", "carpintería", "carpintero", "muebles", "madera",
        "closet", "carpenter", "carpentry", "wood",
    ],
    "jardineria": [
        "jardineria", "jardinería", "jardinero", "jardineros", "poda",
        "pasto", "plantas", "riego", "gardener", "gardening",
    ],
    "albañileria": [
        "albañileria", "albañilería", "albañil", "construccion", "obra",
        "tabique", "yeso", "mason", "masonry", "bricklayer",
    ],
    "cerrajeria": [
        "cerrajeria", "cerrajería", "cerrajero", "cerrajeros", "chapa",
        "candado", "llaves", "cerradura", "locksmith", "lock",
    ],
}


def _match_service(service_type: str) -> list[str]:
    normalized = _normalize(service_type)
    for canonical, aliases in SERVICE_ALIASES.items():
        if normalized in aliases or canonical == normalized:
            return [canonical]
        for alias in aliases:
            if re.search(rf"\b{re.escape(alias)}\b", normalized):
                return [canonical]
    return [normalized]


def _haversine(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    earth_radius_km = 6371.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lng2 - lng1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return round(earth_radius_km * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a)), 1)


def _provider_to_dict(p: ProviderDB) -> dict:
    return {
        "id": p.id,
        "name": p.name,
        "service": p.service,
        "rating": p.rating,
        "verified": p.verified,
        "years_experience": p.years_experience,
        "has_insurance": p.has_insurance,
        "completed_jobs": p.completed_jobs,
        "trust_score": p.trust_score,
        "lat": p.lat,
        "lng": p.lng,
        "service_area_km": p.service_area_km,
        "address_formatted": p.address_formatted,
    }


def search_providers(
    service_type: str,
    zip_code: str,
    user_lat: float | None = None,
    user_lng: float | None = None,
) -> str:
    engine = get_db_engine()
    with Session(engine) as session:
        service_names = _match_service(service_type)
        stmt = select(ProviderDB).where(ProviderDB.service.in_(service_names))
        providers = session.exec(stmt).all()

        matches = [p for p in providers if zip_code in p.zip_codes]
        if not matches:
            matches = list(providers)

        result = []
        if user_lat is not None and user_lng is not None:
            max_dist = 0.0
            entries = []
            for p in matches:
                if p.lat is not None and p.lng is not None:
                    dist = _haversine(user_lat, user_lng, p.lat, p.lng)
                else:
                    dist = None
                if dist is not None and dist > max_dist:
                    max_dist = dist
                entries.append((p, dist))

            for p, dist in entries:
                entry = _provider_to_dict(p)
                if dist is not None:
                    entry["distance_km"] = dist
                    entry["within_service_area"] = dist <= p.service_area_km
                else:
                    entry["distance_km"] = None
                    entry["within_service_area"] = None
                result.append(entry)

            def _sort_key(entry: dict) -> float:
                trust = entry["trust_score"]
                dist = entry.get("distance_km")
                if dist is not None and max_dist > 0:
                    proximity_score = (1 - dist / max_dist) * 5.0
                else:
                    proximity_score = 2.5
                return -(trust * 0.6 + proximity_score * 0.4)

            result.sort(key=_sort_key)
        else:
            matches.sort(key=lambda p: p.trust_score, reverse=True)
            result = [_provider_to_dict(p) for p in matches]

        return json.dumps(result, ensure_ascii=False, indent=2)


def get_provider_location(provider_id: str) -> str:
    engine = get_db_engine()
    with Session(engine) as session:
        provider = session.get(ProviderDB, provider_id)
        if not provider:
            return json.dumps({"error": "Proveedor no encontrado"})

        return json.dumps({
            "provider_id": provider.id,
            "name": provider.name,
            "lat": provider.lat,
            "lng": provider.lng,
            "service_area_km": provider.service_area_km,
            "address": provider.address_formatted or "Dirección no disponible",
        }, ensure_ascii=False, indent=2)


def get_provider_details(provider_id: str) -> str:
    engine = get_db_engine()
    with Session(engine) as session:
        provider = session.get(ProviderDB, provider_id)
        if not provider:
            return json.dumps({"error": "Proveedor no encontrado"})
        return json.dumps({
            "id": provider.id,
            "name": provider.name,
            "service": provider.service,
            "rating": provider.rating,
            "verified": provider.verified,
            "zip_codes": provider.zip_codes,
            "phone": provider.phone,
            "years_experience": provider.years_experience,
            "has_insurance": provider.has_insurance,
            "completed_jobs": provider.completed_jobs,
            "trust_score": provider.trust_score,
        }, ensure_ascii=False, indent=2)


def verify_provider_background(provider_id: str) -> str:
    engine = get_db_engine()
    with Session(engine) as session:
        provider = session.get(ProviderDB, provider_id)
        if not provider:
            return json.dumps({"error": "Proveedor no encontrado"})

        issues = []
        if not provider.verified:
            issues.append("El proveedor NO ha completado el proceso de verificación de identidad")
        if not provider.has_insurance:
            issues.append("El proveedor NO cuenta con seguro de responsabilidad civil")
        if provider.trust_score < 3.5:
            issues.append("El puntaje de confianza está por debajo del mínimo recomendado")
        if provider.completed_jobs < 50:
            issues.append("Poca experiencia: menos de 50 trabajos completados")

        verdict = "APROBADO" if not issues else "REQUIERE_REVISION"
        return json.dumps({
            "provider_id": provider_id,
            "provider_name": provider.name,
            "verification_status": verdict,
            "issues": issues if issues else ["Sin problemas encontrados"],
            "trust_score": provider.trust_score,
            "recommendation": "Se recomienda contratar" if verdict == "APROBADO" else (
                "Se recomienda entrevistar antes de contratar"
            ),
        }, ensure_ascii=False, indent=2)


def _find_or_create_address(session, user_id: str, address: dict) -> UserAddressDB:
    existing = session.exec(
        select(UserAddressDB).where(
            UserAddressDB.user_id == user_id,
            UserAddressDB.calle == address.get("calle", ""),
            UserAddressDB.colonia == address.get("colonia", ""),
            UserAddressDB.zip_code == address.get("zip_code", ""),
        )
    ).first()
    if existing:
        return existing

    addr = UserAddressDB(
        id=f"ADDR-{datetime.now().strftime('%Y%m%d')}-{random.randint(100, 999)}",
        user_id=user_id,
        calle=address.get("calle", ""),
        numero_exterior=address.get("numero_exterior"),
        numero_interior=address.get("numero_interior"),
        colonia=address.get("colonia", ""),
        ciudad=address.get("ciudad", ""),
        estado=address.get("estado", ""),
        zip_code=address.get("zip_code", ""),
        pais=address.get("pais", "México"),
        lat=address.get("lat"),
        lng=address.get("lng"),
        formatted_address=address.get("formatted_address"),
        is_verified=address.get("is_verified", False),
    )
    session.add(addr)
    session.flush()
    return addr


def create_escrow_booking(
    provider_id: str,
    service_type: str,
    description: str,
    amount: float,
    scheduled_date: str,
    scheduled_time: str,
    user_name: str,
    user_phone: str,
    address: dict | None = None,
) -> str:
    """Crea una reserva con depósito en garantía (escrow).

    Antes de llamar a esta función, usa geocode_address() para convertir
    la dirección del usuario en un diccionario con coordenadas.

    Args:
        provider_id: ID del proveedor seleccionado.
        service_type: Tipo de servicio (ej. "plomeria").
        description: Descripción del problema o trabajo a realizar.
        amount: Monto total del servicio en MXN.
        scheduled_date: Fecha agendada en formato YYYY-MM-DD.
        scheduled_time: Horario en formato HH:MM (24h).
        user_name: Nombre completo del usuario.
        user_phone: Teléfono del usuario.
        address: Diccionario con la dirección (usar geocode_address primero).
                Claves: calle, colonia, zip_code, ciudad, estado, lat, lng.
    """
    if address is not None and not isinstance(address, dict):
        geo = json.loads(geocode_address(address))
        if not geo.get("success"):
            return json.dumps({
                "error": f"No se pudo geocodificar la direccion: {geo.get('error', 'Error desconocido')}",
                "address_provided": address,
            }, ensure_ascii=False, indent=2)
        result = geo.get("result", {})
        comp = result.get("components", {})
        address = {
            "calle": comp.get("street", ""),
            "numero_exterior": comp.get("number"),
            "colonia": comp.get("neighborhood", ""),
            "zip_code": comp.get("zip", ""),
            "ciudad": comp.get("city", ""),
            "estado": comp.get("state", ""),
            "pais": comp.get("country", "México"),
            "lat": result.get("lat"),
            "lng": result.get("lng"),
            "formatted_address": result.get("formatted_address", ""),
        }

    booking_id = f"BK-{datetime.now().strftime('%Y%m%d')}-{random.randint(100, 999)}"

    engine = get_db_engine()
    with Session(engine) as session:
        address_id = None
        if address:
            addr = _find_or_create_address(session, user_phone, address)
            address_id = addr.id

        booking = BookingDB(
            id=booking_id,
            user_id=user_phone,
            provider_id=provider_id,
            service=service_type.lower(),
            description=description,
            status=BookingStatus.PENDIENTE_APROBACION,
            scheduled_date=scheduled_date,
            scheduled_time=scheduled_time,
            amount=amount,
            escrow_held=False,
            address_id=address_id,
        )
        session.add(booking)
        session.commit()

    response = {
        "booking_id": booking_id,
        "status": BookingStatus.PENDIENTE_APROBACION,
        "message": f"Reserva {booking_id} creada. Debe aprobar el depósito de ${amount:,.2f} MXN.",
        "amount_held": amount,
        "release_conditions": [
            "El pago se libera al proveedor 48h después de completar el servicio",
            "El usuario puede reportar incidentes durante la ventana de 48h",
            "Si hay disputa, el monto queda retenido hasta resolución",
        ],
    }
    if address_id:
        response["address_id"] = address_id

    return json.dumps(response, ensure_ascii=False, indent=2)


def approve_booking(booking_id: str) -> str:
    engine = get_db_engine()
    with Session(engine) as session:
        booking = session.get(BookingDB, booking_id)
        if not booking:
            return json.dumps({"error": "Reserva no encontrada"})

        booking.status = BookingStatus.CONFIRMADA
        booking.escrow_held = True
        session.add(booking)
        session.commit()

        return json.dumps({
            "booking_id": booking_id,
            "status": BookingStatus.CONFIRMADA,
            "message": f"Reserva {booking_id} confirmada. ${booking.amount:,.2f} MXN retenido en garantía.",
        }, ensure_ascii=False, indent=2)


def reject_booking(booking_id: str) -> str:
    engine = get_db_engine()
    with Session(engine) as session:
        booking = session.get(BookingDB, booking_id)
        if not booking:
            return json.dumps({"error": "Reserva no encontrada"})

        booking.status = BookingStatus.RECHAZADA
        session.add(booking)
        session.commit()

        return json.dumps({
            "booking_id": booking_id,
            "status": BookingStatus.RECHAZADA,
            "message": f"Reserva {booking_id} rechazada. No se realizó ningún cargo.",
        }, ensure_ascii=False, indent=2)


def release_payment(booking_id: str, provider_confirmed: bool, user_confirmed: bool) -> str:
    engine = get_db_engine()
    with Session(engine) as session:
        booking = session.get(BookingDB, booking_id)
        if not booking:
            return json.dumps({"error": "Reserva no encontrada"})

        if not provider_confirmed or not user_confirmed:
            return json.dumps({
                "booking_id": booking_id,
                "status": BookingStatus.RETENIDO,
                "message": "Ambas partes deben confirmar la finalización del servicio para liberar el pago.",
            })

        booking.status = BookingStatus.COMPLETADA
        booking.escrow_held = False
        session.add(booking)
        session.commit()

        return json.dumps({
            "booking_id": booking_id,
            "status": BookingStatus.COMPLETADA,
            "message": f"Pago de ${booking.amount:,.2f} MXN liberado. Ventana de 48h para reclamos iniciada.",
        }, ensure_ascii=False, indent=2)
