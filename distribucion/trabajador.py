"""Código que corre en los procesos trabajadores y mensajes que envían.

ejecutar_trabajador es una función de módulo, y no un método, porque con spawn
el proceso hijo la importa por su nombre: así no hay que serializar el
coordinador, que contiene procesos y colas.
"""

import multiprocessing
import os
import queue
import signal
import sys
import traceback
from typing import NamedTuple

from .resultados import Acumulador
from .simulacion import SimuladorJornada

# Cada cuánto un trabajador sin tareas revisa si se canceló la ejecución.
ESPERA_TAREA_S = 0.1

# Cada cuántas jornadas se consulta el evento de cancelación (siempre antes de la
# primera de cada lote). Event.is_set() toma un cerrojo compartido por todos los
# procesos: consultarlo en cada jornada los hacía esperarse unos a otros y el
# tiempo con 2 o más trabajadores no bajaba del secuencial. 50 jornadas son
# unos 2-3 ms de cálculo, así que la cancelación sigue siendo inmediata.
JORNADAS_ENTRE_CONSULTAS = 50


class ResultadoLote(NamedTuple):
    id_trabajador: int
    id_lote: int
    parcial: Acumulador


class ErrorTrabajador(NamedTuple):
    id_trabajador: int
    id_lote: int | None
    mensaje: str
    traza: str


class SalidaTrabajador(NamedTuple):
    """Último mensaje de todo trabajador que termina de forma controlada."""

    id_trabajador: int
    dias: int


def ejecutar_trabajador(id_trabajador, caso, parametros, tareas, resultados, cancelar):
    # Con Ctrl+C decide el proceso principal, que avisa mediante el evento.
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    dias = 0
    lote = None
    codigo_salida = 0
    try:
        simulador = SimuladorJornada(caso, parametros)
        while (lote := _siguiente_lote(tareas, resultados, cancelar)) is not None:
            parcial = Acumulador.vacio(caso)
            for id_dia in range(lote.inicio, lote.fin):
                if (id_dia - lote.inicio) % JORNADAS_ENTRE_CONSULTAS == 0 \
                        and cancelar.is_set():
                    break
                parcial.agregar(simulador.simular(id_dia), caso)
            dias += parcial.dias
            if parcial.dias:
                resultados.put(ResultadoLote(id_trabajador, lote.id_lote, parcial))
    except Exception as error:
        codigo_salida = 1
        resultados.put(ErrorTrabajador(
            id_trabajador,
            lote.id_lote if lote is not None else None,
            f"{type(error).__name__}: {error}",
            traceback.format_exc()))
    resultados.put(SalidaTrabajador(id_trabajador, dias))
    sys.exit(codigo_salida)


def _siguiente_lote(tareas, resultados, cancelar):
    """Devuelve un lote, o None si hay que terminar."""
    while not cancelar.is_set():
        try:
            # El centinela es None, así que se devuelve tal cual.
            return tareas.get(timeout=ESPERA_TAREA_S)
        except queue.Empty:
            # No significa «fin»: solo que aún no hay tareas.
            principal = multiprocessing.parent_process()
            if principal is not None and not principal.is_alive():
                # Nadie leerá los resultados: no esperar a que se envíen.
                resultados.cancel_join_thread()
                return None
    return None
