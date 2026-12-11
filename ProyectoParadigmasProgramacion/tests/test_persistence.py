import json
import sqlite3

import pytest

from planificador import servicios
from planificador.genetic_algorithm import ConfiguracionGenetica
from planificador.persistence import ErrorPersistencia, RepositorioSQLite
from planificador.scenarios import escenario_a_dict, generar_escenario


@pytest.fixture()
def escenario():
    return generar_escenario("PEQUENO", 2026)


def test_guardar_cerrar_reabrir_misma_ejecucion(tmp_path, escenario):
    ruta = tmp_path / "p.db"
    with RepositorioSQLite(ruta) as repo:
        guardada = repo.guardar_ejecucion(servicios.ejecutar_inicial(escenario), escenario)
    assert guardada.id == "E001"
    with RepositorioSQLite(ruta) as repo:
        abierta = repo.abrir_ejecucion("E001")
    assert abierta == guardada
    assert abierta.parametros == guardada.parametros
    assert abierta.asignaciones == guardada.asignaciones
    assert abierta.metricas == guardada.metricas


def test_ids_consecutivos_y_listado(tmp_path, escenario):
    with RepositorioSQLite(tmp_path / "p.db") as repo:
        ids = [repo.guardar_ejecucion(servicios.ejecutar_inicial(escenario), escenario).id
               for _ in range(3)]
        assert ids == ["E001", "E002", "E003"]
        listado = repo.listar_ejecuciones(escenario.id)
        assert [f["id"] for f in listado] == ids
        assert {"fecha", "algoritmo", "semilla", "estado"} <= set(listado[0])


def test_genetico_guarda_historial_y_parametros(tmp_path, escenario):
    ejecucion, _ = servicios.ejecutar_genetico(escenario, ConfiguracionGenetica(6, 3, semilla=4))
    with RepositorioSQLite(tmp_path / "p.db") as repo:
        guardada = repo.guardar_ejecucion(ejecucion, escenario)
        abierta = repo.abrir_ejecucion(guardada.id)
    assert abierta.historial == ejecucion.historial
    assert abierta.parametros["semilla"] == 4
    assert abierta.aptitud == ejecucion.aptitud


def test_abrir_no_recalcula_usa_instantanea(tmp_path, escenario):
    with RepositorioSQLite(tmp_path / "p.db") as repo:
        guardada = repo.guardar_ejecucion(servicios.ejecutar_inicial(escenario), escenario)
        instantanea = repo.escenario_de_ejecucion(guardada)
    assert escenario_a_dict(instantanea) == escenario_a_dict(escenario)


def test_escenario_no_coincide_no_guarda(tmp_path, escenario):
    otro = generar_escenario("PEQUENO", 9)
    with RepositorioSQLite(tmp_path / "p.db") as repo:
        with pytest.raises(ErrorPersistencia):
            repo.guardar_ejecucion(servicios.ejecutar_inicial(escenario), otro)
        assert repo.listar_ejecuciones() == []


def test_guardar_y_cargar_escenario(tmp_path, escenario):
    with RepositorioSQLite(tmp_path / "p.db") as repo:
        repo.guardar_escenario(escenario)
        assert repo.listar_escenarios()[0]["actividades"] == 20
        assert escenario_a_dict(repo.cargar_escenario(escenario.id)) == escenario_a_dict(escenario)
        assert repo.eliminar_escenario(escenario.id)
        with pytest.raises(ErrorPersistencia):
            repo.cargar_escenario(escenario.id)


def test_eliminar_y_ejecucion_inexistente(tmp_path, escenario):
    with RepositorioSQLite(tmp_path / "p.db") as repo:
        guardada = repo.guardar_ejecucion(servicios.ejecutar_inicial(escenario), escenario)
        assert repo.eliminar_ejecucion(guardada.id)
        assert not repo.eliminar_ejecucion(guardada.id)
        with pytest.raises(ErrorPersistencia):
            repo.abrir_ejecucion(guardada.id)


def test_exportar_json(tmp_path, escenario):
    with RepositorioSQLite(tmp_path / "p.db") as repo:
        guardada = repo.guardar_ejecucion(servicios.ejecutar_inicial(escenario), escenario)
        ruta = repo.exportar_ejecucion(guardada.id, tmp_path / "out" / "e.json")
    datos = json.loads(ruta.read_text(encoding="utf-8"))
    assert datos["id"] == "E001" and datos["escenario"]["id"] == escenario.id
    assert len(datos["asignaciones"]) == guardada.metricas["actividades_asignadas"]


def test_archivo_corrupto_error_controlado(tmp_path):
    ruta = tmp_path / "corrupto.db"
    ruta.write_bytes(b"esto no es una base de datos SQLite" * 100)
    with pytest.raises(ErrorPersistencia):
        RepositorioSQLite(ruta)


def test_datos_danados_en_ejecucion(tmp_path, escenario):
    ruta = tmp_path / "p.db"
    with RepositorioSQLite(ruta) as repo:
        repo.guardar_ejecucion(servicios.ejecutar_inicial(escenario), escenario)
    con = sqlite3.connect(ruta)
    with con:
        con.execute("UPDATE ejecuciones SET asignaciones = '{roto' WHERE id = 'E001'")
    con.close()
    with RepositorioSQLite(ruta) as repo:
        with pytest.raises(ErrorPersistencia):
            repo.abrir_ejecucion("E001")
