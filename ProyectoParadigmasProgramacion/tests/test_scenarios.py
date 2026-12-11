import json

import pytest

from planificador.excepciones import ValidacionError
from planificador.models import EstadoRecurso
from planificador.scenarios import (
    TAMANOS, ErrorEscenario, cargar_escenario, copiar_escenario, escenario_a_dict,
    escenario_desde_dict, generar_escenario, guardar_escenario, huella_escenario,
)


@pytest.mark.parametrize("tamano, actividades, recursos", [
    ("PEQUENO", 20, 5), ("MEDIANO", 100, 20), ("GRANDE", 500, 50),
])
def test_tamanos_exactos(tamano, actividades, recursos):
    resumen = generar_escenario(tamano, 2026).resumen()
    assert resumen["total_actividades"] == actividades
    assert resumen["total_recursos"] == recursos


def test_misma_semilla_mismos_datos():
    a = generar_escenario("MEDIANO", 2026)
    b = generar_escenario("MEDIANO", 2026)
    assert escenario_a_dict(a) == escenario_a_dict(b)


def test_otra_semilla_otros_datos():
    assert huella_escenario(generar_escenario("MEDIANO", 2026)) != \
        huella_escenario(generar_escenario("MEDIANO", 2027))


def test_acepta_nombre_con_enie_y_minusculas():
    assert generar_escenario("pequeño", 1).resumen()["total_actividades"] == 20


def test_tamano_invalido():
    with pytest.raises(ValidacionError):
        generar_escenario("ENORME", 1)


def test_tamano_personalizado_y_semilla_invalida():
    assert generar_escenario(actividades=7, recursos=3, semilla=1).resumen()["total_actividades"] == 7
    with pytest.raises(ValidacionError):
        generar_escenario("PEQUENO", "abc")


def test_datos_generados_variados_y_validos():
    escenario = generar_escenario("GRANDE", 2026)
    prioridades = {a.prioridad for a in escenario.actividades}
    assert len(prioridades) == 4
    assert all(r.costo_por_hora >= 0 for r in escenario.recursos)
    assert len({len(r.disponibilidad) for r in escenario.recursos}) > 1
    assert any(a.dependencias for a in escenario.actividades)
    # Parte de las actividades no tiene recursos compatibles.
    activos = [r for r in escenario.recursos if r.esta_activo()]
    sin_compatibles = [
        a for a in escenario.actividades
        if sum(r.tiene_habilidades(a.habilidades_requeridas) for r in activos) < a.cantidad_recursos
    ]
    assert 0 < len(sin_compatibles) < len(escenario.actividades) // 10
    assert escenario.configuracion["semilla"] == 2026


def test_ida_y_vuelta_json(tmp_path):
    original = generar_escenario("PEQUENO", 5)
    ruta = guardar_escenario(original, tmp_path / "e.json")
    cargado = cargar_escenario(ruta)
    assert escenario_a_dict(cargado) == escenario_a_dict(original)
    assert huella_escenario(cargado) == huella_escenario(original)


def test_cargar_json_mal_formado(tmp_path):
    ruta = tmp_path / "malo.json"
    ruta.write_text("{ no es json", encoding="utf-8")
    with pytest.raises(ErrorEscenario, match="JSON inválido"):
        cargar_escenario(ruta)


def test_cargar_archivo_inexistente(tmp_path):
    with pytest.raises(ErrorEscenario):
        cargar_escenario(tmp_path / "no_existe.json")


def test_cargar_reporta_todos_los_errores():
    datos = escenario_a_dict(generar_escenario("PEQUENO", 3))
    datos["recursos"][0]["capacidad"] = 0
    datos["recursos"][1]["costo_por_hora"] = -5
    del datos["actividades"][0]["duracion_horas"]
    with pytest.raises(ErrorEscenario) as error:
        escenario_desde_dict(datos)
    assert len(error.value.errores) == 3


def test_cargar_rechaza_referencia_inexistente():
    datos = escenario_a_dict(generar_escenario("PEQUENO", 3))
    datos["actividades"][0]["dependencias"] = ["NO_EXISTE"]
    with pytest.raises(ErrorEscenario, match="NO_EXISTE"):
        escenario_desde_dict(datos)


def test_cargar_rechaza_ciclo():
    datos = escenario_a_dict(generar_escenario("PEQUENO", 3))
    datos["actividades"][0]["dependencias"] = ["A002"]
    datos["actividades"][1]["dependencias"] = ["A001"]
    with pytest.raises(ErrorEscenario, match="Ciclo"):
        escenario_desde_dict(datos)


def test_cargar_rechaza_id_duplicado():
    datos = escenario_a_dict(generar_escenario("PEQUENO", 3))
    datos["recursos"].append(dict(datos["recursos"][0]))
    with pytest.raises(ErrorEscenario, match="duplicado"):
        escenario_desde_dict(datos)


def test_cargar_rechaza_contenido_que_no_es_objeto():
    with pytest.raises(ErrorEscenario):
        escenario_desde_dict([1, 2, 3])


def test_copiar_escenario_no_altera_el_original():
    original = generar_escenario("PEQUENO", 3)
    huella = huella_escenario(original)
    recursos = list(original.recursos)
    recursos[0] = type(recursos[0])(
        recursos[0].id, recursos[0].nombre, recursos[0].capacidad, recursos[0].disponibilidad,
        recursos[0].costo_por_hora, recursos[0].habilidades, EstadoRecurso.INACTIVO,
    )
    copia = copiar_escenario(original, recursos=recursos)
    assert huella_escenario(original) == huella
    assert not copia.consultar_recurso(recursos[0].id).esta_activo()
    assert json.dumps(escenario_a_dict(copia))  # serializable


def test_tamanos_definidos():
    assert {k: (v.actividades, v.recursos) for k, v in TAMANOS.items()} == {
        "PEQUENO": (20, 5), "MEDIANO": (100, 20), "GRANDE": (500, 50),
    }
