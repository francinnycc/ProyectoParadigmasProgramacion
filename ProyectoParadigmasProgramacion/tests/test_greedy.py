from datetime import datetime, timedelta, timezone

import pytest

from planificador.excepciones import CicloDependenciasError, ValidacionError
from planificador.greedy import ordenar_actividades, planificar_greedy
from planificador.models import Actividad, Asignacion, Escenario, Intervalo, RecursoHumano
from planificador.reports import Incidencia
from planificador.rules_engine import MotorReglas


def hora(valor):
    return datetime(2026, 12, 1) + timedelta(hours=valor)


def recurso(id="R1", capacidad=1, periodos=((8, 18),), costo=100, **opciones):
    return RecursoHumano(
        id, id, capacidad, [Intervalo(hora(i), hora(f)) for i, f in periodos],
        costo, opciones.get("habilidades", ("redes",)), opciones.get("estado", "ACTIVO"),
    )


def actividad(id="A1", duracion=2, prioridad="ALTA", inicio=8, limite=14, **opciones):
    return Actividad(
        id, id, duracion, prioridad, hora(inicio), hora(limite),
        opciones.get("cantidad", 1), opciones.get("habilidades", ("redes",)),
        opciones.get("dependencias", ()), opciones.get("estado", "PENDIENTE"),
    )


def escenario(recursos=(), actividades=()):
    resultado = Escenario("E1", "Prueba", semilla=7)
    for r in recursos:
        resultado.agregar_recurso(r)
    for a in actividades:
        resultado.agregar_actividad(a)
    return resultado


def test_orden_prioridad_limite_id():
    tareas = [actividad("Z", prioridad="BAJA"), actividad("B"),
              actividad("A"), actividad("C", limite=12)]
    assert [a.id for a in ordenar_actividades(tareas)] == ["C", "A", "B", "Z"]


def test_plan_factible_costos_y_no_mutacion():
    e = escenario([recurso()], [actividad(), actividad("A2")])
    antes = e.resumen()
    resultado = planificar_greedy(e)
    assert resultado.reporte.factible
    assert [(a.inicio, a.fin) for a in resultado.asignaciones] == [
        (hora(8), hora(10)), (hora(10), hora(12)),
    ]
    assert resultado.metricas.costo_total == pytest.approx(440)
    assert all(a.esta_pendiente() for a in e.actividades)
    assert e.resumen() == antes
    assert not resultado.pendientes


def test_dependiente_prioritario_espera_predecesora():
    e = escenario([recurso()], [actividad("P", prioridad="BAJA"),
        actividad("H", prioridad="CRITICA", dependencias=("P",)), actividad("Z")])
    r = planificar_greedy(e)
    assert [a.actividad_id for a in r.asignaciones] == ["Z", "P", "H"]
    assert r.asignaciones[-1].inicio == hora(12)
    assert r.reporte.factible


def test_dependencia_completada_y_cancelada():
    e = escenario([recurso()], [actividad("P", estado="COMPLETADA"),
        actividad("C", estado="CANCELADA"), actividad("H", dependencias=("P",)),
        actividad("X", dependencias=("C",))])
    r = planificar_greedy(e)
    assert [a.actividad_id for a in r.asignaciones] == ["H"]
    assert r.pendientes[0].actividad_id == "X"
    assert "C" in r.pendientes[0].motivo


def test_dependencia_bloqueada_por_predecesora_sin_recursos():
    e = escenario([recurso()], [actividad("P", habilidades=("otra",)),
        actividad("H", dependencias=("P",))])
    r = planificar_greedy(e)
    assert len(r.pendientes) == 2
    assert "habilidades" in r.pendientes[0].motivo
    assert "P" in r.pendientes[1].motivo


def test_capacidad_concurrente():
    e = escenario([recurso(capacidad=2)], [actividad("A1"), actividad("A2"), actividad("A3")])
    r = planificar_greedy(e)
    assert [a.inicio for a in r.asignaciones] == [hora(8), hora(8), hora(10)]
    assert r.reporte.factible


def test_cantidad_distinta_y_costo_desempate():
    e = escenario([recurso("R3", costo=200), recurso("R2"), recurso("R1")],
                  [actividad(cantidad=2)])
    r = planificar_greedy(e)
    assert r.asignaciones[0].recursos_ids == ("R1", "R2")
    assert r.asignaciones[0].costo == pytest.approx(440)


def test_primero_horario_temprano_luego_costo():
    e = escenario([recurso("Caro", costo=200), recurso("Barato", periodos=((9, 18),), costo=1)],
                  [actividad()])
    assert planificar_greedy(e).asignaciones[0].recursos_ids == ("Caro",)


@pytest.mark.parametrize("periodos,inicio", [
    (((8, 9), (9, 10)), 8),
    (((8, 9), (10, 13)), 10),
    (((8, 9.5), (9, 11)), 8),
])
def test_periodos_contiguos_huecos_y_solapes(periodos, inicio):
    e = escenario([recurso(periodos=periodos)], [actividad()])
    r = planificar_greedy(e)
    assert r.asignaciones[0].inicio == hora(inicio)
    assert r.reporte.factible


def test_disponibilidad_simultanea():
    e = escenario([recurso("R1", periodos=((8, 10),)),
                   recurso("R2", periodos=((10, 12),))], [actividad(cantidad=2)])
    r = planificar_greedy(e)
    assert not r.asignaciones
    assert "simultánea" in r.pendientes[0].motivo


@pytest.mark.parametrize("recursos,motivo", [
    ([], "activos"), ([recurso(estado="INACTIVO")], "activos"),
    ([recurso(habilidades=("otra",))], "habilidades"),
    ([recurso(periodos=((8, 9),))], "disponibilidad"),
])
def test_motivos_pendientes(recursos, motivo):
    r = planificar_greedy(escenario(recursos, [actividad()]))
    assert motivo in r.pendientes[0].motivo
    assert r.metricas.actividades_pendientes == 1


def test_no_confundir_cantidad_con_capacidad():
    r = planificar_greedy(escenario([recurso(capacidad=10)], [actividad(cantidad=2)]))
    assert not r.asignaciones
    assert "insuficientes" in r.pendientes[0].motivo


def test_retraso_es_penalizacion():
    e = escenario([recurso(periodos=((15, 18),))], [actividad(limite=14)])
    r = planificar_greedy(e)
    assert r.reporte.factible
    assert r.metricas.retraso_total_horas == 3
    assert r.metricas.actividades_retrasadas == 1


def test_existentes_y_dependencias():
    e = escenario([recurso()], [actividad("P", estado="ASIGNADA"),
                               actividad("H", dependencias=("P",))])
    previas = [Asignacion("P", ("R1",), hora(8), hora(10), 220)]
    r = planificar_greedy(e, previas)
    assert len(previas) == 1
    assert r.asignaciones[0] is previas[0]
    assert r.asignaciones[1].inicio == hora(10)
    assert not r.pendientes


def test_asignada_sin_asignacion():
    r = planificar_greedy(escenario([recurso()], [actividad(estado="ASIGNADA")]))
    assert "ASIGNADA" in r.pendientes[0].motivo


def test_plan_inicial_invalido():
    e = escenario([recurso()], [actividad()])
    with pytest.raises(ValidacionError):
        planificar_greedy(e, [Asignacion("A1", ("R1",), hora(7), hora(9), 0)])


def test_capacidad_ocupada_sin_horario_alternativo():
    e = escenario([recurso(periodos=((8, 10),))], [actividad("A1"), actividad("A2")])
    r = planificar_greedy(e)
    assert "Capacidad ocupada" in r.pendientes[0].motivo


def test_regla_adicional_prueba_otro_grupo():
    def regla(contexto):
        for a in contexto.asignaciones:
            if "R1" in a.recursos_ids:
                yield Incidencia("EXTRA", a.actividad_id, "No usar R1")
    e = escenario([recurso("R1", costo=1), recurso("R2")], [actividad()])
    r = planificar_greedy(e, motor=MotorReglas([regla]))
    assert r.asignaciones[0].recursos_ids == ("R2",)


def test_regla_adicional_rechaza_todo():
    def regla(contexto):
        for a in contexto.asignaciones:
            yield Incidencia("EXTRA", a.actividad_id, "No permitido")
    r = planificar_greedy(escenario([recurso()], [actividad()]), motor=MotorReglas([regla]))
    assert "No permitido" in r.pendientes[0].motivo


def test_ciclo_mutado():
    e = escenario([recurso()], [actividad("A1"), actividad("A2")])
    e.obtener_actividad("A1").dependencias = ("A2",)
    e.obtener_actividad("A2").dependencias = ("A1",)
    with pytest.raises(CicloDependenciasError):
        planificar_greedy(e)


def test_fechas_incompatibles():
    e = escenario([recurso()], [actividad()])
    e.obtener_recurso("R1").disponibilidad = [Intervalo(
        hora(8).replace(tzinfo=timezone.utc), hora(18).replace(tzinfo=timezone.utc),
    )]
    with pytest.raises(ValidacionError, match="comparables"):
        planificar_greedy(e)


def test_vacio_y_reproducible():
    assert planificar_greedy(escenario()).metricas.total_actividades == 0
    e = escenario([recurso()], [actividad()])
    assert planificar_greedy(e) == planificar_greedy(e)
