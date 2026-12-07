import pickle

import pytest

from planificador import parallel as par
from planificador import performance as perf


def _cuadrado(x: int) -> int:
    return x * x


def _falla_en_impares(x: int) -> int:
    if x % 2:
        raise ValueError(f"impar: {x}")
    return x


def _mata_proceso(_x: int) -> int:
    import os

    os._exit(1)


ESCENARIO = par.crear_escenario_prueba(30, 5, 2026)
EVALUADOR = par.EvaluadorPlanificacion(ESCENARIO)
SEMILLAS = par.generar_semillas(8, 2026)


def test_escenario_prueba_cantidades_exactas() -> None:
    r = ESCENARIO.resumen()
    assert r["total_recursos"] == 5 and r["total_actividades"] == 30


def test_escenario_prueba_reproducible() -> None:
    a = par.crear_escenario_prueba(20, 4, 7)
    b = par.crear_escenario_prueba(20, 4, 7)
    assert a.resumen() == b.resumen()
    assert [x.prioridad for x in a.actividades] == [x.prioridad for x in b.actividades]


def test_escenario_prueba_semillas_distintas() -> None:
    a = par.crear_escenario_prueba(20, 4, 7)
    b = par.crear_escenario_prueba(20, 4, 8)
    assert [x.dependencias for x in a.actividades] != [
        x.dependencias for x in b.actividades
    ]


@pytest.mark.parametrize("a,r", [(0, 5), (5, 0)])
def test_escenario_prueba_invalido(a: int, r: int) -> None:
    with pytest.raises(par.ParametroInvalido):
        par.crear_escenario_prueba(a, r, 1)


def test_generar_semillas_reproducible_y_distinta() -> None:
    assert par.generar_semillas(5, 7) == par.generar_semillas(5, 7)
    assert par.generar_semillas(5, 7) != par.generar_semillas(5, 8)


def test_generar_semillas_invalido() -> None:
    with pytest.raises(par.ParametroInvalido):
        par.generar_semillas(0, 1)


def test_evaluador_determinista() -> None:
    assert EVALUADOR(SEMILLAS[0]) == EVALUADOR(SEMILLAS[0])


def test_evaluador_no_modifica_escenario() -> None:
    antes = ESCENARIO.resumen()
    EVALUADOR(SEMILLAS[1])
    assert ESCENARIO.resumen() == antes


def test_evaluador_es_picklable() -> None:
    copia = pickle.loads(pickle.dumps(EVALUADOR))
    assert copia(SEMILLAS[0]) == EVALUADOR(SEMILLAS[0])


def test_secuencial_resultados() -> None:
    r = par.ejecutar_secuencial(_cuadrado, [1, 2, 3])
    assert r.valores == (1, 4, 9) and r.modalidad == "secuencial" and not r.fallos


def test_paralelo_resultados_y_orden() -> None:
    r = par.ejecutar_paralelo(_cuadrado, list(range(20)), procesos=2)
    assert r.valores == tuple(x * x for x in range(20))
    assert r.modalidad == "paralelo" and r.procesos == 2


def test_equivalencia_secuencial_paralelo_con_escenario() -> None:
    s = par.ejecutar_secuencial(EVALUADOR, SEMILLAS)
    p = par.ejecutar_paralelo(EVALUADOR, SEMILLAS, procesos=2)
    assert s.valores == p.valores and not p.fallos


def test_duraciones_positivas() -> None:
    assert par.ejecutar_secuencial(_cuadrado, [1]).duracion_s > 0
    assert par.ejecutar_paralelo(_cuadrado, [1], procesos=1).duracion_s > 0


def test_errores_por_tarea_secuencial() -> None:
    r = par.ejecutar_secuencial(_falla_en_impares, [0, 1, 2, 3])
    assert [f.indice for f in r.fallos] == [1, 3]
    assert "ValueError" in r.fallos[0].error


def test_errores_por_tarea_paralelo_no_tumban_el_lote() -> None:
    r = par.ejecutar_paralelo(_falla_en_impares, [0, 1, 2, 3], procesos=2)
    assert [f.indice for f in r.fallos] == [1, 3]
    assert r.valores == (0, None, 2, None)


def test_paralelo_procesos_invalidos() -> None:
    with pytest.raises(par.ParametroInvalido):
        par.ejecutar_paralelo(_cuadrado, [1], procesos=0)


def test_paralelo_chunksize_invalido() -> None:
    with pytest.raises(par.ParametroInvalido):
        par.ejecutar_paralelo(_cuadrado, [1], procesos=1, chunksize=0)


def test_proceso_caido_se_reporta_como_error_paralelo() -> None:
    with pytest.raises(par.ErrorParalelo):
        par.ejecutar_paralelo(_mata_proceso, [1, 2], procesos=2)


def test_lote_vacio() -> None:
    assert par.ejecutar_secuencial(_cuadrado, []).valores == ()


def test_aceleracion_ejemplo_enunciado() -> None:
    assert perf.aceleracion(8, 5) == pytest.approx(1.60)
    assert perf.aceleracion(8, 10) == pytest.approx(0.80)


def test_aceleracion_divisor_cero() -> None:
    with pytest.raises(par.ParametroInvalido):
        perf.aceleracion(1.0, 0)


def test_interpretacion() -> None:
    assert "Desaceleración" in perf.interpretar(0.80, 4)
    assert "Aceleración" in perf.interpretar(1.60, 4)
    assert "Sin diferencia" in perf.interpretar(1.01, 4)


def test_eficiencia_y_fraccion_serial() -> None:
    assert perf.eficiencia(2.0, 4) == 0.5
    assert perf.fraccion_serial_implicita(2.0, 1) is None
    assert perf.fraccion_serial_implicita(2.0, 2) == pytest.approx(0.0)


def test_comparar_integracion() -> None:
    inf = perf.comparar(EVALUADOR, SEMILLAS, procesos=2, repeticiones=2)
    assert inf.equivalentes and inf.fallos_paralelo == 0 and inf.fallos_secuencial == 0
    assert inf.aceleracion == pytest.approx(inf.t_secuencial_s / inf.t_paralelo_s)
    assert "Resultados equivalentes: SÍ" in perf.formatear(inf)


def test_comparar_repeticiones_invalidas() -> None:
    with pytest.raises(par.ParametroInvalido):
        perf.comparar(_cuadrado, [1], procesos=1, repeticiones=0)


def test_experimento_guarda_configuracion(tmp_path) -> None:
    perf.ejecutar_experimento(4, [1], 10, 3, 1, 99, tmp_path)
    assert (tmp_path / "rf07_config.json").exists()
    assert (tmp_path / "rf07_resultados.csv").exists()


ESCENARIO_PEQUENO = par.crear_escenario_prueba(10, 3, 5)


def test_plan_aleatorio_reproducible() -> None:
    assert par.plan_aleatorio(ESCENARIO, 1) == par.plan_aleatorio(ESCENARIO, 1)
    assert par.plan_aleatorio(ESCENARIO, 1) != par.plan_aleatorio(ESCENARIO, 2)


def test_evaluador_reglas_determinista_y_picklable() -> None:
    ev = par.EvaluadorReglas(ESCENARIO)
    copia = pickle.loads(pickle.dumps(ev))
    assert ev(SEMILLAS[0]) == ev(SEMILLAS[0]) == copia(SEMILLAS[0])


def test_evaluador_reglas_fitness_solo_si_es_factible() -> None:
    r = par.EvaluadorReglas(ESCENARIO)(SEMILLAS[0])
    assert (r.fitness is None) == (not r.factible)
    assert r.incidencias > 0 and not r.factible


def test_evaluador_genetico_resumen() -> None:
    ev = par.EvaluadorGenetico(ESCENARIO_PEQUENO, poblacion=4, generaciones=2)
    r = ev(7)
    assert r == ev(7)
    assert r.factible and 0 <= r.asignadas <= 10


def test_equivalencia_secuencial_paralelo_con_reglas() -> None:
    ev = par.EvaluadorReglas(ESCENARIO)
    s = par.ejecutar_secuencial(ev, SEMILLAS)
    p = par.ejecutar_paralelo(ev, SEMILLAS, procesos=2)
    assert s.valores == p.valores and not p.fallos


def test_equivalencia_secuencial_paralelo_con_genetico() -> None:
    ev = par.EvaluadorGenetico(ESCENARIO_PEQUENO, poblacion=4, generaciones=2)
    s = par.ejecutar_secuencial(ev, SEMILLAS[:4])
    p = par.ejecutar_paralelo(ev, SEMILLAS[:4], procesos=2)
    assert s.valores == p.valores and not p.fallos


def test_crear_evaluador_carga_invalida() -> None:
    with pytest.raises(par.ParametroInvalido):
        perf.crear_evaluador("otra", ESCENARIO, 4, 2)


@pytest.mark.parametrize("carga", perf.CARGAS)
def test_experimento_con_cada_carga(carga: str, tmp_path) -> None:
    inf = perf.ejecutar_experimento(2, [1], 10, 3, 1, 5, tmp_path, carga, 4, 2)
    assert inf[0].equivalentes
