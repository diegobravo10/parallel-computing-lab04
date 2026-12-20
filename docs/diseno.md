# Diseño

## Diagrama de clases

```mermaid
classDiagram
    class CasoDistribucion {
        hora_salida, hora_limite
        descarga_min, descarga_max
        costos en centavos
        entregas_por_jornada
    }
    class Ruta { vehiculo_id }
    class Parada { cliente_id, origen_id, viaje_min, viaje_max }
    class ParametrosEjecucion {
        dias, semilla, trabajadores
        tamano_lote, probabilidad_incidente, demora_incidente
        desde_textos()
    }
    class SimuladorJornada { simular(id_dia) Jornada }
    class Jornada { id_dia, entregas_por_ruta }
    class Entrega { cliente_id, hora_fin, retraso }
    class PlanLotes { lote(id_lote) Lote }
    class Lote { id_lote, inicio, fin }
    class Acumulador { agregar(jornada), combinar(otro) }
    class Consolidador { registrar(id_lote, parcial), verificar_completo() }
    class Indicadores { calcular(total, caso) }
    class ResultadoEjecucion { modo, estado, segundos, cumple_meta, error }
    class Ejecucion {
        <<abstracta>>
        iniciar(), avanzar(), cancelar()
        esperar(), cerrar(), resultado()
    }
    class EjecucionSecuencial
    class EjecucionMultiproceso { pids }
    class ejecutar_trabajador { <<función>> }
    class Aplicacion {
        <<GUI Tkinter>>
        ejecutar(modo), cancelar(), cerrar()
        ejecutar_experimentos()
    }
    class ComparadorTiempos { registrar(resultado), filas(clave) }
    class Corrida { dias, modo, trabajadores, repeticion }
    class RegistroCSV { iniciar(), agregar(fila) }

    CasoDistribucion *-- Ruta
    Ruta *-- Parada
    SimuladorJornada --> CasoDistribucion
    SimuladorJornada --> ParametrosEjecucion
    SimuladorJornada ..> Jornada : crea
    Jornada *-- Entrega
    PlanLotes ..> Lote : crea
    Consolidador *-- Acumulador : total
    Consolidador --> PlanLotes
    Ejecucion *-- PlanLotes
    Ejecucion *-- Consolidador
    Ejecucion ..> ResultadoEjecucion : crea
    ResultadoEjecucion *-- Indicadores
    ResultadoEjecucion --> Acumulador
    Ejecucion <|-- EjecucionSecuencial
    Ejecucion <|-- EjecucionMultiproceso
    EjecucionSecuencial *-- SimuladorJornada
    EjecucionMultiproceso ..> ejecutar_trabajador : lanza procesos
    ejecutar_trabajador *-- SimuladorJornada
    Aplicacion --> Ejecucion : avanzar() con after()
    Aplicacion *-- ComparadorTiempos
    ComparadorTiempos --> ResultadoEjecucion
    Aplicacion ..> Corrida : plan de experimentos
    Aplicacion --> RegistroCSV
```

`Aplicacion` solo conoce la interfaz pública de `Ejecucion` (`iniciar`, `avanzar`, `cancelar`,
`cerrar`, `resultado`, `progreso`, `pids`). Los textos de resultados (`filas_resultado`,
«sin datos», meta) y la comparación de tiempos viven en `presentacion.py`, sin widgets, para
probarlos sin abrir una ventana.

## Responsabilidades

| Módulo | Responsabilidad | No conoce |
|---|---|---|
| `configuracion` | Leer y validar el JSON y los parámetros | Simulación, procesos, GUI |
| `simulacion` | Calcular una jornada | Lotes, procesos, GUI |
| `resultados` | Sumar, controlar lotes y calcular indicadores | Procesos, GUI |
| `ejecucion` | Ciclo de vida común y modo secuencial | Colas, GUI |
| `trabajador` | Código que corre en cada proceso hijo | Coordinador, GUI |
| `coordinador` | Procesos, colas, cancelación y cierre | GUI |
| `consola` | Presentación en la terminal | Detalles de procesos |
| `presentacion` | Textos de resultados y comparación entre configuraciones equivalentes | Widgets, procesos |
| `gui` | Ventana Tkinter: entradas, controles, seguimiento, resultados, cierre | Colas, procesos, sorteos |
| `experimentos` | Plan de las 18 corridas, filas del CSV y datos del entorno | Widgets |
| `analisis` | Promedios, S, E y gráficas a partir del CSV | Simulación, procesos |

Vehículo, jornada, lote y proceso son conceptos distintos: una **jornada** simula a los dos
**vehículos**, un **lote** agrupa jornadas para repartirlas y un **proceso** ejecuta tantos
lotes como alcance a tomar.

## Flujo de procesos y mensajes

```mermaid
sequenceDiagram
    participant U as GUI o consola
    participant P as EjecucionMultiproceso
    participant T as Cola de tareas
    participant W as Trabajadores
    participant R as Cola de resultados

    U->>P: iniciar()
    P->>W: Process.start() con caso y parámetros
    loop avanzar() cada 20 ms
        P->>T: Lote(id, inicio, fin)
        W->>T: get() del siguiente lote
        W->>W: simula jornadas, consulta Event entre ellas
        W->>R: ResultadoLote(id, acumulador)
        P->>R: get_nowait() y consolida
    end
    P->>T: un centinela por trabajador
    W->>R: SalidaTrabajador
    P->>W: exitcode y join()
    P->>P: verifica lotes, cierra colas, detiene el reloj
    U->>P: resultado()
```

| Mensaje | Dirección | Contenido |
|---|---|---|
| `Lote` | Principal → trabajador | Identificador y rango de días |
| `None` (centinela) | Principal → trabajador | No hay más trabajo |
| `ResultadoLote` | Trabajador → principal | Acumulador de un lote |
| `ErrorTrabajador` | Trabajador → principal | Excepción, traza y lote afectado |
| `SalidaTrabajador` | Trabajador → principal | Confirmación de salida controlada |

## Decisiones principales

1. **Una interfaz para los dos modos.** `avanzar()` hace un trabajo corto y regresa. La GUI lo
   llama con `after()` y no necesita hilos ni saber qué modo se ejecuta.
2. **Semilla por día.** Cada jornada usa `random.Random(semilla + id_dia)`, así que el reparto
   no cambia los datos.
3. **Sumas enteras.** Los costos se acumulan en centavos. Las sumas enteras no dependen del
   orden de llegada, por lo que los modos se comparan con igualdad exacta.
4. **Mismos lotes y consolidación en secuencial.** La diferencia de tiempo mide el paralelismo
   y no dos algoritmos distintos.
5. **Despacho limitado.** Hay como máximo unos 10 000 días en vuelo por trabajador. Evita
   encolar todo de una vez y permite detener el despacho al cancelar.
6. **`ejecutar_trabajador` es una función de módulo.** Con `spawn` el hijo la importa por su
   nombre. Un método obligaría a serializar el coordinador, que contiene procesos y colas.
7. **El evento de cancelación se consulta cada 50 jornadas** (y siempre antes de la primera de
   cada lote). `Event.is_set()` toma un cerrojo compartido por todos los procesos; consultarlo
   en cada jornada hacía que los trabajadores se esperaran entre sí. En una medición por consola
   con N = 100 000, 2 trabajadores tardaban unos 6,3 s consultando en cada jornada y 3,3 s
   consultando cada 50. 50 jornadas son unos 2 ms de cálculo, así que la cancelación sigue
   siendo inmediata y se conservan todas las jornadas completas. La consulta ocurre siempre
   entre jornadas, nunca a mitad de una. `test_cancelar_conserva_todas_las_jornadas_completas`
   comprueba que el resultado cancelado es idéntico a simular en secuencial los k días
   completados, y que no queda ningún proceso vivo.
8. **La GUI no usa hilos.** Llama a `avanzar()` con `after()`; las comparaciones de tiempo
   solo aceptan ejecuciones completadas con el mismo caso (huella SHA-256 del contenido del
   JSON), N, semilla, lote, probabilidad y demora. Con otro JSON se simula otro problema, así
   que no se calcula S ni E entre ellos. Los 18 experimentos se rechazan si el caso cargado no
   es `caso_distribucion.json`.
9. **Los experimentos se lanzan desde la GUI.** Así la medición corresponde a la aplicación
   con GUI, como pide la guía, y se intercalan los modos en cada repetición para que una
   perturbación pasajera del equipo no afecte solo a uno.

### Alternativas consideradas

Una única clase con una rama por modo tendría menos archivos, pero mezclaría el cálculo con
las colas y obligaría a crear procesos para probar la simulación. También se consideró que la
GUI leyera directamente las colas; se descartó porque la lógica de cierre dependería de Tkinter.
Para la GUI se consideró un hilo que llamara a `esperar()`; se descartó porque Tkinter no admite
actualizar widgets desde otro hilo y `after()` con pasos cortos ya mantiene la ventana fluida.

## Cancelación, errores y cierre

| Situación | Qué ocurre | Estado final |
|---|---|---|
| Fin normal | Centinelas, confirmaciones, código 0 y todos los lotes verificados | completada |
| Cancelación | Se detiene el despacho y se activa el `Event`; cada trabajador envía las jornadas completas de su lote y sale | cancelada |
| Excepción en un trabajador | Envía `ErrorTrabajador` y sale con código 1; se detiene al resto | fallida |
| Muerte sin aviso | Hay código de salida, pero falta la confirmación | fallida |
| Lote duplicado o faltante | Lo detecta `Consolidador` | fallida |
| Muere el proceso principal | Cada trabajador lo nota al quedarse sin tareas y termina | no aplica |

Para evitar bloqueos:

- Los trabajadores esperan tareas con un límite de 0,1 s y vuelven a consultar el evento.
  `queue.Empty` nunca se interpreta como fin del trabajo.
- `join()` se llama solo cuando el proceso ya terminó y sus resultados se recibieron.
- El código de salida se lee **antes** de vaciar la cola de resultados. Al revés, un proceso que
  termina entre ambos pasos parecería haber muerto sin avisar.
- Tras cancelar se retiran los lotes sobrantes; si no, el hilo interno de la cola podría quedar
  bloqueado al escribir.
- Si un proceso muere sin aviso se usan centinelas en vez del evento: pudo morir con el cerrojo
  del evento tomado, y `set()` bloquearía la GUI.
- `terminate()` solo se usa si un proceso no responde 5 s después de pedir el cierre, y la
  ejecución se marca como fallida.

**Limitación conocida:** el progreso avanza por lotes recibidos. Con un lote muy grande la barra
salta de golpe, aunque la cancelación sí recupera las jornadas hechas dentro del lote.

## Medición

`time.perf_counter()` se inicia en `iniciar()`, antes de preparar los lotes y crear los procesos,
y se detiene después de consolidar y cerrar procesos y colas. No incluye la carga del JSON.
Multiproceso consulta las colas cada 20 ms; secuencial calcula en bloques de 30 ms sin espera.
La GUI actualiza barra y etiquetas en cada llamada a `avanzar()`, con la misma frecuencia en
todas las corridas. La pausa de 1 s entre corridas de los experimentos queda fuera del tiempo.
