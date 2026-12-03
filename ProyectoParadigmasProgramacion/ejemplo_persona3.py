"""Ejecutar desde la raíz del proyecto: python ejemplo_persona3.py."""
import json
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from planificador.comparison import comparar_resultados
from planificador.greedy import planificar_greedy
from planificador.models import Actividad, Escenario, Intervalo, RecursoHumano


def crear_escenario():
    escenario = Escenario("E1", "Demostración persona 3", semilla=42)
    def hora(valor):
        return datetime(2026, 12, 1, valor)
    escenario.agregar_recurso(RecursoHumano(
        "R1", "Técnico de redes", 1, [Intervalo(hora(8), hora(16))], 100, ["redes"],
    ))
    escenario.agregar_actividad(Actividad(
        "A1", "Preparar equipo", 2, "MEDIA", hora(8), hora(10), 1, ["redes"],
    ))
    escenario.agregar_actividad(Actividad(
        "A2", "Instalar red", 3, "ALTA", hora(8), hora(12), 1, ["redes"], ["A1"],
    ))
    escenario.agregar_actividad(Actividad(
        "A3", "Revisión mecánica", 1, "BAJA", hora(8), hora(16), 1, ["mecánica"],
    ))
    return escenario


if __name__ == "__main__":
    escenario = crear_escenario()
    resultado = planificar_greedy(escenario)
    for asignacion in resultado.asignaciones:
        print(f"{asignacion.actividad_id}: {asignacion.inicio:%H:%M} a "
              f"{asignacion.fin:%H:%M}, recursos={asignacion.recursos_ids}, "
              f"costo={asignacion.costo:.2f}")
    for pendiente in resultado.pendientes:
        print(f"Pendiente {pendiente.actividad_id}: {pendiente.motivo}")
    print(json.dumps(resultado.metricas.a_dict(), ensure_ascii=False, indent=2))

    # Comprobación de la interfaz usando el mismo plan en ambas posiciones.
    # Este ejemplo NO ejecuta ni simula un algoritmo genético.
    comparacion = comparar_resultados(
        escenario, resultado.asignaciones, resultado.asignaciones,
    )
    print("Comparación del mismo plan (debe dar EMPATE):", comparacion.ganador)
