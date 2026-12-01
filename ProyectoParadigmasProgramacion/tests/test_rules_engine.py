from datetime import datetime, timedelta

from planificador.models import (
    Actividad,
    Asignacion,
    Escenario,
    Intervalo,
    RecursoHumano,
)

from planificador.rules_engine import MotorReglas
from planificador.reports import CodigoRegla, Incidencia


FECHA_BASE = datetime(2026, 12, 1)


# Obtener la fecha y hora para las pruebas
def obtener_hora(hora):
    return FECHA_BASE + timedelta(hours=hora)


# Crear escenario de prueba
def crear_escenario(
    capacidad=1,
    estado="ACTIVO",
    habilidades=("redes",),
    disponibilidad=None,
):
    escenario = Escenario("E1", "Prueba")

    if disponibilidad is None:
        disponibilidad = [
            Intervalo(obtener_hora(8), obtener_hora(18))
        ]

    recurso = RecursoHumano(
        "R1",
        "Tecnico",
        capacidad,
        disponibilidad,
        100,
        habilidades,
        estado,
    )

    escenario.agregar_recurso(recurso)

    for actividad_id in ("A1", "A2", "A3"):
        actividad = Actividad(
            actividad_id,
            actividad_id,
            2,
            "ALTA",
            obtener_hora(8),
            obtener_hora(14),
            1,
            ["redes"],
        )

        escenario.agregar_actividad(actividad)

    return escenario


# Crear una asignacion de prueba
def crear_asignacion(
    actividad_id="A1",
    inicio=8,
    fin=10,
    recursos=("R1",),
):
    return Asignacion(
        actividad_id,
        recursos,
        obtener_hora(inicio),
        obtener_hora(fin),
        200,
    )


# Obtener los codigos de las incidencias
def obtener_codigos(escenario, asignaciones):
    motor = MotorReglas()
    reporte = motor.validar(escenario, asignaciones)

    codigos = set()

    for incidencia in reporte.incidencias:
        codigos.add(incidencia.codigo)

    return codigos


# Validar una planificacion vacia
def test_planificacion_vacia():
    escenario = crear_escenario()
    motor = MotorReglas()

    reporte = motor.validar(escenario, [])

    assert reporte.factible


# Validar una asignacion correcta
def test_asignacion_factible():
    escenario = crear_escenario()
    asignacion = crear_asignacion()

    reporte = MotorReglas().validar(escenario, [asignacion])

    assert reporte.factible


# Validar asignaciones sin conflictos
def test_asignaciones_factibles():
    escenario = crear_escenario()

    asignaciones = [
        crear_asignacion(),
        crear_asignacion("A2", 10, 12),
    ]

    reporte = MotorReglas().validar(escenario, asignaciones)

    assert reporte.factible


# Validar una actividad inexistente
def test_actividad_inexistente():
    escenario = crear_escenario()
    asignacion = crear_asignacion("X")

    codigos = obtener_codigos(escenario, [asignacion])

    assert CodigoRegla.REFERENCIA_INVALIDA in codigos


# Validar un recurso inexistente
def test_recurso_inexistente():
    escenario = crear_escenario()
    asignacion = crear_asignacion(recursos=("X",))

    codigos = obtener_codigos(escenario, [asignacion])

    assert CodigoRegla.REFERENCIA_INVALIDA in codigos


# Validar un recurso inactivo
def test_recurso_inactivo():
    escenario = crear_escenario(estado="INACTIVO")
    asignacion = crear_asignacion()

    codigos = obtener_codigos(escenario, [asignacion])

    assert CodigoRegla.RECURSO_INACTIVO in codigos


# Validar las habilidades del recurso
def test_habilidades_incompatibles():
    escenario = crear_escenario(habilidades=("mecanica",))
    asignacion = crear_asignacion()

    codigos = obtener_codigos(escenario, [asignacion])

    assert CodigoRegla.HABILIDAD_INCOMPATIBLE in codigos


# Validar la disponibilidad del recurso
def test_sin_disponibilidad():
    escenario = crear_escenario()
    asignacion = crear_asignacion(inicio=17, fin=19)

    codigos = obtener_codigos(escenario, [asignacion])

    assert CodigoRegla.SIN_DISPONIBILIDAD in codigos


# Validar capacidad de un recurso
def test_capacidad_excedida():
    escenario = crear_escenario()

    asignaciones = [
        crear_asignacion(),
        crear_asignacion("A2", 9, 11),
    ]

    codigos = obtener_codigos(escenario, asignaciones)

    assert CodigoRegla.CAPACIDAD_EXCEDIDA in codigos


# Validar un recurso con capacidad de dos actividades
def test_capacidad_dos_excedida():
    escenario = crear_escenario(capacidad=2)

    asignaciones = [
        crear_asignacion(),
        crear_asignacion("A2", 9, 11),
        crear_asignacion("A3", 9, 11),
    ]

    codigos = obtener_codigos(escenario, asignaciones)

    assert CodigoRegla.CAPACIDAD_EXCEDIDA in codigos


# Validar recursos duplicados
def test_recursos_duplicados():
    escenario = crear_escenario()
    asignacion = crear_asignacion(recursos=("R1", "R1"))

    codigos = obtener_codigos(escenario, [asignacion])

    assert CodigoRegla.CANTIDAD_INCORRECTA in codigos


# Validar la hora de inicio
def test_inicio_no_permitido():
    escenario = crear_escenario()
    asignacion = crear_asignacion(inicio=7, fin=9)

    codigos = obtener_codigos(escenario, [asignacion])

    assert CodigoRegla.INICIO_NO_PERMITIDO in codigos


# Validar actividades duplicadas
def test_actividad_duplicada():
    escenario = crear_escenario()

    asignaciones = [
        crear_asignacion(),
        crear_asignacion(inicio=10, fin=12),
    ]

    codigos = obtener_codigos(escenario, asignaciones)

    assert CodigoRegla.CONFLICTO_ASIGNACION in codigos


# Validar la duracion de la actividad
def test_duracion_incorrecta():
    escenario = crear_escenario()
    asignacion = crear_asignacion(fin=11)

    codigos = obtener_codigos(escenario, [asignacion])

    assert CodigoRegla.CONFLICTO_ASIGNACION in codigos


# Validar capacidad suficiente
def test_capacidad_dos():
    escenario = crear_escenario(capacidad=2)

    asignaciones = [
        crear_asignacion(),
        crear_asignacion("A2", 9, 11),
    ]

    reporte = MotorReglas().validar(escenario, asignaciones)

    assert reporte.factible


# Validar el intervalo donde ocurre el conflicto
def test_conflicto_intervalo():
    escenario = crear_escenario()

    asignaciones = [
        crear_asignacion(),
        crear_asignacion("A2", 9, 11),
    ]

    reporte = MotorReglas().validar(escenario, asignaciones)

    incidencia_encontrada = None

    for incidencia in reporte.incidencias:
        if incidencia.codigo == CodigoRegla.CAPACIDAD_EXCEDIDA:
            incidencia_encontrada = incidencia
            break

    assert incidencia_encontrada is not None

    assert incidencia_encontrada.contexto["inicio"] == obtener_hora(9).isoformat()
    assert incidencia_encontrada.contexto["fin"] == obtener_hora(10).isoformat()
    assert incidencia_encontrada.contexto["actividades"] == ["A1", "A2"]


# Validar las dependencias entre actividades
def test_dependencia():
    escenario = crear_escenario()

    actividad = escenario.obtener_actividad("A2")
    actividad.dependencias = ["A1"]

    # Dependencia sin asignar
    asignaciones = [
        crear_asignacion("A2"),
    ]

    codigos = obtener_codigos(escenario, asignaciones)

    assert CodigoRegla.DEPENDENCIA_INCUMPLIDA in codigos

    # Dependencia sin finalizar
    asignaciones = [
        crear_asignacion(),
        crear_asignacion("A2", 9, 11),
    ]

    codigos = obtener_codigos(escenario, asignaciones)

    assert CodigoRegla.DEPENDENCIA_INCUMPLIDA in codigos

    # Dependencia cumplida
    asignaciones = [
        crear_asignacion(),
        crear_asignacion("A2", 10, 12),
    ]

    reporte = MotorReglas().validar(escenario, asignaciones)

    assert reporte.factible


# Validar dependencias circulares
def test_ciclo():
    escenario = crear_escenario()

    escenario.obtener_actividad("A1").dependencias = ["A2"]
    escenario.obtener_actividad("A2").dependencias = ["A1"]

    codigos = obtener_codigos(escenario, [])

    assert CodigoRegla.DEPENDENCIA_INCUMPLIDA in codigos


# Validar penalizacion por retraso
def test_retraso():
    escenario = crear_escenario()
    asignacion = crear_asignacion(inicio=13, fin=15)

    reporte = MotorReglas().validar(escenario, [asignacion])

    assert reporte.factible
    assert reporte.total_retraso_horas == 1
    assert reporte.a_dict()["estado"] == "FACTIBLE"


# Validar disponibilidad en intervalos consecutivos
def test_disponibilidad_contigua():
    disponibilidad = [
        Intervalo(obtener_hora(8), obtener_hora(9)),
        Intervalo(obtener_hora(9), obtener_hora(10)),
    ]

    escenario = crear_escenario(disponibilidad=disponibilidad)
    asignacion = crear_asignacion()

    reporte = MotorReglas().validar(escenario, [asignacion])

    assert reporte.factible


# Validar disponibilidad con espacios entre intervalos
def test_disponibilidad_hueco():
    disponibilidad = [
        Intervalo(obtener_hora(8), obtener_hora(9)),
        Intervalo(obtener_hora(10), obtener_hora(12)),
    ]

    escenario = crear_escenario(disponibilidad=disponibilidad)
    asignacion = crear_asignacion()

    codigos = obtener_codigos(escenario, [asignacion])

    assert CodigoRegla.SIN_DISPONIBILIDAD in codigos


# Validar que se puedan agregar nuevas reglas
def test_extensible():

    def regla_adicional(contexto):
        yield Incidencia("EXTRA", "A1", "Regla adicional")

    escenario = crear_escenario()
    asignacion = crear_asignacion()

    motor = MotorReglas([regla_adicional])

    reporte = motor.validar(escenario, [asignacion])

    assert not reporte.factible


# Validar que no se modifiquen los datos originales
def test_no_mutacion():
    escenario = crear_escenario()

    asignaciones = [
        crear_asignacion(),
    ]

    resumen_original = escenario.resumen()

    motor = MotorReglas()

    reporte = motor.validar_asignacion(
        escenario,
        crear_asignacion("A2", 10, 12),
        asignaciones,
    )

    assert reporte.factible
    assert asignaciones == [crear_asignacion()]
    assert escenario.resumen() == resumen_original


# Validar la cantidad de recursos requeridos
def test_cantidad_insuficiente():
    escenario = crear_escenario()

    actividad = escenario.obtener_actividad("A1")
    actividad.cantidad_recursos = 2

    asignacion = crear_asignacion()

    codigos = obtener_codigos(escenario, [asignacion])

    assert CodigoRegla.CANTIDAD_INCORRECTA in codigos


# Validar una dependencia completada
def test_dependencia_completada():
    escenario = crear_escenario()

    escenario.obtener_actividad("A1").estado = "COMPLETADA"
    escenario.obtener_actividad("A2").dependencias = ["A1"]

    asignacion = crear_asignacion("A2")

    reporte = MotorReglas().validar(escenario, [asignacion])

    assert reporte.factible


# Validar la conversion del enum a texto
def test_codigo_serializado():
    escenario = crear_escenario(estado="INACTIVO")
    asignacion = crear_asignacion()

    reporte = MotorReglas().validar(escenario, [asignacion])

    resultado = reporte.a_dict()
    codigo = resultado["incidencias"][0]["codigo"]

    assert codigo == "RECURSO_INACTIVO"
    assert type(codigo) is str


# Validar el codigo de penalizacion
def test_codigo_penalizacion():
    escenario = crear_escenario()
    asignacion = crear_asignacion(inicio=13, fin=15)

    reporte = MotorReglas().validar(escenario, [asignacion])

    resultado = reporte.a_dict()

    assert resultado["penalizaciones"][0]["codigo"] == "RETRASO"