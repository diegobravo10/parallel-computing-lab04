"""Contrato común de los dos modos y ejecución secuencial."""

import time
from abc import ABC, abstractmethod

from .configuracion import CasoDistribucion, ParametrosEjecucion
from .resultados import (Acumulador, Consolidador, ErrorConsolidacion, Estado,
                         Indicadores, PlanLotes, ResultadoEjecucion)
from .simulacion import SimuladorJornada


class Ejecucion(ABC):
    """Ejecución que progresa con llamadas cortas a avanzar().

    Quien la use (GUI, consola o prueba) decide cuándo llamar a avanzar(), de
    modo que ni el cálculo ni las colas bloquean el bucle gráfico.
    """

    modo: str
    intervalo_ms: int  # espera recomendada entre llamadas a avanzar()

    def __init__(self, caso: CasoDistribucion, parametros: ParametrosEjecucion):
        self.caso = caso
        self.parametros = parametros
        self.estado = Estado.PENDIENTE
        self._error: str | None = None
        self._segundos = 0.0

    # --- Uso público ---

    def iniciar(self) -> None:
        if self.estado is not Estado.PENDIENTE:
            raise RuntimeError("Cada ejecución se inicia una sola vez.")
        self._inicio = time.perf_counter()
        self.estado = Estado.EN_CURSO
        self._plan = PlanLotes(self.parametros.dias, self.parametros.tamano_lote)
        self._consolidador = Consolidador(self.caso, self._plan)
        self._preparar()

    def avanzar(self) -> None:
        if self.estado in (Estado.EN_CURSO, Estado.CANCELANDO):
            self._avanzar()

    def cancelar(self) -> None:
        """Pide la cancelación; hay que seguir avanzando hasta que termine."""
        if self.estado is Estado.EN_CURSO:
            self.estado = Estado.CANCELANDO
            self._solicitar_cancelacion()

    def esperar(self) -> ResultadoEjecucion:
        """Avanza hasta terminar. Bloquea: no usar dentro del bucle gráfico."""
        while not self.terminada:
            self.avanzar()
            if self.intervalo_ms and not self.terminada:
                time.sleep(self.intervalo_ms / 1000)
        return self.resultado()

    def cerrar(self) -> None:
        """Cancela si hace falta y libera los recursos (cierre de ventana)."""
        if self.estado is not Estado.PENDIENTE:
            self.cancelar()
            self.esperar()

    @property
    def terminada(self) -> bool:
        return self.estado in (Estado.COMPLETADA, Estado.CANCELADA, Estado.FALLIDA)

    @property
    def dias_completados(self) -> int:
        if self.estado is Estado.PENDIENTE:
            return 0
        return self._consolidador.total.dias

    @property
    def progreso(self) -> float:
        """Fracción de días completados, de 0 a 1."""
        return self.dias_completados / self.parametros.dias

    def resultado(self) -> ResultadoEjecucion:
        if not self.terminada:
            raise RuntimeError("La ejecución todavía no termina.")
        indicadores = Indicadores.calcular(self._consolidador.total, self.caso)
        cumple_meta = None
        if self.estado is Estado.COMPLETADA:
            total = self._consolidador.total
            cumple_meta = (total.jornadas_puntuales / total.dias
                           >= self.caso.meta_jornadas_puntuales)
        return ResultadoEjecucion(
            modo=self.modo,
            parametros=self.parametros,
            estado=self.estado,
            segundos=self._segundos,
            total=self._consolidador.total,
            indicadores=indicadores,
            cumple_meta=cumple_meta,
            trabajadores=self._informes(),
            error=self._error,
        )

    # --- Para las subclases ---

    @abstractmethod
    def _preparar(self) -> None: ...

    @abstractmethod
    def _avanzar(self) -> None: ...

    def _solicitar_cancelacion(self) -> None:
        pass

    def _informes(self) -> tuple:
        return ()

    def _finalizar(self) -> None:
        """Fija el estado final. Se llama con los recursos ya liberados."""
        if self._error is None and self.estado is Estado.EN_CURSO:
            try:
                self._consolidador.verificar_completo()
            except ErrorConsolidacion as error:
                self._error = str(error)
        if self._error is not None:
            estado = Estado.FALLIDA
        elif self.estado is Estado.CANCELANDO:
            estado = Estado.CANCELADA
        else:
            estado = Estado.COMPLETADA
        self._segundos = time.perf_counter() - self._inicio
        self.estado = estado


class EjecucionSecuencial(Ejecucion):
    """Referencia de corrección y rendimiento, sin procesos trabajadores.

    Usa los mismos lotes y la misma consolidación que el modo multiproceso.
    """

    modo = "secuencial"
    intervalo_ms = 0  # toda espera entre bloques alargaría el tiempo medido
    SEGUNDOS_POR_BLOQUE = 0.03

    def _preparar(self) -> None:
        self._simulador = SimuladorJornada(self.caso, self.parametros)
        self._siguiente_lote = 0
        self._abrir_lote()

    def _abrir_lote(self) -> None:
        self._lote = self._plan.lote(self._siguiente_lote)
        self._parcial = Acumulador.vacio(self.caso)

    @property
    def dias_completados(self) -> int:
        dias = super().dias_completados
        if self.estado in (Estado.EN_CURSO, Estado.CANCELANDO):
            dias += self._parcial.dias
        return dias

    def _avanzar(self) -> None:
        try:
            if self.estado is Estado.CANCELANDO:
                if self._parcial.dias:
                    self._consolidador.registrar(self._lote.id_lote, self._parcial)
                self._finalizar()
                return
            limite = time.perf_counter() + self.SEGUNDOS_POR_BLOQUE
            while time.perf_counter() < limite:
                id_dia = self._lote.inicio + self._parcial.dias
                self._parcial.agregar(self._simulador.simular(id_dia), self.caso)
                if self._parcial.dias == len(self._lote):
                    self._consolidador.registrar(self._lote.id_lote, self._parcial)
                    self._siguiente_lote += 1
                    if self._siguiente_lote == len(self._plan):
                        self._finalizar()
                        return
                    self._abrir_lote()
        except Exception as error:
            self._error = f"{type(error).__name__}: {error}"
            self._finalizar()
