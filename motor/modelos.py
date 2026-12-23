"""Tipos de datos compartidos por los lectores y el motor."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, time


@dataclass
class Cliente:
    codigo: str
    nombre: str
    lat: float | None
    lng: float | None
    calle: str = ""
    altura: str = ""
    localidad: str = ""
    subcanal: str = ""
    ruta_venta: str = ""
    ruta_distribucion: str = ""
    ventanas: list = field(default_factory=list)  # [(inicio_s, fin_s)] de "Horario Ent."
    nota_horario: str = ""  # texto de "Horario Ent." que no es un horario ("LLAMAR 15 MIN ANTES")
    razon_social: str = ""


@dataclass
class LineaPedido:
    fecha: date
    cliente: str
    pallets: float
    bultos: int
    pedido: str
    kg_por_bulto: float

    @property
    def kg(self) -> float:
        return self.bultos * self.kg_por_bulto


@dataclass
class PedidoCliente:
    """Todo lo que hay que entregarle a un cliente, sumando sus pedidos."""
    cliente: str
    pallets: float = 0.0
    bultos: int = 0
    kg: float = 0.0
    pedidos: set[str] = field(default_factory=set)
    fecha_mas_vieja: date | None = None


@dataclass
class Camion:
    patente: str
    pallets: float
    kg: float
    disponible: bool
    propio: bool = True
    balanceo: str = ""
    id_chess: str = ""
    zona: str = ""
    zona_backup: str = ""
    observaciones: str = ""


@dataclass
class VentanaCliente:
    """Horarios y tipo que trae la sección "ABM Clientes" de la planilla de flota."""
    cliente: str
    apertura: time | None = None
    cierre: time | None = None
    apertura2: time | None = None
    cierre2: time | None = None
    tipo: str = ""
    tiempo_atencion_min: float | None = None


@dataclass
class Articulo:
    codigo: str
    descripcion: str
    unidades_por_bulto: float | None
    hl_por_bulto: float | None
    bultos_por_pallet: float | None
    kg_por_bulto: float | None
    anulado: bool = False


@dataclass
class ZonaCamion:
    fecha: date
    patente: str
    zonas: list[str]
    chofer: str = ""
    observaciones: str = ""
    disponible: bool = True
