"""Salida del ruteo: CSV para descargar y resumen por camión."""
from __future__ import annotations

import csv
import io

from .ruteo import Resultado


def hhmm(seg: int) -> str:
    return f"{seg // 3600:02d}:{seg % 3600 // 60:02d}"


def horario(p) -> str:
    return "; ".join(f"{hhmm(a)} a {hhmm(b)}" for a, b in p.ventanas) or p.nota_horario


def csv_rutas(res: Resultado) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")
    w.writerow(["camion", "vuelta", "orden", "cliente", "parte", "llegada", "horario", "fuera_de_horario",
                "pallets", "bultos", "kg", "zona", "lat", "lng"])
    for r in res.rutas:
        for n, v in enumerate(r.visitas, start=1):
            p = v.parada
            w.writerow([r.vehiculo.patente.removesuffix("-2"), r.vehiculo.vuelta, n, p.cliente,
                        f"{p.parte}/{p.partes}" if p.partes > 1 else "", hhmm(v.llegada_s), horario(p),
                        "SI" if v.fuera_de_horario else "", f"{p.pallets:.2f}".replace(".", ","),
                        p.bultos, f"{p.kg:.0f}", (p.zona or "").split("·")[0], f"{p.lat:.6f}", f"{p.lng:.6f}"])
    for p, motivo in res.sin_rutear:
        w.writerow(["SIN RUTEAR", "", "", p.cliente, "", "", horario(p), "", f"{p.pallets:.2f}".replace(".", ","),
                    p.bultos, f"{p.kg:.0f}", (p.zona or "").split("·")[0], f"{p.lat:.6f}", f"{p.lng:.6f}"])
    return buf.getvalue()


def resumen(res: Resultado) -> str:
    lineas = []
    for r in sorted(res.rutas, key=lambda r: r.vehiculo.patente):
        lineas.append(
            f"{r.vehiculo.patente:10} v{r.vehiculo.vuelta} {len(r.visitas):3d} clientes  "
            f"{r.pallets:5.1f}/{r.vehiculo.pallets:<4g} pallets ({r.ocupacion:4.0%})  {r.bultos:5d} bultos  "
            f"{r.kg:7.0f} kg  {hhmm(r.salida_s)}-{hhmm(r.regreso_s)}  {r.distancia_m / 1000:5.1f} km  "
            f"fuera de horario: {sum(v.fuera_de_horario for v in r.visitas)}")
    tot = sum(r.pallets for r in res.rutas)
    lineas.append(f"Ruteados: {sum(len(r.visitas) for r in res.rutas)} paradas, {tot:.1f} pallets en {len(res.rutas)} viajes")
    lineas.append(f"Sin rutear: {len(res.sin_rutear)} paradas, {sum(p.pallets for p, _ in res.sin_rutear):.1f} pallets")
    return "\n".join(lineas)


def rutas_dict(res: Resultado, nombres: dict[str, str] | None = None) -> dict:
    """Estructura para la web: un elemento por viaje con sus paradas en orden, y los sin rutear."""
    nombres = nombres or {}

    def parada(p, extra=None):
        d = {"cliente": p.cliente, "nombre": nombres.get(p.cliente, ""), "lat": round(p.lat, 6),
             "lng": round(p.lng, 6), "pallets": round(p.pallets, 2), "bultos": p.bultos,
             "kg": round(p.kg), "zona": (p.zona or "").split("·")[0], "tipo": p.tipo,
             "parte": f"{p.parte}/{p.partes}" if p.partes > 1 else "",
             "horario": "; ".join(f"{hhmm(a)} a {hhmm(b)}" for a, b in p.ventanas), "nota_horario": p.nota_horario}
        d.update(extra or {})
        return d

    viajes = []
    for r in sorted(res.rutas, key=lambda r: (r.vehiculo.principal or r.vehiculo.patente, r.vehiculo.vuelta)):
        viajes.append({
            "patente": r.vehiculo.patente.removesuffix("-2"), "vuelta": r.vehiculo.vuelta,
            "capacidad": r.vehiculo.pallets, "pallets": round(r.pallets, 2), "bultos": r.bultos,
            "kg": round(r.kg), "ocupacion": round(r.ocupacion, 3), "zonas": r.zonas,
            "salida": hhmm(r.salida_s), "regreso": hhmm(r.regreso_s), "km": round(r.distancia_m / 1000, 1),
            "paradas": [parada(v.parada, {"llegada": hhmm(v.llegada_s), "fuera_de_horario": v.fuera_de_horario})
                        for v in r.visitas],
        })
    return {"viajes": viajes,
            "sin_rutear": [parada(p, {"motivo": m}) for p, m in res.sin_rutear]}


def _ccw(a, b, c) -> bool:
    return (c[1] - a[1]) * (b[0] - a[0]) > (b[1] - a[1]) * (c[0] - a[0])


def cruces(rutas) -> int:
    """Cantidad de cruces entre tramos de camiones distintos (en línea recta, sin contar las
    idas y vueltas al depósito). Sirve para medir si los repartos se pisan."""
    segs = []
    for k, r in enumerate(rutas):
        pts = [(v.parada.lat, v.parada.lng) for v in r.visitas]
        segs += [(k, a, b) for a, b in zip(pts, pts[1:])]
    n = 0
    for i in range(len(segs)):
        ki, a, b = segs[i]
        for kj, c, d in segs[i + 1:]:
            if ki != kj and _ccw(a, c, d) != _ccw(b, c, d) and _ccw(a, b, c) != _ccw(a, b, d):
                n += 1
    return n
