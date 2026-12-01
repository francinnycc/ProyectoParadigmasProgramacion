from datetime import datetime

import pytest

from planificador import (
    EntidadNoEncontradaError,
    EstadoRecurso,
    GestorRecursos,
    IdDuplicadoError,
    Intervalo,
    RecursoEquipo,
    RecursoHumano,
    TipoRecurso,
    ValidacionError,
)

INICIO = datetime(2026, 1, 1, 8, 0)
FIN = datetime(2026, 1, 1, 10, 0)


def crear_recurso(
    id: str = "R001",
    cls: type[RecursoHumano] | type[RecursoEquipo] = RecursoHumano,
    **cambios: object,
) -> RecursoHumano | RecursoEquipo:
    valores: dict[str, object] = {
        "id": id,
        "nombre": "Ana",
        "capacidad": 2,
        "disponibilidad": [Intervalo(INICIO, FIN)],
        "costo_por_hora": 100.0,
        "habilidades": {"python", "sql"},
    }
    valores.update(cambios)
    return cls(**valores)


def test_registrar_y_consultar() -> None:
    gestor = GestorRecursos()
    recurso = crear_recurso("R001")
    gestor.registrar(recurso)
    assert gestor.consultar("R001") is recurso
    assert gestor.obtener("R999") is None


def test_id_duplicado_no_guarda() -> None:
    gestor = GestorRecursos([crear_recurso("R001")])
    with pytest.raises(IdDuplicadoError) as excinfo:
        gestor.registrar(crear_recurso("R001"))
    assert excinfo.value.id == "R001"
    assert len(gestor.listar()) == 1


def test_registrar_rechaza_no_recurso() -> None:
    gestor = GestorRecursos()
    with pytest.raises(ValidacionError) as excinfo:
        gestor.registrar("R001")
    assert excinfo.value.campo == "recurso"


def test_consultar_inexistente() -> None:
    gestor = GestorRecursos()
    with pytest.raises(EntidadNoEncontradaError) as excinfo:
        gestor.consultar("R999")
    assert excinfo.value.campo == "id"
    assert excinfo.value.id == "R999"


def test_listar_con_filtros() -> None:
    gestor = GestorRecursos(
        [
            crear_recurso("R001"),
            crear_recurso(
                "R002",
                cls=RecursoEquipo,
                nombre="Taladro",
                habilidades={"mecanica"},
            ),
            crear_recurso(
                "R003", estado=EstadoRecurso.INACTIVO, habilidades={"mecanica"}
            ),
        ]
    )
    assert [recurso.id for recurso in gestor.listar()] == ["R001", "R002", "R003"]
    assert [recurso.id for recurso in gestor.listar(activos=True)] == ["R001", "R002"]
    assert [
        recurso.id for recurso in gestor.listar(tipo=TipoRecurso.EQUIPO)
    ] == ["R002"]
    assert [recurso.id for recurso in gestor.listar(habilidad="python")] == ["R001"]


def test_editar_valido_es_atomico_y_devuelve_copia() -> None:
    original = crear_recurso("R001")
    gestor = GestorRecursos([original])
    editado = gestor.editar(
        "R001", nombre="Beto", capacidad=5, costo_por_hora=200.0
    )
    assert editado.nombre == "Beto"
    assert editado.capacidad == 5
    assert editado.costo_por_hora == 200.0
    assert gestor.consultar("R001") is editado
    assert original.nombre == "Ana"


@pytest.mark.parametrize(
    ("cambios", "campo"),
    [
        ({"capacidad": 0}, "capacidad"),
        ({"costo_por_hora": -1}, "costo_por_hora"),
        ({"habilidades": set()}, "habilidades"),
    ],
)
def test_editar_fallido_deja_original(
    cambios: dict[str, object], campo: str
) -> None:
    gestor = GestorRecursos([crear_recurso("R001")])
    original = gestor.consultar("R001")

    with pytest.raises(ValidacionError) as excinfo:
        gestor.editar("R001", **cambios)

    assert excinfo.value.campo == campo
    assert gestor.consultar("R001") is original
    assert original.nombre == "Ana"
    assert original.capacidad == 2


def test_editar_con_intervalo_invertido_no_cambia() -> None:
    gestor = GestorRecursos([crear_recurso("R001")])
    original = gestor.consultar("R001")
    with pytest.raises(ValidacionError) as excinfo:
        gestor.editar("R001", disponibilidad=[Intervalo(FIN, INICIO)])
    assert excinfo.value.campo == "intervalo"
    assert gestor.consultar("R001") is original


def test_desactivar_y_no_aparecer_en_disponibles() -> None:
    gestor = GestorRecursos([crear_recurso("R001"), crear_recurso("R002")])
    gestor.desactivar("R001")
    assert gestor.consultar("R001").estado is EstadoRecurso.INACTIVO
    assert [recurso.id for recurso in gestor.listar(activos=True)] == ["R002"]
    assert [
        recurso.id for recurso in gestor.disponibles_para_nueva_asignacion()
    ] == ["R002"]


def test_listar_devuelve_tupla_no_lista_interna() -> None:
    gestor = GestorRecursos([crear_recurso("R001")])
    recursos = gestor.listar()
    assert isinstance(recursos, tuple)
    assert isinstance(gestor.consultar("R001").disponibilidad, tuple)


def test_inicializacion_con_id_duplicado_falla() -> None:
    with pytest.raises(IdDuplicadoError):
        GestorRecursos([crear_recurso("R001"), crear_recurso("R001")])
