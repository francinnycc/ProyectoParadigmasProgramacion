import pytest

from planificador.comparison import comparar_algoritmos, comparar_resultados
from planificador.excepciones import ValidacionError
from planificador.metrics import calcular_metricas
from planificador.models import Asignacion
from test_greedy import actividad, escenario, hora, recurso


def asignacion(id="A1", rid="R1", inicio=8, fin=10, costo=0):
    return Asignacion(id, (rid,), hora(inicio), hora(fin), costo)


def test_costos_recalculados_y_generadores():
    e = escenario([recurso()], [actividad()])
    m = calcular_metricas(e, (a for a in [asignacion(costo=99999)]))
    assert m.costo_total == pytest.approx(220)
    assert m.actividades_asignadas == 1
    assert m.a_dict()["factible"]


def test_costos_polimorficos():
    from planificador.models import RecursoEquipo, UnidadOperativa
    r = recurso()
    e = escenario([r, RecursoEquipo("R2", "Equipo", 1, r.disponibilidad, 100, ("redes",)),
                   UnidadOperativa("R3", "Unidad", 1, r.disponibilidad, 100, ("redes",))],
                  [actividad(cantidad=3)])
    a = Asignacion("A1", ("R1", "R2", "R3"), hora(8), hora(10), 0)
    assert calcular_metricas(e, [a]).costo_total == pytest.approx(670)


def test_genetico_mas_barato():
    e = escenario([recurso("R1"), recurso("R2", costo=50)], [actividad()])
    r = comparar_resultados(e, [asignacion()], [asignacion(rid="R2")])
    assert r.ganador == "GENETICO"
    assert r.diferencia_costo == pytest.approx(-110)
    assert r.tiempo_inicial_segundos is None
    assert r.a_dict()["genetico"]["factible"]


def test_cobertura_antes_que_costo():
    e = escenario([recurso()], [actividad()])
    r = comparar_resultados(e, [asignacion()], [])
    assert r.ganador == "INICIAL"
    assert r.diferencia_pendientes == 1


def test_retraso_antes_que_costo():
    e = escenario([recurso("R1"), recurso("R2", costo=1)], [actividad(limite=10)])
    r = comparar_resultados(e, [asignacion()], [asignacion(rid="R2", inicio=10, fin=12)])
    assert r.ganador == "INICIAL"
    assert r.diferencia_retraso_horas == 2


def test_infactible_no_gana_y_duplicado_no_cuenta_doble():
    e = escenario([recurso()], [actividad()])
    r = comparar_resultados(e, [asignacion()], [asignacion(), asignacion()])
    assert r.ganador == "INICIAL"
    assert not r.genetico.factible
    assert r.genetico.actividades_asignadas == 1


def test_ambos_invalidos_y_empate():
    e = escenario([recurso()], [actividad()])
    mala = asignacion(inicio=7, fin=9)
    assert comparar_resultados(e, [mala], [mala]).ganador == "NINGUNO"
    assert comparar_resultados(e, [asignacion()], [asignacion()]).ganador == "EMPATE"
    assert comparar_resultados(e, [mala], [asignacion()]).ganador == "GENETICO"


def test_objetivos_excluyen_completadas_canceladas():
    e = escenario([], [actividad("P"), actividad("C", estado="COMPLETADA"),
                        actividad("X", estado="CANCELADA"), actividad("A", estado="ASIGNADA")])
    m = calcular_metricas(e, [])
    assert m.total_actividades == m.actividades_pendientes == 2


def test_referencia_sin_costo_conocido():
    e = escenario([recurso()], [actividad()])
    with pytest.raises(ValidacionError):
        calcular_metricas(e, [asignacion(rid="DESCONOCIDO")])


@pytest.mark.parametrize("tiempo", [-1, float("inf"), True])
def test_validar_tiempos(tiempo):
    with pytest.raises(ValidacionError):
        comparar_resultados(escenario(), [], [], tiempo_inicial_segundos=tiempo)


def test_ejecucion_aislada_y_evaluacion_original():
    e = escenario([recurso()], [actividad()])
    def inicial(copia):
        copia.obtener_recurso("R1").costo_por_hora = 0
        return [asignacion()]
    def genetico(copia):
        assert copia.obtener_recurso("R1").costo_por_hora == 100
        copia.obtener_actividad("A1").estado = "COMPLETADA"
        return []
    r = comparar_algoritmos(e, genetico, inicial)
    assert r.inicial.costo_total == pytest.approx(220)
    assert r.genetico.actividades_pendientes == 1
    assert e.obtener_actividad("A1").esta_pendiente()
    assert e.obtener_recurso("R1").costo_por_hora == 100
    assert r.tiempo_inicial_segundos >= 0
    assert r.tiempo_genetico_segundos >= 0


def test_adaptador_del_genetico_y_greedy_predeterminado():
    e = escenario([recurso()], [actividad()])
    r = comparar_algoritmos(e, lambda copia: (a for a in [asignacion()]))
    assert r.ganador == "EMPATE"


def test_retorno_incorrecto():
    with pytest.raises(ValidacionError):
        comparar_algoritmos(escenario(), lambda copia: ["no es asignacion"])


def test_motor_adicional_se_aplica_al_greedy_predeterminado():
    from planificador.reports import Incidencia
    from planificador.rules_engine import MotorReglas
    def regla(contexto):
        for a in contexto.asignaciones:
            if "R1" in a.recursos_ids:
                yield Incidencia("EXTRA", a.actividad_id, "No usar R1")
    e = escenario([recurso("R1", costo=1), recurso("R2")], [actividad()])
    r = comparar_algoritmos(e, lambda copia: [asignacion(rid="R2")], motor=MotorReglas([regla]))
    assert r.inicial.factible
    assert r.ganador == "EMPATE"
