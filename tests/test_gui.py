"""La GUI: entradas inválidas, bloqueo, cancelación, cierre con trabajadores activos.

Las pruebas manejan la ventana real (oculta) y avanzan su bucle con update(),
igual que lo haría mainloop().
"""

import json
import multiprocessing
import tempfile
import time
import tkinter as tk
import unittest
from pathlib import Path

from distribucion.experimentos import CSV_MEDICIONES, Corrida, leer_csv
from distribucion.gui import Aplicacion
from distribucion.presentacion import SIN_DATOS
from distribucion.resultados import Estado
from tests.comun import JSON_ORIGINAL
from tests.test_ejecucion import _esta_vivo

LIMITE_S = 60


class PruebasGui(unittest.TestCase):
    def setUp(self):
        try:
            self.raiz = tk.Tk()
        except tk.TclError as error:  # equipo sin pantalla
            self.skipTest(f"Tkinter no disponible: {error}")
        self.raiz.withdraw()
        self.app = Aplicacion(self.raiz, JSON_ORIGINAL, interactiva=False)
        self.app.imprimir_avisos = False

    def tearDown(self):
        if not self.app._cerrando:
            self.app.cerrar()
        self.assertEqual(multiprocessing.active_children(), [])

    # --- Utilidades ---

    def _girar(self, hasta, limite=LIMITE_S):
        """Hace correr el bucle gráfico hasta que se cumpla la condición."""
        fin = time.perf_counter() + limite
        while not hasta():
            self.assertLess(time.perf_counter(), fin, "la GUI no terminó a tiempo")
            self.raiz.update()
            time.sleep(0.002)

    def _esperar_fin(self):
        self._girar(lambda: not self.app.ocupada)
        return self.app.ultimo_resultado

    def _valores(self, tabla):
        return [tuple(tabla.item(i)["values"]) for i in tabla.get_children()]

    def _resultado_en_pantalla(self):
        return {str(nombre): str(valor) for nombre, valor in
                self._valores(self.app.tabla_resultado)}

    def _poner(self, **valores):
        for nombre, valor in valores.items():
            self.app.variables[nombre].set(str(valor))

    # --- Pruebas ---

    def test_valores_iniciales_del_json(self):
        self.assertEqual({n: v.get() for n, v in self.app.variables.items()}, {
            "dias": "10000", "semilla": "2026", "trabajadores": "2",
            "tamano_lote": "100", "probabilidad_incidente": "0.1", "demora_incidente": "20"})

    def test_entradas_invalidas(self):
        casos = {
            "dias": ("0", "Días"), "semilla": ("-1", "Semilla"),
            "tamano_lote": ("diez", "Lote"), "probabilidad_incidente": ("1,5", "Probabilidad"),
            "demora_incidente": ("2.5", "Demora"), "trabajadores": ("0", "Trabajadores"),
        }
        for campo, (texto, mensaje) in casos.items():
            with self.subTest(campo=campo):
                self._poner(dias=100, semilla=1, tamano_lote=10, probabilidad_incidente=0.1,
                            demora_incidente=20, trabajadores=2)
                self._poner(**{campo: texto})
                self.app.avisos.clear()
                self.assertFalse(self.app.ejecutar("multiproceso"))
                self.assertIn(mensaje, self.app.avisos[-1][1])
                self.assertIsNone(self.app.ejecucion)
                self.assertEqual(str(self.app.boton_secuencial["state"]), "normal")

    def test_trabajadores_no_aplica_en_secuencial(self):
        self._poner(dias=50, trabajadores="no aplica")
        self.assertTrue(self.app.ejecutar("secuencial"))
        resultado = self._esperar_fin()
        self.assertEqual(resultado.estado, Estado.COMPLETADA)
        self.assertEqual(self._resultado_en_pantalla()["Procesos trabajadores"], "no aplica")

    def test_json_ausente_e_invalido(self):
        with tempfile.TemporaryDirectory() as carpeta:
            self.app.ruta_caso = Path(carpeta) / "no_existe.json"
            self.assertFalse(self.app.ejecutar("secuencial"))
            self.assertIn("No se encontró", self.app.avisos[-1][1])

            datos = json.loads(JSON_ORIGINAL.read_text(encoding="utf-8"))
            del datos["rutas"][0]["paradas"][2]["viaje_max_minutos"]
            self.app.ruta_caso = Path(carpeta) / "roto.json"
            self.app.ruta_caso.write_text(json.dumps(datos), encoding="utf-8")
            self.assertFalse(self.app.ejecutar("multiproceso"))
            self.assertIn("viaje_max_minutos", self.app.avisos[-1][1])
        self.assertIsNone(self.app.ejecucion)

    def test_bloquea_parametros_y_ejecuciones_superpuestas(self):
        self._poner(dias=5_000_000, trabajadores=2)
        self.assertTrue(self.app.ejecutar("multiproceso"))
        self.assertEqual(str(self.app.entradas["dias"]["state"]), "disabled")
        for boton in (self.app.boton_secuencial, self.app.boton_multiproceso,
                      self.app.boton_experimentos):
            self.assertEqual(str(boton["state"]), "disabled")
        self.assertEqual(str(self.app.boton_cancelar["state"]), "normal")
        primera = self.app.ejecucion
        self.assertFalse(self.app.ejecutar("secuencial"))
        self.assertFalse(self.app.ejecutar_experimentos(confirmar=False))
        self.assertIs(self.app.ejecucion, primera)
        self.app.cancelar()
        self._esperar_fin()
        self.assertEqual(str(self.app.entradas["dias"]["state"]), "normal")

    def test_cancelar_multiproceso_sin_congelar(self):
        self._poner(dias=5_000_000, trabajadores=2, tamano_lote=100)
        self.app.ejecutar("multiproceso")
        # Mientras calcula, el bucle gráfico sigue respondiendo y el progreso avanza.
        self._girar(lambda: self.app.ejecucion.dias_completados >= 2000)
        self.assertIn("en curso", self.app.var_estado.get())
        pids = self.app.ejecucion.pids
        self.app.cancelar()
        resultado = self._esperar_fin()

        self.assertEqual(resultado.estado, Estado.CANCELADA)
        pantalla = self._resultado_en_pantalla()
        self.assertEqual(pantalla["Estado"], "cancelada")
        self.assertNotEqual(pantalla["Escenarios completados"], "0")
        self.assertIn("no se evalúa", pantalla["Meta de 95 % de jornadas puntuales"])
        # Un resultado cancelado no entra en la comparación de tiempos.
        self.assertEqual(self._valores(self.app.tabla_comparacion), [])
        self.assertEqual([t.codigo_salida for t in resultado.trabajadores], [0, 0])
        self.assertFalse(any(_esta_vivo(pid) for pid in pids))

    def test_cancelar_sin_dias_completados_muestra_sin_datos(self):
        self._poner(dias=1000)
        self.app.ejecutar("secuencial")
        self.app.cancelar()  # antes del primer bloque de cálculo
        resultado = self._esperar_fin()
        self.assertEqual((resultado.estado, resultado.total.dias), (Estado.CANCELADA, 0))
        pantalla = self._resultado_en_pantalla()
        for indicador in ("Entregas puntuales", "Jornadas completamente puntuales",
                          "Retraso promedio por entrega", "Costo promedio diario"):
            self.assertEqual(pantalla[indicador], SIN_DATOS)

    def test_cerrar_ventana_con_trabajadores_activos(self):
        self._poner(dias=5_000_000, trabajadores=2)
        self.app.ejecutar("multiproceso")
        self._girar(lambda: self.app.ejecucion.dias_completados > 0)
        ejecucion = self.app.ejecucion
        pids = ejecucion.pids
        self.assertTrue(all(_esta_vivo(pid) for pid in pids))

        self.app.cerrar()  # lo mismo que pulsar la X de la ventana

        with self.assertRaises(tk.TclError):
            self.raiz.winfo_exists()  # la ventana ya no existe
        self.assertEqual(ejecucion.estado, Estado.CANCELADA)
        self.assertEqual([t.codigo_salida for t in ejecucion.resultado().trabajadores],
                         [0, 0])
        self.assertEqual(multiprocessing.active_children(), [])
        self.assertFalse(any(_esta_vivo(pid) for pid in pids))

    def test_comparacion_solo_entre_configuraciones_equivalentes(self):
        self._poner(dias=1500, trabajadores=1)
        self.app.ejecutar("secuencial")
        self._esperar_fin()
        self.app.ejecutar("multiproceso")
        self._esperar_fin()
        filas = self._valores(self.app.tabla_comparacion)
        self.assertEqual([f[0] for f in filas], ["Secuencial", "Multiproceso, 1 trabajador"])
        self.assertEqual(filas[1][5], "sí")       # mismos acumuladores
        self.assertNotEqual(filas[1][3], "—")     # hay aceleramiento

        self._poner(semilla=7)                    # otra configuración
        self.app.ejecutar("multiproceso")
        self._esperar_fin()
        filas = self._valores(self.app.tabla_comparacion)
        self.assertEqual(len(filas), 1)
        self.assertEqual(filas[0][3], "—")        # sin secuencial no hay S
        self.assertIn("semilla 7", self.app.var_config_comparada.get())
        self.assertEqual(len(self.app.tabla_historial.get_children()), 3)

    def test_serie_de_experimentos_escribe_el_csv(self):
        plan = [Corrida(120, "secuencial", 0, 1), Corrida(120, "multiproceso", 1, 1),
                Corrida(120, "multiproceso", 2, 1)]
        with tempfile.TemporaryDirectory() as carpeta:
            ruta = Path(carpeta) / "mediciones.csv"
            self.assertTrue(self.app.ejecutar_experimentos(plan, ruta, confirmar=False))
            self._esperar_fin()
            filas = leer_csv(ruta)
            self.assertTrue((Path(carpeta) / "entorno.json").exists())
        self.assertEqual([f["estado"] for f in filas], ["completada"] * 3)
        self.assertEqual([f["trabajadores"] for f in filas], ["0", "1", "2"])
        self.assertEqual({f["semilla"] for f in filas}, {"2026"})
        self.assertEqual(len({(f["entregas_puntuales"], f["costo_total_centavos"])
                              for f in filas}), 1)
        self.assertIn("Se completaron las 3", self.app.avisos[-1][1])

    def test_experimentos_exigen_el_caso_original(self):
        antes = CSV_MEDICIONES.stat().st_mtime_ns if CSV_MEDICIONES.exists() else None
        with tempfile.TemporaryDirectory() as carpeta:
            copia = Path(carpeta) / "otro_caso.json"
            datos = json.loads(JSON_ORIGINAL.read_text(encoding="utf-8"))
            datos["hora_salida"] = "07:45"
            copia.write_text(json.dumps(datos), encoding="utf-8")
            self.app.ruta_caso = copia
            ruta = Path(carpeta) / "mediciones.csv"
            plan = [Corrida(100, "secuencial", 0, 1)]
            self.assertFalse(self.app.ejecutar_experimentos(plan, ruta, confirmar=False))
            self.assertFalse(ruta.exists())
        self.assertIsNone(self.app.ejecucion)
        titulo, mensaje = self.app.avisos[-1]
        self.assertEqual(titulo, "Experimentos")
        self.assertIn("otro_caso.json", mensaje)
        self.assertIn("caso original", mensaje)
        despues = CSV_MEDICIONES.stat().st_mtime_ns if CSV_MEDICIONES.exists() else None
        self.assertEqual(antes, despues)  # las mediciones oficiales no se tocan

    def test_experimentos_desatendidos_con_otro_caso_cierran_sin_medir(self):
        with tempfile.TemporaryDirectory() as carpeta:
            copia = Path(carpeta) / "otro_caso.json"
            copia.write_text(JSON_ORIGINAL.read_text(encoding="utf-8"), encoding="utf-8")
            self.app.ruta_caso = copia
            ruta = Path(carpeta) / "mediciones.csv"
            self.assertFalse(self.app.ejecutar_experimentos(
                [Corrida(100, "secuencial", 0, 1)], ruta, confirmar=False,
                salir_al_terminar=True))
            self.assertFalse(ruta.exists())
        self.assertTrue(self.app._cerrando)

    def test_comparacion_no_mezcla_casos_json(self):
        self._poner(dias=1500, trabajadores=1)
        self.assertTrue(self.app.ejecutar("secuencial"))
        self._esperar_fin()
        with tempfile.TemporaryDirectory() as carpeta:
            copia = Path(carpeta) / "otro_caso.json"
            datos = json.loads(JSON_ORIGINAL.read_text(encoding="utf-8"))
            datos["hora_salida"] = "07:45"
            copia.write_text(json.dumps(datos), encoding="utf-8")
            self.app.ruta_caso = copia
            self.assertTrue(self.app.ejecutar("multiproceso"))
            self._esperar_fin()
        filas = self._valores(self.app.tabla_comparacion)
        self.assertEqual(len(filas), 1)  # solo la ejecución con el otro caso
        self.assertTrue(str(filas[0][0]).startswith("Multiproceso"))
        self.assertEqual((str(filas[0][3]), str(filas[0][4])), ("—", "—"))

    def test_cancelar_una_serie_de_experimentos(self):
        plan = [Corrida(5_000_000, "multiproceso", 2, 1), Corrida(100, "secuencial", 0, 1)]
        with tempfile.TemporaryDirectory() as carpeta:
            ruta = Path(carpeta) / "mediciones.csv"
            self.app.ejecutar_experimentos(plan, ruta, confirmar=False)
            self._girar(lambda: self.app.ejecucion.dias_completados > 0)
            self.app.cancelar()
            self._esperar_fin()
            filas = leer_csv(ruta)
        self.assertEqual([f["estado"] for f in filas], ["cancelada"])
        self.assertIn("detenidos", self.app.avisos[-1][1])


if __name__ == "__main__":
    unittest.main()
