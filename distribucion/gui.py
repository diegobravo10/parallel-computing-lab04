"""Interfaz gráfica en Tkinter.

    python -m distribucion.gui                  # uso normal
    python -m distribucion.gui --experimentos   # las 18 mediciones y cierra

La ventana vive en el proceso principal y es lo único que toca widgets. No sabe
de procesos ni de colas: llama a Ejecucion.avanzar() con after(), que hace un
trabajo corto y regresa, así que el bucle gráfico nunca queda bloqueado.
"""

import argparse
import sys
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, font, messagebox, ttk

from .configuracion import ErrorConfiguracion, ParametrosEjecucion, cargar_caso
from .coordinador import EjecucionMultiproceso
from .ejecucion import EjecucionSecuencial
from .experimentos import (CSV_MEDICIONES, RegistroCSV, describir_entorno, fila,
                           guardar_entorno, plan_experimentos)
from .presentacion import (NO_APLICA, ComparadorTiempos, clave_configuracion, decimal,
                           describir_configuracion, entero, filas_resultado, segundos)
from .resultados import Estado

JSON_INICIAL = Path(__file__).resolve().parent.parent / "caso_distribucion.json"
MODOS = {clase.modo: clase for clase in (EjecucionSecuencial, EjecucionMultiproceso)}

# (atributo de ParametrosEjecucion, etiqueta)
CAMPOS = (
    ("dias", "Días (N, entero ≥ 1)"),
    ("semilla", "Semilla (entero ≥ 0)"),
    ("trabajadores", "Trabajadores (entero ≥ 1)"),
    ("tamano_lote", "Tamaño de lote (entero ≥ 1)"),
    ("probabilidad_incidente", "Probabilidad de incidente (0 a 1)"),
    ("demora_incidente", "Demora por incidente (min, entero ≥ 0)"),
)
# Pausa entre corridas de los experimentos, fuera del tiempo medido: deja que
# el sistema termine de liberar los procesos de la corrida anterior.
PAUSA_ENTRE_CORRIDAS_MS = 1000


class Aplicacion:
    """Ventana principal: entradas, controles, seguimiento y resultados."""

    def __init__(self, raiz: tk.Tk, ruta_caso=JSON_INICIAL, interactiva: bool = True):
        self.raiz = raiz
        self.ruta_caso = Path(ruta_caso)
        # Con interactiva=False los avisos no abren diálogos (pruebas y
        # experimentos desatendidos); siempre quedan en self.avisos.
        self.interactiva = interactiva
        self.avisos: list[tuple[str, str]] = []
        self.imprimir_avisos = True    # sin diálogos, se escriben en la terminal
        self.comparador = ComparadorTiempos()
        self.ejecucion = None
        self.ultimo_resultado = None
        self._caso = None
        self._id_pendiente = None      # único after() programado a la vez
        self._cerrando = False
        # Experimentos
        self._pendientes = []
        self._corrida = None
        self._registro = None
        self._total_experimentos = 0
        self._salir_al_terminar = False

        self._construir()
        self._mostrar_valores_iniciales()
        raiz.protocol("WM_DELETE_WINDOW", self.cerrar)

    # --- Construcción -------------------------------------------------------

    def _construir(self) -> None:
        raiz = self.raiz
        raiz.title("Simulación de distribución urbana con multiprocessing")
        # Con escalado de pantalla (DPI) los tamaños fijos se agrandan en proporción.
        self._escala = max(1.0, raiz.winfo_fpixels("1i") / 96)
        alto_linea = font.nametofont("TkDefaultFont").metrics("linespace")
        ttk.Style(raiz).configure("Treeview", rowheight=round(alto_linea * 1.35))
        raiz.minsize(self._px(1000), self._px(660))
        raiz.columnconfigure(0, weight=1)
        raiz.rowconfigure(0, weight=1)

        marco = ttk.Frame(raiz, padding=10)
        marco.grid(sticky="nsew")
        marco.columnconfigure(1, weight=1)
        marco.rowconfigure(1, weight=1)

        izquierda = ttk.Frame(marco)
        izquierda.grid(row=0, column=0, rowspan=2, sticky="nsw", padx=(0, 10))

        # Caso
        caja_caso = ttk.LabelFrame(izquierda, text="Caso (JSON)", padding=8)
        caja_caso.grid(sticky="ew")
        self.var_ruta = tk.StringVar(value=f"Archivo: {self.ruta_caso.name}")
        ttk.Label(caja_caso, textvariable=self.var_ruta).grid(
            row=0, column=0, columnspan=2, sticky="w")
        self.var_estado_caso = tk.StringVar()
        ttk.Label(caja_caso, textvariable=self.var_estado_caso,
                  wraplength=self._px(220)).grid(
            row=1, column=0, sticky="w", pady=(4, 0))
        self.boton_abrir = ttk.Button(caja_caso, text="Abrir…", command=self._elegir_caso)
        self.boton_abrir.grid(row=1, column=1, sticky="e", pady=(4, 0))

        # Parámetros
        caja_param = ttk.LabelFrame(izquierda, text="Parámetros", padding=8)
        caja_param.grid(sticky="ew", pady=(10, 0))
        self.variables: dict[str, tk.StringVar] = {}
        self.entradas: dict[str, ttk.Entry] = {}
        for fila_, (nombre, etiqueta) in enumerate(CAMPOS):
            ttk.Label(caja_param, text=etiqueta).grid(row=fila_, column=0, sticky="w", pady=2)
            variable = tk.StringVar()
            entrada = ttk.Entry(caja_param, textvariable=variable, width=12)
            entrada.grid(row=fila_, column=1, sticky="e", padx=(8, 0), pady=2)
            self.variables[nombre] = variable
            self.entradas[nombre] = entrada
        ttk.Label(caja_param, text="En modo secuencial, «Trabajadores» no aplica.",
                  foreground="gray30").grid(row=len(CAMPOS), column=0, columnspan=2,
                                             sticky="w", pady=(4, 0))

        # Controles
        caja_ctrl = ttk.LabelFrame(izquierda, text="Ejecución", padding=8)
        caja_ctrl.grid(sticky="ew", pady=(10, 0))
        caja_ctrl.columnconfigure(0, weight=1)
        self.boton_secuencial = ttk.Button(
            caja_ctrl, text="Ejecutar secuencial",
            command=lambda: self.ejecutar(EjecucionSecuencial.modo))
        self.boton_multiproceso = ttk.Button(
            caja_ctrl, text="Ejecutar multiproceso",
            command=lambda: self.ejecutar(EjecucionMultiproceso.modo))
        self.boton_cancelar = ttk.Button(caja_ctrl, text="Cancelar", command=self.cancelar,
                                         state="disabled")
        self.boton_experimentos = ttk.Button(
            caja_ctrl, text="Ejecutar los 18 experimentos",
            command=self.ejecutar_experimentos)
        for boton in (self.boton_secuencial, self.boton_multiproceso, self.boton_cancelar):
            boton.grid(sticky="ew", pady=2)
        ttk.Separator(caja_ctrl).grid(sticky="ew", pady=6)
        self.boton_experimentos.grid(sticky="ew", pady=2)

        # Seguimiento
        caja_seg = ttk.LabelFrame(marco, text="Seguimiento", padding=8)
        caja_seg.grid(row=0, column=1, sticky="ew")
        caja_seg.columnconfigure(0, weight=1)
        self.barra = ttk.Progressbar(caja_seg, maximum=100)
        self.barra.grid(sticky="ew")
        self.var_estado = tk.StringVar(value="Estado: sin ejecutar")
        self.var_modo = tk.StringVar(value="Modo: —")
        self.var_trabajadores = tk.StringVar(value="Trabajadores: —")
        self.var_dias = tk.StringVar(value="Días completados: —")
        self.var_experimento = tk.StringVar()
        for variable in (self.var_estado, self.var_modo, self.var_trabajadores,
                         self.var_dias, self.var_experimento):
            ttk.Label(caja_seg, textvariable=variable).grid(sticky="w", pady=1)

        # Pestañas de resultados
        pestanas = self.pestanas = ttk.Notebook(marco)
        pestanas.grid(row=1, column=1, sticky="nsew", pady=(10, 0))

        self.tabla_resultado = self._tabla(
            pestanas, "Resultados", (("indicador", "Indicador", 280),
                                     ("valor", "Valor", 420)))

        marco_comp = ttk.Frame(pestanas, padding=6)
        marco_comp.columnconfigure(0, weight=1)
        marco_comp.rowconfigure(1, weight=1)
        self.var_config_comparada = tk.StringVar(
            value="Todavía no hay ejecuciones completadas.")
        ttk.Label(marco_comp, textvariable=self.var_config_comparada,
                  wraplength=self._px(700)).grid(
            sticky="w")
        self.tabla_comparacion = self._tabla(
            marco_comp, None, (("modo", "Ejecución", 220), ("tiempo", "Tiempo", 80),
                               ("rendimiento", "Días/s", 90), ("s", "S = Ts/Tp", 90),
                               ("e", "E = S/p", 70), ("iguales", "Mismos resultados", 130)))
        ttk.Label(marco_comp, wraplength=self._px(700), foreground="gray30", text=(
            "Solo se comparan ejecuciones completadas con igual N, semilla, lote, "
            "probabilidad y demora; se conserva la última de cada modo. «Mismos "
            "resultados» compara los acumuladores enteros con los del secuencial.")).grid(
            sticky="w", pady=(6, 0))
        pestanas.add(marco_comp, text="Comparación de tiempos")

        self.tabla_historial = self._tabla(
            pestanas, "Historial", (("n", "#", 40), ("modo", "Modo", 100),
                                    ("trab", "Trab.", 50), ("dias", "N", 80),
                                    ("estado", "Estado", 90), ("completados", "Completados", 90),
                                    ("tiempo", "Tiempo", 90), ("jornadas", "Jornadas punt.", 100)))

    def _px(self, pixeles: int) -> int:
        return round(pixeles * self._escala)

    def _tabla(self, padre, titulo, columnas) -> ttk.Treeview:
        marco = ttk.Frame(padre, padding=6 if titulo else 0)
        marco.columnconfigure(0, weight=1)
        marco.rowconfigure(0, weight=1)
        tabla = ttk.Treeview(marco, columns=[c[0] for c in columnas], show="headings")
        for nombre, encabezado, ancho in columnas:
            tabla.heading(nombre, text=encabezado, anchor="w")
            tabla.column(nombre, width=self._px(ancho), anchor="w", stretch=True)
        tabla.grid(row=0, column=0, sticky="nsew")
        barra = ttk.Scrollbar(marco, orient="vertical", command=tabla.yview)
        barra.grid(row=0, column=1, sticky="ns")
        tabla.configure(yscrollcommand=barra.set)
        if titulo:
            padre.add(marco, text=titulo)
        else:
            marco.grid(row=1, column=0, sticky="nsew")
        return tabla

    # --- Caso y parámetros ----------------------------------------------------

    def _mostrar_valores_iniciales(self) -> None:
        try:
            caso, parametros = cargar_caso(self.ruta_caso)
        except ErrorConfiguracion as error:
            self.var_estado_caso.set("No se pudo cargar el caso.")
            self._avisar("Archivo del caso", str(error))
            return
        self._mostrar_parametros(parametros)
        self._describir_caso(caso)

    def _describir_caso(self, caso) -> None:
        self.var_estado_caso.set(
            f"Válido: {len(caso.rutas)} rutas, {caso.entregas_por_jornada} entregas por "
            "jornada.")

    def _elegir_caso(self) -> None:
        ruta = filedialog.askopenfilename(
            parent=self.raiz, title="Abrir caso de distribución",
            filetypes=(("JSON", "*.json"), ("Todos", "*.*")))
        if ruta:
            self.ruta_caso = Path(ruta)
            self.var_ruta.set(f"Archivo: {self.ruta_caso.name}")
            self._mostrar_valores_iniciales()

    def _mostrar_parametros(self, parametros: ParametrosEjecucion) -> None:
        for nombre, variable in self.variables.items():
            variable.set(str(getattr(parametros, nombre)))

    def leer_parametros(self, modo: str) -> ParametrosEjecucion:
        textos = {nombre: variable.get() for nombre, variable in self.variables.items()}
        if modo == EjecucionSecuencial.modo:
            textos["trabajadores"] = "1"  # no aplica: no se valida lo que diga el campo
        return ParametrosEjecucion.desde_textos(**textos)

    # --- Ejecución ----------------------------------------------------------

    @property
    def ocupada(self) -> bool:
        return (self.ejecucion is not None and not self.ejecucion.terminada) \
            or bool(self._pendientes) or self._corrida is not None

    def ejecutar(self, modo: str, parametros: ParametrosEjecucion | None = None) -> bool:
        """Valida y lanza una ejecución. False si no se pudo iniciar."""
        if self._cerrando or (self.ejecucion is not None and not self.ejecucion.terminada):
            return False  # impide ejecuciones superpuestas
        # El JSON se vuelve a leer y validar antes de cada ejecución, fuera del
        # tiempo medido: así se detecta un archivo borrado o modificado.
        try:
            caso, _ = cargar_caso(self.ruta_caso)
            if parametros is None:
                parametros = self.leer_parametros(modo)
        except ErrorConfiguracion as error:
            self.var_estado_caso.set("Revise el caso o los parámetros.")
            self._avisar("No se puede iniciar", str(error))
            return False
        self._describir_caso(caso)

        self._caso = caso
        self.ejecucion = MODOS[modo](caso, parametros)
        self._bloquear(True)
        self.var_modo.set(f"Modo: {modo}")
        self.barra["value"] = 0
        self.ejecucion.iniciar()  # aquí empieza el tiempo medido
        self._actualizar_seguimiento()
        self._programar(0, self._ciclo)
        return True

    def cancelar(self) -> None:
        self._pendientes = []  # también detiene una serie de experimentos
        if self.ejecucion is not None and not self.ejecucion.terminada:
            self.ejecucion.cancelar()
            self._actualizar_seguimiento()
        elif self._corrida is not None:  # en la pausa entre dos corridas
            self._cancelar_programado()
            self._fin_experimentos("Experimentos cancelados entre corridas.")

    def _ciclo(self) -> None:
        self._id_pendiente = None
        ejecucion = self.ejecucion
        try:
            ejecucion.avanzar()
        except Exception as error:  # no debería ocurrir: el núcleo informa por estado
            self._avisar("Error interno", f"{type(error).__name__}: {error}")
            self._pendientes, self._corrida = [], None
            self._bloquear(False)
            return
        self._actualizar_seguimiento()
        if ejecucion.terminada:
            self._al_terminar(ejecucion.resultado())
        else:
            # Redibuja también cuando la espera es 0 (secuencial).
            self.raiz.update_idletasks()
            self._programar(ejecucion.intervalo_ms, self._ciclo)

    def _actualizar_seguimiento(self) -> None:
        ejecucion = self.ejecucion
        p = ejecucion.parametros
        self.barra["value"] = 100 * ejecucion.progreso
        self.var_estado.set(f"Estado: {ejecucion.estado.value}")
        if ejecucion.modo == EjecucionSecuencial.modo:
            self.var_trabajadores.set(f"Trabajadores: {NO_APLICA}")
        else:
            pids = ", ".join(str(pid) for pid in ejecucion.pids)
            self.var_trabajadores.set(
                f"Trabajadores: {p.trabajadores}" + (f" (PID {pids})" if pids else ""))
        self.var_dias.set(
            f"Días completados: {entero(ejecucion.dias_completados)} de {entero(p.dias)} "
            f"({decimal(100 * ejecucion.progreso, 1)} %)")

    def _al_terminar(self, resultado) -> None:
        self.ultimo_resultado = resultado
        meta = self._caso.meta_jornadas_puntuales
        self._llenar(self.tabla_resultado, filas_resultado(resultado, meta))
        self._agregar_historial(resultado)
        self.comparador.registrar(resultado, self._caso)
        self._mostrar_comparacion(clave_configuracion(resultado.parametros, self._caso))

        if resultado.estado is Estado.FALLIDA:
            self._avisar("La ejecución falló", resultado.error or "Causa desconocida.")

        if self._corrida is not None:
            self._registro.agregar(fila(resultado, self._corrida.repeticion))
            if resultado.estado is not Estado.COMPLETADA:
                self._fin_experimentos(
                    f"Experimentos detenidos: la corrida «{self._corrida}» terminó "
                    f"{resultado.estado.value}. El CSV tiene solo las corridas hechas.")
            elif self._pendientes:
                self._programar(PAUSA_ENTRE_CORRIDAS_MS, self._siguiente_experimento)
            else:
                self._fin_experimentos(
                    f"Se completaron las {self._total_experimentos} corridas. "
                    f"Mediciones en {self._registro.ruta}.", error=False)
            return
        self._bloquear(False)

    # --- Experimentos (sección 8) ----------------------------------------------

    def ejecutar_experimentos(self, plan=None, ruta_csv=CSV_MEDICIONES,
                              confirmar: bool = True,
                              salir_al_terminar: bool = False) -> bool:
        if self.ocupada or self._cerrando:
            return False
        if not _es_caso_original(self.ruta_caso):
            self._avisar("Experimentos", (
                f"El caso cargado es «{self.ruta_caso.name}». Los 18 experimentos "
                f"oficiales deben realizarse con el caso original "
                f"«{JSON_INICIAL.name}» (sección 8 de la guía).\n\n"
                "Abra el caso original y vuelva a intentarlo."))
            if salir_al_terminar:
                self.cerrar()
            return False
        try:
            _, base = cargar_caso(self.ruta_caso)
        except ErrorConfiguracion as error:
            self._avisar("No se puede iniciar", str(error))
            return False
        plan = list(plan_experimentos() if plan is None else plan)
        if confirmar and self.interactiva and not messagebox.askokcancel(
                "Experimentos", parent=self.raiz, message=(
                    f"Se ejecutarán {len(plan)} corridas, una tras otra, con semilla "
                    "2026, lote 100, probabilidad 0,10 y demora 20.\n\n"
                    f"Se reemplazará {ruta_csv}.\n\nCierre los programas pesados y "
                    "mantenga el equipo conectado a la corriente.")):
            return False
        self._registro = RegistroCSV(ruta_csv)
        self._registro.iniciar()
        guardar_entorno(describir_entorno(self.raiz.tk.call("info", "patchlevel")),
                        Path(ruta_csv).parent / "entorno.json")
        self._base = base
        self._pendientes = plan
        self._total_experimentos = len(plan)
        self._salir_al_terminar = salir_al_terminar
        self._siguiente_experimento()
        return True

    def _siguiente_experimento(self) -> None:
        self._id_pendiente = None
        self._corrida = self._pendientes.pop(0)
        numero = self._total_experimentos - len(self._pendientes)
        self.var_experimento.set(
            f"Experimento {numero} de {self._total_experimentos}: {self._corrida}")
        parametros = self._corrida.parametros(self._base)
        self._mostrar_parametros(parametros)
        if not self.ejecutar(self._corrida.modo, parametros):
            self._fin_experimentos("No se pudo iniciar una corrida de los experimentos.")

    def _fin_experimentos(self, mensaje: str, error: bool = True) -> None:
        self._pendientes, self._corrida = [], None
        self.var_experimento.set(mensaje)
        self._bloquear(False)
        self._avisar("Experimentos", mensaje, error=error)
        if self._salir_al_terminar:
            self.cerrar()

    # --- Cierre ---------------------------------------------------------------

    def cerrar(self) -> None:
        """Cierre de la ventana: cancela, espera a los trabajadores y libera todo."""
        if self._cerrando:
            return
        self._cerrando = True
        self._pendientes = []
        self._cancelar_programado()
        if self.ejecucion is not None and not self.ejecucion.terminada:
            self.var_estado.set("Estado: cerrando, esperando a los trabajadores…")
            self.raiz.update_idletasks()
            self.ejecucion.cerrar()  # cancela y espera el cierre ordenado
        self.raiz.destroy()

    # --- Utilidades -----------------------------------------------------------

    def _programar(self, milisegundos: int, funcion) -> None:
        self._id_pendiente = self.raiz.after(milisegundos, funcion)

    def _cancelar_programado(self) -> None:
        if self._id_pendiente is not None:
            self.raiz.after_cancel(self._id_pendiente)
            self._id_pendiente = None

    def _bloquear(self, ocupada: bool) -> None:
        normal, inactivo = ("disabled", "normal") if ocupada else ("normal", "disabled")
        for entrada in self.entradas.values():
            entrada.configure(state=normal)
        for boton in (self.boton_secuencial, self.boton_multiproceso,
                      self.boton_experimentos, self.boton_abrir):
            boton.configure(state=normal)
        self.boton_cancelar.configure(state=inactivo)

    def _llenar(self, tabla: ttk.Treeview, filas) -> None:
        tabla.delete(*tabla.get_children())
        for valores in filas:
            tabla.insert("", "end", values=valores)

    def _agregar_historial(self, resultado) -> None:
        numero = len(self.tabla_historial.get_children()) + 1
        secuencial = resultado.modo == EjecucionSecuencial.modo
        jornadas = ("sin datos" if resultado.indicadores is None
                    else f"{decimal(resultado.indicadores.porcentaje_jornadas_puntuales)} %")
        self.tabla_historial.insert("", 0, values=(
            numero, resultado.modo, "—" if secuencial else resultado.parametros.trabajadores,
            entero(resultado.parametros.dias), resultado.estado.value,
            entero(resultado.total.dias), segundos(resultado.segundos), jornadas))

    def _mostrar_comparacion(self, clave: tuple) -> None:
        filas = self.comparador.filas(clave)
        self.var_config_comparada.set(
            f"Configuración: {describir_configuracion(clave)}." if filas else
            f"Configuración: {describir_configuracion(clave)}. Sin ejecuciones "
            "completadas con estos parámetros.")
        guion = "—"
        self._llenar(self.tabla_comparacion, [(
            f.etiqueta, segundos(f.segundos), entero(round(f.rendimiento)),
            guion if f.aceleramiento is None else decimal(f.aceleramiento, 3),
            guion if f.eficiencia is None else decimal(f.eficiencia, 3),
            guion if f.mismos_resultados is None or f.trabajadores == 0
            else ("sí" if f.mismos_resultados else "NO"))
            for f in filas])

    def _avisar(self, titulo: str, mensaje: str, error: bool = True) -> None:
        self.avisos.append((titulo, mensaje))
        if self.interactiva:
            mostrar = messagebox.showerror if error else messagebox.showinfo
            mostrar(titulo, mensaje, parent=self.raiz)
        elif self.imprimir_avisos:
            print(f"{titulo}: {mensaje}", file=sys.stderr if error else sys.stdout)


def _es_caso_original(ruta) -> bool:
    try:
        return Path(ruta).resolve().samefile(JSON_INICIAL)
    except OSError:
        return False


def main(argv=None) -> None:
    analizador = argparse.ArgumentParser(description="GUI de la simulación de distribución")
    analizador.add_argument("--caso", type=Path, default=JSON_INICIAL)
    analizador.add_argument("--experimentos", action="store_true",
                            help="ejecuta las 18 mediciones y cierra la ventana")
    analizador.add_argument("--csv", type=Path, default=CSV_MEDICIONES)
    opciones = analizador.parse_args(argv)

    if sys.platform == "win32":
        try:  # texto nítido con escalado de pantalla
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except (AttributeError, OSError):
            pass

    raiz = tk.Tk()
    aplicacion = Aplicacion(raiz, opciones.caso, interactiva=not opciones.experimentos)
    if opciones.experimentos:
        raiz.after(500, lambda: aplicacion.ejecutar_experimentos(
            ruta_csv=opciones.csv, confirmar=False, salir_al_terminar=True))
    raiz.mainloop()


# Obligatorio con spawn: los trabajadores importan este módulo y no deben abrir
# otra ventana.
if __name__ == "__main__":
    main()
