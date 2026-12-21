"""Lector de la planilla "LoToROS - Artículos"."""
from __future__ import annotations

from collections.abc import Sequence

from ..modelos import Articulo
from .texto import clave, numero


def leer(filas: Sequence[Sequence[object]]) -> dict[str, Articulo]:
    encabezado = [clave(c) for c in filas[0]]

    def col(nombre: str) -> int | None:
        return encabezado.index(nombre) if nombre in encabezado else None

    c = {n: col(n) for n in ("codigo", "descripcion", "unid x bulto", "hl x bulto", "bultos x pallet", "kg x bulto", "anulado")}
    if c["codigo"] is None:
        raise ValueError("La planilla de artículos no tiene la columna 'Código'")
    articulos: dict[str, Articulo] = {}
    for fila in filas[1:]:
        def v(n: str):
            j = c[n]
            return fila[j] if j is not None and j < len(fila) else None

        codigo = str(v("codigo") or "").strip()
        if not codigo:
            continue
        articulos[codigo] = Articulo(
            codigo=codigo,
            descripcion=str(v("descripcion") or "").strip(),
            unidades_por_bulto=numero(v("unid x bulto")),
            hl_por_bulto=numero(v("hl x bulto")),
            bultos_por_pallet=numero(v("bultos x pallet")) or None,
            kg_por_bulto=numero(v("kg x bulto")),
            anulado=clave(v("anulado") or "") == "si",
        )
    return articulos
