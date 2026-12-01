from dataclasses import asdict, dataclass, field
from enum import Enum


# Códigos de las reglas
class CodigoRegla(str, Enum):
    REFERENCIA_INVALIDA = "REFERENCIA_INVALIDA"
    RECURSO_INACTIVO = "RECURSO_INACTIVO"
    HABILIDAD_INCOMPATIBLE = "HABILIDAD_INCOMPATIBLE"
    SIN_DISPONIBILIDAD = "SIN_DISPONIBILIDAD"
    CAPACIDAD_EXCEDIDA = "CAPACIDAD_EXCEDIDA"
    CANTIDAD_INCORRECTA = "CANTIDAD_INCORRECTA"
    DEPENDENCIA_INCUMPLIDA = "DEPENDENCIA_INCUMPLIDA"
    INICIO_NO_PERMITIDO = "INICIO_NO_PERMITIDO"
    CONFLICTO_ASIGNACION = "CONFLICTO_ASIGNACION"


# Datos de una incidencia
@dataclass(frozen=True, slots=True)
class Incidencia:
    codigo: CodigoRegla | str
    actividad_id: str
    descripcion: str
    recurso_id: str | None = None
    contexto: dict[str, object] = field(default_factory=dict)


# Penalización por retraso
@dataclass(frozen=True, slots=True)
class Penalizacion:
    actividad_id: str
    horas_retraso: float
    codigo: str = "RETRASO"


# Resultado de la validación
@dataclass(frozen=True, slots=True)
class ReporteValidacion:
    incidencias: tuple[Incidencia, ...] = ()
    penalizaciones: tuple[Penalizacion, ...] = ()

    @property
    def factible(self) -> bool:
        return not self.incidencias

    @property
    def estado(self) -> str:
        return "FACTIBLE" if self.factible else "NO FACTIBLE"

    @property
    def total_retraso_horas(self) -> float:
        return sum(penalizacion.horas_retraso for penalizacion in self.penalizaciones)

    def a_dict(self) -> dict[str, object]:
        incidencias = []

        for incidencia in self.incidencias:
            datos = asdict(incidencia)
            if isinstance(incidencia.codigo, CodigoRegla):
                datos["codigo"] = incidencia.codigo.value
            incidencias.append(datos)

        return {
            "estado": self.estado,
            "factible": self.factible,
            "incidencias": incidencias,
            "penalizaciones": [asdict(penalizacion) for penalizacion in self.penalizaciones],
            "total_retraso_horas": self.total_retraso_horas,
        }
