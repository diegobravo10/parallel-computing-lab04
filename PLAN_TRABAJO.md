# Plan de trabajo: Práctica 04

Simulación de distribución urbana con `multiprocessing`.
**Cierre en AVAC: lunes 21 de diciembre de 2026, 14:00** (una entrega por pareja).

## Reparto

| | Integrante 1 (Diego Bravo) | Integrante 2 (por completar) |
|---|---|---|
| **Qué hace** | Núcleo: configuración, simulación, ejecución secuencial y multiproceso | GUI, experimentos e informe |
| **Secciones de la guía** | 1, 2, 3, 4 y 7 (núcleo) | 5 (presentación), 6, 7 (GUI), 8, 9 y 10 |
| **Rúbrica** | Simulación 20 %, multiprocessing y cierre 35 %, diseño 10 % | GUI 15 %, experimentos y análisis 20 % |
| **Depende de** | Nada | La parte 1 |

La parte 1 pesa más en la rúbrica, pero la 2 incluye el informe completo. Cada uno redacta
en el informe lo que hizo, y ambos revisan el PDF final.

## Parte 1: núcleo

| # | Tarea | Archivo |
|---|---|---|
| 1.1 | Cargar y validar el JSON y los parámetros de ejecución | `distribucion/configuracion.py` |
| 1.2 | Simular una jornada con el orden de sorteos de la guía | `distribucion/simulacion.py` |
| 1.3 | Acumuladores enteros, indicadores y control de lotes | `distribucion/resultados.py` |
| 1.4 | Ejecución secuencial por bloques cortos | `distribucion/ejecucion.py` |
| 1.5 | Trabajador: lotes, cancelación, errores y confirmación de salida | `distribucion/trabajador.py` |
| 1.6 | Coordinador: `Process`, dos `Queue`, `Event`, centinelas y `join()` | `distribucion/coordinador.py` |
| 1.7 | Pruebas de la sección 7 que no dependen de la GUI | `tests/` |
| 1.8 | Diagrama de clases, flujo de mensajes y decisiones | `docs/diseno.md` |

**Terminada cuando:** todas las pruebas pasan y los modos secuencial, con 1 y con 2
trabajadores, dan acumuladores idénticos.

## Parte 2: GUI, experimentos e informe

| # | Tarea | Sugerencia |
|---|---|---|
| 2.1 | GUI en Tkinter: seis entradas, tres botones, progreso, estado, modo y trabajadores | `distribucion/gui.py` |
| 2.2 | Indicadores de la sección 5, con «sin datos» si no se completó ningún día | `ResultadoEjecucion.indicadores` |
| 2.3 | Comparar tiempos secuencial y paralelo solo si la configuración es equivalente | `distribucion/gui.py` |
| 2.4 | Probar entradas inválidas, cancelación y cierre de ventana con trabajadores activos | `tests/` o procedimiento documentado |
| 2.5 | 18 ejecuciones completas desde la aplicación con GUI, guardadas en CSV | `experimentos/mediciones.csv` |
| 2.6 | Promedio, mínimo, máximo, rendimiento, S = Ts/Tp y E = S/p; tabla y gráfica | `experimentos/` |
| 2.7 | Capturas de la GUI y README final | `docs/capturas/` |
| 2.8 | Informe en PDF con las seis preguntas de la sección 9 | fuera del código |

**Terminada cuando:** el CSV tiene 18 filas «completada», los indicadores coinciden entre
modos para cada N y el informe cita el commit exacto evaluado.

### Cómo conectar la GUI con el núcleo

Los dos modos se usan igual, así que la GUI no necesita saber nada de procesos ni de colas:

```python
ejecucion = EjecucionMultiproceso(caso, parametros)   # o EjecucionSecuencial
ejecucion.iniciar()

def ciclo():
    ejecucion.avanzar()                               # corto, no bloquea
    barra["value"] = 100 * ejecucion.progreso
    if ejecucion.terminada:
        mostrar(ejecucion.resultado())
    else:
        ventana.update_idletasks()                    # redibuja también con espera 0
        ventana.after(ejecucion.intervalo_ms, ciclo)
```

- **Validar entradas:** `ParametrosEjecucion.desde_textos(...)` recibe los textos de los
  campos y lanza `ErrorConfiguracion` con un mensaje listo para mostrar.
- **Botón cancelar:** `ejecucion.cancelar()` y seguir llamando a `avanzar()` hasta que termine.
- **Cerrar la ventana:** `ejecucion.cerrar()` y después `ventana.destroy()`.
- **Punto de entrada:** debe estar protegido con `if __name__ == "__main__":` por usar `spawn`.
- **Mediciones:** no cambiar `intervalo_ms` entre las 18 ejecuciones y anotarlo en el informe:
  multiproceso consulta las colas cada 20 ms; secuencial calcula en bloques de 30 ms con
  espera 0. Si el secuencial esperara 20 ms entre bloques, su tiempo se inflaría cerca de
  un 70 % y el aceleramiento parecería mejor de lo que es.

## Calendario

| Fecha | Integrante 1 | Integrante 2 |
|---|---|---|
| Mar 15 | Tareas 1.1 a 1.8 | Leer la guía y `docs/diseno.md` |
| Mié 16 | Revisar la parte 1 y entregarla | Maqueta de la GUI (2.1) |
| Jue 17 | Apoyo en la integración | GUI conectada (2.1 a 2.3) |
| Vie 18 | Redactar modelo, diseño y flujo para el informe | Pruebas de la GUI (2.4) |
| Sáb 19 | Revisar las mediciones | Las 18 ejecuciones y métricas (2.5, 2.6) |
| Dom 20 | Revisar el informe | Informe, capturas y README (2.7, 2.8) |
| Lun 21 | Revisión conjunta y entrega **antes de las 14:00** | Igual |

## Acuerdos

- No cambiar el orden de los sorteos ni la versión de Python: se perdería la comparabilidad.
- No editar `caso_distribucion.json`.
- Ejecutar `python -m unittest` antes de cada commit.
- Las 18 mediciones se hacen en un solo equipo, conectado a la corriente y sin otros
  programas pesados abiertos.

## Versiones

| Componente | Versión |
|---|---|
| Python | 3.12.0 (64 bits) |
| `multiprocessing`, `random`, `time`, `unittest` | Biblioteca estándar de Python 3.12.0 |
| Tcl/Tk (Tkinter) | 8.6.13 |
| Git | 2.54.0.windows.1 |
| Sistema operativo | Windows 11 Home 10.0.26300 |
| Equipo de desarrollo | Intel Core Ultra 9 185H, 16 núcleos físicos / 22 lógicos, 32 GB de RAM |

Documentación, en la edición de la versión instalada (consultada el 15/12/2026; edición 3.12.16):

- <https://docs.python.org/3.12/library/multiprocessing.html>
- <https://docs.python.org/3.12/library/random.html>
- <https://docs.python.org/3.12/library/time.html#time.perf_counter>

Los enlaces de la guía (`docs.python.org/3/`) abren la edición más reciente, hoy la 3.15.3.
