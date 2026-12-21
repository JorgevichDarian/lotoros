"""Prueba del grafo de OSRM: tiempos y distancias desde el depósito.

Usa solo puntos públicos (centros de localidades), nunca clientes reales.
Falla si alguna localidad no es alcanzable o da un valor absurdo.
"""
import json
import sys
import urllib.request
from pathlib import Path

LOCALIDADES = {
    "Neuquén centro": (-68.0591, -38.9516),
    "Plottier": (-68.2333, -38.9667),
    "Senillosa": (-68.4333, -39.0167),
    "Centenario": (-68.1333, -38.8333),
    "Cipolletti": (-67.9833, -38.9333),
    "Cinco Saltos": (-68.0667, -38.8167),
    "Barda del Medio": (-68.1589, -38.7253),
    "Villa Manzano": (-68.2167, -38.6833),
    "San Patricio del Chañar": (-68.2667, -38.6167),
}


def main(base: str) -> int:
    region = json.loads((Path(__file__).parent.parent / "config" / "region.json").read_text())
    dep = region["deposito"]
    puntos = [(dep["lng"], dep["lat"])] + list(LOCALIDADES.values())
    coords = ";".join(f"{lng},{lat}" for lng, lat in puntos)
    url = f"{base}/table/v1/driving/{coords}?sources=0&annotations=duration,distance"
    with urllib.request.urlopen(url, timeout=30) as r:
        data = json.load(r)
    if data.get("code") != "Ok":
        print("OSRM respondió:", data)
        return 1
    errores = 0
    print(f"{'Destino':26} {'min':>6} {'km':>7}")
    for nombre, dur, dist in zip(LOCALIDADES, data["durations"][0][1:], data["distances"][0][1:]):
        if dur is None or dist is None or not (60 <= dur <= 2 * 3600) or dist > 120_000:
            errores += 1
            print(f"{nombre:26} ERROR (dur={dur}, dist={dist})")
            continue
        print(f"{nombre:26} {dur / 60:6.1f} {dist / 1000:7.1f}")
    return 1 if errores else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "http://localhost:5000"))
