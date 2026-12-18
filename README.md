# Simulación de distribución urbana con multiprocessing

Práctica 04 de Computación Paralela. Estima, mediante simulación Monte Carlo, la puntualidad y
el costo de una operación de reparto con dos vehículos y 12 restaurantes, y compara la ejecución
secuencial con la multiproceso desde una interfaz gráfica en Tkinter.

El commit evaluado se indica en el informe y en la entrega de AVAC (ver
[Identificar el commit](#identificar-el-commit-evaluado)).

## Requisitos

| Componente | Versión |
|---|---|
| Python | 3.12 o superior, 64 bits (núcleo desarrollado con 3.12.0; aplicación completa, pruebas y mediciones con 3.14.0) |
| Tkinter | El que trae Python (Tcl/Tk 8.6) |
| matplotlib | 3.11.0, **solo** para generar las gráficas de los experimentos |

La aplicación y las pruebas usan solo la biblioteca estándar. Para las gráficas:

```
python -m pip install -r requirements.txt
```

Desarrollado y probado en Windows 11. Todos los comandos se ejecutan desde la carpeta del
repositorio.

## Ejecución

### Interfaz gráfica

```
python -m distribucion.gui
```

1. Los seis parámetros se cargan desde `caso_distribucion.json` (días, semilla, trabajadores,
   lote, probabilidad y demora por incidente). Con **Abrir…** se elige otro JSON.
2. **Ejecutar secuencial** o **Ejecutar multiproceso**. Mientras se procesa, los parámetros y
   los botones de ejecución se bloquean; la barra muestra los días completados y se ven el
   estado, el modo y los PID de los trabajadores.
3. **Cancelar** detiene la ejecución y muestra la cantidad de días efectivamente completados.
4. Pestañas:
   - **Resultados**: indicadores de la sección 5 y la evaluación de la meta del 95 %.
   - **Comparación de tiempos**: S = Ts/Tp y E = S/p entre ejecuciones completadas con la
     misma configuración (N, semilla, lote, probabilidad y demora).
   - **Historial**: todas las ejecuciones de la sesión.

Cerrar la ventana durante una ejecución cancela, espera a que los trabajadores salgan y libera
procesos y colas antes de cerrar.

![GUI con una ejecución multiproceso en curso](docs/capturas/02_multiproceso_en_curso.png)

Más capturas en [docs/capturas/](docs/capturas/).

### Consola (sin GUI)

```
python -m distribucion.consola --modo secuencial
python -m distribucion.consola --modo multiproceso --trabajadores 2
```

Admite `--dias`, `--semilla`, `--trabajadores`, `--lote`, `--probabilidad` y `--demora`.
Ctrl+C cancela y muestra el avance.

## Experimentos (sección 8)

Las 18 mediciones se toman **desde la aplicación con GUI**: con el botón **Ejecutar los 18
experimentos**, o de forma desatendida (la ventana se abre, corre todo y se cierra):

```
python -m distribucion.gui --experimentos
python -m distribucion.analisis
```

| Archivo | Contenido |
|---|---|
| [experimentos/mediciones.csv](experimentos/mediciones.csv) | Las 18 corridas: parámetros, repetición, días completados, segundos, estado, acumuladores e indicadores |
| [experimentos/entorno.json](experimentos/entorno.json) | Sistema operativo, CPU, núcleos, RAM, versiones de Python y Tcl/Tk, método de inicio |
| [experimentos/resumen.md](experimentos/resumen.md) / [resumen.csv](experimentos/resumen.csv) | Promedio, mínimo, máximo, rendimiento, S y E |
| [experimentos/tiempos.png](experimentos/tiempos.png), [aceleramiento.png](experimentos/aceleramiento.png) | Gráficas |

Las corridas usan semilla 2026, lote 100, probabilidad 0,10, demora 20 y el JSON original. Se
intercalan los modos (secuencial, 1 y 2 trabajadores) en cada repetición. En el CSV,
`trabajadores = 0` indica el modo secuencial.

**Qué se mide:** `time.perf_counter()` desde `iniciar()`, antes de preparar los lotes y crear los
procesos, hasta después de consolidar y cerrar procesos y colas. No incluye la carga del JSON,
la escritura del CSV ni las gráficas. La GUI actualiza el progreso en cada llamada a
`avanzar()`: en multiproceso cada 20 ms; en secuencial, después de cada bloque de 30 ms de
cálculo, sin espera entre bloques.

### Resultados en el equipo de medición

Intel Core i7-13620H (10 núcleos físicos, 16 lógicos), 15,7 GB de RAM, Windows 11, Python 3.14.0, Tcl/Tk 8.6.15, `spawn`.

| N | Ejecución | Promedio (s) | Mín. (s) | Máx. (s) | Días/s | S | E |
|---:|---|---:|---:|---:|---:|---:|---:|
| 10 000 | Secuencial | 0,335 | 0,333 | 0,338 | 29 826 | — | — |
| 10 000 | Multiproceso, 1 trab. | 0,645 | 0,640 | 0,656 | 15 496 | 0,520 | 0,520 |
| 10 000 | Multiproceso, 2 trab. | 0,468 | 0,468 | 0,469 | 21 369 | 0,716 | 0,358 |
| 100 000 | Secuencial | 3,209 | 3,196 | 3,219 | 31 162 | — | — |
| 100 000 | Multiproceso, 1 trab. | 3,674 | 3,655 | 3,701 | 27 221 | 0,874 | 0,874 |
| 100 000 | Multiproceso, 2 trab. | 1,982 | 1,975 | 1,992 | 50 457 | 1,619 | 0,810 |

En los tres modos se obtuvieron los mismos acumuladores enteros. Con N = 100 000: 84,84 % de
jornadas completamente puntuales, por lo que **no se alcanza la meta del 95 %**. El costo
promedio diario es de USD 122,39.

### ¿Qué haría falta para llegar al 95 %? (análisis de sensibilidad)

No forma parte de las 18 mediciones. Se cambia un solo factor a la vez, con N = 100 000 y
semilla 2026, sin modificar `caso_distribucion.json`:

| Cambio | Jornadas puntuales | Costo diario |
|---|---:|---:|
| Ninguno (plan actual) | 84,84 % | USD 122,39 |
| Salida a las 07:45 (copia del JSON con `"hora_salida": "07:45"`) | 95,87 % | USD 120,63 |
| Probabilidad de incidente 0,045 | 95,35 % | USD 120,70 |
| Demora por incidente de 12 min | 96,50 % | USD 120,53 |

```
python -m distribucion.consola --modo multiproceso --dias 100000 --probabilidad 0.045
python -m distribucion.consola --modo multiproceso --dias 100000 --demora 12
python -m distribucion.consola --modo multiproceso --dias 100000 --caso copia_con_salida_0745.json
```

La tabla completa y su interpretación están en el informe.

## Pruebas

```
python -m unittest
```

Son 55 pruebas, que tardan unos 30 s. Las de la GUI abren una ventana oculta de Tkinter.

| Validación de la guía (sección 7) | Prueba |
|---|---|
| 1. Ruta pequeña calculada a mano | `PruebaRutaDelJson` en `tests/test_ruta_json.py` (ruta V1 real, entregas a las 12:00, 12:25 y 12:45) y `PruebaRutaManual` en `tests/test_simulacion.py` |
| 2. Secuencial frente a 1 y 2 trabajadores | `PruebasEquivalencia` en `tests/test_ejecucion.py` y las 18 corridas del CSV |
| 3. 23 días en lotes de 10 | `test_23_dias_en_lotes_de_10` |
| 4. Probabilidades 0 y 1 | `test_probabilidades_extremas`, `test_probabilidades_0_y_1` |
| 4. Cancelación durante una ejecución | `PruebasCancelacion` y `test_cancelar_multiproceso_sin_congelar` (GUI) |
| 4. Entrada inválida | `tests/test_configuracion.py` y `test_entradas_invalidas`, `test_json_ausente_e_invalido` (GUI) |
| 4. Cierre de la aplicación con trabajadores activos | `test_cerrar_ventana_con_trabajadores_activos` (GUI): comprueba con `tasklist` que los PID ya no existen |

El detalle de cada validación y su evidencia está en [docs/validacion.md](docs/validacion.md).

## Estructura

```
caso_distribucion.json     datos del caso (no se modifica)
distribucion/
  configuracion.py         carga y validación del JSON y de los parámetros
  simulacion.py            una jornada: sorteos, reloj, retrasos
  resultados.py            acumuladores, lotes, consolidación, indicadores
  ejecucion.py             contrato común y modo secuencial
  trabajador.py            código de cada proceso trabajador
  coordinador.py           modo multiproceso: Process, Queue, Event, centinelas, join
  presentacion.py          textos de resultados y comparación de tiempos (sin widgets)
  gui.py                   interfaz Tkinter
  experimentos.py          plan de las 18 corridas, CSV y datos del entorno
  analisis.py              métricas y gráficas a partir del CSV
  consola.py               ejecución en terminal
tests/                     pruebas unitarias y de la GUI
experimentos/              mediciones, resumen y gráficas
docs/                      diseño, validaciones y capturas
informe/                   informe técnico (LaTeX y PDF)
```

## Documentación

- [Diseño, diagrama de clases y flujo de mensajes](docs/diseno.md)
- [Validaciones de la sección 7](docs/validacion.md)
- [Plan de trabajo](PLAN_TRABAJO.md)

## Identificar el commit evaluado

```
git log -1 --format=%H
```

Un commit no puede contener su propio hash: se copia el hash del último commit subido a GitHub
en el informe y en la entrega de AVAC.
