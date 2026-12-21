"""Zonas de frecuencia del My Maps (capa "Frecuencia"): solo avisan, no filtran.

El nombre de cada zona trae los días de entrega, por ejemplo "LU-JU", "MA-VI" o
"MI-VI Entregas especiales". Una zona sin días en el nombre ("Centro NQN") no genera aviso.
"""
from __future__ import annotations

import re
from datetime import date

from .fuentes.kml import Zona, zona_de

DIAS = ["LU", "MA", "MI", "JU", "VI", "SA", "DO"]


def dias_de(nombre: str) -> set[str]:
    return {d for d in re.findall(r"\b(LU|MA|MI|JU|VI|SA|DO)\b", nombre.upper())}


def marcar(rutas: dict, capa: list[Zona] | None, dia: date) -> int:
    """Agrega a cada parada de rutas_dict() "frecuencia" y "fuera_de_frecuencia".
    Devuelve cuántas paradas ruteadas quedaron fuera de su día."""
    if not capa:
        return 0
    hoy = DIAS[dia.weekday()]
    fuera = 0
    paradas = [(p, True) for v in rutas.get("viajes", []) for p in v["paradas"]]
    paradas += [(p, False) for p in rutas.get("sin_rutear", [])]
    for p, ruteada in paradas:
        nombre = zona_de(capa, p["lat"], p["lng"]) or ""
        dias = dias_de(nombre)
        p["frecuencia"] = nombre
        p["fuera_de_frecuencia"] = bool(dias) and hoy not in dias
        fuera += ruteada and p["fuera_de_frecuencia"]
    return fuera
