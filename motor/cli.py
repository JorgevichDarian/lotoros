"""Corre el ruteo desde la línea de comandos con archivos locales.

    python -m motor.cli --beway pedidos.txt --clientes clientes.json --flota flota.xlsx \
        --fecha 2026-12-22 [--osrm http://localhost:5000] [--modo todos|ocupacion] [--csv salida.csv]
"""
from __future__ import annotations

import argparse
import json
from datetime import date

from .correr import correr
from .fuentes import beway, flota
from .modelos import Cliente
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
    c = correr(pedidos, clientes, camiones, ventanas, a.fecha, a.osrm, a.modo, a.segundos)
    res = c.resultado
    print(f"Pedidos: {c.pedidos_clientes} clientes, {c.pedidos_pallets:.1f} pallets; "
          f"flota: {c.flota_pallets:g} pallets; segunda vuelta: {'sí' if c.segunda_vuelta else 'no'}")
    for x in (av1 + c.avisos)[:15]:
        print("aviso:", x)
    print(resumen(res))
    if a.csv:
        open(a.csv, "w", encoding="utf-8").write(csv_rutas(res))


if __name__ == "__main__":
    main()
