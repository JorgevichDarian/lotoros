"""Una corrida completa del ruteo a partir de las fuentes ya leídas."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from . import armar, matriz
from .modelos import Camion, Cliente, PedidoCliente, VentanaCliente
from .ruteo import Opciones, Resultado, asignar_zonas, dividir_grandes, resolver


@dataclass
class Corrida:
    resultado: Resultado
    pedidos_clientes: int
    pedidos_pallets: float
    flota_pallets: float
    segunda_vuelta: bool
    matriz: str
    avisos: list[str] = field(default_factory=list)


def correr(pedidos: dict[str, PedidoCliente], clientes: dict[str, Cliente], camiones: list[Camion],
           ventanas: dict[str, VentanaCliente], fecha: date, osrm: str | None = None,
           modo: str = "todos", segundos: int = 60, zonas=None) -> Corrida:
    """zonas: lista de kml.Zona (capa "Zonas de reparto"); sin ellas, bloques de ~2 km."""
    sv = armar.necesita_segunda_vuelta(pedidos, camiones)
    paradas, av2 = armar.paradas_del_dia(pedidos, clientes, ventanas, {}, zona_de=armar.zona_por_poligonos(zonas) if zonas else armar.zona_por_bloques())
    vehiculos = armar.vehiculos_del_dia(camiones, fecha, {}, sv)
    paradas = dividir_grandes(paradas, vehiculos)
    reg = armar.region()["deposito"]
    dep = (reg["lat"], reg["lng"])
    pts = [dep] + [(p.lat, p.lng) for p in paradas]
    dur, dist = matriz.osrm(osrm, pts) if osrm else matriz.linea_recta(pts)
    permitidos, av3 = asignar_zonas(paradas, vehiculos, dep)
    r = armar.reglas()
    op = Opciones(modo=modo, segundos_busqueda=segundos,
                  penalidad_cruce_rio_s=r["penalidad_cruce_rio_seg"],
                  tiempo_en_ruta_ideal_s=r["tiempo_en_ruta_ideal_min"] * 60,
                  recarga_ocupacion_min=r.get("recarga", {}).get("ocupacion_ideal", 0.6))
    res = resolver(paradas, vehiculos, dep, dur, dist, permitidos, op)
    return Corrida(res, len(pedidos), sum(p.pallets for p in pedidos.values()),
                   sum(c.pallets for c in camiones if c.disponible), sv,
                   "OSRM" if osrm else "línea recta", av2 + av3)
