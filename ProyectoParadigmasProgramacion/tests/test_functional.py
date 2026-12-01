import copy
from datetime import datetime, timedelta

import pytest

from planificador import (
    Actividad,
    Asignacion,
    Escenario,
    Intervalo,
    Prioridad,
    RecursoEquipo,
    RecursoHumano,
    UnidadOperativa,
)
from planificador import functional as fn

T0 = datetime(2026, 3, 2, 8, 0)


def h(horas: float) -> timedelta:
    return timedelta(hours=horas)


@pytest.fixture
def recursos():
    disp = [Intervalo(T0, T0 + h(16))]
    return (
        RecursoHumano("R001", "Ana", 1, disp, 1000.0, {"elec"}),
        RecursoEquipo("R002", "Bomba", 2, disp, 2000.0, {"bomba"}, "INACTIVO"),
        UnidadOperativa("R003", "Cuadrilla", 1, disp, 3000.0, {"campo"}),
    )


@pytest.fixture
def actividades():
    def act(id, dur, prio, limite):
        return Actividad(id, id, dur, prio, T0, T0 + h(limite), 1, {"elec"})

    return (
        act("A001", 4, Prioridad.ALTA, 10),
        act("A002", 2, Prioridad.BAJA, 20),
        act("A003", 3, Prioridad.ALTA, 5),
        act("A004", 1, Prioridad.CRITICA, 6),
    )


@pytest.fixture
def asignaciones(recursos):
    r1, _, r3 = recursos
    return (
        Asignacion("A001", ("R001",), T0, T0 + h(4), r1.costo_de(4)),
        Asignacion(
            "A003", ("R001", "R003"), T0 + h(4), T0 + h(8),
            r1.costo_de(4) + r3.costo_de(4),
        ),
    )


def test_filtrar_activos_equivalentes(recursos) -> None:
    assert fn.filtrar_activos_funcional(recursos) == fn.filtrar_activos_imperativo(
        recursos
    )


def test_filtrar_activos_excluye_inactivos(recursos) -> None:
    assert [r.id for r in fn.filtrar_activos_funcional(recursos)] == ["R001", "R003"]


def test_filtrar_activos_vacio() -> None:
    assert fn.filtrar_activos_funcional(()) == ()


def test_costo_total_ejemplo_enunciado() -> None:
    assert fn.costo_total_funcional([1000, 2000, 3000]) == 6000
    assert fn.costo_total_imperativo([1000, 2000, 3000]) == 6000


def test_costo_total_vacio() -> None:
    assert fn.costo_total_funcional([]) == fn.costo_total_imperativo([]) == 0


def test_costo_total_no_modifica_entrada() -> None:
    datos = [1000, 2000, 3000]
    copia = list(datos)
    fn.costo_total_funcional(datos)
    fn.costo_total_imperativo(datos)
    assert datos == copia


def test_costo_total_asignaciones_usa_recargos(asignaciones) -> None:
    # R001 humano +10 %, R003 unidad operativa +20 %
    esperado = 4 * 1000 * 1.10 + (4 * 1000 * 1.10 + 4 * 3000 * 1.20)
    assert fn.costo_total_asignaciones(asignaciones) == pytest.approx(esperado)


def test_costo_por_recurso(recursos, asignaciones) -> None:
    res = fn.costo_por_recurso(asignaciones, {r.id: r for r in recursos})
    assert res == {"R001": pytest.approx(8800.0), "R003": pytest.approx(14400.0)}


def test_costo_por_recurso_suma_igual_a_total(recursos, asignaciones) -> None:
    por_recurso = fn.costo_por_recurso(asignaciones, {r.id: r for r in recursos})
    assert sum(por_recurso.values()) == pytest.approx(
        fn.costo_total_asignaciones(asignaciones)
    )


def test_costo_por_recurso_id_inexistente(asignaciones) -> None:
    with pytest.raises(KeyError):
        fn.costo_por_recurso(asignaciones, {})


def test_agrupar_equivalentes(actividades) -> None:
    assert fn.agrupar_por_prioridad_funcional(
        actividades
    ) == fn.agrupar_por_prioridad_imperativo(actividades)


def test_agrupar_contenido(actividades) -> None:
    g = fn.agrupar_por_prioridad_funcional(actividades)
    assert [a.id for a in g[Prioridad.ALTA]] == ["A001", "A003"]
    assert set(g) == {Prioridad.ALTA, Prioridad.BAJA, Prioridad.CRITICA}


def test_agrupar_vacio() -> None:
    assert fn.agrupar_por_prioridad_funcional([]) == {}


def test_agrupar_no_muta_entrada(actividades) -> None:
    antes = tuple(actividades)
    fn.agrupar_por_prioridad_funcional(actividades)
    assert actividades == antes


def test_agrupar_acepta_generador(actividades) -> None:
    assert fn.agrupar_por_prioridad_funcional(
        a for a in actividades
    ) == fn.agrupar_por_prioridad_funcional(actividades)


def test_contar_activos(recursos) -> None:
    assert fn.contar_activos(recursos) == 2


def test_conteo_por_prioridad(actividades) -> None:
    assert fn.conteo_por_prioridad(actividades) == {
        Prioridad.ALTA: 2,
        Prioridad.BAJA: 1,
        Prioridad.CRITICA: 1,
    }


def test_tareas_retrasadas_solo_las_tardias(asignaciones, actividades) -> None:
    assert fn.tareas_retrasadas(asignaciones, actividades) == (("A003", 3.0),)


def test_retraso_total(asignaciones, actividades) -> None:
    assert fn.retraso_total(asignaciones, actividades) == 3.0


def test_retraso_nunca_negativo(actividades) -> None:
    a = Asignacion("A002", ("R001",), T0, T0 + h(1), 0.0)
    assert fn.retraso_horas(a, actividades[1].fecha_limite) == 0.0


def test_horas_disponibles(recursos) -> None:
    assert fn.horas_disponibles(recursos) == {"R001": 16.0, "R002": 16.0, "R003": 16.0}


def test_utilizacion(recursos, asignaciones) -> None:
    assert fn.utilizacion_por_recurso(asignaciones, recursos) == {
        "R001": 0.5,
        "R002": 0.0,
        "R003": 0.25,
    }


def test_ordenar_actividades_criterio_rf04(actividades) -> None:
    ids = [a.id for a in fn.ordenar_actividades(actividades)]
    assert ids == ["A004", "A003", "A001", "A002"]


def test_ordenar_no_muta_entrada(actividades) -> None:
    antes = tuple(actividades)
    fn.ordenar_actividades(actividades)
    assert actividades == antes


def test_componer() -> None:
    f = fn.componer(lambda x: x + 1, lambda x: x * 2)
    assert f(5) == 11


def test_resumen_ejecucion_con_escenario(recursos, actividades, asignaciones) -> None:
    esc = Escenario("E001", "Demo", 1)
    for r in recursos:
        esc.agregar_recurso(r)
    for a in actividades:
        esc.agregar_actividad(a)
    r1 = fn.resumen_ejecucion(asignaciones, esc)
    assert r1 == fn.resumen_ejecucion(asignaciones, esc)
    assert r1["recursos_activos"] == 2
    assert r1["retraso_total_h"] == 3.0
    assert r1["costo_total"] == pytest.approx(23200.0)


def test_resumen_no_modifica_escenario(recursos, actividades, asignaciones) -> None:
    esc = Escenario("E001", "Demo", 1)
    for r in recursos:
        esc.agregar_recurso(r)
    for a in actividades:
        esc.agregar_actividad(a)
    antes = copy.deepcopy(esc.resumen())
    fn.resumen_ejecucion(asignaciones, esc)
    assert esc.resumen() == antes
