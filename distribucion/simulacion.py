"""Simulación de una jornada. No conoce procesos, colas ni widgets."""

import random
from typing import NamedTuple

from .configuracion import CasoDistribucion, ParametrosEjecucion, Ruta


class Entrega(NamedTuple):
    cliente_id: str
    hora_fin: int  # minutos desde medianoche
    retraso: int   # minutos; 0 si fue puntual


class Jornada(NamedTuple):
    id_dia: int
    entregas_por_ruta: tuple[tuple[Entrega, ...], ...]  # mismo orden que caso.rutas


class SimuladorJornada:
    """Genera y recorre un escenario diario.

    Cada día crea su propio generador con semilla + id_dia, por lo que su
    resultado no depende del proceso ni del lote que lo calcule.
    """

    def __init__(self, caso: CasoDistribucion, parametros: ParametrosEjecucion,
                 crear_generador=random.Random):
        self._caso = caso
        self._parametros = parametros
        # Se puede reemplazar en las pruebas para controlar los sorteos.
        self._crear_generador = crear_generador

    def simular(self, id_dia: int) -> Jornada:
        generador = self._crear_generador(self._parametros.semilla + id_dia)
        return Jornada(id_dia, tuple(
            self._recorrer(ruta, generador) for ruta in self._caso.rutas))

    def _recorrer(self, ruta: Ruta, generador) -> tuple[Entrega, ...]:
        caso = self._caso
        probabilidad = self._parametros.probabilidad_incidente
        demora = self._parametros.demora_incidente
        reloj = caso.hora_salida
        entregas = []
        for parada in ruta.paradas:
            # Orden fijado por la guía: viaje, incidente y descarga. Los tres
            # sorteos se hacen siempre, incluso con probabilidad 0 o 1.
            viaje = generador.randint(parada.viaje_min, parada.viaje_max)
            hay_incidente = generador.random() < probabilidad
            descarga = generador.randint(caso.descarga_min, caso.descarga_max)
            reloj += viaje + (demora if hay_incidente else 0) + descarga
            entregas.append(Entrega(
                parada.cliente_id, reloj, max(0, reloj - caso.hora_limite)))
        return tuple(entregas)
