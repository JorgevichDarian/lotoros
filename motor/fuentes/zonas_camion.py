"""Lector de la planilla "LoToROS - Zonas por camión"."""
from __future__ import annotations

from collections.abc import Sequence
from datetime import date

from ..modelos import ZonaCamion
from .texto import clave, fecha


def leer(filas: Sequence[Sequence[object]], dia: date) -> list[ZonaCamion]:
    """Devuelve las asignaciones del día pedido. Las zonas vienen separadas por ';'."""
    encabezado = [clave(c) for c in filas[0]]
    for obligatoria in ("fecha", "patente", "zonas"):
        if obligatoria not in encabezado:
            raise ValueError(f"Falta la columna '{obligatoria}' en Zonas por camión")
    i = {n: encabezado.index(n) for n in encabezado}
    resultado: list[ZonaCamion] = []
    for fila in filas[1:]:
        def v(n: str):
            j = i.get(n)
            return fila[j] if j is not None and j < len(fila) else ""

        if fecha(v("fecha")) != dia:
            continue
        patente = str(v("patente") or "").strip().upper().replace(" ", "")
        if not patente:
            continue
        zonas = [z.strip() for z in str(v("zonas") or "").split(";") if z.strip()]
        disp = clave(v("disponibilidad") or "disponible")
        resultado.append(ZonaCamion(
            fecha=dia,
            patente=patente,
            zonas=zonas,
            chofer=str(v("chofer") or "").strip(),
            observaciones=str(v("observaciones") or "").strip(),
            disponible=disp in ("", "disponible"),
        ))
    return resultado
