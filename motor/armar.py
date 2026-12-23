"""Arma el problema de ruteo del día a partir de las fuentes ya leídas."""
from __future__ import annotations

import re

import json
from datetime import date
from pathlib import Path

from .geo import lado_del_rio
from .modelos import Camion, Cliente, PedidoCliente, VentanaCliente
from .ruteo import Parada, Vehiculo

RAIZ = Path(__file__).parent.parent
DIAS = ["lun", "mar", "mie", "jue", "vie", "sab", "dom"]


def reglas() -> dict:
    return json.loads((RAIZ / "config" / "reglas.json").read_text())


def region() -> dict:
    return json.loads((RAIZ / "config" / "region.json").read_text())


def _seg(hhmm: str) -> int:
    h, m = hhmm.split(":")
    return int(h) * 3600 + int(m) * 60


def es_supermercado(razon_social: str, cadenas: list[str]) -> bool:
    """Supermercado según la razón social (lista en reglas.json). Se busca como palabra
    completa: "ABC" no marca "ABCD"."""
    texto = " " + re.sub(r"[^A-Z0-9]+", " ", (razon_social or "").upper()) + " "
    return any(" " + re.sub(r"[^A-Z0-9]+", " ", c.upper()).strip() + " " in texto for c in cadenas)


def _tipo(cliente: Cliente, ventana: VentanaCliente | None, equivalencias: dict[str, str],
          cadenas: list[str] | None = None) -> str:
    if cadenas and es_supermercado(cliente.razon_social, cadenas):
        return "supermercado"
    crudo = (ventana.tipo if ventana and ventana.tipo else cliente.subcanal or "").strip().upper()
    return equivalencias.get(crudo, "")


def ventana_de_trabajo(lista: list[tuple[int, int]], desde: int = 6 * 3600, hasta: int = 18 * 3600) -> tuple[int, int] | None:
    """Ventana que usa el solver: une las ventanas del cliente que caen en el horario de reparto.
    "09:30 a 14:00; 18:00 a 22:00" → 09:30-14:00 (la de la noche no se puede cumplir).
    Si hay un corte en el medio ("09 a 12; 15 a 18") se toma 09-18 y la llegada se controla
    después contra cada ventana."""
    utiles = [(a, b) for a, b in lista if b > desde and a < hasta]
    if not utiles:
        return None
    return min(a for a, _ in utiles), max(b for _, b in utiles)


def lado_por_zona(zona: str | None) -> str | None:
    """El nombre de la zona de My Maps dice la provincia mejor que la línea aproximada del río
    (que, por ejemplo, ponía Santa Genoveva del lado de Cipolletti)."""
    base = (zona or "").split("·")[0].lower()
    if base.startswith(("neuquen", "neuquén", "plottier", "senillosa", "centenario", "vista alegre", "chañar",
                        "san patricio", "añelo")):
        return "neuquen"
    if base.startswith(("cipolletti", "cipoletti", "cinco saltos", "barda y cordero", "villa manzano", "cordero", "fernandez oro", "fernández oro", "allen", "barda del medio")):
        return "rionegro"
    return None


def paradas_del_dia(pedidos: dict[str, PedidoCliente], clientes: dict[str, Cliente],
                    ventanas: dict[str, VentanaCliente], demoras: dict[str, float],
                    zona_de=None) -> tuple[list[Parada], list[str]]:
    r = reglas()
    rio = r["rio_neuquen"]
    equivalencias = {k.upper(): v for k, v in r.get("tipos_cliente", {}).items()}
    paradas: list[Parada] = []
    avisos: list[str] = []
    for cod, ped in sorted(pedidos.items()):
        c = clientes.get(cod)
        if c is None:
            avisos.append(f"cliente {cod}: tiene pedido pero no está en la planilla de clientes")
            continue
        if c.lat is None or c.lng is None:
            avisos.append(f"cliente {cod}: tiene pedido pero no tiene coordenadas")
            continue
        v = ventanas.get(cod)
        ventana = None
        lista: list[tuple[int, int]] = []
        if v and v.apertura and v.cierre:
            # la sección "ABM Clientes" de la planilla de flota manda sobre la planilla de clientes
            seg = lambda t: t.hour * 3600 + t.minute * 60  # noqa: E731
            lista = [(seg(v.apertura), seg(v.cierre))]
            if v.apertura2 and v.cierre2:
                lista.append((seg(v.apertura2), seg(v.cierre2)))
        elif c.ventanas:
            lista = [tuple(x) for x in c.ventanas]
        ventana = ventana_de_trabajo(lista)
        servicio = (v.tiempo_atencion_min if v and v.tiempo_atencion_min else None) or demoras.get(cod) or r["demora_por_defecto_min"]
        paradas.append(Parada(
            id=cod, cliente=cod, lat=c.lat, lng=c.lng, pallets=ped.pallets, kg=ped.kg, bultos=ped.bultos,
            servicio_min=float(servicio), ventana=ventana, ventanas=lista, nota_horario=c.nota_horario, tipo=_tipo(c, v, equivalencias, r.get("supermercados_razon_social", [])),
            zona=(z := zona_de(c.lat, c.lng) if zona_de else None), lado=lado_por_zona(z) or lado_del_rio(c.lat, c.lng, rio),
        ))
    return paradas, avisos


def zona_por_bloques(paso_grados: float = 0.018):
    """Zonas provisorias mientras no estén los polígonos del My Maps: bloques de ~2 km."""
    def zona(lat: float, lng: float) -> str:
        return f"B{int((lat + 90) // paso_grados)}_{int((lng + 180) // paso_grados)}"
    return zona


def zona_por_poligonos(zonas, paso_grados: float = 0.018, sin_zona: str = "Sin zona"):
    """Zona del My Maps que contiene al cliente. Cada zona se parte además en bloques de ~2 km
    ("Zona·Bxx_yy") para poder repartir una zona grande entre varios camiones llenando primero
    los bloques más cercanos. Fuera de los polígonos: "Sin zona·Bxx_yy"."""
    from .fuentes.kml import zona_de
    bloque = zona_por_bloques(paso_grados)

    def zona(lat: float, lng: float) -> str:
        return f"{zona_de(zonas, lat, lng) or sin_zona}·{bloque(lat, lng)}"
    return zona


def vehiculos_del_dia(camiones: list[Camion], dia: date, zonas_por_patente: dict[str, list[str]],
                      segunda_vuelta: bool) -> list[Vehiculo]:
    r = reglas()
    ini, fin = r["salida"][DIAS[dia.weekday()]]
    salida = (_seg(ini), _seg(fin))
    maxc = r["max_clientes_por_capacidad"]
    restr = r["restricciones_camion"]
    vehiculos: list[Vehiculo] = []
    for c in camiones:
        if not c.disponible:
            continue
        tipos = set(restr[c.patente]) if c.patente in restr else None
        if tipos is None and "SUPERMERCADO" in c.zona.upper():
            tipos = {"supermercado"}
        jornada = r["jornada_max_con_segunda_vuelta_min" if segunda_vuelta else "jornada_max_min"] * 60
        v = Vehiculo(
            patente=c.patente, pallets=c.pallets, kg=c.kg,
            max_clientes=int(maxc.get(str(int(c.pallets)), r["max_clientes_por_defecto"])),
            salida=salida, jornada_max_s=jornada, tipos_permitidos=tipos,
            zonas=set(zonas_por_patente.get(c.patente, [])),
        )
        vehiculos.append(v)
        if segunda_vuelta:
            # Darian 23/12: los camiones exclusivos también hacen segundo viaje, solo con supermercados
            maxc2 = int(r.get("recarga", {}).get("max_clientes", 4))
            vehiculos.append(Vehiculo(
                patente=f"{c.patente}-2", pallets=c.pallets, kg=c.kg,
                max_clientes=maxc2 if tipos is None else min(maxc2, v.max_clientes),
                salida=(11 * 3600, 17 * 3600), jornada_max_s=jornada, tipos_permitidos=tipos,
                zonas=v.zonas, vuelta=2, principal=c.patente,
            ))
    return vehiculos


def necesita_segunda_vuelta(pedidos: dict[str, PedidoCliente], camiones: list[Camion]) -> bool:
    cap = sum(c.pallets for c in camiones if c.disponible)
    total = sum(p.pallets for p in pedidos.values())
    return cap > 0 and total > reglas()["segunda_vuelta_umbral_ocupacion"] * cap
