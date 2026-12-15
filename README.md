# Simulación de distribución urbana con multiprocessing

Práctica 04 de Computación Paralela. Estima, mediante simulación Monte Carlo, la puntualidad y
el costo de una operación de reparto con dos vehículos y 12 restaurantes, y compara la ejecución
secuencial con la multiproceso.

**Estado:** núcleo terminado (simulación, modos secuencial y multiproceso, pruebas). Pendientes
la GUI, los experimentos y el informe; ver [PLAN_TRABAJO.md](PLAN_TRABAJO.md).

## Requisitos

- Python 3.12.0 de 64 bits
- Sin dependencias externas

Desarrollado y probado en Windows 11.

## Ejecución

Desde la carpeta del repositorio:

```
python -m distribucion.consola --modo secuencial
python -m distribucion.consola --modo multiproceso --trabajadores 2
```

Los valores iniciales salen de `caso_distribucion.json`. Se pueden cambiar con `--dias`,
`--semilla`, `--trabajadores`, `--lote`, `--probabilidad` y `--demora`. Ctrl+C cancela la
ejecución y muestra el avance.

## Pruebas

```
python -m unittest
```

| Validación de la guía (sección 7) | Prueba |
|---|---|
| 1. Ruta pequeña calculada a mano | `PruebaRutaManual` en `tests/test_simulacion.py` |
| 2. Secuencial frente a 1 y 2 trabajadores | `PruebasEquivalencia` en `tests/test_ejecucion.py` |
| 3. 23 días en lotes de 10 | `test_23_dias_en_lotes_de_10` |
| 4. Probabilidades 0 y 1 | `test_probabilidades_extremas`, `test_probabilidades_0_y_1` |
| 4. Cancelación y cierre con trabajadores activos | `PruebasCancelacion` (falta probarlo con la ventana) |
| 4. Entradas inválidas | `tests/test_configuracion.py` |

## Documentación

- [Diseño, diagrama de clases y flujo de mensajes](docs/diseno.md)
- [Plan de trabajo y versiones](PLAN_TRABAJO.md)
