"""Acumuladores, control de lotes e indicadores."""

from dataclasses import dataclass, field
from enum import Enum

from .configuracion import CasoDistribucion, ParametrosEjecucion
from .simulacion import Jornada


class Estado(Enum):
    PENDIENTE = "pendiente"
    EN_CURSO = "en curso"
    CANCELANDO = "cancelando"
    COMPLETADA = "completada"
    CANCELADA = "cancelada"
    FALLIDA = "fallida"


class ErrorConsolidacion(Exception):
    """Lote duplicado, desconocido, incompleto o faltante."""


@dataclass(frozen=True)
class Lote:
    """Días con identificador en [inicio, fin)."""

    id_lote: int
    inicio: int
    fin: int

    def __len__(self):
        return self.fin - self.inicio


class PlanLotes:
    """Divide los días 0..N-1 en lotes; el último puede ser más corto."""

    def __init__(self, dias: int, tamano_lote: int):
        self._dias = dias
        self._tamano = tamano_lote

    def __len__(self):
        return -(-self._dias // self._tamano)

    def lote(self, id_lote: int) -> Lote:
        inicio = id_lote * self._tamano
        return Lote(id_lote, inicio, min(inicio + self._tamano, self._dias))


@dataclass
class Acumulador:
    """Sumas enteras de un conjunto de jornadas completas."""

    dias: int = 0
    jornadas_puntuales: int = 0
    retraso_total: int = 0
    costo_total_centavos: int = 0
    puntuales_por_ruta: list[int] = field(default_factory=list)
    tardias_por_ruta: list[int] = field(default_factory=list)

    @classmethod
    def vacio(cls, caso: CasoDistribucion):
        cantidad = len(caso.rutas)
        return cls(puntuales_por_ruta=[0] * cantidad, tardias_por_ruta=[0] * cantidad)

    @property
    def entregas_puntuales(self) -> int:
        return sum(self.puntuales_por_ruta)

    @property
    def entregas_tardias(self) -> int:
        return sum(self.tardias_por_ruta)

    def agregar(self, jornada: Jornada, caso: CasoDistribucion) -> None:
        tardias_dia = 0
        for indice, entregas in enumerate(jornada.entregas_por_ruta):
            tardias = 0
            for entrega in entregas:
                if entrega.retraso > 0:
                    tardias += 1
                    self.retraso_total += entrega.retraso
            self.tardias_por_ruta[indice] += tardias
            self.puntuales_por_ruta[indice] += len(entregas) - tardias
            tardias_dia += tardias
        self.dias += 1
        self.jornadas_puntuales += tardias_dia == 0
        self.costo_total_centavos += (
            len(caso.rutas) * caso.costo_vehiculo_centavos
            + tardias_dia * caso.penalizacion_centavos)

    def combinar(self, otro: "Acumulador") -> None:
        self.dias += otro.dias
        self.jornadas_puntuales += otro.jornadas_puntuales
        self.retraso_total += otro.retraso_total
        self.costo_total_centavos += otro.costo_total_centavos
        for indice in range(len(self.puntuales_por_ruta)):
            self.puntuales_por_ruta[indice] += otro.puntuales_por_ruta[indice]
            self.tardias_por_ruta[indice] += otro.tardias_por_ruta[indice]


class Consolidador:
    """Une los resultados parciales y detecta duplicados y faltantes."""

    def __init__(self, caso: CasoDistribucion, plan: PlanLotes):
        self.total = Acumulador.vacio(caso)
        self._plan = plan
        self._recibidos: set[int] = set()
        self._parciales: set[int] = set()

    @property
    def lotes_recibidos(self) -> int:
        return len(self._recibidos)

    @property
    def completo(self) -> bool:
        return len(self._recibidos) == len(self._plan) and not self._parciales

    def registrar(self, id_lote: int, parcial: Acumulador) -> None:
        """Suma un lote. Solo es más corto que lo previsto si hubo cancelación."""
        if not 0 <= id_lote < len(self._plan):
            raise ErrorConsolidacion(f"Se recibió un lote desconocido: {id_lote}.")
        if id_lote in self._recibidos:
            raise ErrorConsolidacion(f"El lote {id_lote} se recibió dos veces.")
        esperados = len(self._plan.lote(id_lote))
        if parcial.dias > esperados:
            raise ErrorConsolidacion(
                f"El lote {id_lote} trae {parcial.dias} días y se esperaban {esperados}.")
        self._recibidos.add(id_lote)
        if parcial.dias < esperados:
            self._parciales.add(id_lote)
        self.total.combinar(parcial)

    def verificar_completo(self) -> None:
        if not self.completo:
            faltantes = len(self._plan) - len(self._recibidos)
            raise ErrorConsolidacion(
                f"Resultado incompleto: {faltantes} lotes sin recibir y "
                f"{len(self._parciales)} a medias.")


@dataclass(frozen=True)
class IndicadoresRuta:
    vehiculo_id: str
    porcentaje_puntuales: float
    entregas_tardias: int


@dataclass(frozen=True)
class Indicadores:
    """Indicadores de la sección 5 de la guía."""

    porcentaje_entregas_puntuales: float
    porcentaje_jornadas_puntuales: float
    retraso_promedio_minutos: float
    costo_promedio_usd: float
    rutas: tuple[IndicadoresRuta, ...]

    @classmethod
    def calcular(cls, total: Acumulador, caso: CasoDistribucion):
        """Devuelve None («sin datos») si no se completó ningún día."""
        if total.dias == 0:
            return None
        entregas = total.dias * caso.entregas_por_jornada
        return cls(
            porcentaje_entregas_puntuales=100 * total.entregas_puntuales / entregas,
            porcentaje_jornadas_puntuales=100 * total.jornadas_puntuales / total.dias,
            retraso_promedio_minutos=total.retraso_total / entregas,
            costo_promedio_usd=total.costo_total_centavos / 100 / total.dias,
            rutas=tuple(
                IndicadoresRuta(
                    ruta.vehiculo_id,
                    100 * total.puntuales_por_ruta[i] / (total.dias * len(ruta.paradas)),
                    total.tardias_por_ruta[i])
                for i, ruta in enumerate(caso.rutas)),
        )


@dataclass(frozen=True)
class InformeTrabajador:
    """Evidencia de la ejecución y el cierre de un proceso."""

    id_trabajador: int
    pid: int
    dias: int
    codigo_salida: int | None


@dataclass(frozen=True)
class ResultadoEjecucion:
    modo: str
    parametros: ParametrosEjecucion
    estado: Estado
    segundos: float
    total: Acumulador
    indicadores: Indicadores | None
    cumple_meta: bool | None  # None si la ejecución no se completó
    trabajadores: tuple[InformeTrabajador, ...] = ()
    error: str | None = None
