"""Motor de ruteo de LoToROS en dos fases.

Fase 1 (asignar_zonas): decide qué camiones pueden atender cada parada, con la
regla "un camión por zona". Fase 2 (resolver): OR-Tools ordena las paradas de
toda la flota respetando esas asignaciones.

Unidades internas: tiempo en segundos desde las 00:00, pallets × 100 (enteros).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from ortools.constraint_solver import pywrapcp, routing_enums_pb2

from .geo import haversine_m

P = 100  # escala de pallets
CORTE_SECTOR_KM = 25.0  # salto que corta el sector de un camión (p. ej. de Neuquén a Chañar)
CELDA_SIN_ZONA = 0.06
RECARGA_CUALQUIER_ZONA = False  # True rutea algunos clientes más pero cruza recorridos
LOCALIDAD_LEJANA_KM = 15.0
ZONA_CERCANA_KM = 15.0
CORTE_ZONA_LLENO = 0.75
COLA_ZONA = 0.35  # resto de zona (en cuotas) que se queda con el camión en vez de pasar al siguiente  # con esta parte de su cuota, el camión no empieza otra zona  # un cliente fuera de los polígonos va con la zona más cercana hasta esta distancia  # zonas a más de esto del depósito se reparten primero
VECINOS_POR_SECTOR = 0  # camiones vecinos que también pueden tomar un bloque (1 o 2 rutearon menos clientes)


@dataclass
class Parada:
    id: str
    cliente: str
    lat: float
    lng: float
    pallets: float
    kg: float = 0.0
    bultos: int = 0
    servicio_min: float = 10.0
    ventana: tuple[int, int] | None = None  # segundos desde 00:00 (la que usa el solver, blanda)
    ventanas: list[tuple[int, int]] = field(default_factory=list)  # todas las del cliente
    nota_horario: str = ""
    tipo: str = ""  # "supermercado", "chino", ...
    zona: str | None = None
    lado: str = "neuquen"
    parte: int = 1
    partes: int = 1


@dataclass
class Vehiculo:
    patente: str
    pallets: float
    kg: float
    max_clientes: int
    salida: tuple[int, int]
    jornada_max_s: int
    tipos_permitidos: set[str] | None = None  # None = cualquier cliente
    zonas: set[str] = field(default_factory=set)
    vuelta: int = 1
    principal: str | None = None  # patente del viaje 1, si este es la segunda vuelta


@dataclass
class Opciones:
    modo: str = "todos"  # "todos" | "ocupacion"
    segundos_busqueda: int = 60
    penalidad_cruce_rio_s: int = 3600
    penalidad_fuera_horario_por_s: int = 1
    usar_ventanas: bool = False  # Darian 23/12: el horario del cliente no arma la ruta, solo se muestra
    prioridad_supermercado: float = 25.0  # Darian 23/12: un supermercado entra antes que varios clientes chicos
    penalidad_sin_rutear: int = 10_000_000
    costo_fijo_ocupacion: int = 500_000
    recarga_ocupacion_min: float = 0.6
    penalidad_recarga_baja: int = 30  # por centésimo de pallet que falta para el 60%
    tiempo_en_ruta_ideal_s: int = 390 * 60


@dataclass
class Visita:
    parada: Parada
    llegada_s: int
    fuera_de_horario: bool


@dataclass
class Ruta:
    vehiculo: Vehiculo
    visitas: list[Visita]
    salida_s: int
    regreso_s: int
    pallets: float
    kg: float
    bultos: int
    zonas: list[str]
    distancia_m: int

    @property
    def ocupacion(self) -> float:
        return self.pallets / self.vehiculo.pallets if self.vehiculo.pallets else 0.0


@dataclass
class Resultado:
    rutas: list[Ruta]
    sin_rutear: list[tuple[Parada, str]]
    avisos: list[str]


# ---------------------------------------------------------------- preparación

def compatible(v: Vehiculo, p: Parada) -> bool:
    return v.tipos_permitidos is None or p.tipo in v.tipos_permitidos


def dividir_grandes(paradas: list[Parada], vehiculos: list[Vehiculo]) -> list[Parada]:
    """Parte un pedido que no entra en ningún camión compatible en entregas iguales."""
    resultado: list[Parada] = []
    for p in paradas:
        caps = [v.pallets for v in vehiculos if compatible(v, p) and v.vuelta == 1]
        cap = max(caps) if caps else 0
        if cap <= 0 or p.pallets <= cap:
            resultado.append(p)
            continue
        n = math.ceil(p.pallets / cap - 1e-9)
        for k in range(n):
            resultado.append(Parada(
                id=f"{p.id}#{k + 1}", cliente=p.cliente, lat=p.lat, lng=p.lng,
                pallets=p.pallets / n, kg=p.kg / n, bultos=round(p.bultos / n),
                servicio_min=p.servicio_min, ventana=p.ventana, ventanas=p.ventanas, nota_horario=p.nota_horario, tipo=p.tipo, zona=p.zona,
                lado=p.lado, parte=k + 1, partes=n,
            ))
    return resultado


def recibe_a_la_tarde(p: Parada, desde: int = 15 * 3600) -> bool:
    """Puede ir en una recarga: tiene un horario abierto a la tarde, o no tiene ventana."""
    if p.ventanas:
        return any(b >= desde for _, b in p.ventanas)
    return p.ventana is None or p.ventana[1] >= desde


def fuera_de_ventana(p: Parada, llegada: int) -> bool:
    if p.ventanas:
        return not any(a <= llegada <= b for a, b in p.ventanas)
    return bool(p.ventana and not (p.ventana[0] <= llegada <= p.ventana[1]))


def zona_base(z: str | None) -> str:
    """Las zonas grandes se parten en bloques "Zona·Bxx_yy"; esto devuelve "Zona"."""
    return (z or "").split("·")[0]


def _dueno_cercano(p: Parada, por_zona: dict[str, list[Parada]], duenos: dict[str, set[int]]) -> set[int]:
    mejor, dmin = set(), float("inf")
    for z, ids in duenos.items():
        for q in por_zona.get(z, []):
            d = (q.lat - p.lat) ** 2 + ((q.lng - p.lng) * 0.78) ** 2
            if d < dmin:
                mejor, dmin = ids, d
    return set(mejor)


def asignar_zonas(paradas: list[Parada], vehiculos: list[Vehiculo], deposito: tuple[float, float],
                  usar_ventanas: bool = False) -> tuple[dict[str, set[int]], list[str]]:
    """Fase 1. Devuelve, por parada, el conjunto de índices de vehículos permitidos.

    - Zonas cargadas en la planilla para un camión: solo ese camión (o esos camiones).
    - Zonas sin camión: se reparten por cercanía y capacidad, una zona entera por camión.
    - Paradas sin zona (no hay polígonos todavía): cualquier camión compatible.
    """
    avisos: list[str] = []
    principales = [i for i, v in enumerate(vehiculos) if v.vuelta == 1]
    restringidos = [i for i in principales if vehiculos[i].tipos_permitidos is not None]

    def especial(p: Parada) -> bool:
        # supermercados y chinos: los pueden llevar los camiones de uso restringido, sin importar la zona
        return any(compatible(vehiculos[i], p) for i in restringidos)

    comunes = [i for i in principales if vehiculos[i].tipos_permitidos is None]
    por_zona: dict[str, list[Parada]] = {}
    for p in paradas:
        if p.zona and not especial(p):
            por_zona.setdefault(p.zona, []).append(p)

    duenos: dict[str, set[int]] = {}
    for z in por_zona:
        d = {i for i in principales if zona_base(z) in vehiculos[i].zonas}
        if d:
            duenos[z] = d

    carga = {i: 0.0 for i in principales}
    principales = comunes or principales
    centro: dict[int, tuple[float, float]] = {}
    for z, ids in duenos.items():
        pal = sum(p.pallets for p in por_zona[z])
        for i in ids:
            carga[i] += pal / len(ids)
    for i in principales:
        pts = [(p.lat, p.lng) for z, ids in duenos.items() if i in ids for p in por_zona[z]]
        centro[i] = (sum(a for a, _ in pts) / len(pts), sum(b for _, b in pts) / len(pts)) if pts else deposito

    libres = [z for z in por_zona if z not in duenos]
    if libres:
        avisos += _barrido_por_zonas(libres, por_zona, principales, vehiculos, carga, duenos, deposito)

    permitidos: dict[str, set[int]] = {}
    for p in paradas:
        base = {i for i, v in enumerate(vehiculos) if compatible(v, p)}
        if especial(p):
            elegidos = {i for i in restringidos if compatible(vehiculos[i], p)} | duenos.get(p.zona or "", set())
            # si los camiones restringidos no alcanzan, el supermercado también puede ir en el
            # primer viaje del camión dueño del sector donde cae
            elegidos |= _dueno_cercano(p, por_zona, duenos)
            permitidos[p.id] = base & elegidos
        elif p.zona and p.zona in duenos:
            elegidos = duenos[p.zona]
            # la segunda vuelta de un camión puede atender sus mismas zonas
            if RECARGA_CUALQUIER_ZONA:
                # una recarga puede llevar clientes de cualquier sector que hayan quedado afuera
                elegidos = elegidos | {i for i, v in enumerate(vehiculos) if v.vuelta == 2}
            else:
                elegidos = elegidos | {i for i, v in enumerate(vehiculos) if v.principal and any(vehiculos[j].patente == v.principal for j in elegidos)}
            permitidos[p.id] = base & elegidos
        else:
            permitidos[p.id] = base
        if vehiculos and any(v.vuelta == 2 for v in vehiculos):
            # supermercados siempre en el primer viaje; con ventanas, la recarga solo lleva a
            # quien recibe a la tarde
            if p.tipo == "supermercado" or (usar_ventanas and not recibe_a_la_tarde(p)):
                permitidos[p.id] = {i for i in permitidos[p.id] if vehiculos[i].vuelta == 1}
    return permitidos, avisos


def _barrido_por_zonas(libres: list[str], por_zona: dict[str, list[Parada]], principales: list[int],
                       vehiculos: list[Vehiculo], carga: dict[int, float], duenos: dict[str, set[int]],
                       deposito: tuple[float, float]) -> list[str]:
    """Reparte los bloques sin camión asignado en sectores continuos.

    Los bloques se ordenan por lado del río, luego por el ángulo (desde el depósito) del centro
    de su zona y por último por el ángulo del propio bloque. Un camión deja de sumar bloques
    cuando cambia el lado del río o el bloque siguiente queda a más de CORTE_SECTOR_KM: así los bloques de una misma zona
    quedan juntos y cada camión toma un tramo continuo de esa secuencia. La demanda se reparte
    en proporción a la capacidad (pallets y clientes) de cada camión, para que salgan todos y
    lo que no entra se descarte en los bordes de cada tramo y no en un camión aparte.
    """
    avisos: list[str] = []
    cos = math.cos(math.radians(deposito[0]))

    def centro(ps: list[Parada]) -> tuple[float, float]:
        return sum(p.lat for p in ps) / len(ps), sum(p.lng for p in ps) / len(ps)

    def angulo(c: tuple[float, float]) -> float:
        return math.atan2(c[0] - deposito[0], (c[1] - deposito[1]) * cos)

    celda = CELDA_SIN_ZONA

    centros_zona: dict[str, list[Parada]] = {}
    for z in libres:
        if zona_base(z) not in ("", "Sin zona"):
            centros_zona.setdefault(zona_base(z), []).extend(por_zona[z])
    centros_zona = {g: centro(ps) for g, ps in centros_zona.items()}
    cache_grupo: dict[str, str] = {}

    def grupo(z: str) -> str:
        """Zona de My Maps del bloque. Fuera de los polígonos va con la zona más cercana (hasta
        ZONA_CERCANA_KM, por ejemplo las afueras de Chañar con Chañar); si no hay ninguna cerca,
        se agrupa por celdas de ~6 km para que los bloques de una misma localidad vayan juntos."""
        if z in cache_grupo:
            return cache_grupo[z]
        base = zona_base(z)
        if base not in ("", "Sin zona"):
            g = base
        else:
            la, ln = centro(por_zona[z])
            cerca = min(centros_zona, default=None,
                        key=lambda k: math.hypot(centros_zona[k][0] - la, (centros_zona[k][1] - ln) * cos))
            if cerca and math.hypot(centros_zona[cerca][0] - la, (centros_zona[cerca][1] - ln) * cos) * 111 <= ZONA_CERCANA_KM:
                g = cerca
            else:
                g = f"Sin zona·{math.floor(la / celda)}_{math.floor(ln / celda)}"
        cache_grupo[z] = g
        return g

    grupos: dict[str, list[Parada]] = {}
    for z in libres:
        grupos.setdefault(grupo(z), []).extend(por_zona[z])
    ang_grupo = {g: angulo(centro(ps)) for g, ps in grupos.items()}
    dist_grupo = {g: math.hypot(centro(ps)[0] - deposito[0], (centro(ps)[1] - deposito[1]) * cos) * 111.0
                  for g, ps in grupos.items()}

    def lado_de(z: str) -> str:
        ps = por_zona[z]
        return max({p.lado for p in ps}, key=lambda l: sum(p.pallets for p in ps if p.lado == l))

    def lado_de_puntos(ps: list[Parada]) -> str:
        return max({p.lado for p in ps}, key=lambda l: sum(p.pallets for p in ps if p.lado == l))

    def clave(z: str) -> tuple:
        ps = por_zona[z]
        g = grupo(z)
        lado = lado_de(z)
        # las localidades lejanas (Chañar, Villa Manzano, Cinco Saltos…) van primero, así reciben
        # camión propio antes de que se repartan los camiones de la ciudad
        lejana = 0 if dist_grupo[g] > LOCALIDAD_LEJANA_KM else 1
        return (lado, lejana, ang_grupo[g], g, angulo(centro(ps)))

    libres = sorted(libres, key=clave)
    todos = [i for i in principales if carga[i] < vehiculos[i].pallets * 0.5]
    if not todos:
        return [f"{len(libres)} bloques sin camión con lugar: solo se rutean si sobra"]
    pal_z = {z: sum(p.pallets for p in por_zona[z]) for z in libres}
    cli_z = {z: len({p.cliente for p in por_zona[z]}) for z in libres}
    total_pal, total_cli = sum(pal_z.values()), sum(cli_z.values())
    cap_pal = sum(max(vehiculos[i].pallets - carga[i], 0.1) for i in todos)

    def km(a: tuple[float, float], b: tuple[float, float]) -> float:
        return math.hypot(a[0] - b[0], (a[1] - b[1]) * cos) * 111.0

    # cada lado del río recibe camiones en proporción a su demanda (así un lado no se queda
    # con el resto de la flota y el otro con un solo camión para todo)
    lados: dict[str, list[str]] = {}
    for z in libres:
        lados.setdefault(lado_de(z), []).append(z)

    def peso(zs: list[str]) -> float:
        return sum(pal_z[z] for z in zs) / max(total_pal, 0.1) + sum(cli_z[z] for z in zs) / max(total_cli, 1)

    reparto: dict[str, list[int]] = {}
    libres_camiones = list(todos)
    orden_lados = sorted(lados, key=lambda l: peso(lados[l]))
    for n, l in enumerate(orden_lados):
        if n == len(orden_lados) - 1:
            cant = len(libres_camiones)
        else:
            cant = max(1, round(len(todos) * peso(lados[l]) / max(sum(peso(v) for v in lados.values()), 1e-9)))
            cant = min(cant, len(libres_camiones) - (len(orden_lados) - 1 - n))
        reparto[l], libres_camiones = libres_camiones[:cant], libres_camiones[cant:]

    pendientes: list[str] = []
    sector: dict[int, list[Parada]] = {}
    for l, zs in lados.items():
        camiones = reparto.get(l) or todos[-1:]
        _tramos(zs, camiones, vehiculos, carga, duenos, por_zona, pal_z, cli_z, centro, km,
                pendientes, sector, avisos, grupo)
    _compactar(sector, duenos, por_zona, pal_z, cli_z, vehiculos, centro, km, lado_de, total_pal, total_cli, todos)
    if VECINOS_POR_SECTOR:
        # cada bloque también lo puede tomar el camión del sector vecino (mismo lado del río), así
        # si un camión se llena, sus clientes chicos los puede levantar el de al lado
        orden = [i for i in todos if i in sector]
        lado_sec = {i: lado_de_puntos(sector[i]) for i in orden}
        for z, ids in list(duenos.items()):
            if z not in pal_z or len(ids) != 1:
                continue
            (i,) = ids
            if i not in orden:
                continue
            j = orden.index(i)
            for vec in orden[max(j - VECINOS_POR_SECTOR, 0): j + VECINOS_POR_SECTOR + 1]:
                if lado_sec[vec] == lado_sec[i] and km(centro(sector[vec]), centro(por_zona[z])) <= CORTE_SECTOR_KM:
                    ids.add(vec)
    for z in pendientes:
        c = centro(por_zona[z])
        if not sector:
            break
        i = min(sector, key=lambda j: km(centro(sector[j]), c))
        duenos[z] = {i}
        carga[i] += pal_z[z]
    if total_pal > cap_pal:
        avisos.append(f"La demanda sin camión fijo ({total_pal:.1f} pallets) supera la capacidad libre "
                      f"({cap_pal:.1f}); en cada sector queda afuera lo que no entra")
    return avisos


def _tramos(libres, camiones, vehiculos, carga, duenos, por_zona, pal_z, cli_z, centro, km,
            pendientes, sector, avisos, grupo) -> None:
    """Parte la secuencia de bloques de un lado del río en tramos continuos, uno por camión."""
    total_pal = sum(pal_z[z] for z in libres)
    total_cli = sum(cli_z[z] for z in libres)
    cap_pal = sum(max(vehiculos[i].pallets - carga[i], 0.1) for i in camiones)
    cap_cli = sum(vehiculos[i].max_clientes for i in camiones)
    cuota_pal = {i: max(total_pal, 0.1) * max(vehiculos[i].pallets - carga[i], 0.1) / cap_pal for i in camiones}
    cuota_cli = {i: max(total_cli, 1) * vehiculos[i].max_clientes / cap_cli for i in camiones}

    def lado_de(z: str) -> str:
        ps = por_zona[z]
        return max({p.lado for p in ps}, key=lambda l: sum(p.pallets for p in ps if p.lado == l))

    ultimo = ""
    k, pal, cli = 0, 0.0, 0
    puntos: list[Parada] = []
    for z in libres:
        i = camiones[k]
        llena = max(pal / cuota_pal[i], cli / cuota_cli[i]) if (pal or cli) else 0.0
        mitad = max((pal + pal_z[z] / 2) / cuota_pal[i], (cli + cli_z[z] / 2) / cuota_cli[i])
        # cortar también cuando el bloque siguiente queda lejos de lo que ya lleva el camión:
        # así un tramo no junta, por ejemplo, Cipolletti con Cinco Saltos
        dist = km(centro(puntos), centro(por_zona[z])) if puntos else 0.0
        cambia_lado = bool(puntos and lado_de(z) != lado_de(ultimo))
        # si el camión ya está casi lleno, no sumarle la punta de otra zona: esa zona arranca
        # con el camión siguiente
        otra_zona = bool(puntos) and grupo(z) != grupo(ultimo) and llena >= CORTE_ZONA_LLENO
        lejos = (dist > CORTE_SECTOR_KM and llena >= 0.5) or cambia_lado or otra_zona
        if mitad > 1 and not lejos and puntos and grupo(z) == grupo(ultimo):
            # no dejar la cola chica de una zona para el camión siguiente (que después seguiría
            # en otra zona lejos): si lo que falta de esta zona es poco, lo intenta este camión
            idx = libres.index(z)
            cola = [x for x in libres[idx:] if grupo(x) == grupo(z)]
            if max(sum(pal_z[x] for x in cola) / cuota_pal[i], sum(cli_z[x] for x in cola) / cuota_cli[i]) < COLA_ZONA:
                mitad = 0.0
        if llena > 0 and (mitad > 1 or lejos):
            if k + 1 < len(camiones):
                k, pal, cli = k + 1, 0.0, 0
                puntos = []
                i = camiones[k]
                # lo que falta repartir se recalcula sobre los camiones que quedan: si hubo cortes
                # por distancia, los siguientes sectores crecen y no sobra todo para el último
                resto = libres[libres.index(z):]
                rp, rc = sum(pal_z[x] for x in resto), sum(cli_z[x] for x in resto)
                quedan = camiones[k:]
                cp = sum(max(vehiculos[j].pallets - carga[j], 0.1) for j in quedan)
                cc = sum(vehiculos[j].max_clientes for j in quedan)
                for j in quedan:
                    cuota_pal[j] = max(rp, 0.1) * max(vehiculos[j].pallets - carga[j], 0.1) / cp
                    cuota_cli[j] = max(rc, 1) * vehiculos[j].max_clientes / cc
            elif lejos or llena > 1.5:
                # ya no quedan camiones: el bloque va al sector más cercano (y si no entra, queda
                # sin rutear) en vez de colgarse del último camión y alargarle la ruta
                pendientes.append(z)
                continue
        puntos.extend(por_zona[z])
        sector.setdefault(i, []).extend(por_zona[z])
        ultimo = z
        duenos[z] = {i}
        if pal_z[z] > vehiculos[i].pallets and k + 1 < len(camiones):
            duenos[z].add(camiones[k + 1])
            avisos.append(f"El bloque {z} ({pal_z[z]:.1f} pallets) no entra en un camión: se reparte entre dos")
        pal += pal_z[z]
        cli += cli_z[z]
        carga[i] += pal_z[z]


def _compactar(sector, duenos, por_zona, pal_z, cli_z, vehiculos, centro, km, lado_de,
               total_pal, total_cli, camiones, vueltas: int = 3) -> None:
    """Mejora el reparto del barrido: cada bloque pasa al camión cuyo sector tiene el centro
    más cercano (del mismo lado del río), si ese camión no queda sobrecargado. Corrige los
    camiones que el barrido dejó con puntas sueltas de varias zonas."""
    cap_pal = sum(vehiculos[i].pallets for i in camiones) or 1
    cap_cli = sum(vehiculos[i].max_clientes for i in camiones) or 1
    tope_pal = {i: 1.15 * total_pal * vehiculos[i].pallets / cap_pal for i in camiones}
    tope_cli = {i: 1.15 * total_cli * vehiculos[i].max_clientes / cap_cli for i in camiones}
    for _ in range(vueltas):
        bloques = {i: [z for z, ids in duenos.items() if ids == {i} and z in pal_z] for i in sector}
        centros = {i: centro([p for z in zs for p in por_zona[z]]) for i, zs in bloques.items() if zs}
        lado_sec = {i: lado_de(max(zs, key=lambda z: pal_z[z])) for i, zs in bloques.items() if zs}
        carga_p = {i: sum(pal_z[z] for z in zs) for i, zs in bloques.items()}
        carga_c = {i: sum(cli_z[z] for z in zs) for i, zs in bloques.items()}
        cambios = 0
        for i, zs in bloques.items():
            for z in zs:
                c = centro(por_zona[z])
                actual = km(centros[i], c)
                mejor = min((j for j in centros if lado_sec[j] == lado_de(z)), key=lambda j: km(centros[j], c), default=i)
                if mejor == i or km(centros[mejor], c) > actual * 0.7:
                    continue
                if carga_p[mejor] + pal_z[z] > tope_pal.get(mejor, 0) or carga_c[mejor] + cli_z[z] > tope_cli.get(mejor, 0):
                    continue
                duenos[z] = {mejor}
                carga_p[mejor] += pal_z[z]; carga_c[mejor] += cli_z[z]
                carga_p[i] -= pal_z[z]; carga_c[i] -= cli_z[z]
                cambios += 1
        if not cambios:
            break


# ---------------------------------------------------------------- fase 2

def resolver(paradas: list[Parada], vehiculos: list[Vehiculo], deposito: tuple[float, float],
             dur: list[list[int]], dist: list[list[int]], permitidos: dict[str, set[int]],
             op: Opciones) -> Resultado:
    """dur/dist: matrices con el depósito en el índice 0 y las paradas en el orden dado."""
    n = len(paradas) + 1
    nv = len(vehiculos)
    if nv == 0:
        return Resultado([], [(p, "no hay camiones disponibles") for p in paradas], [])
    servicio = [0] + [int(p.servicio_min * 60) for p in paradas]

    def construir(fijos: dict[int, int | None] | None, solo_super: bool = False):
        """fijos: nodo -> camión obligatorio, o None para dejarlo afuera (etapa de supermercados)."""
        mgr = pywrapcp.RoutingIndexManager(n, nv, 0)
        rt = pywrapcp.RoutingModel(mgr)

        servicio = [0] + [int(p.servicio_min * 60) for p in paradas]
        lado = [None] + [p.lado for p in paradas]

        def costo(i, j):
            a, b = mgr.IndexToNode(i), mgr.IndexToNode(j)
            c = dur[a][b]
            if a and b and lado[a] != lado[b]:
                c += op.penalidad_cruce_rio_s
            return c

        rt.SetArcCostEvaluatorOfAllVehicles(rt.RegisterTransitCallback(costo))

        def transito(i, j):
            a, b = mgr.IndexToNode(i), mgr.IndexToNode(j)
            return dur[a][b] + servicio[a]

        t_cb = rt.RegisterTransitCallback(transito)
        rt.AddDimension(t_cb, 24 * 3600, 24 * 3600, False, "tiempo")
        tiempo = rt.GetDimensionOrDie("tiempo")

        pal = [0] + [int(round(p.pallets * P)) for p in paradas]
        rt.AddDimensionWithVehicleCapacity(
            rt.RegisterUnaryTransitCallback(lambda i: pal[mgr.IndexToNode(i)]), 0,
            [int(v.pallets * P) for v in vehiculos], True, "pallets")
        # varias partes del mismo cliente en un camión cuentan como un solo cliente
        primera = {}
        cuenta = [0]
        for p in paradas:
            cuenta.append(0 if p.cliente in primera else 1)
            primera.setdefault(p.cliente, True)
        rt.AddDimensionWithVehicleCapacity(
            rt.RegisterUnaryTransitCallback(lambda i: cuenta[mgr.IndexToNode(i)]), 0,
            [v.max_clientes for v in vehiculos], True, "clientes")

        for k, v in enumerate(vehiculos):
            tiempo.CumulVar(rt.Start(k)).SetRange(*v.salida)
            tiempo.SetSpanUpperBoundForVehicle(v.jornada_max_s, k)
            tiempo.SetCumulVarSoftUpperBound(rt.End(k), v.salida[1] + op.tiempo_en_ruta_ideal_s, 5)
            if op.modo == "ocupacion":
                rt.SetFixedCostOfVehicle(op.costo_fijo_ocupacion, k)
            elif solo_super and v.tipos_permitidos is None:
                # en la etapa de supermercados se llenan primero los camiones exclusivos
                rt.SetFixedCostOfVehicle(20000, k)
        if op.modo == "todos":
            tiempo.SetGlobalSpanCostCoefficient(2)

        # segunda vuelta: sale después de que vuelve el viaje 1 y la jornada total no pasa el máximo
        solver = rt.solver()
        idx = {v.patente: k for k, v in enumerate(vehiculos) if v.vuelta == 1}
        carga_dim = rt.GetDimensionOrDie("pallets")
        for k, v in enumerate(vehiculos):
            if v.vuelta == 2 and op.recarga_ocupacion_min > 0:
                # idealmente la recarga sale con 60% o más: si sale con menos, se penaliza pero se permite
                carga_dim.SetCumulVarSoftLowerBound(rt.End(k), int(v.pallets * P * op.recarga_ocupacion_min),
                                                    op.penalidad_recarga_baja)
            if v.vuelta == 2 and v.principal in idx:
                k1 = idx[v.principal]
                solver.Add(tiempo.CumulVar(rt.End(k1)) <= tiempo.CumulVar(rt.Start(k)))
                solver.Add(tiempo.CumulVar(rt.End(k)) - tiempo.CumulVar(rt.Start(k1)) <= v.jornada_max_s)

        for j, p in enumerate(paradas, start=1):
            ix = mgr.NodeToIndex(j)
            es_super = p.tipo == "supermercado"
            pen = op.penalidad_sin_rutear * (op.prioridad_supermercado if es_super else 1)
            rt.AddDisjunction([ix], int(pen))
            perm = permitidos.get(p.id)
            if fijos is not None and fijos.get(j) is not None:
                rt.ActiveVar(ix).SetValue(1)
                rt.VehicleVar(ix).SetValue(fijos[j])
            elif fijos is not None and fijos.get(j, -1) is None:
                rt.ActiveVar(ix).SetValue(0)
            elif perm is not None and len(perm) < nv:
                # -1 = no atendida (la disyunción la penaliza); SetAllowedVehiclesForIndex falla en algunas versiones
                rt.VehicleVar(ix).SetValues([-1] + sorted(perm))
            if p.ventana and op.usar_ventanas:
                tiempo.SetCumulVarSoftLowerBound(ix, p.ventana[0], op.penalidad_fuera_horario_por_s)
                tiempo.SetCumulVarSoftUpperBound(ix, p.ventana[1], op.penalidad_fuera_horario_por_s)

        for k in range(nv):
            rt.AddVariableMinimizedByFinalizer(tiempo.CumulVar(rt.Start(k)))
            rt.AddVariableMinimizedByFinalizer(tiempo.CumulVar(rt.End(k)))
        return mgr, rt, tiempo

    params = pywrapcp.DefaultRoutingSearchParameters()
    params.first_solution_strategy = routing_enums_pb2.FirstSolutionStrategy.PARALLEL_CHEAPEST_INSERTION
    params.local_search_metaheuristic = routing_enums_pb2.LocalSearchMetaheuristic.GUIDED_LOCAL_SEARCH
    supers = [j for j, p in enumerate(paradas, start=1) if p.tipo == "supermercado"]
    sol = None
    t1 = 0
    if supers and op.prioridad_supermercado > 1:
        # Darian 23/12: un supermercado entra antes que varios clientes chicos. El optimizador
        # no saca de a varios clientes para hacerle lugar, así que primero se ubican solo los
        # supermercados y después se arma el resto alrededor, con cada supermercado fijo en su camión.
        t1 = max(1, op.segundos_busqueda // 6)
        mgr, rt, tiempo = construir({j: None for j in range(1, n) if j not in supers}, solo_super=True)
        params.time_limit.seconds = t1
        s1 = rt.SolveWithParameters(params)
        if s1 is not None:
            fijos: dict[int, int | None] = {}
            for k in range(nv):
                i = s1.Value(rt.NextVar(rt.Start(k)))
                while not rt.IsEnd(i):
                    fijos[mgr.IndexToNode(i)] = k
                    i = s1.Value(rt.NextVar(i))
            mgr, rt, tiempo = construir(fijos)
            params.time_limit.seconds = max(1, op.segundos_busqueda - t1)
            sol = rt.SolveWithParameters(params)
    if sol is None:
        mgr, rt, tiempo = construir(None)
        params.time_limit.seconds = max(1, op.segundos_busqueda - t1)
        sol = rt.SolveWithParameters(params)
    if sol is None:
        return Resultado([], [(p, "el optimizador no encontró solución") for p in paradas], ["Sin solución"])

    rutas: list[Ruta] = []
    atendidas: set[int] = set()
    for k, v in enumerate(vehiculos):
        i = rt.Start(k)
        visitas: list[Visita] = []
        metros = 0
        while not rt.IsEnd(i):
            sig = sol.Value(rt.NextVar(i))
            a, b = mgr.IndexToNode(i), mgr.IndexToNode(sig)
            metros += dist[a][b]
            if b:
                p = paradas[b - 1]
                llegada = sol.Value(tiempo.CumulVar(sig))
                fuera = fuera_de_ventana(p, llegada)
                visitas.append(Visita(p, llegada, fuera))
                atendidas.add(b)
            i = sig
        if not visitas:
            continue
        rutas.append(Ruta(
            vehiculo=v, visitas=visitas,
            salida_s=sol.Value(tiempo.CumulVar(rt.Start(k))),
            # la vuelta real: última entrega + su demora + viaje al depósito (el acumulado del
            # final puede tener holgura y mostrar horas que no son)
            regreso_s=visitas[-1].llegada_s + servicio[paradas.index(visitas[-1].parada) + 1]
            + dur[paradas.index(visitas[-1].parada) + 1][0],
            pallets=sum(x.parada.pallets for x in visitas),
            kg=sum(x.parada.kg for x in visitas),
            bultos=sum(x.parada.bultos for x in visitas),
            zonas=sorted({zona_base(x.parada.zona) for x in visitas if x.parada.zona}),
            distancia_m=metros,
        ))
    sin = [(p, motivo_sin_rutear(p, vehiculos, permitidos)) for j, p in enumerate(paradas, start=1) if j not in atendidas]
    return Resultado(rutas, sin, [])


def motivo_sin_rutear(p: Parada, vehiculos: list[Vehiculo], permitidos: dict[str, set[int]]) -> str:
    perm = permitidos.get(p.id, set())
    if not perm:
        return "ningún camión puede atender este cliente (tipo o zona)"
    if all(vehiculos[i].pallets < p.pallets for i in perm):
        return "el pedido no entra en los camiones permitidos"
    return "no alcanzó la capacidad o la jornada de los camiones de su zona"
