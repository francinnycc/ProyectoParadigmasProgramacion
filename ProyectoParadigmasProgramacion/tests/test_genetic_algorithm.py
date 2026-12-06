from random import Random

from planificador.comparison import comparar_algoritmos
from planificador.genetic_algorithm import ConfiguracionGenetica, planificar_genetico
from planificador.operators import Gen, cruzar, mutar

from test_greedy import actividad, escenario, recurso


def test_operadores_conservan_una_copia_de_cada_actividad():
    genes = tuple(Gen(id_actividad) for id_actividad in ("A", "B", "C", "D"))
    azar = Random(7)
    for _ in range(20):
        hijo = mutar(cruzar(genes, genes[::-1], azar), azar)
        assert sorted(gen.actividad_id for gen in hijo) == ["A", "B", "C", "D"]
    assert mutar((), azar) == cruzar((), (), azar) == ()


def test_genetico_encuentra_un_recurso_mas_barato_y_es_reproducible():
    e = escenario(
        [recurso("Caro", costo=200), recurso("Barato", periodos=((9, 18),), costo=1)],
        [actividad("A1")],
    )
    config = ConfiguracionGenetica(poblacion=12, generaciones=5)
    resultado = planificar_genetico(e, config)
    assert resultado == planificar_genetico(e, config)
    assert resultado.asignaciones[0].recursos_ids == ("Barato",)
    assert len(resultado.historial) == 6
    assert all(a >= b for a, b in zip(resultado.historial, resultado.historial[1:]))
    assert comparar_algoritmos(e, planificar_genetico).ganador == "GENETICO"
    assert e.consultar_actividad("A1").esta_pendiente()


def test_dependencias_y_actividades_sin_recursos():
    e = escenario(
        [recurso()],
        [
            actividad("P", prioridad="BAJA"),
            actividad("H", prioridad="CRITICA", dependencias=("P",)),
            actividad("X", habilidades=("inexistente",)),
        ],
    )
    r = planificar_genetico(e, ConfiguracionGenetica(poblacion=8, generaciones=3))
    primera, segunda = r.asignaciones
    assert (primera.actividad_id, segunda.actividad_id) == ("P", "H")
    assert primera.fin <= segunda.inicio
    assert r.plan.reporte.factible
    assert [a.actividad_id for a in r.plan.pendientes] == ["X"]
