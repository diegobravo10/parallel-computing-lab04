"""Reglas del modelo, sin procesos."""

import json
import random
import unittest
from dataclasses import replace

from distribucion.configuracion import Parada, Ruta
from distribucion.resultados import Acumulador, Indicadores
from distribucion.simulacion import SimuladorJornada
from tests.comun import CASO, JSON_ORIGINAL, parametros


class GeneradorFijo:
    """Devuelve valores escritos a mano y comprueba el orden de los sorteos."""

    def __init__(self, sorteos):
        self._sorteos = iter(sorteos)

    def randint(self, minimo, maximo):
        tipo, valor = next(self._sorteos)
        assert tipo == "entero" and minimo <= valor <= maximo
        return valor

    def random(self):
        tipo, valor = next(self._sorteos)
        assert tipo == "decimal"
        return valor


class PruebaRutaManual(unittest.TestCase):
    """Validación 1 de la guía: ruta pequeña calculada a mano.

    Los sorteos se controlan inyectando GeneradorFijo en lugar de
    random.Random. Límite 12:00 (720), probabilidad 0,10, demora 20 min.

    Parada  Viaje  Sorteo  Incidente        Descarga  Reloj  Retraso
    A       100    0.50    no               20        10:00  0
    B        80    0.05    sí (+20)         20        12:00  0  (límite inclusivo)
    C        60    0.10    no (no es < p)   10        13:10  70

    Costo: 60 + 15 x 1 entrega tardía = USD 75.
    """

    def test_reloj_retraso_y_penalizacion(self):
        caso = replace(CASO, rutas=(Ruta("V1", (
            Parada("A", "DEP", 50, 100),
            Parada("B", "A", 50, 100),
            Parada("C", "B", 50, 100))),))
        sorteos = [
            ("entero", 100), ("decimal", 0.50), ("entero", 20),
            ("entero", 80), ("decimal", 0.05), ("entero", 20),
            ("entero", 60), ("decimal", 0.10), ("entero", 10),
        ]
        simulador = SimuladorJornada(
            caso, parametros(), crear_generador=lambda semilla: GeneradorFijo(sorteos))
        jornada = simulador.simular(0)

        self.assertEqual([tuple(e) for e in jornada.entregas_por_ruta[0]],
                         [("A", 600, 0), ("B", 720, 0), ("C", 790, 70)])

        total = Acumulador.vacio(caso)
        total.agregar(jornada, caso)
        self.assertEqual((total.entregas_puntuales, total.entregas_tardias), (2, 1))
        self.assertEqual(total.jornadas_puntuales, 0)
        self.assertEqual(total.retraso_total, 70)
        self.assertEqual(total.costo_total_centavos, 7500)


class PruebasModelo(unittest.TestCase):
    def test_coincide_con_una_implementacion_independiente(self):
        """Repite el procedimiento de la guía directamente sobre el JSON."""
        datos = json.loads(JSON_ORIGINAL.read_text(encoding="utf-8"))
        dias = 500
        puntuales, jornadas, retraso, costo = [0, 0], 0, 0, 0
        for dia in range(dias):
            rng = random.Random(2026 + dia)
            tardias_dia = 0
            for i, ruta in enumerate(datos["rutas"]):
                reloj = 0  # minutos desde la salida
                for p in ruta["paradas"]:
                    reloj += rng.randint(p["viaje_min_minutos"], p["viaje_max_minutos"])
                    if rng.random() < 0.1:
                        reloj += 20
                    reloj += rng.randint(10, 20)
                    if reloj <= 240:
                        puntuales[i] += 1
                    else:
                        tardias_dia += 1
                        retraso += reloj - 240
            jornadas += tardias_dia == 0
            costo += 120 + 15 * tardias_dia

        simulador = SimuladorJornada(CASO, parametros())
        total = Acumulador.vacio(CASO)
        for dia in range(dias):
            total.agregar(simulador.simular(dia), CASO)
        self.assertGreater(total.entregas_tardias, 0)
        self.assertEqual(total, Acumulador(
            dias, jornadas, retraso, costo * 100, puntuales,
            [6 * dias - n for n in puntuales]))

    def test_un_dia_no_depende_de_los_anteriores(self):
        primero = SimuladorJornada(CASO, parametros())
        for dia in range(50):
            primero.simular(dia)
        segundo = SimuladorJornada(CASO, parametros())
        self.assertEqual(primero.simular(77), segundo.simular(77))

    def test_probabilidades_extremas(self):
        """Con p=1 cada parada suma exactamente una demora más que con p=0."""
        sin = SimuladorJornada(CASO, parametros(probabilidad_incidente=0))
        con = SimuladorJornada(CASO, parametros(probabilidad_incidente=1))
        for dia in range(100):
            rutas = zip(sin.simular(dia).entregas_por_ruta,
                        con.simular(dia).entregas_por_ruta)
            for ruta_sin, ruta_con in rutas:
                diferencias = [c.hora_fin - s.hora_fin
                               for s, c in zip(ruta_sin, ruta_con)]
                self.assertEqual(diferencias, [20, 40, 60, 80, 100, 120])

    def test_sin_dias_no_hay_indicadores(self):
        self.assertIsNone(Indicadores.calcular(Acumulador.vacio(CASO), CASO))

    def test_formulas_de_los_indicadores(self):
        total = Acumulador(dias=10, jornadas_puntuales=9, retraso_total=60,
                           costo_total_centavos=124500,
                           puntuales_por_ruta=[60, 57], tardias_por_ruta=[0, 3])
        i = Indicadores.calcular(total, CASO)
        self.assertAlmostEqual(i.porcentaje_entregas_puntuales, 97.5)
        self.assertAlmostEqual(i.porcentaje_jornadas_puntuales, 90)
        self.assertAlmostEqual(i.retraso_promedio_minutos, 0.5)
        self.assertAlmostEqual(i.costo_promedio_usd, 124.5)
        self.assertAlmostEqual(i.rutas[1].porcentaje_puntuales, 95)
        self.assertEqual(i.rutas[1].entregas_tardias, 3)


if __name__ == "__main__":
    unittest.main()
