"""Los dos modos: equivalencia, lotes, cancelación, errores y cierre."""

import multiprocessing
import os
import subprocess
import sys
import textwrap
import time
import unittest
from dataclasses import astuple, replace
from pathlib import Path

from distribucion.coordinador import EjecucionMultiproceso
from distribucion.ejecucion import EjecucionSecuencial
from distribucion.resultados import (Acumulador, Consolidador, ErrorConsolidacion,
                                     Estado, PlanLotes)
from distribucion.trabajador import (ResultadoLote, SalidaTrabajador,
                                     ejecutar_trabajador)
from tests.comun import CASO, ejecutar, parametros

TOLERANCIA = 1e-12
MODOS = (EjecucionSecuencial, EjecucionMultiproceso)


# Trabajadores defectuosos: funciones de módulo para que spawn pueda importarlas.

def trabajador_que_muere(id_trabajador, *argumentos):
    if id_trabajador == 1:
        os._exit(7)
    ejecutar_trabajador(id_trabajador, *argumentos)


def trabajador_que_omite_un_lote(id_trabajador, caso, parametros_, tareas, resultados, _):
    while (lote := tareas.get()) is not None:
        if lote.id_lote != 1:
            resultados.put(_lote_vacio(id_trabajador, lote, caso))
    resultados.put(SalidaTrabajador(id_trabajador, 0))


def trabajador_que_duplica(id_trabajador, caso, parametros_, tareas, resultados, _):
    while (lote := tareas.get()) is not None:
        resultados.put(_lote_vacio(id_trabajador, lote, caso))
        resultados.put(_lote_vacio(id_trabajador, lote, caso))
    resultados.put(SalidaTrabajador(id_trabajador, 0))


def trabajador_que_no_responde(*_):
    time.sleep(60)


def _lote_vacio(id_trabajador, lote, caso):
    parcial = Acumulador.vacio(caso)
    parcial.dias = len(lote)
    return ResultadoLote(id_trabajador, lote.id_lote, parcial)


def _esta_vivo(pid):
    if sys.platform == "win32":
        # En Windows os.kill(pid, 0) termina el proceso en lugar de consultarlo.
        salida = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"],
                                capture_output=True).stdout
        return str(pid).encode() in salida.split()
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


class ConProcesosLimpios(unittest.TestCase):
    def tearDown(self):
        self.assertEqual(multiprocessing.active_children(), [])


class PruebasEquivalencia(ConProcesosLimpios):
    def test_mismos_resultados_en_todos_los_modos(self):
        secuencial = ejecutar(EjecucionSecuencial, dias=3000)
        self.assertEqual(secuencial.estado, Estado.COMPLETADA)
        for trabajadores, lote in ((1, 100), (2, 100), (2, 7), (3, 5000)):
            with self.subTest(trabajadores=trabajadores, lote=lote):
                paralelo = ejecutar(EjecucionMultiproceso, dias=3000,
                                    trabajadores=trabajadores, tamano_lote=lote)
                self.assertEqual(paralelo.estado, Estado.COMPLETADA, paralelo.error)
                # Enteros: igualdad exacta.
                self.assertEqual(paralelo.total, secuencial.total)
                # Medias: tolerancia explícita.
                medias = zip(astuple(paralelo.indicadores)[:4],
                             astuple(secuencial.indicadores)[:4])
                for obtenida, esperada in medias:
                    self.assertAlmostEqual(obtenida, esperada, delta=TOLERANCIA)

    def test_23_dias_en_lotes_de_10(self):
        self.assertEqual([len(PlanLotes(23, 10).lote(i)) for i in range(3)], [10, 10, 3])
        for clase in MODOS:
            with self.subTest(clase.modo):
                resultado = ejecutar(clase, dias=23, tamano_lote=10)
                self.assertEqual(resultado.estado, Estado.COMPLETADA, resultado.error)
                self.assertEqual(resultado.total.dias, 23)
                self.assertEqual(resultado.total.entregas_puntuales
                                 + resultado.total.entregas_tardias, 276)

    def test_probabilidades_0_y_1(self):
        for probabilidad in (0, 1):
            resultados = [ejecutar(clase, dias=200, probabilidad_incidente=probabilidad)
                          for clase in MODOS]
            with self.subTest(probabilidad):
                self.assertEqual(resultados[0].total, resultados[1].total)
                self.assertEqual(resultados[1].estado, Estado.COMPLETADA)

    def test_evidencia_de_los_procesos(self):
        resultado = ejecutar(EjecucionMultiproceso, dias=500, trabajadores=2)
        pids = {t.pid for t in resultado.trabajadores}
        self.assertEqual(len(pids), 2)
        self.assertNotIn(os.getpid(), pids)
        self.assertEqual([t.codigo_salida for t in resultado.trabajadores], [0, 0])
        self.assertEqual(sum(t.dias for t in resultado.trabajadores), 500)

    def test_mas_trabajadores_que_lotes(self):
        resultado = ejecutar(EjecucionMultiproceso, dias=5, trabajadores=4)
        self.assertEqual(resultado.estado, Estado.COMPLETADA, resultado.error)
        self.assertEqual(resultado.total.dias, 5)


class PruebasConsolidador(unittest.TestCase):
    def setUp(self):
        self.consolidador = Consolidador(CASO, PlanLotes(23, 10))

    def _parcial(self, dias):
        parcial = Acumulador.vacio(CASO)
        parcial.dias = dias
        return parcial

    def test_detecta_duplicado_desconocido_y_exceso(self):
        self.consolidador.registrar(0, self._parcial(10))
        for id_lote, dias in ((0, 10), (3, 10), (-1, 10), (2, 4)):
            with self.subTest(id_lote=id_lote), self.assertRaises(ErrorConsolidacion):
                self.consolidador.registrar(id_lote, self._parcial(dias))
        self.assertEqual(self.consolidador.total.dias, 10)

    def test_detecta_faltantes_y_parciales(self):
        self.consolidador.registrar(0, self._parcial(10))
        self.consolidador.registrar(1, self._parcial(9))
        self.consolidador.registrar(2, self._parcial(3))
        with self.assertRaises(ErrorConsolidacion):
            self.consolidador.verificar_completo()


class PruebasCancelacion(ConProcesosLimpios):
    def _avanzar_hasta_tener_dias(self, ejecucion):
        limite = time.monotonic() + 20
        while not ejecucion.dias_completados and time.monotonic() < limite:
            ejecucion.avanzar()
            time.sleep(0.005)
        self.assertFalse(ejecucion.terminada)

    def test_cancelar_durante_la_ejecucion(self):
        for clase in MODOS:
            with self.subTest(clase.modo):
                ejecucion = clase(CASO, parametros(dias=5_000_000))
                ejecucion.iniciar()
                self._avanzar_hasta_tener_dias(ejecucion)
                inicio = time.perf_counter()
                ejecucion.cancelar()
                resultado = ejecucion.esperar()
                self.assertLess(time.perf_counter() - inicio, 3)
                self.assertEqual(resultado.estado, Estado.CANCELADA, resultado.error)
                self.assertGreater(resultado.total.dias, 0)
                self.assertLess(resultado.total.dias, 5_000_000)
                self.assertEqual(resultado.total.entregas_puntuales
                                 + resultado.total.entregas_tardias,
                                 12 * resultado.total.dias)
                self.assertIsNone(resultado.cumple_meta)
                for t in resultado.trabajadores:
                    self.assertEqual(t.codigo_salida, 0)

    def test_recupera_el_avance_de_un_lote_a_medias(self):
        ejecucion = EjecucionMultiproceso(
            CASO, parametros(dias=5_000_000, tamano_lote=5_000_000, trabajadores=1))
        ejecucion.iniciar()
        fin = time.monotonic() + 1.5
        while time.monotonic() < fin:
            ejecucion.avanzar()
            time.sleep(0.02)
        ejecucion.cancelar()
        resultado = ejecucion.esperar()
        self.assertEqual(resultado.estado, Estado.CANCELADA, resultado.error)
        self.assertGreater(resultado.total.dias, 0)

    def test_cancelar_conserva_todas_las_jornadas_completas(self):
        """Con un lote enorme y un trabajador, lo calculado son los días 0..k-1.

        El Event se consulta cada 50 jornadas; aun así, el resultado cancelado
        debe ser idéntico a simular exactamente esos k días en secuencial.
        """
        ejecucion = EjecucionMultiproceso(
            CASO, parametros(dias=5_000_000, tamano_lote=5_000_000, trabajadores=1))
        ejecucion.iniciar()
        fin = time.monotonic() + 1.0
        while time.monotonic() < fin:
            ejecucion.avanzar()
            time.sleep(0.02)
        ejecucion.cancelar()
        resultado = ejecucion.esperar()
        self.assertEqual(resultado.estado, Estado.CANCELADA, resultado.error)
        k = resultado.total.dias
        self.assertGreater(k, 0)
        self.assertEqual(k % 50, 0)  # se detiene justo en una consulta del Event
        self.assertEqual(sum(t.dias for t in resultado.trabajadores), k)
        referencia = ejecutar(EjecucionSecuencial, dias=k, tamano_lote=5_000_000)
        self.assertEqual(resultado.total, referencia.total)
        for t in resultado.trabajadores:
            self.assertEqual(t.codigo_salida, 0)
            self.assertFalse(_esta_vivo(t.pid))

    def test_cancelar_con_dos_trabajadores_no_pierde_jornadas(self):
        ejecucion = EjecucionMultiproceso(
            CASO, parametros(dias=5_000_000, tamano_lote=1_000, trabajadores=2))
        ejecucion.iniciar()
        fin = time.monotonic() + 1.0
        while time.monotonic() < fin:
            ejecucion.avanzar()
            time.sleep(0.02)
        ejecucion.cancelar()
        resultado = ejecucion.esperar()
        self.assertEqual(resultado.estado, Estado.CANCELADA, resultado.error)
        # Todo lo que calcularon los trabajadores llegó al consolidado.
        self.assertEqual(sum(t.dias for t in resultado.trabajadores),
                         resultado.total.dias)
        self.assertEqual(resultado.total.entregas_puntuales
                         + resultado.total.entregas_tardias, 12 * resultado.total.dias)
        for t in resultado.trabajadores:
            self.assertEqual(t.codigo_salida, 0)
            self.assertFalse(_esta_vivo(t.pid))

    def test_cancelar_de_inmediato(self):
        for clase in MODOS:
            with self.subTest(clase.modo):
                ejecucion = clase(CASO, parametros(dias=5_000_000))
                ejecucion.iniciar()
                ejecucion.cancelar()
                resultado = ejecucion.esperar()
                self.assertEqual(resultado.estado, Estado.CANCELADA, resultado.error)
                self.assertEqual(resultado.total.dias, 0)
                self.assertIsNone(resultado.indicadores)

    def test_se_distingue_un_proceso_vivo_de_uno_terminado(self):
        self.assertTrue(_esta_vivo(os.getpid()))

    def test_cerrar_con_trabajadores_activos(self):
        ejecucion = EjecucionMultiproceso(CASO, parametros(dias=5_000_000))
        ejecucion.iniciar()
        self._avanzar_hasta_tener_dias(ejecucion)
        self.assertEqual(len(multiprocessing.active_children()), 2)
        ejecucion.cerrar()
        self.assertEqual(multiprocessing.active_children(), [])
        ejecucion.cerrar()  # repetirlo no tiene efecto

    def test_cerrar_sin_iniciar(self):
        EjecucionMultiproceso(CASO, parametros()).cerrar()


class PruebasFallos(ConProcesosLimpios):
    def _ejecutar_con(self, funcion, **cambios):
        ejecucion = EjecucionMultiproceso(
            CASO, parametros(**cambios), funcion_trabajador=funcion)
        ejecucion.iniciar()
        return ejecucion.esperar()

    def test_excepcion_dentro_de_un_trabajador(self):
        caso_roto = replace(CASO, rutas=(None, None))
        ejecucion = EjecucionMultiproceso(caso_roto, parametros(dias=1000))
        ejecucion.iniciar()
        resultado = ejecucion.esperar()
        self.assertEqual(resultado.estado, Estado.FALLIDA)
        self.assertIn("AttributeError", resultado.error)
        codigos = [t.codigo_salida for t in resultado.trabajadores]
        # Quien falla sale con 1. Un trabajador que recibe la cancelación antes
        # de tomar un lote no llega a fallar y sale bien, con 0.
        self.assertIn(1, codigos)
        self.assertLessEqual(set(codigos), {0, 1})

    def test_trabajador_que_muere_sin_avisar(self):
        resultado = self._ejecutar_con(trabajador_que_muere, dias=5_000_000)
        self.assertEqual(resultado.estado, Estado.FALLIDA)
        self.assertIn("inesperadamente con código 7", resultado.error)
        self.assertIsNone(resultado.cumple_meta)

    def test_lote_faltante(self):
        resultado = self._ejecutar_con(trabajador_que_omite_un_lote, dias=1000)
        self.assertEqual(resultado.estado, Estado.FALLIDA)
        self.assertIn("1 lotes sin recibir", resultado.error)

    def test_lote_duplicado(self):
        resultado = self._ejecutar_con(trabajador_que_duplica, dias=1000)
        self.assertEqual(resultado.estado, Estado.FALLIDA)
        self.assertIn("dos veces", resultado.error)

    def test_trabajador_que_no_responde_al_cierre(self):
        ejecucion = EjecucionMultiproceso(
            CASO, parametros(), funcion_trabajador=trabajador_que_no_responde)
        ejecucion.SEGUNDOS_CIERRE = 0.5
        ejecucion.iniciar()
        ejecucion.cancelar()
        resultado = ejecucion.esperar()
        self.assertEqual(resultado.estado, Estado.FALLIDA)
        self.assertIn("no respondió", resultado.error)

    def test_los_trabajadores_terminan_si_muere_el_principal(self):
        codigo = textwrap.dedent("""
            import os, time
            from distribucion.coordinador import EjecucionMultiproceso
            from tests.comun import CASO, parametros
            if __name__ == "__main__":
                e = EjecucionMultiproceso(CASO, parametros(dias=5_000_000))
                e.iniciar()
                while not e.dias_completados:
                    e.avanzar(); time.sleep(0.01)
                print(*e.pids, flush=True)
                os._exit(0)
        """)
        proceso = subprocess.run(
            [sys.executable, "-c", codigo], capture_output=True, text=True,
            timeout=30, cwd=Path(__file__).resolve().parent.parent)
        pids = [int(pid) for pid in proceso.stdout.split()]
        self.assertEqual(len(pids), 2, proceso.stderr)
        limite = time.monotonic() + 15
        while any(map(_esta_vivo, pids)) and time.monotonic() < limite:
            time.sleep(0.2)
        self.assertEqual([pid for pid in pids if _esta_vivo(pid)], [])


if __name__ == "__main__":
    unittest.main()
