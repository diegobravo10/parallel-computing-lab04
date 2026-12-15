"""Datos del caso y parámetros de ejecución, con su validación."""

import json
import math
from dataclasses import dataclass
from pathlib import Path


class ErrorConfiguracion(ValueError):
    """Dato inválido; su mensaje está pensado para mostrarse al usuario."""


@dataclass(frozen=True)
class Parada:
    cliente_id: str
    origen_id: str
    viaje_min: int
    viaje_max: int


@dataclass(frozen=True)
class Ruta:
    vehiculo_id: str
    paradas: tuple[Parada, ...]


@dataclass(frozen=True)
class CasoDistribucion:
    """Plan de distribución leído del JSON. La GUI no lo modifica.

    Las horas son minutos desde medianoche y los costos, centavos enteros: así
    las sumas son exactas y no dependen del orden en que llegan los lotes.
    """

    hora_salida: int
    hora_limite: int
    descarga_min: int
    descarga_max: int
    costo_vehiculo_centavos: int
    penalizacion_centavos: int
    meta_jornadas_puntuales: float
    rutas: tuple[Ruta, ...]

    @property
    def entregas_por_jornada(self) -> int:
        return sum(len(ruta.paradas) for ruta in self.rutas)


@dataclass(frozen=True)
class ParametrosEjecucion:
    """Los seis parámetros que el usuario puede cambiar."""

    dias: int
    semilla: int
    trabajadores: int
    tamano_lote: int
    probabilidad_incidente: float
    demora_incidente: int

    def __post_init__(self):
        _entero(self.dias, "Días", 1)
        _entero(self.semilla, "Semilla", 0)
        _entero(self.trabajadores, "Trabajadores", 1)
        _entero(self.tamano_lote, "Lote", 1)
        _numero(self.probabilidad_incidente, "Probabilidad de incidente", 0, 1)
        _entero(self.demora_incidente, "Demora por incidente", 0)

    @classmethod
    def desde_textos(cls, dias, semilla, trabajadores, tamano_lote,
                     probabilidad_incidente, demora_incidente):
        """Crea los parámetros a partir de los textos de un formulario."""
        return cls(
            dias=_texto_a_entero(dias, "Días"),
            semilla=_texto_a_entero(semilla, "Semilla"),
            trabajadores=_texto_a_entero(trabajadores, "Trabajadores"),
            tamano_lote=_texto_a_entero(tamano_lote, "Lote"),
            probabilidad_incidente=_texto_a_decimal(
                probabilidad_incidente, "Probabilidad de incidente"),
            demora_incidente=_texto_a_entero(
                demora_incidente, "Demora por incidente"),
        )


def cargar_caso(ruta_archivo) -> tuple[CasoDistribucion, ParametrosEjecucion]:
    """Lee el JSON y devuelve el caso y los parámetros iniciales."""
    ruta_archivo = Path(ruta_archivo)
    try:
        datos = json.loads(ruta_archivo.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise ErrorConfiguracion(f"No se encontró el archivo {ruta_archivo}.") from None
    except OSError as error:
        raise ErrorConfiguracion(f"No se pudo leer {ruta_archivo}: {error}.") from error
    except ValueError as error:  # JSON mal formado o codificación incorrecta
        raise ErrorConfiguracion(
            f"{ruta_archivo.name} no es un JSON válido: {error}.") from error
    return interpretar_caso(datos)


def interpretar_caso(datos) -> tuple[CasoDistribucion, ParametrosEjecucion]:
    """Valida la estructura ya decodificada del JSON."""
    salida = _hora(_campo(datos, "hora_salida"), "hora_salida")
    limite = _hora(_campo(datos, "hora_limite"), "hora_limite")
    if limite <= salida:
        raise ErrorConfiguracion("hora_limite debe ser posterior a hora_salida.")
    descarga_min, descarga_max = _rango(
        datos, "descarga_min_minutos", "descarga_max_minutos", "El JSON")

    caso = CasoDistribucion(
        hora_salida=salida,
        hora_limite=limite,
        descarga_min=descarga_min,
        descarga_max=descarga_max,
        costo_vehiculo_centavos=_centavos(datos, "costo_vehiculo_usd"),
        penalizacion_centavos=_centavos(datos, "penalizacion_entrega_tardia_usd"),
        meta_jornadas_puntuales=_numero(
            _campo(datos, "meta_jornadas_puntuales"), "meta_jornadas_puntuales", 0, 1),
        rutas=_rutas(_campo(datos, "rutas")),
    )
    parametros = ParametrosEjecucion(
        dias=_campo(datos, "dias"),
        semilla=_campo(datos, "semilla_base"),
        trabajadores=_campo(datos, "trabajadores"),
        tamano_lote=_campo(datos, "tamano_lote"),
        probabilidad_incidente=_campo(datos, "probabilidad_incidente"),
        demora_incidente=_campo(datos, "demora_incidente_minutos"),
    )
    return caso, parametros


# --- Validaciones -----------------------------------------------------------

def _rutas(datos) -> tuple[Ruta, ...]:
    if not isinstance(datos, list) or not datos:
        raise ErrorConfiguracion("«rutas» debe ser una lista con al menos una ruta.")
    rutas = []
    vehiculos, clientes = set(), set()
    for dato_ruta in datos:
        vehiculo = _identificador(dato_ruta, "vehiculo_id", vehiculos)
        dato_paradas = _campo(dato_ruta, "paradas")
        if not isinstance(dato_paradas, list) or not dato_paradas:
            raise ErrorConfiguracion(f"La ruta {vehiculo} no tiene paradas.")
        paradas = []
        for dato in dato_paradas:
            cliente = _identificador(dato, "cliente_id", clientes)
            origen = _identificador(dato, "origen_id")
            if paradas and origen != paradas[-1].cliente_id:
                raise ErrorConfiguracion(
                    f"La parada {cliente} debe partir de {paradas[-1].cliente_id}, "
                    f"no de {origen}.")
            viaje_min, viaje_max = _rango(
                dato, "viaje_min_minutos", "viaje_max_minutos", f"La parada {cliente}")
            paradas.append(Parada(cliente, origen, viaje_min, viaje_max))
        rutas.append(Ruta(vehiculo, tuple(paradas)))
    return tuple(rutas)


def _campo(datos, nombre):
    if not isinstance(datos, dict):
        raise ErrorConfiguracion(
            f"Se esperaba un objeto JSON con el campo «{nombre}».")
    if nombre not in datos:
        raise ErrorConfiguracion(f"Falta el campo «{nombre}» en el JSON.")
    return datos[nombre]


def _identificador(datos, nombre, usados=None) -> str:
    valor = _campo(datos, nombre)
    if not isinstance(valor, str) or not valor.strip():
        raise ErrorConfiguracion(f"«{nombre}» debe ser un texto no vacío.")
    if usados is not None:
        if valor in usados:
            raise ErrorConfiguracion(f"«{nombre}» repetido: {valor}.")
        usados.add(valor)
    return valor


def _rango(datos, campo_min, campo_max, contexto) -> tuple[int, int]:
    minimo = _entero(_campo(datos, campo_min), campo_min, 0)
    maximo = _entero(_campo(datos, campo_max), campo_max, 0)
    if minimo > maximo:
        raise ErrorConfiguracion(
            f"{contexto} tiene {campo_min} ({minimo}) mayor que {campo_max} ({maximo}).")
    return minimo, maximo


def _entero(valor, nombre, minimo) -> int:
    # bool es subclase de int, pero «true» no es una cantidad válida.
    if isinstance(valor, bool) or not isinstance(valor, int) or valor < minimo:
        raise ErrorConfiguracion(
            f"{nombre} debe ser un entero mayor o igual a {minimo}.")
    return valor


def _numero(valor, nombre, minimo, maximo=math.inf):
    if (isinstance(valor, bool) or not isinstance(valor, (int, float))
            or not math.isfinite(valor) or not minimo <= valor <= maximo):
        limites = (f"mayor o igual a {minimo}" if maximo == math.inf
                   else f"entre {minimo} y {maximo}")
        raise ErrorConfiguracion(f"{nombre} debe ser un número {limites}.")
    return valor


def _centavos(datos, nombre) -> int:
    valor = _numero(_campo(datos, nombre), nombre, 0)
    centavos = round(valor * 100)
    if not math.isclose(centavos, valor * 100, abs_tol=1e-6):
        raise ErrorConfiguracion(f"{nombre} admite como máximo dos decimales.")
    return centavos


def _hora(valor, nombre) -> int:
    partes = valor.split(":") if isinstance(valor, str) else []
    if len(partes) == 2 and all(p.isdecimal() and len(p) == 2 for p in partes):
        horas, minutos = map(int, partes)
        if horas < 24 and minutos < 60:
            return horas * 60 + minutos
    raise ErrorConfiguracion(f"{nombre} debe tener el formato HH:MM.")


def _texto_a_entero(texto, nombre) -> int:
    try:
        return int(str(texto).strip())
    except ValueError:
        raise ErrorConfiguracion(f"{nombre} debe ser un número entero.") from None


def _texto_a_decimal(texto, nombre) -> float:
    try:
        return float(str(texto).strip().replace(",", "."))
    except ValueError:
        raise ErrorConfiguracion(f"{nombre} debe ser un número.") from None
