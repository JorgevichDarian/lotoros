"""Geometría simple: distancias en línea recta y de qué lado del río cae un punto."""
from __future__ import annotations

import math


def haversine_m(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6_371_000
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def lado_del_rio(lat: float, lng: float, rio: list[list[float]]) -> str:
    """'neuquen' (oeste del río Neuquén) o 'rionegro' (este). Aproximación por una polilínea."""
    puntos = sorted(rio, key=lambda p: -p[1])  # de norte a sur
    if lat >= puntos[0][1]:
        lon_rio = puntos[0][0]
    elif lat <= puntos[-1][1]:
        lon_rio = puntos[-1][0]
    else:
        for (lo1, la1), (lo2, la2) in zip(puntos, puntos[1:]):
            if la2 <= lat <= la1:
                t = (la1 - lat) / (la1 - la2) if la1 != la2 else 0
                lon_rio = lo1 + t * (lo2 - lo1)
                break
    return "neuquen" if lng < lon_rio else "rionegro"
