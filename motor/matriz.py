"""Matrices de tiempos y distancias: OSRM por calle, o línea recta para pruebas."""
from __future__ import annotations

import requests

from .geo import haversine_m


def osrm(base: str, puntos: list[tuple[float, float]]) -> tuple[list[list[int]], list[list[int]]]:
    """puntos = [(lat, lng)]. Devuelve (segundos, metros) enteros."""
    from urllib.parse import quote
    coords = "polyline(" + quote(polilinea(puntos), safe="") + ")"
    r = requests.get(f"{base}/table/v1/driving/{coords}", params={"annotations": "duration,distance"}, timeout=300)
    r.raise_for_status()
    data = r.json()
    if data.get("code") != "Ok":
        raise RuntimeError(f"OSRM: {data.get('code')} {data.get('message', '')}")
    n = len(puntos)
    # None = OSRM no encontró camino: se usa un valor alto pero que no rompe el horizonte del día.
    # Ojo: 0 es válido (diagonal, puntos repetidos al dividir pedidos grandes).
    def val(x, sin_camino: int) -> int:
        return sin_camino if x is None else int(round(x))
    dur = [[val(data["durations"][i][j], 4 * 3600) for j in range(n)] for i in range(n)]
    dist = [[val(data["distances"][i][j], 200_000) for j in range(n)] for i in range(n)]
    return dur, dist


def linea_recta(puntos: list[tuple[float, float]], kmh: float = 30.0, factor: float = 1.35) -> tuple[list[list[int]], list[list[int]]]:
    """Aproximación sin OSRM: distancia en línea recta × factor, a velocidad constante."""
    dist = [[int(haversine_m(a[0], a[1], b[0], b[1]) * factor) for b in puntos] for a in puntos]
    dur = [[int(d / (kmh / 3.6)) for d in fila] for fila in dist]
    return dur, dist


def polilinea(puntos: list[tuple[float, float]]) -> str:
    """Codifica [(lat, lng)] en el formato polyline de Google (precisión 1e-5), que OSRM acepta
    como polyline(...) y acorta mucho la URL cuando hay cientos de puntos."""
    out, plat, plng = [], 0, 0
    for lat, lng in puntos:
        ilat, ilng = round(lat * 1e5), round(lng * 1e5)
        for d in (ilat - plat, ilng - plng):
            v = ~(d << 1) if d < 0 else d << 1
            while v >= 0x20:
                out.append(chr((0x20 | (v & 0x1F)) + 63))
                v >>= 5
            out.append(chr(v + 63))
        plat, plng = ilat, ilng
    return "".join(out)


def ruta(base: str, puntos: list[tuple[float, float]]) -> tuple[str, int, int]:
    """Recorrido por calles (respeta el sentido de circulación del perfil de auto de OSRM)
    que pasa por los puntos en ese orden. Devuelve (polyline precisión 5, metros, segundos)."""
    from urllib.parse import quote
    coords = "polyline(" + quote(polilinea(puntos), safe="") + ")"
    r = requests.get(f"{base}/route/v1/driving/{coords}", timeout=120,
                     params={"overview": "full", "geometries": "polyline", "steps": "false"})
    r.raise_for_status()
    data = r.json()
    if data.get("code") != "Ok" or not data.get("routes"):
        raise RuntimeError(f"OSRM route: {data.get('code')} {data.get('message', '')}")
    x = data["routes"][0]
    return x["geometry"], int(round(x["distance"])), int(round(x["duration"]))
