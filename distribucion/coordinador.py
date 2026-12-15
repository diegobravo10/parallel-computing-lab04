"""Ejecución multiproceso: procesos, colas, cancelación y cierre."""

import multiprocessing
import queue
import time

from .ejecucion import Ejecucion
from .resultados import ErrorConsolidacion, Estado, InformeTrabajador
from .trabajador import (ErrorTrabajador, ResultadoLote, SalidaTrabajador,
                         ejecutar_trabajador)

CENTINELA = None
MARCA_FIN = "fin de la cola"


class _Trabajador:
    """Lo que el coordinador sabe de un proceso."""

    def __init__(self, id_trabajador, proceso):
        self.id_trabajador = id_trabajador
        self.proceso = proceso
        self.pid = proceso.pid
        self.dias = 0
        self.confirmo_salida = False
        self.codigo_salida = None


class EjecucionMultiproceso(Ejecucion):
    """Reparte lotes entre una cantidad fija de procesos.

    Todo ocurre en el proceso principal y cada llamada a avanzar() es corta:
    recibe resultados, despacha lotes y revisa el estado de los procesos.
    """

    modo = "multiproceso"
    intervalo_ms = 20

    # Días despachados y aún no recibidos, por trabajador. Alcanza para que no
    # queden ociosos entre ciclos sin llenar la cola con todos los lotes.
    DIAS_EN_VUELO = 10_000
    MAX_ENVIOS_POR_CICLO = 1_000
    SEGUNDOS_RECEPCION = 0.01
    # Margen para el cierre cooperativo después de una cancelación o un fallo.
    SEGUNDOS_CIERRE = 5.0

    def __init__(self, caso, parametros, funcion_trabajador=ejecutar_trabajador):
        super().__init__(caso, parametros)
        self._funcion_trabajador = funcion_trabajador  # reemplazable en pruebas
        self._trabajadores: list[_Trabajador] = []
        self._limite_cierre = None

    @property
    def pids(self) -> tuple[int, ...]:
        return tuple(t.pid for t in self._trabajadores)

    # --- Arranque ---

    def _preparar(self) -> None:
        contexto = multiprocessing.get_context("spawn")
        self._tareas = contexto.Queue()
        self._resultados = contexto.Queue()
        self._evento_cancelar = contexto.Event()
        self._siguiente_lote = 0
        self._centinelas_enviados = False
        lotes_por_trabajador = max(2, self.DIAS_EN_VUELO // self.parametros.tamano_lote)
        self._max_lotes_en_vuelo = lotes_por_trabajador * self.parametros.trabajadores

        for id_trabajador in range(1, self.parametros.trabajadores + 1):
            proceso = contexto.Process(
                target=self._funcion_trabajador,
                args=(id_trabajador, self.caso, self.parametros, self._tareas,
                      self._resultados, self._evento_cancelar),
                name=f"Trabajador-{id_trabajador}",
                daemon=True,  # red de seguridad si el principal termina con un error
            )
            try:
                proceso.start()
            except Exception as error:
                self._fallar(f"No se pudo crear el trabajador {id_trabajador}: {error}")
                return
            self._trabajadores.append(_Trabajador(id_trabajador, proceso))
        self._despachar()

    # --- Ciclo ---

    def _avanzar(self) -> None:
        # Los códigos de salida se leen ANTES de vaciar la cola: un proceso que
        # ya terminó entregó antes todos sus mensajes, así que si después de
        # vaciarla falta su confirmación, la salida fue inesperada.
        for trabajador in self._trabajadores:
            if trabajador.codigo_salida is None:
                trabajador.codigo_salida = trabajador.proceso.exitcode
        terminados = [t for t in self._trabajadores if t.codigo_salida is not None]

        if self._recibir():
            for trabajador in terminados:
                if not trabajador.confirmo_salida:
                    self._fallar(
                        f"El trabajador {trabajador.id_trabajador} (PID {trabajador.pid}) "
                        f"terminó inesperadamente con código {trabajador.codigo_salida}.",
                        muerte_inesperada=True)
            if len(terminados) == len(self._trabajadores):
                self._concluir()
                return
        self._despachar()
        self._vigilar_cierre()

    def _despachar(self) -> None:
        if self.estado is not Estado.EN_CURSO:
            return
        for _ in range(self.MAX_ENVIOS_POR_CICLO):
            en_vuelo = self._siguiente_lote - self._consolidador.lotes_recibidos
            if (self._siguiente_lote == len(self._plan)
                    or en_vuelo >= self._max_lotes_en_vuelo):
                break
            self._tareas.put(self._plan.lote(self._siguiente_lote))
            self._siguiente_lote += 1
        if self._siguiente_lote == len(self._plan):
            self._enviar_centinelas()

    def _enviar_centinelas(self) -> None:
        if not self._centinelas_enviados:
            self._centinelas_enviados = True
            for _ in self._trabajadores:
                self._tareas.put(CENTINELA)

    def _recibir(self) -> bool:
        """Consolida mensajes un tiempo corto. True si no quedó ninguno."""
        limite = time.perf_counter() + self.SEGUNDOS_RECEPCION
        while time.perf_counter() < limite:
            try:
                mensaje = self._resultados.get_nowait()
            except queue.Empty:
                return True
            self._procesar(mensaje)
        return False

    def _procesar(self, mensaje) -> None:
        trabajador = self._trabajadores[mensaje.id_trabajador - 1]
        if isinstance(mensaje, ResultadoLote):
            try:
                self._consolidador.registrar(mensaje.id_lote, mensaje.parcial)
            except ErrorConsolidacion as error:
                self._fallar(str(error))
            else:
                trabajador.dias += mensaje.parcial.dias
        elif isinstance(mensaje, ErrorTrabajador):
            lote = "" if mensaje.id_lote is None else f" en el lote {mensaje.id_lote}"
            self._fallar(
                f"El trabajador {trabajador.id_trabajador} (PID {trabajador.pid}) "
                f"falló{lote}: {mensaje.mensaje}\n{mensaje.traza}")
        elif isinstance(mensaje, SalidaTrabajador):
            trabajador.confirmo_salida = True

    # --- Cancelación, fallos y cierre ---

    def _solicitar_cancelacion(self) -> None:
        self._limite_cierre = time.perf_counter() + self.SEGUNDOS_CIERRE
        self._evento_cancelar.set()

    def _fallar(self, mensaje: str, muerte_inesperada: bool = False) -> None:
        if self._error is not None:
            return  # se conserva la primera causa
        self._error = mensaje
        if self.estado is not Estado.EN_CURSO:
            return  # ya se había pedido el cierre
        self.estado = Estado.CANCELANDO
        if muerte_inesperada:
            # Si el proceso murió consultando el evento, dejó tomado su cerrojo
            # y set() bloquearía la GUI. Los centinelas evitan ese riesgo.
            self._limite_cierre = time.perf_counter() + self.SEGUNDOS_CIERRE
            self._enviar_centinelas()
        else:
            self._solicitar_cancelacion()

    def _vigilar_cierre(self) -> None:
        """Último recurso si un proceso no responde; no es la vía normal."""
        if self._limite_cierre is None or time.perf_counter() < self._limite_cierre:
            return
        for trabajador in self._trabajadores:
            if trabajador.codigo_salida is None:
                self._fallar(f"El trabajador {trabajador.id_trabajador} no respondió "
                             "al cierre y se forzó su finalización.")
                trabajador.proceso.terminate()

    def _concluir(self) -> None:
        """Todos los procesos terminaron y la cola de resultados está vacía."""
        for trabajador in self._trabajadores:
            trabajador.proceso.join()
            trabajador.proceso.close()
            if trabajador.codigo_salida != 0:
                self._fallar(f"El trabajador {trabajador.id_trabajador} terminó con "
                             f"código {trabajador.codigo_salida}.")
        if self.estado is Estado.CANCELANDO:
            self._descartar_tareas()
        for cola in (self._tareas, self._resultados):
            cola.close()
            cola.join_thread()
        self._finalizar()

    def _descartar_tareas(self) -> None:
        """Retira los lotes que nadie tomó.

        Si quedaran en la cola, su hilo interno podría bloquearse al escribir
        en una tubería llena y join_thread() no terminaría.
        """
        self._tareas.put(MARCA_FIN)
        try:
            while self._tareas.get(timeout=0.5) != MARCA_FIN:
                pass
        except (queue.Empty, OSError, EOFError):
            # Un proceso muerto dejó tomado el cerrojo de lectura.
            self._tareas.cancel_join_thread()

    def _informes(self) -> tuple[InformeTrabajador, ...]:
        return tuple(
            InformeTrabajador(t.id_trabajador, t.pid, t.dias, t.codigo_salida)
            for t in self._trabajadores)
