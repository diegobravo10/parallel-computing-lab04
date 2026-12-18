"""Textos de resultados, comparación de tiempos, plan de experimentos y análisis."""

import unittest
from dataclasses import replace

from distribucion.analisis import resumir
from distribucion.ejecucion import EjecucionSecuencial
from distribucion.experimentos import COLUMNAS, fila, plan_experimentos
from distribucion.presentacion import (SIN_DATOS, ComparadorTiempos, clave_configuracion,
                                       decimal, entero, filas_resultado)
from distribucion.resultados import Estado
from tests.comun import CASO, PARAMETROS, ejecutar

META = CASO.meta_jornadas_puntuales


class PruebasFormato(unittest.TestCase):
    def test_numeros(self):
        self.assertEqual(entero(100000), "100 000")
        self.assertEqual(decimal(84.8449, 2), "84,84")
        self.assertEqual(decimal(1234.5, 1), "1 234,5")


class PruebasFilasResultado(unittest.TestCase):
    def test_completada(self):
        resultado = ejecutar(EjecucionSecuencial, dias=300)
        filas = dict(filas_resultado(resultado, META))
        self.assertEqual(filas["Escenarios completados"], "300")
        self.assertEqual(filas["Procesos trabajadores"], "no aplica")
        self.assertIn("puntuales", filas["Ruta V1"])
        self.assertIn("puntuales", filas["Ruta V2"])
        self.assertRegex(filas["Meta de 95 % de jornadas puntuales"], r"^(Sí|No) la alcanza")

    def test_sin_dias_completados(self):
        resultado = ejecutar(EjecucionSecuencial, dias=10)
        vacio = replace(resultado, estado=Estado.CANCELADA, indicadores=None,
                        cumple_meta=None, total=replace(resultado.total, dias=0))
        filas = dict(filas_resultado(vacio, META))
        self.assertEqual(filas["Entregas puntuales"], SIN_DATOS)
        self.assertEqual(filas["Costo promedio diario"], SIN_DATOS)
        self.assertNotIn("Ruta V1", filas)
        self.assertIn("no se evalúa", filas["Meta de 95 % de jornadas puntuales"])


class PruebasComparador(unittest.TestCase):
    def setUp(self):
        self.secuencial = replace(ejecutar(EjecucionSecuencial, dias=200), segundos=2.0)
        self.paralelo = replace(self.secuencial, modo="multiproceso", segundos=1.0,
                                parametros=replace(self.secuencial.parametros,
                                                   trabajadores=2))

    def test_aceleramiento_y_eficiencia(self):
        comparador = ComparadorTiempos()
        comparador.registrar(self.paralelo)
        comparador.registrar(self.secuencial)
        filas = comparador.filas(clave_configuracion(self.secuencial.parametros))
        self.assertEqual([f.trabajadores for f in filas], [0, 2])
        self.assertAlmostEqual(filas[1].aceleramiento, 2.0)
        self.assertAlmostEqual(filas[1].eficiencia, 1.0)
        self.assertAlmostEqual(filas[1].rendimiento, 200.0)
        self.assertTrue(filas[1].mismos_resultados)

    def test_ignora_canceladas_y_otras_configuraciones(self):
        comparador = ComparadorTiempos()
        self.assertFalse(comparador.registrar(replace(self.secuencial,
                                                      estado=Estado.CANCELADA)))
        otra = replace(self.paralelo, parametros=replace(self.paralelo.parametros, semilla=9))
        comparador.registrar(otra)
        clave = clave_configuracion(self.secuencial.parametros)
        self.assertEqual(comparador.filas(clave), [])
        self.assertIsNone(comparador.filas(clave_configuracion(otra.parametros))[0]
                          .aceleramiento)


class PruebasExperimentos(unittest.TestCase):
    def test_plan_de_18_corridas(self):
        plan = plan_experimentos()
        self.assertEqual(len(plan), 18)
        for dias in (10_000, 100_000):
            for modo, trabajadores in (("secuencial", 0), ("multiproceso", 1),
                                       ("multiproceso", 2)):
                repeticiones = sorted(c.repeticion for c in plan
                                      if (c.dias, c.modo, c.trabajadores)
                                      == (dias, modo, trabajadores))
                self.assertEqual(repeticiones, [1, 2, 3])

    def test_parametros_fijos(self):
        for corrida in plan_experimentos():
            p = corrida.parametros(replace(PARAMETROS, semilla=1, tamano_lote=7))
            self.assertEqual((p.semilla, p.tamano_lote, p.probabilidad_incidente,
                              p.demora_incidente, p.dias),
                             (2026, 100, 0.10, 20, corrida.dias))

    def test_fila_csv(self):
        resultado = ejecutar(EjecucionSecuencial, dias=150)
        datos = fila(resultado, 2)
        self.assertLessEqual(datos.keys(), set(COLUMNAS))
        self.assertEqual((datos["tamano"], datos["trabajadores"], datos["repeticion"],
                          datos["dias_completados"], datos["estado"]),
                         (150, 0, 2, 150, "completada"))
        self.assertEqual(datos["entregas_puntuales"] + datos["entregas_tardias"], 150 * 12)


class PruebasAnalisis(unittest.TestCase):
    def _fila(self, tamano, trabajadores, segundos, puntuales=1000):
        return {"tamano": str(tamano), "modo": "secuencial" if trabajadores == 0
                else "multiproceso", "trabajadores": str(trabajadores),
                "segundos": str(segundos), "estado": "completada",
                "entregas_puntuales": str(puntuales), "entregas_tardias": "0",
                "jornadas_puntuales": "5", "retraso_total_min": "0",
                "costo_total_centavos": "1"}

    def test_metricas(self):
        filas = ([self._fila(1000, 0, s) for s in (4, 5, 6)]
                 + [self._fila(1000, 2, s) for s in (2, 3, 2.5)])
        resumen = {(g.tamano, g.trabajadores): g for g in resumir(filas)}
        sec, par = resumen[(1000, 0)], resumen[(1000, 2)]
        self.assertEqual((sec.minimo, sec.maximo, sec.promedio), (4, 6, 5))
        self.assertAlmostEqual(sec.rendimiento, 200)
        self.assertAlmostEqual(par.aceleramiento, 2.0)
        self.assertAlmostEqual(par.eficiencia, 1.0)
        self.assertIsNone(sec.aceleramiento)
        self.assertTrue(par.equivalente)

    def test_detecta_resultados_distintos_y_excluye_canceladas(self):
        filas = [self._fila(1000, 0, 5), self._fila(1000, 1, 5, puntuales=999),
                 dict(self._fila(1000, 1, 1), estado="cancelada")]
        resumen = {(g.tamano, g.trabajadores): g for g in resumir(filas)}
        self.assertFalse(resumen[(1000, 1)].equivalente)
        self.assertEqual(resumen[(1000, 1)].repeticiones, 1)


if __name__ == "__main__":
    unittest.main()
