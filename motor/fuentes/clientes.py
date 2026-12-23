"""Lector de la planilla "Tablero-de-ruta_Clientes-actualizado".

Solo se toman las columnas de la lista blanca. Teléfonos, emails y CUIT
nunca salen de la planilla.
"""
from __future__ import annotations

from collections.abc import Sequence

from ..modelos import Cliente
from .texto import clave, numero, ventanas

# columna en la planilla (normalizada) -> atributo de Cliente
COLUMNAS = {
    "cliente": "codigo",
    "razon social": "razon_social",
    "nombre de fantasia": "fantasia",
    "calle": "calle",
    "altura": "altura",
    "codigo localidad": "localidad",
    "latitud": "lat",
    "longitud": "lng",
    "subcanal mkt": "subcanal",
    "descripcion ruta vta.": "ruta_venta",
    "descripcion ruta dis.": "ruta_distribucion",
    "horario ent.": "ventanas",
}
PROHIBIDAS = {"email", "telefonos", "telefono movil", "identificador", "numero iibb"}


def _coord(valor, minimo: float, maximo: float) -> float | None:
    v = numero(valor)
    if v is None or not (minimo <= v <= maximo) or v == 0:
        return None
    return v


def leer(filas: Sequence[Sequence[object]]) -> tuple[dict[str, Cliente], list[str]]:
    if not filas:
        raise ValueError("La planilla de clientes está vacía")
    encabezado = [clave(c) for c in filas[0]]
    idx = {nombre: encabezado.index(nombre) for nombre in COLUMNAS if nombre in encabezado}
    faltan = {"cliente", "latitud", "longitud"} - idx.keys()
    if faltan:
        raise ValueError(f"Faltan columnas en la planilla de clientes: {', '.join(sorted(faltan))}")
    clientes: dict[str, Cliente] = {}
    avisos: list[str] = []
    for n, fila in enumerate(filas[1:], start=2):
        def v(nombre: str):
            j = idx.get(nombre)
            return fila[j] if j is not None and j < len(fila) else None

        codigo = str(v("cliente") or "").strip()
        if not codigo:
            continue
        lat = _coord(v("latitud"), -40.5, -37.5)
        lng = _coord(v("longitud"), -70.0, -66.5)
        if lat is None or lng is None:
            avisos.append(f"cliente {codigo}: sin coordenadas válidas (fila {n})")
        vent, nota = ventanas(v("horario ent."))
        nombre = str(v("nombre de fantasia") or "").strip() or str(v("razon social") or "").strip()
        clientes[codigo] = Cliente(
            codigo=codigo,
            nombre=nombre,
            lat=lat,
            lng=lng,
            calle=str(v("calle") or "").strip(),
            altura=str(v("altura") or "").strip(),
            localidad=str(v("codigo localidad") or "").strip(),
            subcanal=str(v("subcanal mkt") or "").strip(),
            ruta_venta=str(v("descripcion ruta vta.") or "").strip(),
            ruta_distribucion=str(v("descripcion ruta dis.") or "").strip(),
            ventanas=vent,
            nota_horario=nota,
            razon_social=str(v("razon social") or "").strip(),
        )
    return clientes, avisos
