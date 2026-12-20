"""Textos de resultados y comparación de tiempos. No conoce widgets ni procesos.

La GUI solo coloca en pantalla lo que devuelve este módulo, de modo que las
reglas de presentación («sin datos», meta, comparación entre configuraciones
equivalentes) se prueban sin abrir una ventana.
"""

import hashlib
from dataclasses import dataclass
from decimal import Decimal

from .configuracion import CasoDistribucion, ParametrosEjecucion
from .resultados import Estado, ResultadoEjecucion

SIN_DATOS = "sin datos"
NO_APLICA = "no aplica"


# --- Formato de números -------------------------------------------------------

def entero(valor: int) -> str:
    """10000 → «10 000», como en la guía."""
    return f"{valor:,}".replace(",", " ")


def decimal(valor: float, decimales: int = 2) -> str:
    return f"{valor:,.{decimales}f}".replace(",", " ").replace(".", ",")


def segundos(valor: float) -> str:
    return f"{decimal(valor, 3)} s"


def probabilidad(valor: float) -> str:
    """El valor ingresado, sin redondear: 0.045 → «0,045»; 0.1 → «0,10»."""
    texto = format(Decimal(repr(float(valor))), "f")
    entera, _, fraccion = texto.partition(".")
    return f"{entera},{fraccion.ljust(2, '0')}"


# --- Descripción de una ejecución ---------------------------------------------

def descripcion_procesos(resultado: ResultadoEjecucion) -> str:
    """Cantidad de trabajadores y sus PID; «no aplica» en secuencial."""
    if resultado.modo == "secuencial":
        return NO_APLICA
    pids = ", ".join(str(t.pid) for t in resultado.trabajadores)
    return f"{resultado.parametros.trabajadores} (PID {pids})" if pids else str(
        resultado.parametros.trabajadores)


def filas_resultado(resultado: ResultadoEjecucion, meta: float) -> list[tuple[str, str]]:
    """Indicadores de la sección 5 y datos de la ejecución, como (nombre, valor)."""
    p = resultado.parametros
    filas = [
        ("Estado", resultado.estado.value),
        ("Modo", resultado.modo),
        ("Procesos trabajadores", descripcion_procesos(resultado)),
        ("Escenarios solicitados", entero(p.dias)),
        ("Escenarios completados", entero(resultado.total.dias)),
        ("Tamaño de lote", entero(p.tamano_lote)),
        ("Semilla", str(p.semilla)),
        ("Probabilidad de incidente", probabilidad(p.probabilidad_incidente)),
        ("Demora por incidente", f"{p.demora_incidente} min"),
        ("Tiempo", segundos(resultado.segundos)),
    ]

    i = resultado.indicadores
    if i is None:
        filas += [(nombre, SIN_DATOS) for nombre in (
            "Entregas puntuales", "Jornadas completamente puntuales",
            "Retraso promedio por entrega", "Costo promedio diario")]
    else:
        filas += [
            ("Entregas puntuales", f"{decimal(i.porcentaje_entregas_puntuales)} %"),
            ("Jornadas completamente puntuales",
             f"{decimal(i.porcentaje_jornadas_puntuales)} %"),
            ("Retraso promedio por entrega", f"{decimal(i.retraso_promedio_minutos, 3)} min"),
            ("Costo promedio diario", f"USD {decimal(i.costo_promedio_usd)}"),
        ]
        for ruta in i.rutas:
            filas.append((f"Ruta {ruta.vehiculo_id}",
                          f"{decimal(ruta.porcentaje_puntuales)} % puntuales, "
                          f"{entero(ruta.entregas_tardias)} entregas tardías"))

    filas.append((f"Meta de {decimal(100 * meta, 0)} % de jornadas puntuales",
                  texto_meta(resultado, meta)))
    if resultado.error:
        filas.append(("Error", resultado.error.splitlines()[0]))
    return filas


def texto_meta(resultado: ResultadoEjecucion, meta: float) -> str:
    if resultado.cumple_meta is None:
        # Cancelada o fallida: la guía prohíbe concluir con resultados parciales.
        return f"no se evalúa (ejecución {resultado.estado.value})"
    porcentaje = resultado.indicadores.porcentaje_jornadas_puntuales
    signo = "≥" if resultado.cumple_meta else "<"
    veredicto = "Sí la alcanza" if resultado.cumple_meta else "No la alcanza"
    return f"{veredicto}: {decimal(porcentaje)} % {signo} {decimal(100 * meta, 0)} %"


# --- Comparación de tiempos ---------------------------------------------------

def huella_caso(caso: CasoDistribucion) -> str:
    """Identifica el contenido del caso (rutas, horarios, costos, meta).

    Dos archivos con el mismo contenido dan la misma huella; cualquier cambio
    en el plan de distribución da otra.
    """
    return hashlib.sha256(repr(caso).encode("utf-8")).hexdigest()[:12]


def clave_configuracion(parametros: ParametrosEjecucion, caso: CasoDistribucion) -> tuple:
    """Lo que debe coincidir para que dos tiempos sean comparables.

    Incluye la huella del caso: con otro JSON se simula otro problema, aunque
    los parámetros sean iguales. No incluye los trabajadores: es justamente lo
    que se compara.
    """
    return (huella_caso(caso), parametros.dias, parametros.semilla,
            parametros.tamano_lote, parametros.probabilidad_incidente,
            parametros.demora_incidente)


def describir_configuracion(clave: tuple) -> str:
    huella, dias, semilla, lote, prob, demora = clave
    return (f"N = {entero(dias)}, semilla {semilla}, lote {entero(lote)}, "
            f"probabilidad {probabilidad(prob)}, demora {demora} min, caso {huella[:8]}")


@dataclass(frozen=True)
class FilaComparacion:
    etiqueta: str
    trabajadores: int          # 0 en secuencial
    segundos: float
    rendimiento: float         # días por segundo
    aceleramiento: float | None
    eficiencia: float | None
    mismos_resultados: bool | None  # frente al secuencial; None si no lo hay


class ComparadorTiempos:
    """Conserva la última ejecución completada de cada modo y configuración.

    Solo las ejecuciones completadas entran: la guía no permite calcular el
    aceleramiento con resultados cancelados.
    """

    def __init__(self):
        self._ultimas: dict[tuple, ResultadoEjecucion] = {}

    def registrar(self, resultado: ResultadoEjecucion, caso: CasoDistribucion) -> bool:
        if resultado.estado is not Estado.COMPLETADA:
            return False
        trabajadores = (0 if resultado.modo == "secuencial"
                        else resultado.parametros.trabajadores)
        clave = clave_configuracion(resultado.parametros, caso)
        self._ultimas[(clave, trabajadores)] = resultado
        return True

    def filas(self, clave: tuple) -> list[FilaComparacion]:
        propias = sorted(
            ((trabajadores, resultado)
             for (otra, trabajadores), resultado in self._ultimas.items() if otra == clave),
            key=lambda par: par[0])
        secuencial = next((r for t, r in propias if t == 0), None)
        filas = []
        for trabajadores, resultado in propias:
            aceleramiento = eficiencia = None
            mismos = None
            if secuencial is not None:
                mismos = resultado.total == secuencial.total
                if trabajadores:
                    aceleramiento = secuencial.segundos / resultado.segundos
                    eficiencia = aceleramiento / trabajadores
            filas.append(FilaComparacion(
                etiqueta=("Secuencial" if trabajadores == 0
                          else f"Multiproceso, {trabajadores} trabajador"
                               + ("es" if trabajadores > 1 else "")),
                trabajadores=trabajadores,
                segundos=resultado.segundos,
                rendimiento=resultado.total.dias / resultado.segundos,
                aceleramiento=aceleramiento,
                eficiencia=eficiencia,
                mismos_resultados=mismos,
            ))
        return filas
