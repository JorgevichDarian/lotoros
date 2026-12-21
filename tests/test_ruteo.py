"""Pruebas del motor con un escenario inventado y matriz en línea recta."""
from motor.matriz import linea_recta
from motor.ruteo import Opciones, Parada, Vehiculo, asignar_zonas, dividir_grandes, resolver

DEP = (-38.88966, -68.10383)
H = 3600


def _escenario():
    paradas = []
    for k in range(6):  # zona A, del lado Neuquén
        paradas.append(Parada(f"a{k}", f"a{k}", -38.95 + k * 0.003, -68.06, 1.0, zona="A", lado="neuquen"))
    for k in range(6):  # zona B, Cipolletti
        paradas.append(Parada(f"b{k}", f"b{k}", -38.93 + k * 0.003, -67.98, 1.0, zona="B", lado="rionegro"))
    paradas.append(Parada("s1", "s1", -38.92, -68.08, 10.0, tipo="supermercado", zona="A", lado="neuquen"))
    vehiculos = [
        Vehiculo("C1", 8, 9000, 35, (7 * H + 1800, 8 * H), 9 * H),
        Vehiculo("C2", 8, 9000, 35, (7 * H + 1800, 8 * H), 9 * H),
        Vehiculo("SUP", 14, 15000, 3, (7 * H + 1800, 8 * H), 9 * H, tipos_permitidos={"supermercado"}),
    ]
    return paradas, vehiculos


def _correr(paradas, vehiculos, modo="todos"):
    perm, _ = asignar_zonas(paradas, vehiculos, DEP)
    dur, dist = linea_recta([DEP] + [(p.lat, p.lng) for p in paradas])
    return resolver(paradas, vehiculos, DEP, dur, dist, perm, Opciones(modo=modo, segundos_busqueda=3))


def test_un_camion_por_zona_y_nadie_sin_rutear():
    paradas, vehiculos = _escenario()
    res = _correr(paradas, vehiculos)
    assert not res.sin_rutear
    for r in res.rutas:
        zonas = {v.parada.zona for v in r.visitas if v.parada.tipo != "supermercado"}
        assert len(zonas) <= 1, f"{r.vehiculo.patente} mezcla zonas {zonas}"
        assert r.pallets <= r.vehiculo.pallets + 1e-6


def test_camion_restringido_solo_supermercados():
    paradas, vehiculos = _escenario()
    res = _correr(paradas, vehiculos)
    sup = [r for r in res.rutas if r.vehiculo.patente == "SUP"]
    assert sup and all(v.parada.tipo == "supermercado" for v in sup[0].visitas)


def test_pedido_grande_se_divide():
    vehiculos = [Vehiculo("C1", 8, 9000, 35, (0, 0), 9 * H), Vehiculo("C2", 8, 9000, 35, (0, 0), 9 * H)]
    partes = dividir_grandes([Parada("g", "g", -38.9, -68.1, 12.0)], vehiculos)
    assert len(partes) == 2 and abs(sum(p.pallets for p in partes) - 12) < 1e-9


def test_modo_ocupacion_usa_menos_camiones():
    paradas = [Parada(f"x{k}", f"x{k}", -38.95 + k * 0.002, -68.06, 1.0) for k in range(5)]
    vehiculos = [Vehiculo(f"C{k}", 8, 9000, 35, (7 * H + 1800, 8 * H), 9 * H) for k in range(3)]
    assert len(_correr(paradas, vehiculos, "ocupacion").rutas) == 1


def test_osrm_respeta_ceros_y_caminos_faltantes(monkeypatch):
    from motor import matriz

    class R:
        def raise_for_status(self):
            pass

        def json(self):
            return {"code": "Ok", "durations": [[0, 60], [None, 0]], "distances": [[0, 500], [None, 0]]}

    monkeypatch.setattr(matriz.requests, "get", lambda *a, **k: R())
    dur, dist = matriz.osrm("http://x", [(-38.9, -68.1), (-38.95, -68.05)])
    assert dur == [[0, 60], [4 * 3600, 0]]
    assert dist == [[0, 500], [200_000, 0]]


def test_frecuencia_solo_avisa():
    from datetime import date

    from shapely.geometry import Polygon

    from motor import frecuencia
    from motor.fuentes.kml import Zona

    assert frecuencia.dias_de("MI-VI Entregas especiales") == {"MI", "VI"}
    assert frecuencia.dias_de("Centro NQN") == set()
    capa = [Zona("LU-JU", "Frecuencia", Polygon([(-68.2, -39.0), (-68.0, -39.0), (-68.0, -38.9), (-68.2, -38.9)]))]
    rutas = {"viajes": [{"paradas": [{"lat": -38.95, "lng": -68.1}, {"lat": -38.5, "lng": -68.1}]}],
             "sin_rutear": [{"lat": -38.95, "lng": -68.1}]}
    assert frecuencia.marcar(rutas, capa, date(2026, 12, 22)) == 1  # martes
    p1, p2 = rutas["viajes"][0]["paradas"]
    assert p1["fuera_de_frecuencia"] and p1["frecuencia"] == "LU-JU"
    assert not p2["fuera_de_frecuencia"] and p2["frecuencia"] == ""
    assert rutas["sin_rutear"][0]["fuera_de_frecuencia"]
    assert frecuencia.marcar(rutas, capa, date(2026, 12, 21)) == 0  # lunes
