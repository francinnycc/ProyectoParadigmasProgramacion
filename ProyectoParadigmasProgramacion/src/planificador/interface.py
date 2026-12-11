"""Interfaz mínima de consola (RF-11). Persona 6.

Solo hace entrada/salida y llama a ``servicios``; ninguna regla ni algoritmo
depende de este módulo. Las funciones de lectura y escritura se inyectan, lo
que permite probar el menú completo con pytest.
"""

from __future__ import annotations

import os
from collections.abc import Callable, Iterable, Sequence
from datetime import datetime
from pathlib import Path

from . import servicios
from .actividades import GestorActividades
from .excepciones import ValidacionError
from .genetic_algorithm import ConfiguracionGenetica
from .models import Actividad, Escenario, Intervalo, TipoRecurso
from .performance import formatear
from .persistence import Ejecucion, ErrorPersistencia, RepositorioSQLite
from .recursos import GestorRecursos
from .scenarios import (
    CLASES_RECURSO, ErrorEscenario, cargar_escenario, copiar_escenario,
    generar_escenario, guardar_escenario, huella_escenario,
)

Entrada = Callable[[str], str]
Salida = Callable[[str], None]
FORMATO_FECHA = "%Y-%m-%d %H:%M"


class Cancelado(Exception):
    """El usuario dejó vacío un dato obligatorio."""


class AplicacionConsola:

    def __init__(
        self,
        repositorio: RepositorioSQLite,
        entrada: Entrada = input,
        salida: Salida = print,
        carpeta_datos: Path = Path("datos"),
    ) -> None:
        self.repo = repositorio
        self._leer = entrada
        self._mostrar = salida
        self.carpeta = Path(carpeta_datos)
        self.escenario: Escenario | None = None
        self.ultima: dict[str, Ejecucion] = {}

    # ------------------------------------------------------------------
    # Utilidades de entrada/salida
    # ------------------------------------------------------------------
    def decir(self, texto: str = "") -> None:
        self._mostrar(texto)

    def pedir(self, mensaje: str, defecto: str | None = None) -> str:
        sufijo = f" [{defecto}]" if defecto not in (None, "") else ""
        valor = self._leer(f"{mensaje}{sufijo}: ").strip()
        if not valor and defecto is not None:
            return defecto
        return valor

    def pedir_obligatorio(self, mensaje: str, defecto: str | None = None) -> str:
        valor = self.pedir(mensaje, defecto)
        if not valor:
            raise Cancelado(mensaje)
        return valor

    def pedir_entero(self, mensaje: str, defecto: int | None = None, minimo: int | None = None) -> int:
        texto = self.pedir_obligatorio(mensaje, None if defecto is None else str(defecto))
        try:
            numero = int(texto)
        except ValueError as exc:
            raise ValidacionError(mensaje, "debe ser un número entero") from exc
        if minimo is not None and numero < minimo:
            raise ValidacionError(mensaje, f"debe ser >= {minimo}")
        return numero

    def pedir_real(self, mensaje: str, defecto: float | None = None) -> float:
        texto = self.pedir_obligatorio(mensaje, None if defecto is None else str(defecto))
        try:
            return float(texto.replace(",", "."))
        except ValueError as exc:
            raise ValidacionError(mensaje, "debe ser un número") from exc

    def confirmar(self, mensaje: str) -> bool:
        return self.pedir(f"{mensaje} (s/n)", "n").lower() in ("s", "si", "sí")

    def elegir(self, titulo: str, opciones: Sequence[tuple[str, str]]) -> str:
        self.decir()
        self.decir(f"=== {titulo} ===")
        for clave, texto in opciones:
            self.decir(f"  {clave}. {texto}")
        return self.pedir("Opción").strip().upper()

    def tabla(self, encabezados: Sequence[str], filas: Iterable[Sequence[object]]) -> None:
        filas = [[str(c) for c in fila] for fila in filas]
        anchos = [len(e) for e in encabezados]
        for fila in filas:
            anchos = [max(a, len(c)) for a, c in zip(anchos, fila)]
        linea = " | ".join(e.ljust(a) for e, a in zip(encabezados, anchos))
        self.decir(linea)
        self.decir("-+-".join("-" * a for a in anchos))
        for fila in filas:
            self.decir(" | ".join(c.ljust(a) for c, a in zip(fila, anchos)))

    @staticmethod
    def fecha(texto: str) -> datetime:
        try:
            return datetime.fromisoformat(texto.strip())
        except ValueError as exc:
            raise ValidacionError("fecha", f"use el formato AAAA-MM-DD HH:MM (recibido {texto!r})") from exc

    def intervalos(self, texto: str) -> list[Intervalo]:
        resultado = []
        for parte in filter(None, (p.strip() for p in texto.split(";"))):
            if "/" not in parte:
                raise ValidacionError("disponibilidad", "use inicio/fin; inicio/fin")
            inicio, fin = parte.split("/", 1)
            resultado.append(Intervalo(self.fecha(inicio), self.fecha(fin)))
        return resultado

    @staticmethod
    def lista(texto: str) -> list[str]:
        return [p.strip() for p in texto.split(",") if p.strip()]

    @staticmethod
    def dinero(valor: float) -> str:
        return f"₡{valor:,.2f}"

    def requiere_escenario(self) -> Escenario:
        if self.escenario is None:
            raise ValidacionError("escenario", "Debe cargar o generar un escenario")
        return self.escenario

    # ------------------------------------------------------------------
    # Bucle principal
    # ------------------------------------------------------------------
    MENU = (
        ("1", "Escenarios"),
        ("2", "Recursos"),
        ("3", "Actividades"),
        ("4", "Validar planificación"),
        ("5", "Ejecutar algoritmo inicial"),
        ("6", "Optimización genética"),
        ("7", "Análisis funcional"),
        ("8", "Comparar secuencial y paralelo"),
        ("9", "Comparación de resultados"),
        ("10", "Historial y persistencia"),
        ("0", "Salir"),
    )

    def ejecutar(self) -> None:
        acciones = {
            "1": self.menu_escenarios, "2": self.menu_recursos, "3": self.menu_actividades,
            "4": self.validar, "5": self.algoritmo_inicial, "6": self.algoritmo_genetico,
            "7": self.analisis_funcional, "8": self.paralelo, "9": self.comparacion,
            "10": self.menu_historial,
        }
        self.decir("Sistema Inteligente de Planificación y Optimización de Recursos")
        while True:
            actual = self.escenario.nombre if self.escenario else "ninguno"
            opcion = self.elegir(f"MENÚ PRINCIPAL (escenario: {actual})", self.MENU)
            if opcion == "0":
                self.decir("Hasta luego.")
                return
            accion = acciones.get(opcion)
            if accion is None:
                self.decir("Opción no válida.")
                continue
            self.proteger(accion)

    def proteger(self, accion: Callable[[], None]) -> None:
        """Ninguna operación muestra éxito si falló; los errores no cierran el programa."""
        try:
            accion()
        except Cancelado:
            self.decir("Operación cancelada.")
        except (ValidacionError, ErrorPersistencia) as error:
            self.decir(f"[error] {error}")
        except ValueError as error:
            self.decir(f"[error] valor inválido: {error}")

    # ------------------------------------------------------------------
    # RF-08 Escenarios
    # ------------------------------------------------------------------
    def menu_escenarios(self) -> None:
        opcion = self.elegir("ESCENARIOS", (
            ("1", "Generar (Pequeño 20/5, Mediano 100/20, Grande 500/50)"),
            ("2", "Cargar desde archivo JSON"),
            ("3", "Guardar en archivo JSON"),
            ("4", "Guardar en la base de datos"),
            ("5", "Abrir desde la base de datos"),
            ("6", "Ver resumen"),
            ("0", "Volver"),
        ))
        if opcion == "1":
            self.decir("Tamaños: P = Pequeño, M = Mediano, G = Grande")
            letra = self.pedir("Tamaño", "P").upper()[:1]
            tamano = {"P": "PEQUENO", "M": "MEDIANO", "G": "GRANDE"}.get(letra)
            if tamano is None:
                raise ValidacionError("tamano", "use P, M o G")
            semilla = self.pedir_entero("Semilla", 2026)
            self.decir("Generando escenario...")
            self.escenario = generar_escenario(tamano, semilla)
            self.decir(f"Escenario generado: {self.escenario.id}")
            self.mostrar_resumen()
        elif opcion == "2":
            ruta = self.pedir_obligatorio("Ruta del archivo JSON")
            try:
                self.escenario = cargar_escenario(ruta)
            except ErrorEscenario as error:
                self.decir("No se cargó el escenario. Errores encontrados:")
                for detalle in error.errores:
                    self.decir(f"  - {detalle}")
                return
            self.decir(f"Escenario cargado: {self.escenario.id}")
            self.mostrar_resumen()
        elif opcion == "3":
            escenario = self.requiere_escenario()
            ruta = self.pedir("Ruta de destino", str(self.carpeta / f"{escenario.id}.json"))
            self.decir(f"Escenario guardado en {guardar_escenario(escenario, ruta)}")
        elif opcion == "4":
            escenario = self.requiere_escenario()
            self.decir(f"Escenario {self.repo.guardar_escenario(escenario)} guardado en la base de datos.")
        elif opcion == "5":
            guardados = self.repo.listar_escenarios()
            if not guardados:
                self.decir("No hay escenarios guardados.")
                return
            self.tabla(("ID", "Nombre", "Semilla", "Act.", "Rec.", "Fecha"), (
                (e["id"], e["nombre"], e["semilla"], e["actividades"], e["recursos"], e["fecha"])
                for e in guardados
            ))
            self.escenario = self.repo.cargar_escenario(self.pedir_obligatorio("ID del escenario"))
            self.decir(f"Escenario abierto: {self.escenario.id}")
        elif opcion == "6":
            self.requiere_escenario()
            self.mostrar_resumen()

    def mostrar_resumen(self) -> None:
        r = self.requiere_escenario().resumen()
        self.decir(f"ID: {r['id']} | {r['nombre']} | semilla {r['semilla']}")
        self.decir(f"Recursos: {r['total_recursos']} ({r['recursos_activos']} activos) | "
                   f"Actividades: {r['total_actividades']} | Dependencias: {r['total_dependencias']}")
        self.decir("Por prioridad: " + ", ".join(f"{k}={v}" for k, v in r["por_prioridad"].items()))

    # ------------------------------------------------------------------
    # RF-01 Recursos
    # ------------------------------------------------------------------
    def menu_recursos(self) -> None:
        escenario = self.requiere_escenario()
        opcion = self.elegir("RECURSOS", (
            ("1", "Listar"), ("2", "Consultar"), ("3", "Nuevo"),
            ("4", "Editar"), ("5", "Desactivar"), ("0", "Volver"),
        ))
        gestor = GestorRecursos(escenario.recursos)
        if opcion == "1":
            self.tabla(("ID", "Nombre", "Tipo", "Habilidades", "Cap.", "Costo/h", "Periodos", "Estado"), (
                (r.id, r.nombre, r.tipo.value, ",".join(sorted(r.habilidades)), r.capacidad,
                 self.dinero(r.costo_por_hora), len(r.disponibilidad), r.estado.value)
                for r in gestor.listar()
            ))
        elif opcion == "2":
            r = gestor.consultar(self.pedir_obligatorio("ID del recurso"))
            self.decir(f"{r.id} - {r.descripcion} | {r.tipo.value} | capacidad {r.capacidad} | "
                       f"{self.dinero(r.costo_por_hora)}/h | {r.estado.value}")
            for p in r.disponibilidad:
                self.decir(f"  {p.inicio:{FORMATO_FECHA}} a {p.fin:{FORMATO_FECHA}}")
        elif opcion == "3":
            self.decir("Tipos: " + ", ".join(t.value for t in TipoRecurso))
            tipo = TipoRecurso(self.pedir_obligatorio("Tipo", "HUMANO").upper())
            recurso = CLASES_RECURSO[tipo](
                id=self.pedir_obligatorio("ID"),
                nombre=self.pedir_obligatorio("Nombre"),
                capacidad=self.pedir_entero("Capacidad", 1),
                disponibilidad=self.intervalos(self.pedir_obligatorio(
                    "Disponibilidad (AAAA-MM-DD HH:MM/AAAA-MM-DD HH:MM; ...)")),
                costo_por_hora=self.pedir_real("Costo por hora"),
                habilidades=self.lista(self.pedir_obligatorio("Habilidades (separadas por coma)")),
            )
            gestor.registrar(recurso)
            self.escenario = copiar_escenario(escenario, recursos=gestor.listar())
            self.decir(f"Recurso {recurso.id} guardado.")
        elif opcion == "4":
            actual = gestor.consultar(self.pedir_obligatorio("ID del recurso"))
            self.decir("Deje vacío para conservar el valor actual.")
            disponibilidad = self.pedir("Disponibilidad nueva (inicio/fin; ...)", "")
            habilidades = self.pedir("Habilidades", ",".join(sorted(actual.habilidades)))
            editado = gestor.editar(
                actual.id,
                nombre=self.pedir("Nombre", actual.nombre),
                capacidad=self.pedir_entero("Capacidad", actual.capacidad),
                costo_por_hora=self.pedir_real("Costo por hora", actual.costo_por_hora),
                habilidades=self.lista(habilidades),
                disponibilidad=self.intervalos(disponibilidad) if disponibilidad else None,
            )
            self.escenario = copiar_escenario(escenario, recursos=gestor.listar())
            self.decir(f"Recurso {editado.id} actualizado.")
        elif opcion == "5":
            id = self.pedir_obligatorio("ID del recurso")
            gestor.desactivar(id)
            self.escenario = copiar_escenario(escenario, recursos=gestor.listar())
            self.decir(f"Recurso {id} desactivado. Las ejecuciones guardadas conservan su referencia.")

    # ------------------------------------------------------------------
    # RF-02 Actividades
    # ------------------------------------------------------------------
    def menu_actividades(self) -> None:
        escenario = self.requiere_escenario()
        opcion = self.elegir("ACTIVIDADES", (
            ("1", "Listar"), ("2", "Ver detalle"), ("3", "Nueva"),
            ("4", "Editar"), ("5", "Eliminar pendiente"), ("0", "Volver"),
        ))
        gestor = GestorActividades(escenario.actividades)
        if opcion == "1":
            self.tabla(("ID", "Descripción", "Dur.(h)", "Prioridad", "Inicio", "Límite",
                        "Habilidades", "Cant.", "Depende de", "Estado"), (
                (a.id, a.descripcion, f"{a.horas:g}", a.prioridad.name,
                 f"{a.inicio_permitido:{FORMATO_FECHA}}", f"{a.fecha_limite:{FORMATO_FECHA}}",
                 ",".join(sorted(a.habilidades_requeridas)), a.cantidad_recursos,
                 ",".join(sorted(a.dependencias)) or "-", a.estado.value)
                for a in gestor.listar()
            ))
        elif opcion == "2":
            a = gestor.consultar(self.pedir_obligatorio("ID de la actividad"))
            self.decir(f"{a.id} - {a.descripcion}")
            self.decir(f"  Duración {a.horas:g} h | prioridad {a.prioridad.name} | estado {a.estado.value}")
            self.decir(f"  Ventana {a.inicio_permitido:{FORMATO_FECHA}} a {a.fecha_limite:{FORMATO_FECHA}}")
            self.decir(f"  Requiere {a.cantidad_recursos} recurso(s) con: "
                       f"{', '.join(sorted(a.habilidades_requeridas)) or '-'}")
            self.decir(f"  Dependencias: {', '.join(sorted(a.dependencias)) or '-'}")
        elif opcion == "3":
            actividad = Actividad(
                id=self.pedir_obligatorio("ID"),
                descripcion=self.pedir_obligatorio("Descripción"),
                duracion=self.pedir_real("Duración (horas)"),
                prioridad=self.pedir_obligatorio("Prioridad (BAJA, MEDIA, ALTA, CRITICA)", "MEDIA"),
                inicio_permitido=self.fecha(self.pedir_obligatorio("Inicio permitido (AAAA-MM-DD HH:MM)")),
                fecha_limite=self.fecha(self.pedir_obligatorio("Fecha límite (AAAA-MM-DD HH:MM)")),
                cantidad_recursos=self.pedir_entero("Cantidad de recursos", 1),
                habilidades_requeridas=self.lista(self.pedir("Habilidades requeridas", "")),
                dependencias=self.lista(self.pedir("Dependencias (IDs separados por coma)", "")),
            )
            gestor.registrar(actividad)
            self.escenario = copiar_escenario(escenario, actividades=gestor.listar())
            self.decir(f"Actividad {actividad.id} guardada.")
        elif opcion == "4":
            a = gestor.consultar(self.pedir_obligatorio("ID de la actividad"))
            self.decir("Deje vacío para conservar el valor actual.")
            editada = gestor.editar(
                a.id,
                descripcion=self.pedir("Descripción", a.descripcion),
                duracion=self.pedir_real("Duración (horas)", a.horas),
                prioridad=self.pedir("Prioridad", a.prioridad.name),
                cantidad_recursos=self.pedir_entero("Cantidad de recursos", a.cantidad_recursos),
                habilidades_requeridas=self.lista(self.pedir(
                    "Habilidades requeridas", ",".join(sorted(a.habilidades_requeridas)))),
                dependencias=self.lista(self.pedir("Dependencias", ",".join(sorted(a.dependencias)))),
                estado=self.pedir("Estado (PENDIENTE, ASIGNADA, COMPLETADA, CANCELADA)", a.estado.value),
            )
            self.escenario = copiar_escenario(escenario, actividades=gestor.listar())
            self.decir(f"Actividad {editada.id} actualizada.")
        elif opcion == "5":
            id = self.pedir_obligatorio("ID de la actividad")
            if not self.confirmar(f"¿Eliminar {id}?"):
                raise Cancelado(id)
            gestor.eliminar(id)
            self.escenario = copiar_escenario(escenario, actividades=gestor.listar())
            self.decir(f"Actividad {id} eliminada.")

    # ------------------------------------------------------------------
    # Ejecuciones: selección y presentación
    # ------------------------------------------------------------------
    def elegir_ejecucion(self, mensaje: str = "ID de la ejecución", solo_escenario: bool = True) -> Ejecucion:
        filtro = self.escenario.id if (solo_escenario and self.escenario) else None
        filas = self.repo.listar_ejecuciones(filtro)
        if not filas:
            raise ValidacionError("ejecucion", "no hay ejecuciones guardadas para este escenario")
        self.tabla(("ID", "Fecha", "Algoritmo", "Escenario", "Semilla", "Estado", "Tiempo (s)"), (
            (f["id"], f["fecha"], f["algoritmo"], f["escenario_id"], f["semilla"], f["estado"],
             f"{f['tiempo_segundos']:.3f}") for f in filas
        ))
        return self.repo.abrir_ejecucion(self.pedir_obligatorio(mensaje, filas[-1]["id"]))

    def mostrar_ejecucion(self, ejecucion: Ejecucion, escenario: Escenario, limite: int = 40) -> None:
        limites = {a.id: a.fecha_limite for a in escenario.actividades}
        self.decir(f"Ejecución {ejecucion.id or '(sin guardar)'} | {ejecucion.algoritmo} | "
                   f"{ejecucion.fecha} | semilla {ejecucion.semilla}")
        self.decir("Parámetros: " + ", ".join(f"{k}={v}" for k, v in ejecucion.parametros.items()))
        filas = []
        for a in sorted(ejecucion.asignaciones, key=lambda x: (x.inicio, x.actividad_id)):
            retraso = max(0.0, (a.fin - limites[a.actividad_id]).total_seconds() / 3600) \
                if a.actividad_id in limites else 0.0
            filas.append((a.actividad_id, ",".join(a.recursos_ids), f"{a.inicio:{FORMATO_FECHA}}",
                          f"{a.fin:{FORMATO_FECHA}}", self.dinero(a.costo), f"{retraso:g}",
                          "RETRASADA" if retraso else "A TIEMPO"))
        self.tabla(("Actividad", "Recursos", "Inicio", "Fin", "Costo", "Retraso (h)", "Estado"),
                   filas[:limite])
        if len(filas) > limite:
            self.decir(f"... {len(filas) - limite} asignaciones más (use Exportar para verlas todas)")
        m = ejecucion.metricas
        self.decir(f"Asignadas: {m['actividades_asignadas']} | Pendientes: {m['actividades_pendientes']} | "
                   f"Costo: {self.dinero(m['costo_total'])} | Retraso: {m['retraso_total_horas']:g} h "
                   f"({m['actividades_retrasadas']} act.)")
        self.decir(f"Factibilidad: {ejecucion.estado} | Incidencias: {m['total_incidencias']} | "
                   f"Tiempo de cómputo: {ejecucion.tiempo_segundos:.3f} s | Aptitud: {ejecucion.aptitud}")
        if ejecucion.pendientes:
            self.decir("Motivos de no asignación:")
            for actividad_id, motivo in ejecucion.pendientes:
                self.decir(f"  {actividad_id}: {motivo}")

    def guardar(self, ejecucion: Ejecucion, escenario: Escenario) -> Ejecucion:
        guardada = self.repo.guardar_ejecucion(ejecucion, escenario)
        self.ultima[guardada.algoritmo] = guardada
        self.decir(f"Ejecución guardada con ID {guardada.id}.")
        return guardada

    # ------------------------------------------------------------------
    # RF-03, RF-04, RF-05
    # ------------------------------------------------------------------
    def validar(self) -> None:
        self.requiere_escenario()
        ejecucion = self.elegir_ejecucion("ID de la planificación a validar")
        escenario = self.repo.escenario_de_ejecucion(ejecucion)
        if huella_escenario(escenario) != huella_escenario(self.escenario):
            self.decir("Aviso: el escenario cambió desde esa ejecución; se valida con la versión original.")
        reporte = servicios.validar_ejecucion(escenario, ejecucion)
        self.decir(f"Estado global: {reporte.estado}")
        if reporte.incidencias:
            self.tabla(("Regla", "Actividad", "Recurso", "Descripción", "Contexto"), (
                (getattr(i.codigo, "value", i.codigo), i.actividad_id, i.recurso_id or "-",
                 i.descripcion, i.contexto or "") for i in reporte.incidencias
            ))
        else:
            self.decir("Sin incidencias de restricciones duras.")
        self.decir(f"Penalizaciones por retraso (no son violaciones): "
                   f"{len(reporte.penalizaciones)} actividades, {reporte.total_retraso_horas:g} h")
        for p in reporte.penalizaciones[:20]:
            self.decir(f"  {p.actividad_id}: {p.horas_retraso:g} h")

    def algoritmo_inicial(self) -> None:
        escenario = self.requiere_escenario()
        self.decir(f"Criterio: {servicios.CRITERIO_INICIAL}")
        self.decir("Ejecutando algoritmo inicial...")
        ejecucion = servicios.ejecutar_inicial(escenario)
        self.decir("Algoritmo inicial finalizado.")
        ejecucion = self.guardar(ejecucion, escenario)
        self.mostrar_ejecucion(ejecucion, escenario)

    def algoritmo_genetico(self) -> None:
        escenario = self.requiere_escenario()
        base = ConfiguracionGenetica()
        config = ConfiguracionGenetica(
            poblacion=self.pedir_entero("Población", base.poblacion, 2),
            generaciones=self.pedir_entero("Generaciones máximas", base.generaciones, 0),
            prob_cruce=self.pedir_real("Probabilidad de cruzamiento (0-1)", base.prob_cruce),
            prob_mutacion=self.pedir_real("Probabilidad de mutación (0-1)", base.prob_mutacion),
            elite=self.pedir_entero("Elitismo (individuos)", base.elite, 1),
            semilla=self.pedir_entero("Semilla", escenario.semilla if escenario.semilla is not None else 2026),
        )
        if len(escenario.actividades) >= 300:
            self.decir("Aviso: con escenarios grandes la optimización puede tardar varios minutos.")
        self.decir("Ejecutando optimización genética, por favor espere...")
        ejecucion, _ = servicios.ejecutar_genetico(escenario, config)
        self.decir("Optimización finalizada.")
        ejecucion = self.guardar(ejecucion, escenario)
        self.mostrar_ejecucion(ejecucion, escenario)
        self.decir("Evolución de la aptitud (pendientes, retraso h, costo):")
        historial = ejecucion.historial
        paso = max(1, len(historial) // 15)
        costos = [h[2] for h in historial]
        minimo, maximo = min(costos), max(costos)
        for generacion in sorted({*range(0, len(historial), paso), len(historial) - 1}):
            pendientes, retraso, costo = historial[generacion]
            barra = "#" * (1 + int(29 * (costo - minimo) / (maximo - minimo))) if maximo > minimo else "#"
            self.decir(f"  Gen {generacion:4d}: {pendientes:4d} | {retraso:10.2f} | "
                       f"{self.dinero(costo):>18} {barra}")
        ahorro = servicios.ahorro_frente_a_inicial(escenario, ejecucion)
        if ahorro["mejoro"]:
            texto = f"Mejora frente al algoritmo inicial: costo {self.dinero(ahorro['costo_inicial'])} → " \
                    f"{self.dinero(ahorro['costo_genetico'])}"
            if ahorro["misma_cobertura"] and ahorro["porcentaje"] is not None:
                texto += f" (ahorro {self.dinero(ahorro['ahorro'])}, {ahorro['porcentaje']:.1f} %)"
            else:
                texto += (f"; pendientes {ahorro['pendientes_inicial']} → {ahorro['pendientes_genetico']}, "
                          f"retraso {ahorro['retraso_inicial']:g} → {ahorro['retraso_genetico']:g} h")
            self.decir(texto)
        else:
            self.decir("Sin mejora frente al algoritmo inicial con estos parámetros.")

    # ------------------------------------------------------------------
    # RF-06, RF-07
    # ------------------------------------------------------------------
    def analisis_funcional(self) -> None:
        escenario = self.requiere_escenario()
        ejecucion = None
        if self.repo.listar_ejecuciones(escenario.id) and self.confirmar("¿Analizar una ejecución guardada?"):
            ejecucion = self.elegir_ejecucion()
            escenario = self.repo.escenario_de_ejecucion(ejecucion)
        r = servicios.analisis_funcional(escenario, ejecucion)
        self.decir(f"Recursos activos: {r['recursos_activos']}")
        self.decir("Actividades por prioridad: " + ", ".join(
            f"{getattr(k, 'name', k)}={v}" for k, v in sorted(r["actividades_por_prioridad"].items())))
        if ejecucion is not None:
            self.decir(f"Costo total: {self.dinero(r['costo_total'])}")
            self.tabla(("Recurso", "Costo", "Utilización"), (
                (rid, self.dinero(r["costo_por_recurso"].get(rid, 0.0)), f"{u * 100:.1f} %")
                for rid, u in sorted(r["utilizacion"].items())
            ))
            self.decir(f"Tareas retrasadas: {len(r['tareas_retrasadas'])} | "
                       f"retraso total {r['retraso_total_h']:g} h")
        self.decir("Comparación funcional vs. imperativa:")
        for nombre, iguales in servicios.equivalencias_funcional_imperativo(escenario, ejecucion):
            self.decir(f"  {nombre}: {'equivalentes' if iguales else 'DIFERENTES'}")

    def paralelo(self) -> None:
        escenario = self.requiere_escenario()
        self.decir("Cargas: sintetica (rápida), reglas (motor de reglas), genetico (más pesada)")
        carga = self.pedir("Carga", "reglas").lower()
        evaluaciones = self.pedir_entero("Número de evaluaciones independientes", 40, 1)
        procesos = self.pedir_entero("Cantidad de procesos", min(4, os.cpu_count() or 1), 1)
        semilla = self.pedir_entero("Semilla", escenario.semilla if escenario.semilla is not None else 2026)
        repeticiones = self.pedir_entero("Repeticiones", 3, 1)
        if carga == "genetico" and len(escenario.actividades) >= 100:
            self.decir("Aviso: la carga genética sobre este escenario puede tardar varios minutos.")
        self.decir("Ejecutando en modo secuencial y paralelo...")
        informe = servicios.prueba_paralela(escenario, evaluaciones, procesos, semilla, carga, repeticiones)
        self.decir(formatear(informe))

    # ------------------------------------------------------------------
    # RF-09
    # ------------------------------------------------------------------
    def comparacion(self) -> None:
        self.requiere_escenario()
        sugerida_a = self.ultima.get("INICIAL")
        sugerida_b = self.ultima.get("GENETICO")
        self.decir("Seleccione A (normalmente el algoritmo inicial) y B (normalmente el genético).")
        filas = self.repo.listar_ejecuciones(self.escenario.id)
        if len(filas) < 2:
            raise ValidacionError("comparacion", "se necesitan al menos dos ejecuciones de este escenario")
        self.tabla(("ID", "Algoritmo", "Estado", "Fecha"),
                   ((f["id"], f["algoritmo"], f["estado"], f["fecha"]) for f in filas))
        a = self.repo.abrir_ejecucion(self.pedir_obligatorio("Ejecución A", sugerida_a.id if sugerida_a else None))
        b = self.repo.abrir_ejecucion(self.pedir_obligatorio("Ejecución B", sugerida_b.id if sugerida_b else None))
        if a.escenario_huella != b.escenario_huella:
            self.decir("Las ejecuciones usan escenarios distintos: la comparación no es válida.")
            return
        escenario = self.repo.escenario_de_ejecucion(a)
        c = servicios.comparar_ejecuciones(escenario, a, b)
        self.tabla(("Indicador", f"A: {a.algoritmo} {a.id}", f"B: {b.algoritmo} {b.id}",
                    "Diferencia", "%", "B frente a A"), (
            (f.indicador, f"{f.valor_a:,.2f}", f"{f.valor_b:,.2f}", f"{f.diferencia:+,.2f}",
             f"{f.porcentaje:+.1f}" if f.porcentaje is not None else "n/a", f.interpretacion)
            for f in c.filas
        ))
        self.decir(f"Factibilidad: A={'FACTIBLE' if c.factible_a else 'NO FACTIBLE'} | "
                   f"B={'FACTIBLE' if c.factible_b else 'NO FACTIBLE'}")
        self.decir(f"Aptitud (pendientes, retraso, costo): A={c.aptitud_a} | B={c.aptitud_b}")
        self.decir(f"Violaciones por tipo: A={dict(c.violaciones_a) or 'ninguna'} | "
                   f"B={dict(c.violaciones_b) or 'ninguna'}")
        for advertencia in c.advertencias:
            self.decir(f"Advertencia: {advertencia}")
        self.decir(f"Resultado: {c.ganador} (criterio: factibilidad, pendientes, retraso y costo; "
                   f"el tiempo es informativo)")

    # ------------------------------------------------------------------
    # RF-10 Historial
    # ------------------------------------------------------------------
    def menu_historial(self) -> None:
        opcion = self.elegir("HISTORIAL Y PERSISTENCIA", (
            ("1", "Listar escenarios guardados"),
            ("2", "Listar ejecuciones"),
            ("3", "Abrir ejecución"),
            ("4", "Ejecutar de nuevo (reproducibilidad)"),
            ("5", "Exportar ejecución a JSON"),
            ("6", "Eliminar ejecución"),
            ("7", "Eliminar escenario guardado"),
            ("0", "Volver"),
        ))
        if opcion == "1":
            self.tabla(("ID", "Nombre", "Semilla", "Act.", "Rec.", "Fecha"), (
                (e["id"], e["nombre"], e["semilla"], e["actividades"], e["recursos"], e["fecha"])
                for e in self.repo.listar_escenarios()
            ))
        elif opcion == "2":
            self.tabla(("ID", "Fecha", "Algoritmo", "Escenario", "Semilla", "Estado"), (
                (f["id"], f["fecha"], f["algoritmo"], f["escenario_id"], f["semilla"], f["estado"])
                for f in self.repo.listar_ejecuciones()
            ))
        elif opcion == "3":
            ejecucion = self.elegir_ejecucion(solo_escenario=False)
            escenario = self.repo.escenario_de_ejecucion(ejecucion)
            self.mostrar_ejecucion(ejecucion, escenario)
            if self.confirmar("¿Usar el escenario de esta ejecución como escenario actual?"):
                self.escenario = escenario
        elif opcion == "4":
            original = self.elegir_ejecucion(solo_escenario=False)
            escenario = self.repo.escenario_de_ejecucion(original)
            self.decir("Ejecutando de nuevo con los mismos parámetros y semilla...")
            nueva = servicios.ejecutar_de_nuevo(escenario, original)
            iguales = servicios.mismos_resultados(original, nueva)
            self.decir("Resultado reproducible: asignaciones y métricas idénticas." if iguales
                       else "Los resultados difieren de la ejecución original.")
            self.decir(f"Tiempo original {original.tiempo_segundos:.3f} s, nuevo {nueva.tiempo_segundos:.3f} s")
            if self.confirmar("¿Guardar la nueva ejecución?"):
                self.guardar(nueva, escenario)
        elif opcion == "5":
            ejecucion = self.elegir_ejecucion(solo_escenario=False)
            ruta = self.pedir("Archivo de destino", str(self.carpeta / f"{ejecucion.id}.json"))
            self.decir(f"Exportada a {self.repo.exportar_ejecucion(ejecucion.id, ruta)}")
        elif opcion == "6":
            ejecucion = self.elegir_ejecucion(solo_escenario=False)
            if self.confirmar(f"¿Eliminar definitivamente la ejecución {ejecucion.id}?"):
                self.repo.eliminar_ejecucion(ejecucion.id)
                self.decir(f"Ejecución {ejecucion.id} eliminada.")
            else:
                self.decir("No se eliminó nada.")
        elif opcion == "7":
            id = self.pedir_obligatorio("ID del escenario guardado")
            if self.confirmar(f"¿Eliminar el escenario {id}? (las ejecuciones conservan su copia)"):
                self.decir("Escenario eliminado." if self.repo.eliminar_escenario(id)
                           else f"No existe el escenario {id}.")
