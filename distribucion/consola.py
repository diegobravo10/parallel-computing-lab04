"""Ejecución desde la terminal, sin GUI:

    python -m distribucion.consola --modo multiproceso --trabajadores 2
"""

import argparse
import sys
from dataclasses import replace
from pathlib import Path

from .configuracion import ErrorConfiguracion, cargar_caso
from .coordinador import EjecucionMultiproceso
from .ejecucion import EjecucionSecuencial
from .resultados import Estado

MODOS = {clase.modo: clase for clase in (EjecucionSecuencial, EjecucionMultiproceso)}
JSON_INICIAL = Path(__file__).resolve().parent.parent / "caso_distribucion.json"


def imprimir(resultado) -> None:
    p = resultado.parametros
    print(f"Modo:                  {resultado.modo}")
    print(f"Estado:                {resultado.estado.value}")
    print(f"Días:                  {resultado.total.dias} de {p.dias}")
    print(f"Lote / semilla:        {p.tamano_lote} / {p.semilla}")
    print(f"Tiempo:                {resultado.segundos:.3f} s")
    for t in resultado.trabajadores:
        print(f"Trabajador {t.id_trabajador}:          PID {t.pid}, {t.dias} días, "
              f"código de salida {t.codigo_salida}")
    if resultado.indicadores is None:
        print("Indicadores:           sin datos")
    else:
        i = resultado.indicadores
        print(f"Entregas puntuales:    {i.porcentaje_entregas_puntuales:.2f} %")
        print(f"Jornadas puntuales:    {i.porcentaje_jornadas_puntuales:.2f} %")
        print(f"Retraso promedio:      {i.retraso_promedio_minutos:.3f} min")
        print(f"Costo promedio diario: USD {i.costo_promedio_usd:.2f}")
        for ruta in i.rutas:
            print(f"Ruta {ruta.vehiculo_id}:               "
                  f"{ruta.porcentaje_puntuales:.2f} % puntuales, "
                  f"{ruta.entregas_tardias} tardías")
    if resultado.cumple_meta is not None:
        print(f"Alcanza la meta:       {'sí' if resultado.cumple_meta else 'no'}")
    if resultado.error:
        print(f"Error: {resultado.error}", file=sys.stderr)


def main() -> int:
    analizador = argparse.ArgumentParser(description="Simulación de distribución urbana")
    analizador.add_argument("--modo", choices=MODOS, default=EjecucionSecuencial.modo)
    analizador.add_argument("--caso", type=Path, default=JSON_INICIAL)
    analizador.add_argument("--dias", type=int)
    analizador.add_argument("--semilla", type=int)
    analizador.add_argument("--trabajadores", type=int)
    analizador.add_argument("--lote", type=int, dest="tamano_lote")
    analizador.add_argument("--probabilidad", type=float, dest="probabilidad_incidente")
    analizador.add_argument("--demora", type=int, dest="demora_incidente")
    opciones = vars(analizador.parse_args())
    clase = MODOS[opciones.pop("modo")]
    try:
        caso, parametros = cargar_caso(opciones.pop("caso"))
        parametros = replace(
            parametros, **{k: v for k, v in opciones.items() if v is not None})
    except ErrorConfiguracion as error:
        print(f"Error: {error}", file=sys.stderr)
        return 2

    ejecucion = clase(caso, parametros)
    ejecucion.iniciar()
    try:
        resultado = ejecucion.esperar()
    except KeyboardInterrupt:
        ejecucion.cerrar()
        resultado = ejecucion.resultado()
    imprimir(resultado)
    return 0 if resultado.estado is Estado.COMPLETADA else 1


if __name__ == "__main__":
    sys.exit(main())
