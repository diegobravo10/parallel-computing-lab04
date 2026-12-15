"""Datos compartidos por las pruebas."""

from dataclasses import replace
from pathlib import Path

from distribucion.configuracion import cargar_caso

JSON_ORIGINAL = Path(__file__).resolve().parent.parent / "caso_distribucion.json"
CASO, PARAMETROS = cargar_caso(JSON_ORIGINAL)


def parametros(**cambios):
    return replace(PARAMETROS, **cambios)


def ejecutar(clase, **cambios):
    ejecucion = clase(CASO, parametros(**cambios))
    ejecucion.iniciar()
    return ejecucion.esperar()
