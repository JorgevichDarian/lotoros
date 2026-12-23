"""Corrida de ruteo en GitHub Actions.

Lee las fuentes de Drive con la cuenta de servicio (sin claves), rutea con OSRM local y guarda
el resultado completo en Firestore (corridas/{id}). El repo es público: en el log solo se
imprimen totales, nunca clientes, patentes ni choferes.

    python scripts/ruteo_actions.py --fecha 2026-12-22 [--modo todos] [--osrm http://localhost:5000]
"""
from __future__ import annotations

import argparse
import datetime as dt
import io
import json
import os
import sys
import tempfile
from pathlib import Path

import google.auth
import google.auth.transport.requests
import requests

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from motor import frecuencia  # noqa: E402
from motor import armar, matriz  # noqa: E402
from motor.correr import correr  # noqa: E402
from motor.fuentes import beway, clientes as fclientes, flota, kml  # noqa: E402
from motor.salida import cruces, csv_rutas, rutas_dict  # noqa: E402

CFG = json.loads((RAIZ / "config" / "google.json").read_text())
DRIVE = "https://www.googleapis.com/drive/v3/files"
ALCANCES = ["https://www.googleapis.com/auth/drive.readonly",
            "https://www.googleapis.com/auth/spreadsheets.readonly",
            "https://www.googleapis.com/auth/datastore"]


class Google:
    def __init__(self) -> None:
        self.cred, _ = google.auth.default(scopes=ALCANCES)

    def _h(self) -> dict:
        if not self.cred.valid:
            self.cred.refresh(google.auth.transport.requests.Request())
        return {"Authorization": f"Bearer {self.cred.token}"}

    def buscar(self, q: str) -> list[dict]:
        r = requests.get(DRIVE, headers=self._h(), timeout=60, params={
            "q": q + " and trashed = false", "orderBy": "modifiedTime desc", "pageSize": 100,
            "fields": "files(id,name,modifiedTime)", "supportsAllDrives": "true",
            "includeItemsFromAllDrives": "true"})
        r.raise_for_status()
        return r.json().get("files", [])

    def bajar(self, file_id: str) -> bytes:
        r = requests.get(f"{DRIVE}/{file_id}", headers=self._h(), timeout=120,
                         params={"alt": "media", "supportsAllDrives": "true"})
        if r.status_code == 404:
            raise SystemExit(f"La cuenta de servicio no ve el archivo {file_id}: falta compartirlo.")
        r.raise_for_status()
        return r.content

    def hoja(self, sheet_id: str, rango: str) -> list[list]:
        r = requests.get(f"https://sheets.googleapis.com/v4/spreadsheets/{sheet_id}/values/{rango}",
                         headers=self._h(), timeout=120, params={"valueRenderOption": "UNFORMATTED_VALUE"})
        r.raise_for_status()
        return r.json().get("values", [])

    def guardar(self, coleccion: str, doc: str, campos: dict) -> None:
        def valor(v):
            if isinstance(v, bool):
                return {"booleanValue": v}
            if isinstance(v, int):
                return {"integerValue": str(v)}
            if isinstance(v, float):
                return {"doubleValue": v}
            if isinstance(v, dt.datetime):
                return {"timestampValue": v.isoformat()}
            if isinstance(v, list):
                return {"arrayValue": {"values": [valor(x) for x in v]}}
            if isinstance(v, dict):
                return {"mapValue": {"fields": {k: valor(x) for k, x in v.items()}}}
            return {"stringValue": str(v)}
        url = (f"https://firestore.googleapis.com/v1/projects/{CFG['proyecto']}/databases/(default)"
               f"/documents/{coleccion}/{doc}")
        r = requests.patch(url, headers=self._h(), timeout=60,
                           json={"fields": {k: valor(v) for k, v in campos.items()}})
        if not r.ok:
            raise SystemExit(f"Firestore respondió {r.status_code} al guardar la corrida.")


def buscar_flota(g: Google, raiz: str, fecha: dt.date) -> str:
    """Disponibilidad de Flota / AÑO AAAA / AAAA.MM - Mes / ... AAAA.MM.DD.xlsx (recorre carpetas,
    así no depende del índice de búsqueda de Drive)."""
    carpeta = "mimeType = 'application/vnd.google-apps.folder'"
    anio = [f for f in g.buscar(f"'{raiz}' in parents and {carpeta}") if str(fecha.year) in f["name"]]
    mes = [f for a in anio for f in g.buscar(f"'{a['id']}' in parents and {carpeta}")
           if f["name"].startswith(f"{fecha:%Y.%m}")]
    clave = f"{fecha:%Y.%m.%d}"
    for m in mes:
        archivos = [f for f in g.buscar(f"'{m['id']}' in parents and not {carpeta}")
                    if clave in f["name"] and f["name"].lower().endswith(".xlsx")]
        if archivos:
            return archivos[0]["id"]
    raise SystemExit(f"No encuentro la flota del {clave} en la carpeta Disponibilidad de Flota.")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fecha", required=True, type=dt.date.fromisoformat)
    ap.add_argument("--modo", default="todos", choices=["todos", "ocupacion"])
    ap.add_argument("--osrm", default="http://localhost:5000")
    ap.add_argument("--segundos", type=int, default=120)
    ap.add_argument("--beway", help="ID del archivo BeWay en Drive (si no, el .txt más nuevo de la carpeta LoToROS)")
    ap.add_argument("--flota", help="ID del xlsx de flota (si no, se busca por nombre con la fecha)")
    a = ap.parse_args()
    g = Google()
    fuentes = CFG["fuentes"]

    if a.beway:
        bid = a.beway
    else:
        f = g.buscar(f"'{fuentes['carpeta']}' in parents and name contains '.txt'")
        if not f:
            raise SystemExit("No hay archivo BeWay (.txt) en la carpeta LoToROS.")
        bid = f[0]["id"]
    pedidos, av1 = beway.leer(g.bajar(bid).decode("utf-8", errors="replace"))

    clientes, av_cli = fclientes.leer(g.hoja(fuentes["clientes"], fuentes.get("clientes_pestana", "Hoja 1")))

    if a.flota:
        fid = a.flota
    else:
        fid = buscar_flota(g, fuentes["flota_carpeta"], a.fecha)
    with tempfile.NamedTemporaryFile(suffix=".xlsx") as tmp:
        tmp.write(g.bajar(fid))
        tmp.flush()
        camiones, ventanas = flota.leer(tmp.name)

    # Zonas del My Maps (solo los polígonos, exportados a "LoToROS - zonas.json" en la carpeta).
    zonas, zonas_geo, capa_frec = None, "", None
    f = g.buscar(f"'{fuentes['carpeta']}' in parents and name contains 'zonas.json'")
    if f:
        datos_zonas = json.loads(g.bajar(f[0]["id"]))
        capas = kml.desde_json(datos_zonas)
        zonas = capas.get(fuentes.get("capa_zonas", "Zonas de reparto"))
        capa_frec = capas.get(fuentes.get("capa_frecuencia", "Frecuencia"))
        zonas_geo = json.dumps({"zonas": [{"nombre": z["nombre"], "anillos": z["anillos"]}
                                          for z in datos_zonas.get(fuentes.get("capa_zonas", "Zonas de reparto"), [])]},
                               ensure_ascii=False, separators=(",", ":"))
    c = correr(pedidos, clientes, camiones, ventanas, a.fecha, a.osrm, a.modo, a.segundos, zonas)
    res = c.resultado
    rut = sum(len(r.visitas) for r in res.rutas)
    pal = sum(r.pallets for r in res.rutas)
    km = [r.distancia_m / 1000 for r in res.rutas]
    ocup = [r.ocupacion for r in res.rutas]
    resumen = {
        "pedidos_clientes": c.pedidos_clientes, "pedidos_pallets": round(c.pedidos_pallets, 1),
        "flota_pallets": c.flota_pallets, "segunda_vuelta": c.segunda_vuelta, "matriz": c.matriz, "zonas": "My Maps" if zonas else "bloques de 2 km",
        "viajes": len(res.rutas), "paradas_ruteadas": rut, "pallets_ruteados": round(pal, 1),
        "paradas_sin_rutear": len(res.sin_rutear),
        "pallets_sin_rutear": round(sum(p.pallets for p, _ in res.sin_rutear), 1),
        "km_min": round(min(km), 1) if km else 0, "km_max": round(max(km), 1) if km else 0,
        "km_total": round(sum(km), 1),
        "ocupacion_media": round(sum(ocup) / len(ocup), 3) if ocup else 0,
        "fuera_de_horario": sum(v.fuera_de_horario for r in res.rutas for v in r.visitas),
    }
    rutas = rutas_dict(res, {k: v.nombre for k, v in clientes.items()})
    resumen["fuera_de_frecuencia"] = frecuencia.marcar(rutas, capa_frec, a.fecha)
    # Recorrido por calles de cada viaje, para dibujarlo en el mapa.
    dep = (armar.region()["deposito"]["lat"], armar.region()["deposito"]["lng"])
    sin_geo = 0
    for v in rutas["viajes"]:
        try:
            v["geometria"], _, _ = matriz.ruta(a.osrm, [dep] + [(p["lat"], p["lng"]) for p in v["paradas"]] + [dep])
        except Exception:  # noqa: BLE001 - si falla, la web dibuja líneas rectas
            v["geometria"] = ""
            sin_geo += 1
    resumen["viajes_sin_recorrido"] = sin_geo
    resumen["cruces_entre_camiones"] = cruces(res.rutas)
    resumen["supermercados_viaje1"] = sum(1 for r in res.rutas if r.vehiculo.vuelta == 1 for v in r.visitas if v.parada.tipo == "supermercado")
    resumen["supermercados_recarga"] = sum(1 for r in res.rutas if r.vehiculo.vuelta == 2 for v in r.visitas if v.parada.tipo == "supermercado")
    resumen["supermercados_sin_rutear"] = sum(1 for p, _ in res.sin_rutear if p.tipo == "supermercado")
    resumen["con_ventana"] = sum(1 for v in rutas["viajes"] for p in v["paradas"] if p.get("horario"))
    corrida = f"{a.fecha:%Y-%m-%d}-{a.modo}-{os.environ.get('GITHUB_RUN_ID', 'local')}"
    g.guardar("corridas", corrida, {
        "fecha": f"{a.fecha:%Y-%m-%d}", "modo": a.modo, "creada": dt.datetime.now(dt.timezone.utc),
        "resumen": resumen, "csv": csv_rutas(res),
        "zonas_geo": zonas_geo,
        **rutas, "avisos": (av1 + av_cli + c.avisos)[:300],
    })
    # Solo totales en el log (repo público).
    print(f"Corrida guardada en Firestore: corridas/{corrida}")
    for k, v in resumen.items():
        print(f"  {k}: {v}")
    print(f"  avisos: {len(av1) + len(av_cli) + len(c.avisos)}")


if __name__ == "__main__":
    main()
