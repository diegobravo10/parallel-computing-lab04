"""Plan de las 18 mediciones de la sección 8, registro en CSV y datos del entorno.

Las corridas las lanza la GUI (la medición debe corresponder a la aplicación
con GUI); este módulo solo dice qué correr y cómo guardarlo.
"""

import csv
import json
import os
import platform
import subprocess
import sys
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path

from .configuracion import ParametrosEjecucion
from .coordinador import EjecucionMultiproceso
from .ejecucion import EjecucionSecuencial
from .resultados import ResultadoEjecucion

CARPETA = Path(__file__).resolve().parent.parent / "experimentos"
CSV_MEDICIONES = CARPETA / "mediciones.csv"
JSON_ENTORNO = CARPETA / "entorno.json"

TAMANOS = (10_000, 100_000)
REPETICIONES = 3
TRABAJADORES_PARALELOS = (1, 2)
# Fijos en todas las corridas (sección 8).
SEMILLA, LOTE, PROBABILIDAD, DEMORA = 2026, 100, 0.10, 20


@dataclass(frozen=True)
class Corrida:
    dias: int
    modo: str
    trabajadores: int  # 0 en secuencial: no hay procesos trabajadores
    repeticion: int

    def parametros(self, base: ParametrosEjecucion) -> ParametrosEjecucion:
        return replace(base, dias=self.dias, semilla=SEMILLA, tamano_lote=LOTE,
                       probabilidad_incidente=PROBABILIDAD, demora_incidente=DEMORA,
                       # El valor no se usa en secuencial, pero debe ser válido.
                       trabajadores=max(1, self.trabajadores))

    def __str__(self):
        modo = ("secuencial" if self.modo == EjecucionSecuencial.modo
                else f"multiproceso con {self.trabajadores}")
        return f"N = {self.dias}, {modo}, repetición {self.repeticion}"


def plan_experimentos(tamanos=TAMANOS, repeticiones=REPETICIONES) -> list[Corrida]:
    """18 corridas. Las repeticiones se intercalan entre modos para que una
    perturbación pasajera del equipo no afecte solo a uno de ellos."""
    plan = []
    for dias in tamanos:
        for repeticion in range(1, repeticiones + 1):
            plan.append(Corrida(dias, EjecucionSecuencial.modo, 0, repeticion))
            for trabajadores in TRABAJADORES_PARALELOS:
                plan.append(Corrida(dias, EjecucionMultiproceso.modo, trabajadores,
                                    repeticion))
    return plan


# --- CSV ----------------------------------------------------------------------

COLUMNAS = (
    "tamano", "modo", "trabajadores", "lote", "semilla", "probabilidad", "demora",
    "repeticion", "dias_completados", "segundos", "estado",
    # Acumuladores enteros: deben coincidir exactamente entre modos.
    "entregas_puntuales", "entregas_tardias", "jornadas_puntuales",
    "retraso_total_min", "costo_total_centavos",
    # Indicadores de la sección 5.
    "pct_entregas_puntuales", "pct_jornadas_puntuales", "retraso_promedio_min",
    "costo_promedio_usd", "v1_pct_puntuales", "v1_tardias", "v2_pct_puntuales",
    "v2_tardias", "cumple_meta",
    "pids", "fecha",
)


def fila(resultado: ResultadoEjecucion, repeticion: int) -> dict:
    p, total, i = resultado.parametros, resultado.total, resultado.indicadores
    secuencial = resultado.modo == EjecucionSecuencial.modo
    datos = {
        "tamano": p.dias,
        "modo": resultado.modo,
        "trabajadores": 0 if secuencial else p.trabajadores,
        "lote": p.tamano_lote,
        "semilla": p.semilla,
        "probabilidad": p.probabilidad_incidente,
        "demora": p.demora_incidente,
        "repeticion": repeticion,
        "dias_completados": total.dias,
        "segundos": f"{resultado.segundos:.6f}",
        "estado": resultado.estado.value,
        "entregas_puntuales": total.entregas_puntuales,
        "entregas_tardias": total.entregas_tardias,
        "jornadas_puntuales": total.jornadas_puntuales,
        "retraso_total_min": total.retraso_total,
        "costo_total_centavos": total.costo_total_centavos,
        "cumple_meta": "" if resultado.cumple_meta is None
                       else ("si" if resultado.cumple_meta else "no"),
        "pids": " ".join(str(t.pid) for t in resultado.trabajadores),
        "fecha": datetime.now().isoformat(timespec="seconds"),
    }
    if i is not None:
        datos.update({
            "pct_entregas_puntuales": f"{i.porcentaje_entregas_puntuales:.6f}",
            "pct_jornadas_puntuales": f"{i.porcentaje_jornadas_puntuales:.6f}",
            "retraso_promedio_min": f"{i.retraso_promedio_minutos:.6f}",
            "costo_promedio_usd": f"{i.costo_promedio_usd:.6f}",
        })
        for numero, ruta in enumerate(i.rutas[:2], start=1):
            datos[f"v{numero}_pct_puntuales"] = f"{ruta.porcentaje_puntuales:.6f}"
            datos[f"v{numero}_tardias"] = ruta.entregas_tardias
    return datos


class RegistroCSV:
    """Escribe una fila por corrida en cuanto termina, para no perderlas."""

    def __init__(self, ruta: Path):
        self.ruta = Path(ruta)

    def iniciar(self) -> None:
        self.ruta.parent.mkdir(parents=True, exist_ok=True)
        with self.ruta.open("w", newline="", encoding="utf-8") as archivo:
            csv.DictWriter(archivo, COLUMNAS).writeheader()

    def agregar(self, datos: dict) -> None:
        with self.ruta.open("a", newline="", encoding="utf-8") as archivo:
            csv.DictWriter(archivo, COLUMNAS).writerow(datos)


def leer_csv(ruta: Path) -> list[dict]:
    with Path(ruta).open(newline="", encoding="utf-8") as archivo:
        return list(csv.DictReader(archivo))


# --- Entorno ------------------------------------------------------------------

def describir_entorno(version_tk: str) -> dict:
    """Datos que la sección 8 pide registrar junto con las mediciones."""
    entorno = {
        "sistema_operativo": platform.platform(),
        "cpu": platform.processor(),
        "nucleos_fisicos": None,
        "nucleos_logicos": os.cpu_count(),
        "ram_gb": None,
        "python": sys.version,
        "tcl_tk": version_tk,
        "metodo_inicio": "spawn",
        "intervalo_multiproceso_ms": EjecucionMultiproceso.intervalo_ms,
        "bloque_secuencial_s": EjecucionSecuencial.SEGUNDOS_POR_BLOQUE,
        "intervalo_secuencial_ms": EjecucionSecuencial.intervalo_ms,
        "fecha": datetime.now().isoformat(timespec="seconds"),
    }
    if sys.platform == "win32":
        entorno.update(_entorno_windows())
    return entorno


def _entorno_windows() -> dict:
    orden = ("$p = Get-CimInstance Win32_Processor | Select-Object -First 1; "
             "$m = (Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory; "
             "@{cpu=$p.Name.Trim(); nucleos_fisicos=$p.NumberOfCores; "
             "ram_gb=[math]::Round($m/1GB,1)} | ConvertTo-Json")
    try:
        salida = subprocess.run(["powershell", "-NoProfile", "-Command", orden],
                                capture_output=True, text=True, timeout=30).stdout
        return json.loads(salida)
    except (OSError, ValueError, subprocess.SubprocessError):
        return {}


def guardar_entorno(entorno: dict, ruta: Path = JSON_ENTORNO) -> None:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text(json.dumps(entorno, indent=2, ensure_ascii=False) + "\n",
                    encoding="utf-8")
