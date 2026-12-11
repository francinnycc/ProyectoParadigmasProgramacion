"""Flujo completo del sistema (Persona 6): servicios e interfaz de consola."""

import pytest

from planificador import servicios
from planificador.excepciones import ValidacionError
from planificador.genetic_algorithm import ConfiguracionGenetica
from planificador.interface import AplicacionConsola
from planificador.persistence import RepositorioSQLite
from planificador.scenarios import generar_escenario


@pytest.fixture()
def escenario():
    return generar_escenario("PEQUENO", 2026)


def test_inicial_mide_tiempo_y_es_factible(escenario):
    ejecucion = servicios.ejecutar_inicial(escenario)
    assert ejecucion.tiempo_segundos >= 0
    assert ejecucion.estado == "FACTIBLE"
    assert ejecucion.metricas["actividades_asignadas"] + ejecucion.metricas["actividades_pendientes"] == 20
    assert all(motivo for _, motivo in ejecucion.pendientes)


def test_sin_escenario_mensaje_claro():
    with pytest.raises(ValidacionError, match="Debe cargar o generar un escenario"):
        servicios.ejecutar_genetico(None)


def test_genetico_reproducible(escenario):
    config = ConfiguracionGenetica(8, 4, semilla=11)
    a, _ = servicios.ejecutar_genetico(escenario, config)
    b = servicios.ejecutar_de_nuevo(escenario, a)
    assert servicios.mismos_resultados(a, b)


def test_genetico_nunca_peor_que_inicial(escenario):
    inicial = servicios.ejecutar_inicial(escenario)
    genetico, _ = servicios.ejecutar_genetico(escenario, ConfiguracionGenetica(10, 5, semilla=3))
    assert genetico.estado == "FACTIBLE"
    assert tuple(genetico.aptitud) <= tuple(inicial.aptitud)


def test_comparacion_detallada(escenario):
    a = servicios.ejecutar_inicial(escenario)
    b, _ = servicios.ejecutar_genetico(escenario, ConfiguracionGenetica(10, 5, semilla=3))
    comparacion = servicios.comparar_ejecuciones(escenario, a, b)
    etiquetas = [f.indicador for f in comparacion.filas]
    assert "Costo total (₡)" in etiquetas and "Utilización media (%)" in etiquetas
    costo = next(f for f in comparacion.filas if f.indicador.startswith("Costo"))
    assert costo.diferencia == pytest.approx(b.metricas["costo_total"] - a.metricas["costo_total"])
    assert costo.interpretacion in ("mejoró", "empeoró", "no cambió")


def test_comparacion_rechaza_escenarios_distintos(escenario):
    otro = generar_escenario("PEQUENO", 99)
    a = servicios.ejecutar_inicial(escenario)
    b = servicios.ejecutar_inicial(otro)
    with pytest.raises(ValidacionError, match="no es válida"):
        servicios.comparar_ejecuciones(escenario, a, b)


def test_interpretacion_y_advertencia_por_costo():
    assert servicios._interpretar(-5, -1) == "mejoró"
    assert servicios._interpretar(5, -1) == "empeoró"
    assert servicios._interpretar(0, 1) == "no cambió"


def test_validar_ejecucion_guardada(escenario):
    reporte = servicios.validar_ejecucion(escenario, servicios.ejecutar_inicial(escenario))
    assert reporte.factible


def test_equivalencias_funcional(escenario):
    resultado = servicios.equivalencias_funcional_imperativo(escenario, servicios.ejecutar_inicial(escenario))
    assert len(resultado) == 3 and all(iguales for _, iguales in resultado)


def test_paralelo_equivalente(escenario):
    informe = servicios.prueba_paralela(escenario, 6, 2, 2026, "sintetica", 1)
    assert informe.equivalentes and informe.fallos_paralelo == 0


def _consola(tmp_path, respuestas):
    entradas = iter(respuestas)
    salida: list[str] = []
    repo = RepositorioSQLite(tmp_path / "p.db")
    app = AplicacionConsola(repo, lambda _m: next(entradas), salida.append, tmp_path)
    return app, repo, salida


def test_menu_flujo_demostrativo_completo(tmp_path):
    """Secuencia mínima del enunciado: crear, consultar, inicial, validar,
    genético, comparar, paralelo, guardar y recuperar."""
    respuestas = [
        "6",                                  # genético sin escenario -> mensaje
        "1", "1", "P", "2026",                # 1) generar escenario
        "2", "1", "3", "1",                   # 2) consultar recursos y actividades
        "5",                                  # 3) algoritmo inicial
        "4", "",                              # 4) validar
        "6", "8", "4", "0.85", "0.2", "1", "5",  # 5) genético
        "9", "E001", "E002",                  # 6) comparar
        "8", "sintetica", "4", "2", "1", "1",    # 7) secuencial/paralelo
        "1", "4",                             # 8) guardar escenario
        "10", "3", "E001", "n",               # 8) recuperar ejecución
        "0",
    ]
    app, repo, salida = _consola(tmp_path, respuestas)
    with repo:
        app.ejecutar()
    texto = "\n".join(salida)
    assert "Debe cargar o generar un escenario" in texto
    assert "Ejecución guardada con ID E001" in texto
    assert "Ejecución guardada con ID E002" in texto
    assert "Estado global: FACTIBLE" in texto
    assert "B frente a A" in texto
    assert "Resultados equivalentes: SÍ" in texto
    assert "guardado en la base de datos" in texto
    assert texto.count("Ejecución E001 | INICIAL") == 2
    assert "Traceback" not in texto


def test_menu_errores_no_cierran_el_programa(tmp_path):
    respuestas = [
        "99",                                     # opción inválida
        "1", "1", "X",                            # tamaño inválido
        "1", "2", str(tmp_path / "no.json"),      # archivo inexistente
        "1", "1", "P", "1",
        "2", "3", "HUMANO", "R001", "Dup", "1",   # ID duplicado
        "2026-01-05 08:00/2026-01-05 12:00", "10", "redes",
        "3", "5", "A001", "s",                    # A001 tiene dependientes o no
        "0",
    ]
    app, repo, salida = _consola(tmp_path, respuestas)
    with repo:
        app.ejecutar()
    texto = "\n".join(salida)
    assert "Opción no válida." in texto
    assert "use P, M o G" in texto
    assert "No se cargó el escenario" in texto
    assert "ID duplicado" in texto
    assert texto.rstrip().endswith("Hasta luego.")


def test_menu_crear_editar_desactivar_recurso(tmp_path):
    respuestas = [
        "1", "1", "P", "1",
        "2", "3", "EQUIPO", "R100", "Grúa", "2",
        "2026-01-05 08:00/2026-01-05 18:00; 2026-01-06 08:00/2026-01-06 18:00", "5000", "mecanica",
        "2", "4", "R100", "", "", "Grúa grande", "3", "",
        "2", "5", "R100",
        "0",
    ]
    app, repo, salida = _consola(tmp_path, respuestas)
    with repo:
        app.ejecutar()
    recurso = app.escenario.consultar_recurso("R100")
    assert recurso.nombre == "Grúa grande" and recurso.capacidad == 3
    assert not recurso.esta_activo()
    assert len(recurso.disponibilidad) == 2
