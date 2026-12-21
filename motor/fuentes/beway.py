"""Lector del archivo de pedidos BeWay que se exporta de ChessERP.

Formato: una línea por ítem, separada por ';', sin encabezado:
    fecha;cliente;pallets;bultos;pedido;kg_por_bulto
Puede traer pedidos pendientes de días anteriores; se rutean igual.
"""
from __future__ import annotations

from collections.abc import Iterable

from ..modelos import LineaPedido, PedidoCliente
from .texto import fecha, numero

COLUMNAS = ("fecha", "cliente", "pallets", "bultos", "pedido", "kg_por_bulto")


class ErrorBeWay(ValueError):
    pass


def leer_lineas(texto: str) -> tuple[list[LineaPedido], list[str]]:
    """Devuelve las líneas válidas y una lista de avisos por las que se descartan."""
    lineas: list[LineaPedido] = []
    avisos: list[str] = []
    for n, cruda in enumerate(texto.splitlines(), start=1):
        if not cruda.strip():
            continue
        partes = [p.strip() for p in cruda.split(";")]
        if n == 1 and partes[0].lower() == "fecha":
            continue  # encabezado opcional
        if len(partes) < len(COLUMNAS):
            avisos.append(f"línea {n}: tiene {len(partes)} columnas en lugar de {len(COLUMNAS)}")
            continue
        f, cli, pal, bul, ped, kgb = partes[:6]
        f_ok, pal_ok, bul_ok, kgb_ok = fecha(f), numero(pal), numero(bul), numero(kgb)
        if f_ok is None or not cli or pal_ok is None or bul_ok is None:
            avisos.append(f"línea {n}: datos inválidos ({cruda.strip()[:60]})")
            continue
        lineas.append(LineaPedido(f_ok, cli, pal_ok, int(round(bul_ok)), ped, kgb_ok or 0.0))
    if not lineas:
        raise ErrorBeWay("El archivo BeWay no tiene ninguna línea válida")
    return lineas, avisos


def agrupar_por_cliente(lineas: Iterable[LineaPedido]) -> dict[str, PedidoCliente]:
    resultado: dict[str, PedidoCliente] = {}
    for l in lineas:
        p = resultado.setdefault(l.cliente, PedidoCliente(cliente=l.cliente))
        p.pallets += l.pallets
        p.bultos += l.bultos
        p.kg += l.kg
        p.pedidos.add(l.pedido)
        if p.fecha_mas_vieja is None or l.fecha < p.fecha_mas_vieja:
            p.fecha_mas_vieja = l.fecha
    return resultado


def leer(texto: str) -> tuple[dict[str, PedidoCliente], list[str]]:
    lineas, avisos = leer_lineas(texto)
    return agrupar_por_cliente(lineas), avisos
