from dataclasses import FrozenInstanceError
from datetime import datetime

import pytest

from planificador import (
    Actividad,
    Asignacion,
    Escenario,
    EstadoRecurso,
    IdDuplicadoError,
    Intervalo,
    Prioridad,
    RecursoEquipo,
    RecursoHumano,
    TipoRecurso,
    UnidadOperativa,
    ValidacionError,
)

INICIO = datetime(2026, 1, 1, 8, 0)
FIN = datetime(2026, 1, 1, 10, 0)


def crear_recurso(id: str = "R001", **cambios: object) -> RecursoHumano:
    valores: dict[str, object] = {
        "id": id,
        "nombre": "Ana",
        "capacidad": 2,
        "disponibilidad": [Intervalo(INICIO, FIN)],
        "costo_por_hora": 100.0,
        "habilidades": {"python", "sql"},
    }
    valores.update(cambios)
    return RecursoHumano(**valores)


def crear_actividad(id: str = "A001", **cambios: object) -> Actividad:
    valores: dict[str, object] = {
        "id": id,
        "descripcion": "Preparar informe",
        "duracion": 2,
        "prioridad": Prioridad.MEDIA,
        "inicio_permitido": INICIO,
        "fecha_limite": FIN,
        "cantidad_recursos": 1,
        "habilidades_requeridas": {"python"},
        "dependencias": set(),
    }
    valores.update(cambios)
    return Actividad(**valores)


def test_enums_valores_ordenables() -> None:
    assert Prioridad.BAJA < Prioridad.MEDIA < Prioridad.ALTA < Prioridad.CRITICA
    assert Prioridad.CRITICA.value == 4
    assert TipoRecurso.HUMANO.value == "HUMANO"
    assert EstadoRecurso.ACTIVO.value == "ACTIVO"


def test_intervalo_valido_y_duracion() -> None:
    intervalo = Intervalo(INICIO, FIN)
    assert intervalo.duracion.total_seconds() == 7200


def test_intervalo_invertido_lanza_validacion() -> None:
    with pytest.raises(ValidacionError) as excinfo:
        Intervalo(FIN, INICIO)
    assert excinfo.value.campo == "intervalo"
    assert "inicio debe ser menor que fin" in excinfo.value.motivo


def test_intervalo_contiene_y_se_solapa() -> None:
    externo = Intervalo(INICIO, FIN)
    interno = Intervalo(INICIO, datetime(2026, 1, 1, 9, 0))
    posterior = Intervalo(FIN, datetime(2026, 1, 1, 11, 0))
    assert externo.contiene(interno)
    assert not interno.contiene(externo)
    assert externo.se_solapa(interno)
    assert not externo.se_solapa(posterior)


def test_intervalo_inmutable() -> None:
    intervalo = Intervalo(INICIO, FIN)
    with pytest.raises(FrozenInstanceError):
        intervalo.inicio = INICIO


def test_subclases_recurso_tipo_y_polimorfismo() -> None:
    comun: dict[str, object] = {
        "id": "R001",
        "nombre": "Recurso",
        "capacidad": 1,
        "disponibilidad": [Intervalo(INICIO, FIN)],
        "costo_por_hora": 100.0,
        "habilidades": {"python"},
    }
    humano = RecursoHumano(**comun)
    equipo = RecursoEquipo(**comun)
    unidad = UnidadOperativa(**comun)

    assert humano.tipo is TipoRecurso.HUMANO
    assert equipo.tipo is TipoRecurso.EQUIPO
    assert unidad.tipo is TipoRecurso.UNIDAD_OPERATIVA
    assert humano.costo_de(2) == pytest.approx(220.0)
    assert equipo.costo_de(2) == pytest.approx(210.0)
    assert unidad.costo_de(2) == pytest.approx(240.0)
    assert humano.descripcion != equipo.descripcion
    assert equipo.descripcion != unidad.descripcion
    assert humano.descripcion != unidad.descripcion


def test_recurso_cubre_y_tiene_habilidades() -> None:
    recurso = crear_recurso()
    assert recurso.esta_activo()
    assert recurso.cubre(Intervalo(INICIO, FIN))
    assert recurso.tiene_habilidades({"python", "sql"})
    assert not recurso.tiene_habilidades({"java"})

    inactivo = crear_recurso("R002", estado=EstadoRecurso.INACTIVO)
    assert not inactivo.esta_activo()
    assert not inactivo.cubre(Intervalo(INICIO, FIN))


def test_recurso_capacidad_cero_y_costo_negativo() -> None:
    with pytest.raises(ValidacionError) as capacidad:
        crear_recurso(capacidad=0)
    assert capacidad.value.campo == "capacidad"

    with pytest.raises(ValidacionError) as costo:
        crear_recurso(costo_por_hora=-1)
    assert costo.value.campo == "costo_por_hora"


def test_recurso_habilidades_vacias_e_intervalo_invertido() -> None:
    with pytest.raises(ValidacionError) as habilidades:
        crear_recurso(habilidades=set())
    assert habilidades.value.campo == "habilidades"

    with pytest.raises(ValidacionError):
        Intervalo(FIN, INICIO)


def test_asignacion_inmutable_y_copia_de_ids() -> None:
    asignacion = Asignacion("A001", ["R001", "R002"], INICIO, FIN, 200.0)
    assert asignacion.recursos_ids == ("R001", "R002")
    assert isinstance(asignacion.recursos_ids, tuple)
    assert asignacion.intervalo.duracion.total_seconds() == 7200
    with pytest.raises(FrozenInstanceError):
        asignacion.costo = 1.0


def test_asignacion_valida_datos() -> None:
    with pytest.raises(ValidacionError):
        Asignacion("A001", ("R001",), FIN, INICIO, 1.0)
    with pytest.raises(ValidacionError):
        Asignacion("A001", (), INICIO, FIN, 1.0)
    with pytest.raises(ValidacionError):
        Asignacion("A001", ("R001",), INICIO, FIN, -1.0)


def test_escenario_resumen_copias_y_duplicados() -> None:
    escenario = Escenario("E001", "Turno mañana", semilla=7, configuracion={"alpha": 1})
    escenario.agregar_recurso(crear_recurso("R001"))
    escenario.agregar_actividad(
        crear_actividad("A001", prioridad=Prioridad.ALTA, dependencias=set())
    )

    resumen = escenario.resumen()
    assert resumen["total_recursos"] == 1
    assert resumen["total_actividades"] == 1
    assert resumen["recursos_activos"] == 1
    assert resumen["por_prioridad"]["ALTA"] == 1
    assert resumen["total_dependencias"] == 0
    assert isinstance(escenario.recursos, tuple)
    assert isinstance(escenario.actividades, tuple)

    with pytest.raises(TypeError):
        escenario.configuracion["alpha"] = 2
    with pytest.raises(IdDuplicadoError):
        escenario.agregar_recurso(crear_recurso("R001"))
