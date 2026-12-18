"""Validación 1 con las rutas reales del JSON y los valores predeterminados.

Complementa PruebaRutaManual (ruta inventada): aquí se usa el caso original
(salida 08:00, límite 12:00, probabilidad 0,10, demora 20, descargas 10-20) y
solo se fijan los sorteos, todos dentro de los rangos del JSON.

V1, calculado a mano (reloj en minutos desde medianoche, 08:00 = 480):

Parada       Rango   Viaje  random()  Incidente      Descarga  Fin    Retraso
DEP -> R01   15-25   25     0,05      sí (+20)       20        09:05   0
R01 -> R02   10-20   20     0,05      sí (+20)       20        10:05   0
R02 -> R03   15-25   25     0,05      sí (+20)       20        11:10   0
R03 -> R04   10-20   20     0,05      sí (+20)       10        12:00   0  (límite inclusivo)
R04 -> R05   15-25   15     0,50      no             10        12:25  25
R05 -> R06   10-20   10     0,10      no (no < 0,10) 10        12:45  45

V2: viaje mínimo, sin incidente (0,99) y descarga de 10 en cada parada; termina
a las 10:25, todo puntual.

Jornada: 10 puntuales, 2 tardías, 70 min de retraso, no puntual.
Costo: 2 x USD 60 + 2 x USD 15 = USD 150.
"""

import unittest

from distribucion.resultados import Acumulador
from distribucion.simulacion import SimuladorJornada
from tests.comun import CASO, PARAMETROS
from tests.test_simulacion import GeneradorFijo

V1 = [(25, 0.05, 20), (20, 0.05, 20), (25, 0.05, 20),
      (20, 0.05, 10), (15, 0.50, 10), (10, 0.10, 10)]


def _sorteos(paradas):
    for viaje, azar, descarga in paradas:
        yield from (("entero", viaje), ("decimal", azar), ("entero", descarga))


class PruebaRutaDelJson(unittest.TestCase):
    def test_entrega_a_las_12_y_posteriores(self):
        self.assertEqual((PARAMETROS.probabilidad_incidente, PARAMETROS.demora_incidente),
                         (0.1, 20))
        v2 = [(parada.viaje_min, 0.99, CASO.descarga_min) for parada in CASO.rutas[1].paradas]
        sorteos = list(_sorteos(V1)) + list(_sorteos(v2))
        simulador = SimuladorJornada(CASO, PARAMETROS,
                                     crear_generador=lambda semilla: GeneradorFijo(sorteos))
        jornada = simulador.simular(0)

        hora = lambda texto: int(texto[:2]) * 60 + int(texto[3:])  # noqa: E731
        self.assertEqual(
            [(e.cliente_id, e.hora_fin, e.retraso) for e in jornada.entregas_por_ruta[0]],
            [("R01", hora("09:05"), 0), ("R02", hora("10:05"), 0), ("R03", hora("11:10"), 0),
             ("R04", hora("12:00"), 0), ("R05", hora("12:25"), 25), ("R06", hora("12:45"), 45)])
        self.assertEqual(jornada.entregas_por_ruta[1][-1].hora_fin, hora("10:25"))
        self.assertTrue(all(e.retraso == 0 for e in jornada.entregas_por_ruta[1]))

        total = Acumulador.vacio(CASO)
        total.agregar(jornada, CASO)
        self.assertEqual((total.puntuales_por_ruta, total.tardias_por_ruta), ([4, 6], [2, 0]))
        self.assertEqual(total.jornadas_puntuales, 0)
        self.assertEqual(total.retraso_total, 70)
        self.assertEqual(total.costo_total_centavos, 15_000)


if __name__ == "__main__":
    unittest.main()
