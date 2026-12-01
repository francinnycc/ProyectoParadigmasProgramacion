from datetime import datetime

import pytest

from planificador import (
    Actividad,
    AutorreferenciaError,
    CicloDependenciasError,
    DependenciaInexistenteError,
    EntidadNoEncontradaError,
    EstadoActividad,
    GestorActividades,
    IdDuplicadoError,
    OperacionNoPermitidaError,
    Prioridad,
    ValidacionError,
)

INICIO = datetime(2026, 1, 1, 8, 0)
LIMITE = datetime(2026, 1, 1, 20, 0)


def crear_actividad(id: str = "A001", **cambios: object) -> Actividad:
    valores: dict[str, object] = {
        "id": id,
        "descripcion": "Preparar informe",
        "duracion": 2,
        "prioridad": Prioridad.MEDIA,
        "inicio_permitido": INICIO,
        "fecha_limite": LIMITE,
        "cantidad_recursos": 1,
        "habilidades_requeridas": {"python"},
        "dependencias": set(),
    }
    valores.update(cambios)
    return Actividad(**valores)


def test_registrar_y_orden_topologico() -> None:
    gestor = GestorActividades(
        [
            crear_actividad("A001"),
            crear_actividad("A002", dependencias={"A001"}),
            crear_actividad("A003", dependencias={"A002"}),
        ]
    )
    assert gestor.orden_topologico() == ("A001", "A002", "A003")


def test_id_duplicado_no_guarda() -> None:
    gestor = GestorActividades([crear_actividad("A001")])
    with pytest.raises(IdDuplicadoError):
        gestor.registrar(crear_actividad("A001"))
    assert len(gestor.listar()) == 1


def test_duracion_cero() -> None:
    with pytest.raises(ValidacionError) as excinfo:
        crear_actividad("A001", duracion=0)
    assert excinfo.value.campo == "duracion"


def test_fecha_limite_anterior_al_inicio() -> None:
    with pytest.raises(ValidacionError) as excinfo:
        crear_actividad("A001", fecha_limite=datetime(2026, 1, 1, 7, 0))
    assert excinfo.value.campo == "fecha_limite"


def test_cantidad_recursos_cero() -> None:
    with pytest.raises(ValidacionError) as excinfo:
        crear_actividad("A001", cantidad_recursos=0)
    assert excinfo.value.campo == "cantidad_recursos"


def test_prioridad_invalida() -> None:
    with pytest.raises(ValidacionError) as excinfo:
        crear_actividad("A001", prioridad="URGENTE")
    assert excinfo.value.campo == "prioridad"


def test_dependencia_inexistente_no_guarda() -> None:
    gestor = GestorActividades()
    with pytest.raises(DependenciaInexistenteError) as excinfo:
        gestor.registrar(crear_actividad("A001", dependencias={"A999"}))
    assert excinfo.value.id == "A999"
    assert gestor.obtener("A001") is None


def test_autorreferencia() -> None:
    with pytest.raises(AutorreferenciaError) as excinfo:
        crear_actividad("A001", dependencias={"A001"})
    assert excinfo.value.actividad_id == "A001"


def test_ciclo_directo() -> None:
    gestor = GestorActividades([crear_actividad("A001"), crear_actividad("A002")])
    gestor.editar("A001", dependencias={"A002"})
    original = gestor.consultar("A002")
    with pytest.raises(CicloDependenciasError) as excinfo:
        gestor.editar("A002", dependencias={"A001"})
    assert excinfo.value.cadena == ("A001", "A002", "A001")
    assert "A001 -> A002 -> A001" in str(excinfo.value)
    assert gestor.consultar("A002") is original
    assert original.dependencias == frozenset()


def test_ciclo_indirecto_al_editar() -> None:
    gestor = GestorActividades(
        [
            crear_actividad("A002"),
            crear_actividad("A004"),
            crear_actividad("A005", dependencias={"A002", "A004"}),
        ]
    )
    original = gestor.consultar("A002")
    with pytest.raises(CicloDependenciasError) as excinfo:
        gestor.editar("A002", dependencias={"A005"})
    assert excinfo.value.cadena_texto == "A002 -> A005 -> A002"
    assert gestor.consultar("A002") is original
    assert original.dependencias == frozenset()


def test_eliminar_con_dependientes() -> None:
    gestor = GestorActividades(
        [crear_actividad("A001"), crear_actividad("A002", dependencias={"A001"})]
    )
    with pytest.raises(OperacionNoPermitidaError) as excinfo:
        gestor.eliminar("A001")
    assert excinfo.value.campo == "dependencias"
    assert gestor.consultar("A001").esta_pendiente()


def test_eliminar_no_pendiente() -> None:
    gestor = GestorActividades(
        [crear_actividad("A001", estado=EstadoActividad.COMPLETADA)]
    )
    with pytest.raises(OperacionNoPermitidaError) as excinfo:
        gestor.eliminar("A001")
    assert excinfo.value.campo == "estado"
    assert gestor.consultar("A001").esta_pendiente() is False


def test_eliminar_pendiente_sin_dependientes() -> None:
    gestor = GestorActividades([crear_actividad("A001")])
    gestor.eliminar("A001")
    with pytest.raises(EntidadNoEncontradaError):
        gestor.consultar("A001")


@pytest.mark.parametrize(
    ("cambios", "campo"),
    [
        ({"duracion": 0}, "duracion"),
        ({"fecha_limite": datetime(2026, 1, 1, 7, 0)}, "fecha_limite"),
        ({"cantidad_recursos": 0}, "cantidad_recursos"),
        ({"dependencias": {"A999"}}, "id"),
        ({"dependencias": {"A001"}}, "dependencias"),
    ],
)
def test_editar_fallido_deja_original(
    cambios: dict[str, object], campo: str
) -> None:
    gestor = GestorActividades([crear_actividad("A001")])
    original = gestor.consultar("A001")
    with pytest.raises(ValidacionError) as excinfo:
        gestor.editar("A001", **cambios)
    assert excinfo.value.campo == campo
    assert gestor.consultar("A001") is original
    assert original.duracion.total_seconds() == 7200
    assert original.dependencias == frozenset()


def test_listar_con_filtros_y_tupla() -> None:
    gestor = GestorActividades(
        [
            crear_actividad("A001", prioridad=Prioridad.ALTA),
            crear_actividad(
                "A002",
                prioridad=Prioridad.BAJA,
                estado=EstadoActividad.COMPLETADA,
            ),
        ]
    )
    assert isinstance(gestor.listar(), tuple)
    assert [actividad.id for actividad in gestor.listar(prioridad="ALTA")] == ["A001"]
    assert [
        actividad.id
        for actividad in gestor.listar(estado=EstadoActividad.COMPLETADA)
    ] == ["A002"]


def test_inicializacion_con_ciclo_falla() -> None:
    with pytest.raises(CicloDependenciasError):
        GestorActividades(
            [
                crear_actividad("A001", dependencias={"A002"}),
                crear_actividad("A002", dependencias={"A001"}),
            ]
        )
