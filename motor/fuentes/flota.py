"""Lector de "Disponibilidad Flota - Logistica Total - AAAA.MM.DD.xlsx".

La planilla tiene varias secciones en la misma hoja. Se buscan por su encabezado:
- la tabla de camiones (fila que contiene "Patente" y "Capacidad en Paletas");
- "ABM Clientes" (fila que contiene "Cod. Cliente" y "Hora Apertura").
"""
from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from ..modelos import Camion, VentanaCliente
from .texto import clave, hora, numero

Fila = Sequence[object]


def _buscar_encabezado(filas: list[Fila], obligatorias: tuple[str, ...], desde: int = 0) -> tuple[int, dict[str, int]] | None:
    for i in range(desde, len(filas)):
        celdas = {clave(c): j for j, c in enumerate(filas[i]) if c not in (None, "")}
        if all(o in celdas for o in obligatorias):
            return i, celdas
    return None


def _celda(fila: Fila, col: int | None):
    if col is None or col >= len(fila):
        return None
    v = fila[col]
    return v.strip() if isinstance(v, str) else v


def leer_camiones(filas: list[Fila]) -> list[Camion]:
    enc = _buscar_encabezado(filas, ("patente", "capacidad en paletas"))
    if enc is None:
        raise ValueError("No encontré la tabla de camiones (falta la fila con 'Patente' y 'Capacidad en Paletas')")
    inicio, cols = enc
    camiones: list[Camion] = []
    for fila in filas[inicio + 1:]:
        patente = _celda(fila, cols.get("patente"))
        if not patente:
            break  # fin de la tabla
        pallets = numero(_celda(fila, cols.get("capacidad en paletas")))
        if pallets is None:
            continue
        estado = clave(_celda(fila, cols.get("status")) or "")
        camiones.append(Camion(
            patente=str(patente).upper().replace(" ", ""),
            pallets=pallets,
            kg=numero(_celda(fila, cols.get("carga util en kg"))) or 0.0,
            disponible=estado == "disponible",
            propio=clave(_celda(fila, cols.get("propio/3ero")) or "propio") == "propio",
            balanceo=str(_celda(fila, cols.get("prioridad balanceo")) or ""),
            id_chess=str(_celda(fila, cols.get("id chess")) or ""),
            zona=str(_celda(fila, cols.get("zona")) or ""),
            zona_backup=str(_celda(fila, cols.get("zona backup")) or ""),
            observaciones=str(_celda(fila, cols.get("observaciones")) or ""),
        ))
    return camiones


def leer_ventanas(filas: list[Fila]) -> dict[str, VentanaCliente]:
    enc = _buscar_encabezado(filas, ("cod. cliente", "hora apertura"))
    if enc is None:
        return {}
    inicio, cols = enc
    ventanas: dict[str, VentanaCliente] = {}
    for fila in filas[inicio + 1:]:
        cod = _celda(fila, cols.get("cod. cliente"))
        if not cod:
            break
        cod = str(int(cod)) if isinstance(cod, float) and cod.is_integer() else str(cod)
        ventanas[cod] = VentanaCliente(
            cliente=cod,
            apertura=hora(_celda(fila, cols.get("hora apertura"))),
            cierre=hora(_celda(fila, cols.get("hora cierre"))),
            apertura2=hora(_celda(fila, cols.get("hora apertura 2"))),
            cierre2=hora(_celda(fila, cols.get("hora cierre 2"))),
            tipo=str(_celda(fila, cols.get("tipo de cliente")) or ""),
            tiempo_atencion_min=numero(_celda(fila, cols.get("tiempo de atencion"))),
        )
    return ventanas


def filas_de_xlsx(ruta: str | Path) -> list[list[object]]:
    from openpyxl import load_workbook

    libro = load_workbook(ruta, data_only=True, read_only=True)
    hoja = libro.worksheets[0]
    return [list(f) for f in hoja.iter_rows(values_only=True)]


def leer(ruta: str | Path) -> tuple[list[Camion], dict[str, VentanaCliente]]:
    filas = filas_de_xlsx(ruta)
    return leer_camiones(filas), leer_ventanas(filas)
