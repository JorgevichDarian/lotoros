"""Matrices de tiempos y distancias: OSRM por calle, o línea recta para pruebas."""
from __future__ import annotations

import requests

from .geo import haversine_m


def osrm(base: str, puntos: list[tuple[float, float]]) -> tuple[list[list[int]], list[list[int]]]:
    """puntos = [(lat, lng)]. Devuelve (segundos, metros) enteros."""
    coords = ";".join(f"{lng:.6f},{lat:.6f}" for lat, lng in puntos)
    r = requests.get(f"{base}/table/v1/driving/{coords}", params={"annotations": "duration,distance"}, timeout=300)
    r.raise_for_status()
    data = r.json()
    if data.get("code") != "Ok":
        raise RuntimeError(f"OSRM: {data.get('code')} {data.get('message', '')}")
    n = len(puntos)
    dur = [[int(round(data["durations"][i][j] or 10**6)) for j in range(n)] for i in range(n)]
    dist = [[int(round(data["distances"][i][j] or 10**7)) for j in range(n)] for i in range(n)]
    return dur, dist


def linea_recta(puntos: list[tuple[float, float]], kmh: float = 30.0, factor: float = 1.35) -> tuple[list[list[int]], list[list[int]]]:
    """Aproximación sin OSRM: distancia en línea recta × factor, a velocidad constante."""
    dist = [[int(haversine_m(a[0], a[1], b[0], b[1]) * factor) for b in puntos] for a in puntos]
    dur = [[int(d / (kmh / 3.6)) for d in fila] for fila in dist]
    return dur, dist
