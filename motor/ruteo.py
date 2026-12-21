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
    ventana: tuple[int, int] | None = None  # segundos desde 00:00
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
    penalidad_sin_rutear: int = 10_000_000
    costo_fijo_ocupacion: int = 500_000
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
                servicio_min=p.servicio_min, ventana=p.ventana, tipo=p.tipo, zona=p.zona,
                lado=p.lado, parte=k + 1, partes=n,
            ))
    return resultado


def asignar_zonas(paradas: list[Parada], vehiculos: list[Vehiculo], deposito: tuple[float, float]) -> tuple[dict[str, set[int]], list[str]]:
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
        d = {i for i in principales if z in vehiculos[i].zonas}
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
    libres_sin_lugar: list[str] = []
    if libres:
        # barrido por ángulo desde el depósito: cada camión toma un sector continuo de bloques
        def angulo(z: str) -> float:
            ps = por_zona[z]
            la, lo = sum(p.lat for p in ps) / len(ps), sum(p.lng for p in ps) / len(ps)
            return math.atan2(la - deposito[0], (lo - deposito[1]) * math.cos(math.radians(deposito[0])))

        libres.sort(key=angulo)
        libres_camion = [i for i in principales if carga[i] < vehiculos[i].pallets * 0.5]
        k = 0
        clientes_en = {i: 0 for i in principales}
        for z in libres:
            pal = sum(p.pallets for p in por_zona[z])
            ncli = len({p.cliente for p in por_zona[z]})
            while k < len(libres_camion):
                i = libres_camion[k]
                if carga[i] + pal <= vehiculos[i].pallets + 1e-9 and clientes_en[i] + ncli <= vehiculos[i].max_clientes:
                    duenos[z] = {i}
                    carga[i] += pal
                    clientes_en[i] += ncli
                    break
                if carga[i] == 0 and pal > vehiculos[i].pallets:
                    # un bloque más grande que un camión: se reparte entre este y el siguiente
                    duenos[z] = {i} | ({libres_camion[k + 1]} if k + 1 < len(libres_camion) else set())
                    avisos.append(f"La zona {z} ({pal:.1f} pallets) no entra en un solo camión: se reparte entre dos")
                    k += 2
                    break
                k += 1
            else:
                libres_sin_lugar.append(z)
        # bloques que no entraron en el barrido: van enteros al camión más cercano que tenga lugar
        def centro_de(i: int) -> tuple[float, float]:
            pts = [(p.lat, p.lng) for zz, ids in duenos.items() if i in ids and zz in por_zona for p in por_zona[zz]]
            return (sum(a for a, _ in pts) / len(pts), sum(b for _, b in pts) / len(pts)) if pts else deposito

        sin_lugar_final = []
        for z in sorted(libres_sin_lugar, key=lambda z: sum(p.pallets for p in por_zona[z])):
            ps = por_zona[z]
            pal = sum(p.pallets for p in ps)
            ncli = len({p.cliente for p in ps})
            cz = (sum(p.lat for p in ps) / len(ps), sum(p.lng for p in ps) / len(ps))
            cand = sorted((i for i in libres_camion
                           if carga[i] + pal <= vehiculos[i].pallets + 1e-9 and clientes_en[i] + ncli <= vehiculos[i].max_clientes),
                          key=lambda i: haversine_m(*cz, *centro_de(i)))
            if cand:
                duenos[z] = {cand[0]}
                carga[cand[0]] += pal
                clientes_en[cand[0]] += ncli
            else:
                sin_lugar_final.append(z)
        libres_sin_lugar = sin_lugar_final
        if libres_sin_lugar:
            avisos.append(f"{len(libres_sin_lugar)} bloques no entran en la flota del día; solo se rutean si sobra lugar")

    permitidos: dict[str, set[int]] = {}
    for p in paradas:
        base = {i for i, v in enumerate(vehiculos) if compatible(v, p)}
        if especial(p):
            elegidos = {i for i in restringidos if compatible(vehiculos[i], p)} | duenos.get(p.zona or "", set())
            permitidos[p.id] = base & elegidos
        elif p.zona and p.zona in duenos:
            elegidos = duenos[p.zona]
            # la segunda vuelta de un camión puede atender sus mismas zonas
            elegidos = elegidos | {i for i, v in enumerate(vehiculos) if v.principal and any(vehiculos[j].patente == v.principal for j in elegidos)}
            permitidos[p.id] = base & elegidos
        else:
            permitidos[p.id] = base
        if vehiculos and any(v.vuelta == 2 for v in vehiculos):
            tarde = p.ventana is not None and p.ventana[1] > 13 * 3600 and p.ventana[0] >= 13 * 3600
            if not tarde:
                permitidos[p.id] = {i for i in permitidos[p.id] if vehiculos[i].vuelta == 1}
    return permitidos, avisos


# ---------------------------------------------------------------- fase 2

def resolver(paradas: list[Parada], vehiculos: list[Vehiculo], deposito: tuple[float, float],
             dur: list[list[int]], dist: list[list[int]], permitidos: dict[str, set[int]],
             op: Opciones) -> Resultado:
    """dur/dist: matrices con el depósito en el índice 0 y las paradas en el orden dado."""
    n = len(paradas) + 1
    nv = len(vehiculos)
    if nv == 0:
        return Resultado([], [(p, "no hay camiones disponibles") for p in paradas], [])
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
    if op.modo == "todos":
        tiempo.SetGlobalSpanCostCoefficient(2)

    # segunda vuelta: sale después de que vuelve el viaje 1 y la jornada total no pasa el máximo
    solver = rt.solver()
    idx = {v.patente: k for k, v in enumerate(vehiculos) if v.vuelta == 1}
    for k, v in enumerate(vehiculos):
        if v.vuelta == 2 and v.principal in idx:
            k1 = idx[v.principal]
            solver.Add(tiempo.CumulVar(rt.End(k1)) <= tiempo.CumulVar(rt.Start(k)))
            solver.Add(tiempo.CumulVar(rt.End(k)) - tiempo.CumulVar(rt.Start(k1)) <= v.jornada_max_s)

    for j, p in enumerate(paradas, start=1):
        ix = mgr.NodeToIndex(j)
        rt.AddDisjunction([ix], op.penalidad_sin_rutear)
        perm = permitidos.get(p.id)
        if perm is not None and len(perm) < nv:
            # -1 = no atendida (la disyunción la penaliza); SetAllowedVehiclesForIndex falla en algunas versiones
            rt.VehicleVar(ix).SetValues([-1] + sorted(perm))
        if p.ventana:
            tiempo.SetCumulVarSoftLowerBound(ix, p.ventana[0], op.penalidad_fuera_horario_por_s)
            tiempo.SetCumulVarSoftUpperBound(ix, p.ventana[1], op.penalidad_fuera_horario_por_s)

    for k in range(nv):
        rt.AddVariableMinimizedByFinalizer(tiempo.CumulVar(rt.Start(k)))
        rt.AddVariableMinimizedByFinalizer(tiempo.CumulVar(rt.End(k)))

    params = pywrapcp.DefaultRoutingSearchParameters()
    params.first_solution_strategy = routing_enums_pb2.FirstSolutionStrategy.PARALLEL_CHEAPEST_INSERTION
    params.local_search_metaheuristic = routing_enums_pb2.LocalSearchMetaheuristic.GUIDED_LOCAL_SEARCH
    params.time_limit.seconds = op.segundos_busqueda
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
                fuera = bool(p.ventana and not (p.ventana[0] <= llegada <= p.ventana[1]))
                visitas.append(Visita(p, llegada, fuera))
                atendidas.add(b)
            i = sig
        if not visitas:
            continue
        rutas.append(Ruta(
            vehiculo=v, visitas=visitas,
            salida_s=sol.Value(tiempo.CumulVar(rt.Start(k))),
            regreso_s=sol.Value(tiempo.CumulVar(rt.End(k))),
            pallets=sum(x.parada.pallets for x in visitas),
            kg=sum(x.parada.kg for x in visitas),
            bultos=sum(x.parada.bultos for x in visitas),
            zonas=sorted({x.parada.zona for x in visitas if x.parada.zona}),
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
