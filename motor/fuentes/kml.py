"""Lector de las zonas del My Maps exportadas como KML.

Cada capa del My Maps es un <Folder>. Se devuelven los polígonos por capa,
con el nombre de cada zona.
"""
from __future__ import annotations

import xml.etree.ElementTree as ET
from dataclasses import dataclass

from shapely.geometry import Point, Polygon
from shapely.ops import unary_union

NS = {"k": "http://www.opengis.net/kml/2.2"}


@dataclass
class Zona:
    nombre: str
    capa: str
    poligono: Polygon

    def contiene(self, lat: float, lng: float) -> bool:
        return self.poligono.covers(Point(lng, lat))


def _anillo(texto: str) -> list[tuple[float, float]]:
    puntos = []
    for trozo in texto.split():
        partes = trozo.split(",")
        if len(partes) >= 2:
            puntos.append((float(partes[0]), float(partes[1])))
    return puntos


def leer(kml: str | bytes) -> dict[str, list[Zona]]:
    raiz = ET.fromstring(kml)
    capas: dict[str, list[Zona]] = {}
    for carpeta in raiz.iter(f"{{{NS['k']}}}Folder"):
        nombre_capa = (carpeta.findtext("k:name", default="", namespaces=NS) or "").strip()
        for marca in carpeta.findall("k:Placemark", NS):
            nombre = (marca.findtext("k:name", default="", namespaces=NS) or "").strip()
            poligonos = []
            for pol in marca.iter(f"{{{NS['k']}}}Polygon"):
                ext = pol.find("k:outerBoundaryIs/k:LinearRing/k:coordinates", NS)
                if ext is None or not ext.text:
                    continue
                huecos = [_anillo(h.text) for h in pol.findall("k:innerBoundaryIs/k:LinearRing/k:coordinates", NS) if h.text]
                p = Polygon(_anillo(ext.text), huecos)
                if not p.is_valid:
                    p = p.buffer(0)
                poligonos.append(p)
            if poligonos:
                geom = unary_union(poligonos)
                capas.setdefault(nombre_capa, []).append(Zona(nombre, nombre_capa, geom))
    return capas


def zona_de(capa: list[Zona], lat: float, lng: float) -> str | None:
    for z in capa:
        if z.contiene(lat, lng):
            return z.nombre
    return None


def desde_json(datos: dict) -> dict[str, list[Zona]]:
    """Mismo resultado que leer(), desde {capa: [{nombre, anillos: [[[lng, lat], ...]]}]}
    (formato de zonas.json, que guarda solo los polígonos del My Maps)."""
    capas: dict[str, list[Zona]] = {}
    for capa, zonas in datos.items():
        for z in zonas:
            poligonos = []
            for anillo in z.get("anillos", []):
                p = Polygon([(x, y) for x, y in anillo])
                poligonos.append(p if p.is_valid else p.buffer(0))
            if poligonos:
                capas.setdefault(capa, []).append(Zona(z.get("nombre", "").strip(), capa, unary_union(poligonos)))
    return capas
