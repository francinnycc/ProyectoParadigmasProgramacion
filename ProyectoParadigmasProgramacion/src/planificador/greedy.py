from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from itertools import combinations

from .excepciones import ValidacionError
from .models import (
    Actividad, Asignacion, Escenario, EstadoActividad, Recurso, _validar_grafo,
)
from .metrics import MetricasPlanificacion, calcular_metricas
from .reports import ReporteValidacion
from .rules_engine import MotorReglas


@dataclass(frozen=True, slots=True)
class ActividadPendiente:
    actividad_id: str
    motivo: str


@dataclass(frozen=True, slots=True)
class ResultadoGreedy:
    asignaciones: tuple[Asignacion, ...]
    pendientes: tuple[ActividadPendiente, ...]
    metricas: MetricasPlanificacion
    reporte: ReporteValidacion


def ordenar_actividades(actividades: Iterable[Actividad]) -> tuple[Actividad, ...]:
    return tuple(sorted(
        actividades,
        key=lambda actividad: (-int(actividad.prioridad), actividad.fecha_limite, actividad.id),
    ))


# Comprobar cobertura continua, incluyendo periodos contiguos o solapados
def _cubre(recurso: Recurso, inicio: datetime, fin: datetime) -> bool:
    cubierto = inicio
    for periodo in sorted(recurso.disponibilidad, key=lambda p: p.inicio):
        if periodo.inicio > cubierto:
            break
        cubierto = max(cubierto, periodo.fin)
        if cubierto >= fin:
            return True
    return False


# Cada actividad ocupa una unidad de capacidad por recurso, según el motor
def _tiene_capacidad(
    recurso: Recurso, inicio: datetime, fin: datetime, plan: list[Asignacion],
) -> bool:
    ocupaciones = [
        a for a in plan
        if recurso.id in a.recursos_ids and a.inicio < fin and inicio < a.fin
    ]
    eventos = {inicio, *(a.inicio for a in ocupaciones if a.inicio > inicio)}
    return all(
        sum(a.inicio <= tiempo < a.fin for a in ocupaciones) < recurso.capacidad
        for tiempo in eventos
    )


class PlanificadorGreedy:
    def __init__(self, motor: MotorReglas | None = None) -> None:
        self._motor = motor if motor is not None else MotorReglas()

    def planificar(
        self, escenario: Escenario, existentes: Iterable[Asignacion] = (),
        *, orden: tuple[str, ...] | None = None,
        preferir_costo: frozenset[str] = frozenset(),
    ) -> ResultadoGreedy:
        """Crear un plan sin modificar el escenario ni las asignaciones previas."""
        plan = list(existentes)
        _validar_grafo({a.id: a for a in escenario.actividades})
        # Evitar comparaciones ambiguas entre fechas con y sin zona horaria.
        fechas = [
            fecha for a in escenario.actividades
            for fecha in (a.inicio_permitido, a.fecha_limite)
        ] + [
            fecha for r in escenario.recursos for p in r.disponibilidad
            for fecha in (p.inicio, p.fin)
        ] + [fecha for a in plan for fecha in (a.inicio, a.fin)]
        try:
            sorted(fechas)
        except TypeError as error:
            raise ValidacionError("fechas", "deben ser comparables entre sí") from error
        if not self._motor.validar(escenario, plan).factible:
            raise ValidacionError("existentes", "el plan inicial debe ser factible")

        por_actividad = {a.actividad_id: a for a in plan}
        restantes = list(ordenar_actividades(
            a for a in escenario.actividades
            if a.esta_pendiente() and a.id not in por_actividad
        ))
        if orden is not None:
            posiciones = {actividad_id: i for i, actividad_id in enumerate(orden)}
            restantes.sort(key=lambda actividad: posiciones.get(actividad.id, len(posiciones)))
        pendientes: list[ActividadPendiente] = []
        while restantes:
            # Elegir por prioridad entre las actividades cuyas dependencias están listas.
            lista = next((a for a in restantes if self._dependencias_listas(
                escenario, a, por_actividad
            )), None)
            if lista is None:
                for actividad in restantes:
                    faltantes = sorted(
                        d for d in actividad.dependencias
                        if not self._dependencia_lista(escenario, d, por_actividad)
                    )
                    pendientes.append(ActividadPendiente(
                        actividad.id, "Dependencias sin asignar o canceladas: " + ", ".join(faltantes),
                    ))
                break
            restantes.remove(lista)
            candidata, motivo = self._buscar(
                escenario, lista, plan, por_actividad, lista.id in preferir_costo
            )
            if candidata is None:
                pendientes.append(ActividadPendiente(lista.id, motivo))
            else:
                plan.append(candidata)
                por_actividad[lista.id] = candidata

        # Las actividades ya marcadas ASIGNADA necesitan su asignación de entrada.
        pendientes.extend(
            ActividadPendiente(a.id, "Estado ASIGNADA sin asignación previa suministrada")
            for a in escenario.actividades
            if a.estado is EstadoActividad.ASIGNADA and a.id not in por_actividad
        )
        asignaciones = tuple(plan)
        return ResultadoGreedy(
            asignaciones, tuple(pendientes),
            calcular_metricas(escenario, asignaciones, self._motor),
            self._motor.validar(escenario, asignaciones),
        )

    @staticmethod
    def _dependencia_lista(escenario, dependencia_id, por_actividad) -> bool:
        dependencia = escenario.obtener_actividad(dependencia_id)
        return dependencia is not None and dependencia.estado is not EstadoActividad.CANCELADA and (
            dependencia_id in por_actividad or dependencia.estado is EstadoActividad.COMPLETADA
        )

    def _dependencias_listas(self, escenario, actividad, por_actividad) -> bool:
        return all(
            self._dependencia_lista(escenario, d, por_actividad)
            for d in actividad.dependencias
        )

    def _buscar(self, escenario, actividad, plan, por_actividad, preferir_costo=False):
        activos = [r for r in escenario.recursos if r.esta_activo()]
        compatibles = [
            r for r in activos if r.tiene_habilidades(actividad.habilidades_requeridas)
        ]
        cantidad = actividad.cantidad_recursos
        if len(activos) < cantidad:
            return None, f"Recursos activos insuficientes: requiere {cantidad}, hay {len(activos)}"
        if len(compatibles) < cantidad:
            return None, (
                f"Recursos con habilidades compatibles insuficientes: "
                f"requiere {cantidad}, hay {len(compatibles)}"
            )

        minimo = max([
            actividad.inicio_permitido,
            *(por_actividad[d].fin for d in actividad.dependencias if d in por_actividad),
        ])
        # La disponibilidad solo mejora al abrir un periodo o finalizar una ocupación.
        inicios = {minimo}
        inicios.update(p.inicio for r in compatibles for p in r.disponibilidad if p.inicio >= minimo)
        inicios.update(a.fin for a in plan if a.fin >= minimo)
        hubo_cobertura = False
        hubo_capacidad = False
        rechazos: set[str] = set()
        compatibles.sort(key=lambda r: (r.calcular_costo(actividad.horas), r.id))
        mejor_por_costo = None
        for inicio in sorted(inicios):
            try:
                fin = inicio + actividad.duracion
            except OverflowError:
                continue
            cubren = [r for r in compatibles if _cubre(r, inicio, fin)]
            if len(cubren) < cantidad:
                continue
            hubo_cobertura = True
            libres = [r for r in cubren if _tiene_capacidad(r, inicio, fin, plan)]
            if len(libres) < cantidad:
                continue
            hubo_capacidad = True
            # Probar combinaciones permite respetar también reglas adicionales del motor.
            mejor = None
            for grupo in combinations(libres, cantidad):
                propuesta = Asignacion(
                    actividad.id, tuple(sorted(r.id for r in grupo)), inicio, fin,
                    sum(r.calcular_costo(actividad.horas) for r in grupo),
                )
                reporte = self._motor.validar_asignacion(escenario, propuesta, plan)
                if reporte.factible:
                    if mejor is None or (propuesta.costo, propuesta.recursos_ids) < (
                        mejor.costo, mejor.recursos_ids
                    ):
                        mejor = propuesta
                else:
                    rechazos.update(i.descripcion for i in reporte.incidencias)
            if mejor is not None:
                if not preferir_costo:
                    return mejor, ""
                if mejor_por_costo is None or mejor.costo < mejor_por_costo.costo:
                    mejor_por_costo = mejor
        if mejor_por_costo is not None:
            return mejor_por_costo, ""
        if not hubo_cobertura:
            return None, "Sin disponibilidad continua y simultánea para la duración requerida"
        if not hubo_capacidad:
            return None, "Capacidad ocupada en todos los horarios compatibles"
        return None, "Restricciones del motor: " + "; ".join(sorted(rechazos))


def planificar_greedy(
    escenario: Escenario, existentes: Iterable[Asignacion] = (),
    motor: MotorReglas | None = None,
) -> ResultadoGreedy:
    return PlanificadorGreedy(motor).planificar(escenario, existentes)
