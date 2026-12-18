"""Métricas de la sección 8 a partir de experimentos/mediciones.csv.

    python -m distribucion.analisis

Escribe experimentos/resumen.csv, experimentos/resumen.md y las gráficas
experimentos/tiempos.png y experimentos/aceleramiento.png (estas requieren
matplotlib; el resto, solo la biblioteca estándar). Nada de esto forma parte del
tiempo medido.
"""

import argparse
import csv
from dataclasses import dataclass
from pathlib import Path

from .experimentos import CARPETA, CSV_MEDICIONES, leer_csv

# Acumuladores enteros que deben coincidir exactamente entre modos.
ENTEROS = ("entregas_puntuales", "entregas_tardias", "jornadas_puntuales",
           "retraso_total_min", "costo_total_centavos")


@dataclass(frozen=True)
class Grupo:
    tamano: int
    modo: str
    trabajadores: int          # 0 = secuencial
    tiempos: tuple[float, ...]
    promedio: float
    minimo: float
    maximo: float
    rendimiento: float         # N / tiempo promedio, en días por segundo
    aceleramiento: float | None  # S = Ts / Tp
    eficiencia: float | None     # E = S / p
    equivalente: bool          # mismos acumuladores que el secuencial del mismo N

    @property
    def repeticiones(self) -> int:
        return len(self.tiempos)

    @property
    def etiqueta(self) -> str:
        if self.trabajadores == 0:
            return "Secuencial"
        return f"Multiproceso, {self.trabajadores} trab."


def resumir(filas: list[dict]) -> list[Grupo]:
    """Agrupa las corridas completadas por tamaño y cantidad de trabajadores."""
    completas = [f for f in filas if f["estado"] == "completada"]
    claves = sorted({(int(f["tamano"]), int(f["trabajadores"]), f["modo"])
                     for f in completas})
    grupos = []
    for tamano, trabajadores, modo in claves:
        propias = [f for f in completas
                   if (int(f["tamano"]), int(f["trabajadores"])) == (tamano, trabajadores)]
        referencia = [f for f in completas
                      if int(f["tamano"]) == tamano and int(f["trabajadores"]) == 0]
        tiempos = tuple(float(f["segundos"]) for f in propias)
        promedio = sum(tiempos) / len(tiempos)
        aceleramiento = eficiencia = None
        if trabajadores and referencia:
            ts = sum(float(f["segundos"]) for f in referencia) / len(referencia)
            aceleramiento = ts / promedio
            eficiencia = aceleramiento / trabajadores
        firmas = {tuple(f[c] for c in ENTEROS) for f in propias + referencia}
        grupos.append(Grupo(tamano, modo, trabajadores, tiempos, promedio, min(tiempos),
                            max(tiempos), tamano / promedio, aceleramiento, eficiencia,
                            equivalente=len(firmas) == 1))
    return grupos


# --- Salidas ------------------------------------------------------------------

def escribir_csv(grupos: list[Grupo], ruta: Path) -> None:
    with ruta.open("w", newline="", encoding="utf-8") as archivo:
        escritor = csv.writer(archivo)
        escritor.writerow(["tamano", "modo", "trabajadores", "repeticiones", "t1", "t2",
                           "t3", "promedio_s", "minimo_s", "maximo_s",
                           "rendimiento_dias_s", "aceleramiento", "eficiencia",
                           "mismos_acumuladores_que_secuencial"])
        for g in grupos:
            tiempos = [f"{t:.4f}" for t in g.tiempos] + [""] * (3 - len(g.tiempos))
            escritor.writerow([
                g.tamano, g.modo, g.trabajadores, g.repeticiones, *tiempos[:3],
                f"{g.promedio:.4f}", f"{g.minimo:.4f}", f"{g.maximo:.4f}",
                f"{g.rendimiento:.1f}",
                "" if g.aceleramiento is None else f"{g.aceleramiento:.4f}",
                "" if g.eficiencia is None else f"{g.eficiencia:.4f}",
                "si" if g.equivalente else "no"])


def _coma(valor: float, decimales: int) -> str:
    return f"{valor:,.{decimales}f}".replace(",", " ").replace(".", ",")


def tabla_markdown(grupos: list[Grupo]) -> str:
    lineas = [
        "| N | Ejecución | t1 (s) | t2 (s) | t3 (s) | Promedio (s) | Mín. (s) | Máx. (s) "
        "| Rendimiento (días/s) | S | E | Mismos acumuladores |",
        "|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|",
    ]
    for g in grupos:
        tiempos = [_coma(t, 3) for t in g.tiempos] + ["—"] * (3 - len(g.tiempos))
        lineas.append(
            f"| {_coma(g.tamano, 0)} | {g.etiqueta} | {' | '.join(tiempos[:3])} | "
            f"{_coma(g.promedio, 3)} | {_coma(g.minimo, 3)} | {_coma(g.maximo, 3)} | "
            f"{_coma(g.rendimiento, 0)} | "
            f"{'—' if g.aceleramiento is None else _coma(g.aceleramiento, 3)} | "
            f"{'—' if g.eficiencia is None else _coma(g.eficiencia, 3)} | "
            f"{'sí' if g.equivalente else 'NO'} |")
    return "\n".join(lineas) + "\n"


# Tres primeros colores de la paleta categórica validada (seguros para
# daltonismo como conjunto), siempre en este orden: secuencial, 1 y 2 trabajadores.
COLORES = {0: "#257de0", 1: "#f47230", 2: "#00b894"}
TINTA, TINTA_SECUNDARIA, REJILLA = "#191919", "#666666", "#e6e6e6"


def graficar(grupos: list[Grupo], carpeta: Path) -> list[Path]:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    plt.rcParams.update({
        "font.size": 10, "axes.edgecolor": TINTA_SECUNDARIA, "axes.labelcolor": TINTA,
        "xtick.color": TINTA_SECUNDARIA, "ytick.color": TINTA_SECUNDARIA,
        "axes.spines.top": False, "axes.spines.right": False,
    })
    tamanos = sorted({g.tamano for g in grupos})
    rutas = []

    # 1. Tiempo promedio con rango mínimo-máximo: un panel por N (escalas distintas).
    figura, ejes = plt.subplots(1, len(tamanos), figsize=(4.2 * len(tamanos), 3.8),
                                squeeze=False)
    for eje, tamano in zip(ejes[0], tamanos):
        propios = [g for g in grupos if g.tamano == tamano]
        x = range(len(propios))
        eje.bar(x, [g.promedio for g in propios], width=0.6,
                color=[COLORES.get(g.trabajadores, "#999999") for g in propios],
                edgecolor="white", linewidth=2, zorder=2)
        eje.errorbar(x, [g.promedio for g in propios],
                     yerr=[[g.promedio - g.minimo for g in propios],
                           [g.maximo - g.promedio for g in propios]],
                     fmt="none", ecolor=TINTA, elinewidth=1.2, capsize=5, zorder=3)
        for i, g in zip(x, propios):
            eje.annotate(f"{_coma(g.promedio, 2)} s", (i, g.maximo), xytext=(0, 4),
                         textcoords="offset points", ha="center", va="bottom",
                         color=TINTA, fontsize=9)
        eje.set_xticks(list(x), [g.etiqueta.replace(", ", ",\n") for g in propios])
        eje.set_title(f"N = {_coma(tamano, 0)} días", color=TINTA, fontsize=11)
        eje.set_ylabel("Tiempo (s)")
        eje.set_ylim(0, max(g.maximo for g in propios) * 1.18)
        eje.grid(axis="y", color=REJILLA, zorder=0)
    figura.suptitle("Tiempo de ejecución: promedio de 3 repeticiones (barra) y "
                    "mínimo–máximo (línea)", color=TINTA, fontsize=11)
    figura.tight_layout()
    rutas.append(carpeta / "tiempos.png")
    figura.savefig(rutas[-1], dpi=200, facecolor="white")
    plt.close(figura)

    # 2. Aceleramiento frente a trabajadores, con la referencia S = 1.
    paralelos = [g for g in grupos if g.aceleramiento is not None]
    if paralelos:
        figura, eje = plt.subplots(figsize=(5.6, 3.8))
        marcadores = ("o", "s", "^", "D")
        for indice, tamano in enumerate(tamanos):
            propios = sorted((g for g in paralelos if g.tamano == tamano),
                             key=lambda g: g.trabajadores)
            if not propios:
                continue
            xs = [g.trabajadores for g in propios]
            ys = [g.aceleramiento for g in propios]
            # Colores distintos de los de la otra figura, donde el verde es «2 trabajadores».
            color = ("#6a4ce2", "#ec4647")[indice % 2]
            eje.plot(xs, ys, color=color, linewidth=2, marker=marcadores[indice % 4],
                     markersize=8, markeredgecolor="white", markeredgewidth=2, zorder=3,
                     label=f"N = {_coma(tamano, 0)}")
            for x, y in zip(xs, ys):
                eje.annotate(_coma(y, 2), (x, y), xytext=(8, -3 if indice else 6),
                             textcoords="offset points", color=TINTA, fontsize=9)
        maximo = max(g.trabajadores for g in paralelos)
        eje.set_xticks(range(1, maximo + 1))
        eje.set_xlim(0.7, maximo + 0.5)
        eje.axhline(1, color=TINTA_SECUNDARIA, linewidth=1, linestyle="--", zorder=1)
        eje.annotate("S = 1 (igual al secuencial)", (maximo + 0.5, 1),
                     xytext=(-4, 4), textcoords="offset points", ha="right",
                     color=TINTA_SECUNDARIA, fontsize=8)
        eje.set_ylim(0, max(1.2, max(g.aceleramiento for g in paralelos) * 1.25))
        eje.set_xlabel("Procesos trabajadores (p)")
        eje.set_ylabel("Aceleramiento S = Ts / Tp")
        eje.set_title("Aceleramiento respecto del secuencial", color=TINTA, fontsize=11)
        eje.grid(axis="y", color=REJILLA, zorder=0)
        eje.legend(frameon=False, loc="lower right")
        figura.tight_layout()
        rutas.append(carpeta / "aceleramiento.png")
        figura.savefig(rutas[-1], dpi=200, facecolor="white")
        plt.close(figura)
    return rutas


def main(argv=None) -> None:
    analizador = argparse.ArgumentParser(description="Resumen de las mediciones")
    analizador.add_argument("--csv", type=Path, default=CSV_MEDICIONES)
    analizador.add_argument("--salida", type=Path, default=CARPETA)
    opciones = analizador.parse_args(argv)

    filas = leer_csv(opciones.csv)
    grupos = resumir(filas)
    completas = sum(f["estado"] == "completada" for f in filas)
    print(f"{len(filas)} corridas en el CSV, {completas} completadas.")
    escribir_csv(grupos, opciones.salida / "resumen.csv")
    (opciones.salida / "resumen.md").write_text(tabla_markdown(grupos), encoding="utf-8")
    print(tabla_markdown(grupos))
    try:
        for ruta in graficar(grupos, opciones.salida):
            print(f"Gráfica: {ruta}")
    except ImportError:
        print("matplotlib no está instalado: se omiten las gráficas.")


if __name__ == "__main__":
    main()
