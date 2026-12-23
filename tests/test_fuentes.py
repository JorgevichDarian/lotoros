"""Pruebas de los lectores con datos inventados (este repo es público)."""
from datetime import date, time

import pytest

from motor.fuentes import articulos, beway, clientes, flota, kml, zonas_camion


def test_beway_suma_por_cliente_y_tolera_espacios():
    texto = (
        "18/12/26;100;.02;2;5001;12.26  \n"
        "18/12/26;100;.05;3;5001;10\n"
        "15/12/26;100;.1;4;4990;5\n"
        "18/12/26;200;1;60;5002;8\n"
        "basura\n"
    )
    pedidos, avisos = beway.leer(texto)
    p = pedidos["100"]
    assert p.pallets == pytest.approx(0.17)
    assert p.bultos == 9
    assert p.kg == pytest.approx(2 * 12.26 + 3 * 10 + 4 * 5)
    assert p.pedidos == {"5001", "4990"}
    assert p.fecha_mas_vieja == date(2026, 12, 15)
    assert len(avisos) == 1


def test_beway_vacio_falla():
    with pytest.raises(beway.ErrorBeWay):
        beway.leer("\n\n")


def test_clientes_no_copia_datos_personales():
    filas = [
        ["Cliente", "Razón social", "Nombre de fantasia", "Email", "Teléfonos", "Identificador", "Calle", "Altura",
         "Longitud", "Latitud", "Subcanal MKT"],
        ["1", "PERSONA SA", "", "a@b.com", "299000", "20123", "CALLE", "10", "-68.1", "-38.9", "FCVTA"],
        ["2", "OTRA", "KIOSCO", "", "", "", "X", "1", "0", "0", "KIOSCO"],
    ]
    cli, avisos = clientes.leer(filas)
    c = cli["1"]
    assert (c.lat, c.lng, c.nombre, c.subcanal) == (-38.9, -68.1, "PERSONA SA", "FCVTA")
    assert not any("a@b.com" in str(v) or "299000" in str(v) or "20123" in str(v) for v in vars(c).values())
    assert cli["2"].lat is None and cli["2"].nombre == "KIOSCO"
    assert len(avisos) == 1


def test_flota_lee_camiones_y_ventanas():
    filas = [
        ["", "Flota Disponible", "Fecha de Ruteo:"],
        ["", "Propio/3ero", "Patente", "Capacidad en Paletas", "Carga útil en Kg", "Status", "Chofer",
         "Prioridad Balanceo", "Id Chess", "Zona", None, "Zona Backup", None, "Observaciones"],
        ["", "Propio", "AA000AA", 8, 9968, "Disponible", "", "Ruteo Normal", 1, "ZONA A", None, "ZONA B", None, ""],
        ["", "3ro", "BB111", 26, 32857, "No Disponible", "", "Ruteo Normal", 14, "", None, "", None, ""],
        ["", None, None],
        ["", "ABM Clientes"],
        ["", "Cod. Cliente", "Razon Social", "Dirección", "Ciudad", "Provincia", "CP", "Latitud", "Longitud",
         "Hora Apertura", "Hora Cierre", "Hora Apertura 2", "Hora Cierre 2", "Tipo de cliente", "Tiempo de atención"],
        ["", 123.0, "X", "", "", "", "", "", "", "8:00", "13", None, None, "SMK", 20],
        ["", None],
    ]
    camiones = flota.leer_camiones(filas)
    assert [c.patente for c in camiones] == ["AA000AA", "BB111"]
    assert camiones[0].disponible and not camiones[1].disponible
    assert camiones[1].propio is False and camiones[1].pallets == 26
    v = flota.leer_ventanas(filas)["123"]
    assert (v.apertura, v.cierre, v.tipo, v.tiempo_atencion_min) == (time(8, 0), time(13, 0), "SMK", 20)


def test_articulos():
    filas = [
        ["Código", "Descripción", "Unid x bulto", "HL x bulto", "Bultos x pallet", "Kg x bulto", "Alcohólico",
         "Retornable", "Fecha alta", "Proveedor", "Anulado"],
        ["16", "GASEOSA X12", "12", "0.0425", "240", "5.12", "NO", "NO", "2024-04-23", "P", "SI"],
        ["17", "SIN ESTANDAR", "6", "0.09", "", "9.7", "NO", "NO", "", "P", "NO"],
    ]
    a = articulos.leer(filas)
    assert a["16"].bultos_por_pallet == 240 and a["16"].anulado
    assert a["17"].bultos_por_pallet is None and not a["17"].anulado


def test_zonas_camion_filtra_el_dia():
    filas = [
        ["Fecha", "Patente", "Zonas", "Chofer", "Observaciones", "Disponibilidad"],
        ["18/12/2026", "aa 000 aa", "Zona Uno; Zona Dos", "Pérez", "", "Disponible"],
        ["17/12/2026", "BB111", "Zona Tres", "", "", "Disponible"],
    ]
    z = zonas_camion.leer(filas, date(2026, 12, 18))
    assert len(z) == 1 and z[0].patente == "AA000AA" and z[0].zonas == ["Zona Uno", "Zona Dos"]


KML = """<?xml version="1.0" encoding="UTF-8"?>
<kml xmlns="http://www.opengis.net/kml/2.2"><Document>
<Folder><name>Zonas de reparto</name>
 <Placemark><name>Cuadrado</name><Polygon><outerBoundaryIs><LinearRing><coordinates>
  -68.2,-39.0,0 -68.0,-39.0,0 -68.0,-38.8,0 -68.2,-38.8,0 -68.2,-39.0,0
 </coordinates></LinearRing></outerBoundaryIs></Polygon></Placemark>
</Folder>
<Folder><name>Frecuencias</name>
 <Placemark><name>LU-JU</name><Polygon><outerBoundaryIs><LinearRing><coordinates>
  -68.1,-38.95 -68.05,-38.95 -68.05,-38.9 -68.1,-38.9 -68.1,-38.95
 </coordinates></LinearRing></outerBoundaryIs></Polygon></Placemark>
</Folder>
</Document></kml>"""


def test_kml_por_capa():
    capas = kml.leer(KML)
    assert set(capas) == {"Zonas de reparto", "Frecuencias"}
    assert kml.zona_de(capas["Zonas de reparto"], -38.9, -68.1) == "Cuadrado"
    assert kml.zona_de(capas["Frecuencias"], -38.85, -68.15) is None


def test_ventanas_de_horario_ent():
    from motor.fuentes.texto import ventanas

    assert ventanas("09:30 a 14:00; 18:00 a 22:00") == ([(34200, 50400), (64800, 79200)], "")
    assert ventanas("00:00 a 23:59") == ([], "")
    assert ventanas("LLAMAR 15 MIN ANTES DE IR") == ([], "LLAMAR 15 MIN ANTES DE IR")
    assert ventanas("") == ([], "")
    assert ventanas(None) == ([], "")


def test_ventana_de_trabajo():
    from motor.armar import ventana_de_trabajo

    h = 3600
    assert ventana_de_trabajo([(9.5 * h, 14 * h), (18 * h, 22 * h)]) == (9.5 * h, 14 * h)
    assert ventana_de_trabajo([(9 * h, 12 * h), (15 * h, 18 * h)]) == (9 * h, 18 * h)
    assert ventana_de_trabajo([(18 * h, 23 * h)]) is None
    assert ventana_de_trabajo([]) is None


def test_supermercado_por_razon_social():
    from motor.armar import es_supermercado
    cadenas = ["ABC", "SUPER UNO", "COOP. EJ"]
    assert es_supermercado("ABC S.A.", cadenas)
    assert es_supermercado("Coop. Ej. Ltda", cadenas)
    assert es_supermercado("SUPER UNO SA", cadenas)
    assert not es_supermercado("ABCD SRL", cadenas)
    assert not es_supermercado("KIOSCO ABCE", cadenas)
