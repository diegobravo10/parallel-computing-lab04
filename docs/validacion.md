# Validaciones 

Todas son pruebas automatizadas y se repiten con:

```
python -m unittest -v
```

Resultado en el equipo de medición (Windows 11, Python 3.14.0): **55 pruebas, OK**, en unos
30 s. Las pruebas de la GUI abren la ventana real de Tkinter (oculta) y hacen avanzar su
bucle con `update()`, igual que `mainloop()`.

## 1. Ruta pequeña calculada a mano

### Con la ruta V1 real y los valores predeterminados

`PruebaRutaDelJson.test_entrega_a_las_12_y_posteriores` (`tests/test_ruta_json.py`) usa el
caso original sin cambios (salida 08:00, límite 12:00, probabilidad 0,10, demora 20,
descargas de 10 a 20) y fija solo los sorteos, todos dentro de los rangos del JSON.

| Tramo | Rango | Viaje | `random()` | Incidente | Descarga | Fin | Retraso |
|---|---|---:|---:|---|---:|---:|---:|
| DEP → R01 | 15–25 | 25 | 0,05 | sí, +20 | 20 | 09:05 | 0 |
| R01 → R02 | 10–20 | 20 | 0,05 | sí, +20 | 20 | 10:05 | 0 |
| R02 → R03 | 15–25 | 25 | 0,05 | sí, +20 | 20 | 11:10 | 0 |
| R03 → R04 | 10–20 | 20 | 0,05 | sí, +20 | 10 | **12:00** | 0 (límite inclusivo) |
| R04 → R05 | 15–25 | 15 | 0,50 | no | 10 | **12:25** | 25 |
| R05 → R06 | 10–20 | 10 | 0,10 | no (0,10 no es < 0,10) | 10 | **12:45** | 45 |

V2 recibe en cada parada el viaje mínimo, sin incidente (0,99) y una descarga de 10 min:
termina a las 10:25 con todas sus entregas puntuales. Resultado verificado: V1 con 4 entregas
puntuales y 2 tardías, V2 con 6 puntuales, 70 min de retraso, jornada no puntual y costo de
2 × USD 60 + 2 × USD 15 = **USD 150**.

### Con una ruta reducida

`PruebaRutaManual.test_reloj_retraso_y_penalizacion` (`tests/test_simulacion.py`).

**Cómo se controlaron los valores:** `SimuladorJornada` recibe la fábrica del generador. La
prueba inyecta `GeneradorFijo`, que devuelve los sorteos escritos a mano y comprueba además
el orden de la guía: `randint` del viaje, `random()` del incidente y `randint` de la descarga.
La ruta tiene tres paradas, salida 08:00, límite 12:00, probabilidad 0,10 y demora 20.

| Parada | Viaje | `random()` | Incidente | Descarga | Reloj | Retraso |
|---|---:|---:|---|---:|---:|---:|
| A | 100 | 0,50 | no | 20 | 10:00 | 0 |
| B | 80 | 0,05 | sí, +20 | 20 | **12:00** | 0 (límite inclusivo) |
| C | 60 | 0,10 | no (0,10 no es < 0,10) | 10 | **13:10** | 70 |

Se verifica: 2 entregas puntuales y 1 tardía, jornada no puntual, retraso total de 70 min y
costo de USD 60 + 15 × 1 = **USD 75** (en este caso hay un solo vehículo).

`PruebasModelo.test_coincide_con_una_implementacion_independiente` repite el procedimiento
de la guía de forma independiente, directamente sobre el JSON, y compara los acumuladores de 500 días.

## 2. Secuencial frente a multiproceso con 1 y 2 trabajadores

`PruebasEquivalencia.test_mismos_resultados_en_todos_los_modos` (`tests/test_ejecucion.py`):
3 000 días en secuencial y en multiproceso con (1 trabajador, lote 100), (2, 100), (2, 7) y
(3, 5 000).

- **Conteos y acumuladores enteros:** igualdad exacta (`assertEqual` sobre todo el
  `Acumulador`: días, jornadas puntuales, retraso total, costo en centavos y entregas por ruta).
- **Medias:** tolerancia explícita de `1e-12` (`TOLERANCIA`).

Evidencia adicional: en las 18 corridas de [experimentos/mediciones.csv](../experimentos/mediciones.csv)
los acumuladores enteros coinciden entre los tres modos para cada N (columna «Mismos
acumuladores» de [resumen.md](../experimentos/resumen.md)). En la GUI, la pestaña
*Comparación de tiempos* lo indica en la columna «Mismos resultados».

## 3. Días no divisibles por el lote

`test_23_dias_en_lotes_de_10`: el plan produce lotes de 10, 10 y 3 días. En ambos modos se
completan 23 jornadas y 276 entregas. El `Consolidador` rechaza lotes duplicados, desconocidos
o con más días de los esperados, y detecta los faltantes (`PruebasConsolidador`,
`test_lote_faltante`, `test_lote_duplicado`).

## 4. Casos límite, cancelación, errores y cierre

| Caso | Prueba | Qué se comprueba |
|---|---|---|
| Probabilidad 0 y 1 | `test_probabilidades_extremas`, `test_probabilidades_0_y_1` | Con p = 1 cada parada suma exactamente 20 min más que con p = 0; secuencial y multiproceso coinciden |
| Cancelación (núcleo) | `PruebasCancelacion` | Estado «cancelada», días completados > 0, 12 entregas por día, sin evaluar la meta, código de salida 0 |
| Cancelación sin perder jornadas | `test_cancelar_conserva_todas_las_jornadas_completas`, `test_cancelar_con_dos_trabajadores_no_pierde_jornadas` | Con el Event consultado cada 50 jornadas, el resultado cancelado es idéntico al secuencial de los k días completados; los días de los trabajadores suman el total; los PID ya no existen |
| Cancelación (GUI) | `test_cancelar_multiproceso_sin_congelar` | El bucle gráfico sigue respondiendo mientras calcula; tras cancelar, la tabla muestra «cancelada», los días completados y «no se evalúa» en la meta; no entra en la comparación de tiempos; los PID ya no existen |
| Cancelación sin días | `test_cancelar_sin_dias_completados_muestra_sin_datos` | Los indicadores muestran «sin datos» y no se divide entre cero |
| Entrada inválida | `test_entradas_invalidas` (GUI), `tests/test_configuracion.py` | Cada uno de los seis campos con un valor inválido: mensaje comprensible y no se inicia nada |
| JSON ausente o inválido | `test_json_ausente_e_invalido` (GUI) | «No se encontró el archivo…» y «Falta el campo «viaje_max_minutos»…» |
| Trabajadores en secuencial | `test_trabajadores_no_aplica_en_secuencial` | El campo no se valida ni se usa; se muestra «no aplica» |
| Ejecuciones superpuestas | `test_bloquea_parametros_y_ejecuciones_superpuestas` | Entradas y botones bloqueados; un segundo inicio se rechaza |
| Comparación entre casos distintos | `test_no_compara_casos_json_distintos`, `test_comparacion_no_mezcla_casos_json` (GUI) | Mismos parámetros con otro JSON: no se calcula aceleramiento ni eficiencia |
| Experimentos con otro caso | `test_experimentos_exigen_el_caso_original`, `test_experimentos_desatendidos_con_otro_caso_cierran_sin_medir` | Aviso claro, no se escribe ningún CSV y `experimentos/mediciones.csv` no cambia |
| Probabilidad sin redondeo | `test_probabilidad_sin_redondeo`, `test_probabilidad_tal_como_se_ingreso` | 0,045 se muestra como «0,045», no como «0,04» |
| Cierre con trabajadores activos | `test_cerrar_ventana_con_trabajadores_activos` (GUI), `test_cerrar_con_trabajadores_activos` | Ver abajo |
| Fallos de trabajadores | `PruebasFallos` | Excepción en el trabajador, muerte sin aviso (código 7), lote faltante o duplicado y trabajador que no responde: siempre «fallida», nunca «completada» |

### Cierre de la aplicación con trabajadores activos

`test_cerrar_ventana_con_trabajadores_activos` inicia 5 000 000 de días con 2 trabajadores,
espera a que haya días completados, comprueba que los dos PID existen y llama a
`Aplicacion.cerrar()`, el mismo método que se ejecuta al pulsar la X de la ventana. Después
verifica que:

- la ventana fue destruida;
- la ejecución quedó «cancelada» y ambos trabajadores salieron con código 0 (salida
  cooperativa, sin `terminate()`);
- `multiprocessing.active_children()` está vacío;
- **`tasklist` ya no encuentra ninguno de los dos PID** (`_esta_vivo`). En Windows no se usa
  `os.kill(pid, 0)`, porque termina el proceso en lugar de consultarlo.

Salida de una ejecución manual equivalente, hecha con la ventana visible al tomar las capturas:

```
cerrada; estado cancelada codigos [0, 0] hijos vivos [] pids (20352, 8328)
```

## Capturas

| Captura | Muestra |
|---|---|
| [01_inicial.png](capturas/01_inicial.png) | Valores iniciales cargados del JSON |
| [02_multiproceso_en_curso.png](capturas/02_multiproceso_en_curso.png) | Progreso, estado, modo y PID de los trabajadores; parámetros bloqueados |
| [03_resultado_multiproceso.png](capturas/03_resultado_multiproceso.png) | Indicadores de la sección 5 y meta |
| [04_comparacion_tiempos.png](capturas/04_comparacion_tiempos.png) | Secuencial, 1 y 2 trabajadores con la misma configuración: S, E y mismos resultados |
| [05_cancelada.png](capturas/05_cancelada.png) | Ejecución cancelada con los días efectivamente completados |
| [06_historial.png](capturas/06_historial.png) | Historial de la sesión |
| [07_entrada_invalida.png](capturas/07_entrada_invalida.png) | Mensaje de error ante una probabilidad de 1,5 |
