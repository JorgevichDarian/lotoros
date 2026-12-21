"""Corre el ruteo desde la línea de comandos con archivos locales.

    python -m motor.cli --beway pedidos.txt --clientes clientes.json --flota flota.xlsx \
        --fecha 2026-12-22 [--osrm http://localhost:5000] [--modo todos|ocupacion] [--csv salida.csv]
"""
from __future__ import annotations

import argparse
import json
from datetime import date

from . import armar, matriz
from .fuentes import beway, flota
from .modelos import Cliente
from .ruteo import Opciones, asignar_zonas, dividir_grandes, resolver
from .salida import csv_rutas, resumen


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--beway", required=True)
    ap.add_argument("--clientes", required=True, help="JSON con los clientes ya filtrados")
    ap.add_argument("--flota", required=True)
    ap.add_argument("--fecha", required=True, type=date.fromisoformat)
    ap.add_argument("--osrm")
    ap.add_argument("--modo", default="todos", choices=["todos", "ocupacion"])
    ap.add_argument("--segundos", type=int, default=60)
    ap.add_argument("--csv")
    a = ap.parse_args()

    pedidos, av1 = beway.leer(open(a.beway, encoding="utf-8").read())
    clientes = {k: Cliente(**v) for k, v in json.load(open(a.clientes)).items()}
    camiones, ventanas = flota.leer(a.flota)
    sv = armar.necesita_segunda_vuelta(pedidos, camiones)
    paradas, av2 = armar.paradas_del_dia(pedidos, clientes, ventanas, {}, zona_de=armar.zona_por_bloques())
    vehiculos = armar.vehiculos_del_dia(camiones, a.fecha, {}, sv)
    paradas = dividir_grandes(paradas, vehiculos)
    dep = (armar.region()["deposito"]["lat"], armar.region()["deposito"]["lng"])
    pts = [dep] + [(p.lat, p.lng) for p in paradas]
    dur, dist = matriz.osrm(a.osrm, pts) if a.osrm else matriz.linea_recta(pts)
    permitidos, av3 = asignar_zonas(paradas, vehiculos, dep)
    r = armar.reglas()
    op = Opciones(modo=a.modo, segundos_busqueda=a.segundos,
                  penalidad_cruce_rio_s=r["penalidad_cruce_rio_seg"],
                  tiempo_en_ruta_ideal_s=r["tiempo_en_ruta_ideal_min"] * 60)
    res = resolver(paradas, vehiculos, dep, dur, dist, permitidos, op)
    print(f"Pedidos: {len(pedidos)} clientes, {sum(p.pallets for p in pedidos.values()):.1f} pallets; "
          f"flota: {sum(c.pallets for c in camiones if c.disponible):g} pallets; segunda vuelta: {'sí' if sv else 'no'}")
    for x in (av1 + av2 + av3)[:15]:
        print("aviso:", x)
    print(resumen(res))
    if a.csv:
        open(a.csv, "w", encoding="utf-8").write(csv_rutas(res))


if __name__ == "__main__":
    main()
