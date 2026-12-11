"""Generación, serialización y carga de escenarios (RF-08).

Persona 6. Los escenarios generados son reproducibles: la misma semilla y el
mismo tamaño producen exactamente los mismos datos. La carga desde JSON valida
el esquema completo y las referencias antes de devolver un escenario; si hay
errores se informan todos juntos y no se entrega un escenario incompleto.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from random import Random

from .actividades import GestorActividades
from .excepciones import ValidacionError
from .models import (
    Actividad,
    Escenario,
    EstadoRecurso,
    Intervalo,
    Prioridad,
    Recurso,
    RecursoEquipo,
    RecursoHumano,
    TipoRecurso,
    UnidadOperativa,
)

VERSION_FORMATO = 1


@dataclass(frozen=True, slots=True)
class Tamano:
    nombre: str
    actividades: int
    recursos: int


TAMANOS: dict[str, Tamano] = {
    "PEQUENO": Tamano("Pequeño", 20, 5),
    "MEDIANO": Tamano("Mediano", 100, 20),
    "GRANDE": Tamano("Grande", 500, 50),
}

HABILIDADES = (
    "electricidad", "mecanica", "redes", "soldadura",
    "inspeccion", "pintura", "plomeria", "software",
)
CLASES_RECURSO: dict[TipoRecurso, type[Recurso]] = {
    TipoRecurso.HUMANO: RecursoHumano,
    TipoRecurso.EQUIPO: RecursoEquipo,
    TipoRecurso.UNIDAD_OPERATIVA: UnidadOperativa,
}
INICIO_BASE = datetime(2026, 1, 5, 0, 0)  # Lunes
DIAS_HORIZONTE = 14


class ErrorEscenario(ValidacionError):
    """Escenario inválido: agrupa todos los problemas encontrados."""

    def __init__(self, errores: Iterable[str]) -> None:
        self.errores = tuple(errores)
        super().__init__("escenario", "; ".join(self.errores))


# --------------------------------------------------------------------------
# Generación
# --------------------------------------------------------------------------

def _resolver_tamano(tamano: str) -> Tamano:
    clave = tamano.strip().upper().replace("Ñ", "N")
    if clave not in TAMANOS:
        raise ValidacionError(
            "tamano", f"debe ser uno de {', '.join(TAMANOS)} (recibido {tamano!r})"
        )
    return TAMANOS[clave]


def _disponibilidad(tipo: TipoRecurso, rng: Random) -> list[Intervalo]:
    """Turnos variados según el tipo de recurso."""
    intervalos: list[Intervalo] = []
    if tipo is TipoRecurso.HUMANO:
        # Turno fijo de 8 h en días laborales; algunos trabajan sábado.
        entrada = rng.choice((6, 7, 8, 13, 14))
        trabaja_sabado = rng.random() < 0.3
        for dia in range(DIAS_HORIZONTE):
            fecha = INICIO_BASE + timedelta(days=dia)
            if fecha.weekday() == 6 or (fecha.weekday() == 5 and not trabaja_sabado):
                continue
            inicio = fecha + timedelta(hours=entrada)
            intervalos.append(Intervalo(inicio, inicio + timedelta(hours=8)))
    elif tipo is TipoRecurso.EQUIPO:
        # Disponible de forma continua salvo una ventana de mantenimiento.
        mantenimiento = INICIO_BASE + timedelta(days=rng.randint(2, DIAS_HORIZONTE - 3))
        fin_horizonte = INICIO_BASE + timedelta(days=DIAS_HORIZONTE)
        intervalos.append(Intervalo(INICIO_BASE, mantenimiento))
        intervalos.append(Intervalo(mantenimiento + timedelta(hours=24), fin_horizonte))
    else:
        # Unidad operativa: turno extendido de 12 h todos los días.
        entrada = rng.choice((6, 7, 18))
        for dia in range(DIAS_HORIZONTE):
            inicio = INICIO_BASE + timedelta(days=dia, hours=entrada)
            intervalos.append(Intervalo(inicio, inicio + timedelta(hours=12)))
    return intervalos


def generar_escenario(
    tamano: str = "PEQUENO",
    semilla: int = 2026,
    *,
    actividades: int | None = None,
    recursos: int | None = None,
) -> Escenario:
    """Generar un escenario reproducible.

    ``tamano`` puede ser PEQUENO (20/5), MEDIANO (100/20) o GRANDE (500/50).
    ``actividades`` y ``recursos`` permiten un tamaño personalizado.
    """
    if isinstance(semilla, bool) or not isinstance(semilla, int):
        raise ValidacionError("semilla", "debe ser un entero")
    if actividades is None and recursos is None:
        base = _resolver_tamano(tamano)
        nombre_tamano, n_act, n_rec = base.nombre, base.actividades, base.recursos
    else:
        if actividades is None or recursos is None:
            raise ValidacionError("tamano", "indique actividades y recursos a la vez")
        nombre_tamano, n_act, n_rec = "Personalizado", actividades, recursos
    for campo, valor in (("actividades", n_act), ("recursos", n_rec)):
        if isinstance(valor, bool) or not isinstance(valor, int) or valor < 1:
            raise ValidacionError(campo, "debe ser un entero >= 1")

    rng = Random(semilla)
    configuracion = {
        "generador": "scenarios.generar_escenario",
        "version": VERSION_FORMATO,
        "tamano": nombre_tamano,
        "actividades": n_act,
        "recursos": n_rec,
        "semilla": semilla,
        "inicio_horizonte": INICIO_BASE.isoformat(),
        "dias_horizonte": DIAS_HORIZONTE,
    }
    escenario = Escenario(
        f"ESC-{nombre_tamano[:3].upper()}-{semilla}",
        f"Escenario {nombre_tamano.lower()} ({n_act}/{n_rec}) semilla {semilla}",
        semilla,
        configuracion,
    )

    # Recursos: la mayoría de las habilidades provienen de un subconjunto
    # "común", de modo que solo parte de las actividades tenga recursos
    # compatibles para habilidades poco frecuentes.
    tipos = list(TipoRecurso)
    habilidades_comunes = HABILIDADES[:6]
    for i in range(n_rec):
        tipo = tipos[i % len(tipos)] if i < len(tipos) else rng.choice(tipos)
        cantidad = rng.randint(1, 3)
        habilidades = set(rng.sample(habilidades_comunes, cantidad))
        if rng.random() < 0.1:
            habilidades.add(rng.choice(HABILIDADES[6:]))
        costo = {
            TipoRecurso.HUMANO: rng.randrange(3000, 9001, 250),
            TipoRecurso.EQUIPO: rng.randrange(5000, 20001, 500),
            TipoRecurso.UNIDAD_OPERATIVA: rng.randrange(10000, 30001, 500),
        }[tipo]
        estado = EstadoRecurso.INACTIVO if n_rec >= 5 and rng.random() < 0.05 else EstadoRecurso.ACTIVO
        escenario.agregar_recurso(CLASES_RECURSO[tipo](
            id=f"R{i + 1:03d}",
            nombre=f"{tipo.value.replace('_', ' ').title()} {i + 1}",
            capacidad=1 if tipo is TipoRecurso.HUMANO else rng.randint(1, 3),
            disponibilidad=_disponibilidad(tipo, rng),
            costo_por_hora=float(costo),
            habilidades=sorted(habilidades),
            estado=estado,
        ))

    # Actividades: dependencias solo hacia actividades anteriores (sin ciclos).
    prioridades = list(Prioridad)
    for i in range(n_act):
        duracion = rng.randint(1, 6)
        inicio = INICIO_BASE + timedelta(
            days=rng.randint(0, DIAS_HORIZONTE - 4), hours=rng.choice((6, 8, 10, 13))
        )
        limite = inicio + timedelta(hours=duracion + rng.randint(4, 72))
        if rng.random() < 0.05:
            requeridas = [rng.choice(HABILIDADES[6:])]
        else:
            requeridas = rng.sample(habilidades_comunes, 1 if rng.random() < 0.85 else 2)
        candidatas = [f"A{j + 1:03d}" for j in range(max(0, i - 10), i)]
        dependencias = rng.sample(candidatas, min(len(candidatas), rng.choice((0, 0, 1, 1, 2))))
        escenario.agregar_actividad(Actividad(
            id=f"A{i + 1:03d}",
            descripcion=f"Actividad {i + 1}",
            duracion=duracion,
            prioridad=prioridades[i % len(prioridades)] if i < len(prioridades) else rng.choice(prioridades),
            inicio_permitido=inicio,
            fecha_limite=limite,
            cantidad_recursos=1 if rng.random() < 0.85 else 2,
            habilidades_requeridas=requeridas,
            dependencias=dependencias,
        ))
    return escenario


# --------------------------------------------------------------------------
# Serialización (diccionarios compatibles con JSON)
# --------------------------------------------------------------------------

def _horas(duracion: timedelta) -> float:
    return duracion.total_seconds() / 3600


def recurso_a_dict(recurso: Recurso) -> dict[str, object]:
    return {
        "id": recurso.id,
        "nombre": recurso.nombre,
        "tipo": recurso.tipo.value,
        "capacidad": recurso.capacidad,
        "costo_por_hora": recurso.costo_por_hora,
        "habilidades": sorted(recurso.habilidades),
        "estado": recurso.estado.value,
        "disponibilidad": [
            [p.inicio.isoformat(), p.fin.isoformat()] for p in recurso.disponibilidad
        ],
    }


def actividad_a_dict(actividad: Actividad) -> dict[str, object]:
    return {
        "id": actividad.id,
        "descripcion": actividad.descripcion,
        "duracion_horas": _horas(actividad.duracion),
        "prioridad": actividad.prioridad.name,
        "inicio_permitido": actividad.inicio_permitido.isoformat(),
        "fecha_limite": actividad.fecha_limite.isoformat(),
        "cantidad_recursos": actividad.cantidad_recursos,
        "habilidades_requeridas": sorted(actividad.habilidades_requeridas),
        "dependencias": sorted(actividad.dependencias),
        "estado": actividad.estado.value,
    }


def escenario_a_dict(escenario: Escenario) -> dict[str, object]:
    return {
        "formato": "planificador.escenario",
        "version": VERSION_FORMATO,
        "id": escenario.id,
        "nombre": escenario.nombre,
        "semilla": escenario.semilla,
        "configuracion": dict(escenario.configuracion),
        "recursos": [recurso_a_dict(r) for r in escenario.recursos],
        "actividades": [actividad_a_dict(a) for a in escenario.actividades],
    }


def huella_escenario(escenario: Escenario) -> str:
    """Huella SHA-256 del contenido; sirve para saber si dos ejecuciones son comparables."""
    datos = escenario_a_dict(escenario)
    texto = json.dumps(datos, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(texto.encode("utf-8")).hexdigest()


def _fecha(valor: object, campo: str) -> datetime:
    if not isinstance(valor, str):
        raise ValidacionError(campo, "debe ser una fecha ISO (texto)")
    try:
        return datetime.fromisoformat(valor)
    except ValueError as exc:
        raise ValidacionError(campo, f"fecha inválida {valor!r}") from exc


def _requerido(datos: Mapping[str, object], campo: str, contexto: str) -> object:
    if campo not in datos:
        raise ValidacionError(f"{contexto}.{campo}", "campo obligatorio ausente")
    return datos[campo]


def recurso_desde_dict(datos: Mapping[str, object]) -> Recurso:
    if not isinstance(datos, Mapping):
        raise ValidacionError("recurso", "debe ser un objeto")
    ctx = f"recurso {datos.get('id', '?')}"
    tipo_texto = _requerido(datos, "tipo", ctx)
    try:
        clase = CLASES_RECURSO[TipoRecurso(str(tipo_texto).upper())]
    except ValueError as exc:
        raise ValidacionError(f"{ctx}.tipo", f"tipo desconocido {tipo_texto!r}") from exc
    bruto = _requerido(datos, "disponibilidad", ctx)
    if not isinstance(bruto, list):
        raise ValidacionError(f"{ctx}.disponibilidad", "debe ser una lista de [inicio, fin]")
    intervalos = []
    for par in bruto:
        if not isinstance(par, (list, tuple)) or len(par) != 2:
            raise ValidacionError(f"{ctx}.disponibilidad", "cada elemento debe ser [inicio, fin]")
        intervalos.append(Intervalo(
            _fecha(par[0], f"{ctx}.disponibilidad"), _fecha(par[1], f"{ctx}.disponibilidad")
        ))
    return clase(
        id=_requerido(datos, "id", ctx),
        nombre=_requerido(datos, "nombre", ctx),
        capacidad=_requerido(datos, "capacidad", ctx),
        disponibilidad=intervalos,
        costo_por_hora=_requerido(datos, "costo_por_hora", ctx),
        habilidades=_requerido(datos, "habilidades", ctx),
        estado=datos.get("estado", EstadoRecurso.ACTIVO.value),
    )


def actividad_desde_dict(datos: Mapping[str, object]) -> Actividad:
    if not isinstance(datos, Mapping):
        raise ValidacionError("actividad", "debe ser un objeto")
    ctx = f"actividad {datos.get('id', '?')}"
    return Actividad(
        id=_requerido(datos, "id", ctx),
        descripcion=_requerido(datos, "descripcion", ctx),
        duracion=_requerido(datos, "duracion_horas", ctx),
        prioridad=_requerido(datos, "prioridad", ctx),
        inicio_permitido=_fecha(_requerido(datos, "inicio_permitido", ctx), f"{ctx}.inicio_permitido"),
        fecha_limite=_fecha(_requerido(datos, "fecha_limite", ctx), f"{ctx}.fecha_limite"),
        cantidad_recursos=_requerido(datos, "cantidad_recursos", ctx),
        habilidades_requeridas=datos.get("habilidades_requeridas", []),
        dependencias=datos.get("dependencias", []),
        estado=datos.get("estado", "PENDIENTE"),
    )


def construir_escenario(
    id: str,
    nombre: str,
    semilla: int | None,
    configuracion: Mapping[str, object] | None,
    recursos: Iterable[Recurso],
    actividades: Iterable[Actividad],
) -> Escenario:
    """Armar un escenario completo validando IDs y el grafo de dependencias."""
    escenario = Escenario(id, nombre, semilla, configuracion)
    for recurso in recursos:
        escenario.agregar_recurso(recurso)
    gestor = GestorActividades(actividades)  # Valida duplicados, referencias y ciclos.
    for actividad_id in gestor.orden_topologico():
        escenario.agregar_actividad(gestor.consultar(actividad_id))
    return escenario


def escenario_desde_dict(datos: object) -> Escenario:
    """Reconstruir un escenario; reúne todos los errores antes de fallar."""
    if not isinstance(datos, Mapping):
        raise ErrorEscenario(["el contenido debe ser un objeto JSON"])
    errores: list[str] = []
    for campo in ("id", "nombre", "recursos", "actividades"):
        if campo not in datos:
            errores.append(f"{campo}: campo obligatorio ausente")
    if errores:
        raise ErrorEscenario(errores)
    if not isinstance(datos["recursos"], list) or not isinstance(datos["actividades"], list):
        raise ErrorEscenario(["recursos y actividades deben ser listas"])
    configuracion = datos.get("configuracion") or {}
    if not isinstance(configuracion, Mapping):
        errores.append("configuracion: debe ser un objeto")
        configuracion = {}

    recursos: list[Recurso] = []
    for indice, item in enumerate(datos["recursos"]):
        try:
            recursos.append(recurso_desde_dict(item))
        except ValidacionError as error:
            errores.append(f"recursos[{indice}] {error}")
    actividades: list[Actividad] = []
    for indice, item in enumerate(datos["actividades"]):
        try:
            actividades.append(actividad_desde_dict(item))
        except ValidacionError as error:
            errores.append(f"actividades[{indice}] {error}")
    if errores:
        raise ErrorEscenario(errores)
    try:
        return construir_escenario(
            datos["id"], datos["nombre"], datos.get("semilla"), configuracion,
            recursos, actividades,
        )
    except ValidacionError as error:
        raise ErrorEscenario([str(error)]) from error


def copiar_escenario(
    escenario: Escenario,
    *,
    recursos: Iterable[Recurso] | None = None,
    actividades: Iterable[Actividad] | None = None,
) -> Escenario:
    """Nuevo escenario con los mismos datos, reemplazando recursos o actividades."""
    return construir_escenario(
        escenario.id, escenario.nombre, escenario.semilla, escenario.configuracion,
        escenario.recursos if recursos is None else recursos,
        escenario.actividades if actividades is None else actividades,
    )


# --------------------------------------------------------------------------
# Archivos JSON
# --------------------------------------------------------------------------

def guardar_escenario(escenario: Escenario, ruta: str | Path) -> Path:
    """Escribir de forma atómica: primero a un temporal y luego se reemplaza."""
    ruta = Path(ruta)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    temporal = ruta.with_suffix(ruta.suffix + ".tmp")
    temporal.write_text(
        json.dumps(escenario_a_dict(escenario), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    temporal.replace(ruta)
    return ruta


def cargar_escenario(ruta: str | Path) -> Escenario:
    ruta = Path(ruta)
    try:
        texto = ruta.read_text(encoding="utf-8")
    except OSError as error:
        raise ErrorEscenario([f"no se pudo leer {ruta}: {error.strerror or error}"]) from error
    try:
        datos = json.loads(texto)
    except json.JSONDecodeError as error:
        raise ErrorEscenario([
            f"JSON inválido en línea {error.lineno}, columna {error.colno}: {error.msg}"
        ]) from error
    return escenario_desde_dict(datos)
