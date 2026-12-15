import copy
import json
import tempfile
import unittest
from pathlib import Path

from distribucion.configuracion import (ErrorConfiguracion, ParametrosEjecucion,
                                        cargar_caso, interpretar_caso)
from tests.comun import CASO, JSON_ORIGINAL, PARAMETROS


class PruebasJson(unittest.TestCase):
    def setUp(self):
        self.datos = json.loads(JSON_ORIGINAL.read_text(encoding="utf-8"))

    def test_json_original(self):
        self.assertEqual((CASO.hora_salida, CASO.hora_limite), (480, 720))
        self.assertEqual([r.vehiculo_id for r in CASO.rutas], ["V1", "V2"])
        self.assertEqual(CASO.entregas_por_jornada, 12)
        self.assertEqual(CASO.costo_vehiculo_centavos, 6000)
        self.assertEqual(CASO.penalizacion_centavos, 1500)
        self.assertEqual(PARAMETROS, ParametrosEjecucion(10000, 2026, 2, 100, 0.1, 20))

    def test_archivo_ausente(self):
        with self.assertRaisesRegex(ErrorConfiguracion, "No se encontró"):
            cargar_caso("no_existe.json")

    def test_json_mal_formado(self):
        with tempfile.TemporaryDirectory() as carpeta:
            archivo = Path(carpeta) / "malo.json"
            for contenido in (b'{"rutas": [', b"", b"\xff\xfe\x00"):
                archivo.write_bytes(contenido)
                with self.subTest(contenido), self.assertRaisesRegex(
                        ErrorConfiguracion, "no es un JSON válido"):
                    cargar_caso(archivo)

    def test_falta_cualquier_campo(self):
        for campo in self.datos.keys() - {"descripcion"}:
            datos = copy.deepcopy(self.datos)
            del datos[campo]
            with self.subTest(campo), self.assertRaisesRegex(ErrorConfiguracion, campo):
                interpretar_caso(datos)

    def test_datos_invalidos(self):
        def cambiar(funcion):
            datos = copy.deepcopy(self.datos)
            funcion(datos)
            return datos

        parada = lambda d: d["rutas"][0]["paradas"][1]
        casos = {
            "raíz no es objeto": [],
            "hora imposible": cambiar(lambda d: d.update(hora_salida="25:00")),
            "hora numérica": cambiar(lambda d: d.update(hora_salida=800)),
            "límite anterior": cambiar(lambda d: d.update(hora_limite="07:00")),
            "descarga invertida": cambiar(lambda d: d.update(descarga_min_minutos=30)),
            "costo negativo": cambiar(lambda d: d.update(costo_vehiculo_usd=-1)),
            "costo texto": cambiar(lambda d: d.update(costo_vehiculo_usd="60")),
            "meta mayor que 1": cambiar(lambda d: d.update(meta_jornadas_puntuales=95)),
            "sin rutas": cambiar(lambda d: d.update(rutas=[])),
            "ruta sin paradas": cambiar(lambda d: d["rutas"][0].update(paradas=[])),
            "vehículo repetido": cambiar(lambda d: d["rutas"][1].update(vehiculo_id="V1")),
            "cliente repetido": cambiar(lambda d: parada(d).update(cliente_id="R07")),
            "tramo discontinuo": cambiar(lambda d: parada(d).update(origen_id="R05")),
            "viaje invertido": cambiar(lambda d: parada(d).update(viaje_min_minutos=99)),
            "viaje decimal": cambiar(lambda d: parada(d).update(viaje_min_minutos=1.5)),
            "días booleano": cambiar(lambda d: d.update(dias=True)),
        }
        for nombre, datos in casos.items():
            with self.subTest(nombre), self.assertRaises(ErrorConfiguracion):
                interpretar_caso(datos)


class PruebasFormulario(unittest.TestCase):
    VALIDOS = dict(dias="23", semilla="0", trabajadores="1", tamano_lote="10",
                   probabilidad_incidente="0.1", demora_incidente="0")

    def test_textos_validos(self):
        self.assertEqual(ParametrosEjecucion.desde_textos(**self.VALIDOS),
                         ParametrosEjecucion(23, 0, 1, 10, 0.1, 0))

    def test_acepta_coma_decimal(self):
        parametros = ParametrosEjecucion.desde_textos(
            **{**self.VALIDOS, "probabilidad_incidente": " 0,25 "})
        self.assertEqual(parametros.probabilidad_incidente, 0.25)

    def test_textos_invalidos(self):
        invalidos = {
            "dias": ["0", "-5", "", "abc", "1.5"],
            "semilla": ["-1", "x"],
            "trabajadores": ["0", "dos"],
            "tamano_lote": ["0", "1e3"],
            "probabilidad_incidente": ["-0.1", "1.1", "nan", "inf", ""],
            "demora_incidente": ["-1", "2.5"],
        }
        for campo, textos in invalidos.items():
            for texto in textos:
                with self.subTest(campo=campo, texto=texto), \
                        self.assertRaises(ErrorConfiguracion):
                    ParametrosEjecucion.desde_textos(**{**self.VALIDOS, campo: texto})


if __name__ == "__main__":
    unittest.main()
