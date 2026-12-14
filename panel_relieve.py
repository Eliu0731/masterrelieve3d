"""Panel interactivo (ipywidgets) para Colab: elegir la provincia y generar su mapa de relieve con curvas de nivel iluminadas (estilo Tanaka) en 3D o en 2D.

    import panel_relieve as pr
    pr.mostrar()

No hace falta ninguna cuenta: el relieve se descarga de Copernicus (o GEM-15 / Terrarium) y los límites son los del IGN (provincias.gpkg).
Blender usa siempre la GPU cuando la sesión la tiene; sin GPU, el 3D se detiene antes de instalar Blender salvo que se marque «Permitir CPU».
Fondo a elegir (blanco, crema, gris claro, arena, gris oscuro, azul noche, negro o un color propio); con fondo oscuro el texto pasa a claro."""
import os, subprocess, time, traceback

AQUI = os.path.dirname(os.path.abspath(__file__))
DEMS = {"Copernicus GLO-30 (30 m)": "cop30", "GEM-15 de Google (15 m, más detalle)": "gem15", "SRTM / Terrarium (~20 m)": "terrarium"}
# calidad -> (lado del mapa o de la textura en px, ancho del render 3D en px, muestras de Cycles)
CALIDAD_3D = {"borrador (1800 px, 16 muestras)": (4000, 1800, 16), "buena (3000 px, 32 muestras)": (6000, 3000, 32), "alta (3600 px, 40 muestras)": (7200, 3600, 40)}
CALIDAD_2D = {"pantalla (3000 px)": (3000, 0, 0), "buena (4000 px)": (4000, 0, 0), "impresión (6000 px)": (6000, 0, 0)}
INTERVALOS = [("automático (≈10 franjas)", "auto")] + [(f"cada {v} m", v) for v in (10, 20, 25, 50, 100, 200, 250, 500)]
FONDOS_PANEL = [("blanco", "blanco"), ("crema", "crema"), ("gris claro", "gris claro"), ("arena", "arena"),
                ("gris oscuro", "gris oscuro"), ("azul noche", "azul noche"), ("negro", "negro"), ("color propio…", "propio")]


def nombre_gpu():
    try:
        r = subprocess.run(["nvidia-smi", "--query-gpu=name", "--format=csv,noheader"], capture_output=True, text=True, timeout=10)
        return r.stdout.strip().splitlines()[0] if r.returncode == 0 and r.stdout.strip() else None
    except Exception: return None


COMO_PONER_GPU = "Entorno de ejecución → Cambiar tipo de entorno → Acelerador de hardware: GPU T4 → Guardar"
MSG_SIN_GPU = ("Esta sesión de Colab no tiene GPU y el mapa 3D usa Blender, que por CPU tarda muchísimo más. "
               f"Cambia a GPU: {COMO_PONER_GPU}, y vuelve a ejecutar desde la celda 1. "
               "Si de verdad quieres seguir por CPU, marca «Permitir CPU» en el panel y vuelve a generar. El tipo «2D rápido» no necesita GPU.")


def generar_una(provincia, tipo="3d", dem="cop30", calidad=None, intervalo="auto", azimut=315, paleta="dem_poster", curvas="milos", grosor=1.0,
                titulo=None, subtitulo=None, autor=None, fondo=None, progreso=None, blender=None, gpu=None, carpeta="salidas_relieve", trabajo="trabajo_relieve",
                pueblos=0, picos=0, montanas=0, rios=False, construida=False, carpeta_datos="datos_capas", forma="escalones", factor=1.0, phi=60, luz="sol"):
    """Genera UN mapa y devuelve [imagen, GeoTIFF del DEM, GeoPackage de curvas]. tipo: "3d" (Blender) o "2d" (rápido).
    gpu=None: Blender usa la GPU si la sesión la tiene."""
    import mapa_relieve as mr
    if gpu is None: gpu = bool(nombre_gpu())
    lado, ancho, muestras = (CALIDAD_3D.get(calidad, (4000, 1800, 16)) if tipo == "3d" else CALIDAD_2D.get(calidad, (4000, 0, 0)))
    return mr.generar(provincia, tipo, dem, intervalo=intervalo, azimut=azimut, paleta=paleta, curvas=curvas, grosor=grosor, titulo=titulo,
                      subtitulo=subtitulo, autor=autor, fondo=fondo, lado=lado, ancho=ancho or 1800, muestras=muestras or 16, gpu=gpu, blender=blender,
                      forma=forma, factor=factor, phi=phi, luz=luz, carpeta=carpeta, trabajo=trabajo, progreso=progreso, mostrar=False,
                      pueblos=pueblos, picos=picos, montanas=montanas, rios=rios, construida=construida, carpeta_datos=carpeta_datos)


def mostrar(carpeta="salidas_relieve"):
    import ipywidgets as W
    from IPython.display import display, Image as IPImage, clear_output
    import relieve as rl
    estado = dict(blender=None, gpu=nombre_gpu())
    est = {"description_width": "130px"}; ancho = W.Layout(width="460px")
    dd_prov = W.Dropdown(options=rl.provincias(), description="Provincia", layout=ancho, style=est)
    tb_tipo = W.ToggleButtons(options=[("3D (Blender)", "3d"), ("2D rápido", "2d")], description="Tipo", style={"description_width": "130px", "button_width": "150px"})
    dd_dem = W.Dropdown(options=list(DEMS.items()), value="cop30", description="Relieve (DEM)", layout=ancho, style=est)
    dd_cal = W.Dropdown(options=list(CALIDAD_3D), description="Calidad", layout=ancho, style=est)
    # curvas de Tanaka
    dd_int = W.Dropdown(options=INTERVALOS, value="auto", description="Intervalo", layout=ancho, style=est)
    sl_az = W.IntSlider(value=315, min=0, max=355, step=5, description="Luz desde (°)", layout=ancho, style=est)
    lbl_az = W.HTML("<span style='font:11px sans-serif;color:#777'>315 = noroeste, como Milos (0 norte, 90 este, 180 sur, 270 oeste)</span>")
    dd_pal = W.Dropdown(options=[(v, k) for k, v in rl.NOMBRES_PALETA.items()], value="dem_poster", description="Paleta", layout=ancho, style=est)
    dd_cur = W.Dropdown(options=[("Claro y oscuro de la paleta (Milos)", "milos"), ("Blanco y negro (Tanaka clásico)", "bn"), ("Sin curvas", "no")],
                        value="milos", description="Curvas", layout=ancho, style=est)
    sl_gro = W.FloatSlider(value=1.0, min=0.25, max=3.0, step=0.25, description="Grosor", readout_format=".2f", layout=ancho, style=est)
    caja_tanaka = W.VBox([W.HTML("<b style='font:13px sans-serif'>Curvas iluminadas (Tanaka)</b>"), dd_int, sl_az, lbl_az, dd_pal, dd_cur, sl_gro])
    # solo 3D
    dd_forma = W.Dropdown(options=[("Escalones por franja (como Milos)", "escalones"), ("Relieve continuo", "continuo")], value="escalones",
                          description="Forma del 3D", layout=ancho, style=est)
    sl_fac = W.FloatSlider(value=1.0, min=0.25, max=3.0, step=0.25, description="Exageración", readout_format=".2f", layout=ancho, style=est)
    sl_phi = W.IntSlider(value=60, min=30, max=90, step=5, description="Cámara (°)", layout=ancho, style=est)
    dd_luz = W.Dropdown(options=[("Sol desde el mismo lado que las curvas", "sol"), ("HDRI «Venice Sunrise» de Poly Haven (como Milos)", "hdri")],
                        value="sol", description="Luz del 3D", layout=ancho, style=est)
    caja_3d = W.VBox([W.HTML("<b style='font:13px sans-serif'>3D</b>"), dd_forma, sl_fac, sl_phi, dd_luz])
    # textos y fondo
    dd_fondo = W.Dropdown(options=FONDOS_PANEL, value="blanco", description="Fondo", layout=ancho, style=est)
    cp_fondo = W.ColorPicker(value="#f5f0e4", description="Color propio", concise=False, layout=W.Layout(width="300px", display="none"), style=est)
    dd_fondo.observe(lambda _: setattr(cp_fondo.layout, "display", "" if dd_fondo.value == "propio" else "none"), names="value")
    t_tit = W.Text(value="", description="Título", placeholder="vacío = «<Provincia>: modelo digital de elevación»", layout=ancho, style=est)
    t_sub = W.Text(value="", description="Subtítulo", placeholder="vacío = «Curvas de nivel iluminadas cada … m»", layout=ancho, style=est)
    t_aut = W.Text(value="", description="Elaboración", placeholder=f"vacío = {rl.AUTOR}", layout=ancho, style=est)
    # capas
    cb_pueblos = W.Checkbox(value=False, description="Pueblos", indent=False); cb_picos = W.Checkbox(value=False, description="Picos", indent=False)
    cb_mont = W.Checkbox(value=False, description="Montañas", indent=False); cb_rios = W.Checkbox(value=False, description="Ríos", indent=False)
    cb_cons = W.Checkbox(value=False, description="Huella construida", indent=False)
    n_pue = W.BoundedIntText(value=6, min=1, max=20, description="cuántos", layout=W.Layout(width="150px"), style={"description_width": "60px"})
    n_pic = W.BoundedIntText(value=4, min=1, max=15, description="cuántos", layout=W.Layout(width="150px"), style={"description_width": "60px"})
    capas_lbl = W.HTML("<span style='font:12px sans-serif;color:#555'>Capas opcionales, en 2D y en 3D (GeoNames / OpenStreetMap / Overture Maps; "
                       "se descargan una vez por provincia y se añaden a los créditos):</span>")
    capas_caja = W.VBox([capas_lbl, W.HBox([cb_pueblos, n_pue, cb_picos, n_pic]), W.HBox([cb_mont, cb_rios, cb_cons])])
    cb_cpu = W.Checkbox(value=False, description="Permitir CPU (mucho más lento)", indent=False)
    cb_desc = W.Checkbox(value=True, description="Descargar al terminar", indent=False)
    # sin casilla de GPU: Blender usa siempre la GPU cuando la sesión la tiene; esto solo informa
    html_gpu = W.HTML(f"<span style='font:12px sans-serif;color:#2a7'><b>GPU detectada: {estado['gpu']}</b>. Blender la usará.</span>" if estado["gpu"] else
                      "<span style='font:12px sans-serif;color:#b00'><b>Sin GPU en esta sesión.</b> El 3D se detendrá antes de empezar. "
                      f"Para usar la GPU: {COMO_PONER_GPU}, y vuelve a ejecutar desde la celda 1. Para seguir por CPU a propósito, marca «Permitir CPU».</span>")
    b_gen = W.Button(description="Generar mapa", button_style="primary", icon="map", layout=W.Layout(width="200px"))
    barra = W.FloatProgress(value=0, min=0, max=1, description="Progreso", bar_style="info", layout=W.Layout(width="540px"), style=est)
    etq = W.HTML("<span style='font:12px sans-serif;color:#555'>En espera</span>")
    out = W.Output()
    hist = W.Dropdown(options=[], description="Ya generados", layout=W.Layout(width="540px"), style=est)
    b_redesc = W.Button(description="Descargar", icon="download", layout=W.Layout(width="130px"))

    def prog(f, t=""):
        barra.value = max(0.0, min(1.0, f)); etq.value = f"<span style='font:12px sans-serif;color:#333'><b>{int(barra.value * 100)} %</b> · {t}</span>"

    def cambia_tipo(_):
        es3d = tb_tipo.value == "3d"
        dd_cal.options = list(CALIDAD_3D if es3d else CALIDAD_2D)
        dd_cal.value = "borrador (1800 px, 16 muestras)" if es3d else "buena (4000 px)"
        html_gpu.layout.display = "" if es3d else "none"
        caja_3d.layout.display = "" if es3d else "none"
        cb_cpu.layout.display = "" if es3d and not estado["gpu"] else "none"
    tb_tipo.observe(cambia_tipo, names="value"); cambia_tipo(None)

    def descargar(arch):
        try:
            from google.colab import files
            for a in arch:
                if os.path.exists(a): files.download(a)
        except ImportError: print("(fuera de Colab: los archivos quedan en", os.path.abspath(carpeta), ")")

    def refrescar_hist():
        hist.options = sorted(f for f in os.listdir(carpeta) if f.endswith(".jpg") and not f.startswith("_")) if os.path.isdir(carpeta) else []

    def generar(_):
        b_gen.disabled = True; barra.bar_style = "info"; prog(0.0, "Iniciando…")
        with out:
            clear_output(); prov, tipo, t0 = dd_prov.value, tb_tipo.value, time.time()
            if tipo == "3d" and not estado["gpu"] and not cb_cpu.value:          # se detiene antes de instalar Blender
                barra.bar_style = "warning"; barra.value = 0
                etq.value = "<span style='font:12px sans-serif;color:#b00'><b>Detenido: no hay GPU.</b> Cambia a GPU T4, marca «Permitir CPU» o usa «2D rápido».</span>"
                print(MSG_SIN_GPU); b_gen.disabled = False; return
            try:
                if tipo == "3d" and estado.get("blender") is None:
                    import mapa_relieve as mr
                    prog(0.01, "Instalando Blender (una sola vez por sesión, ≈1 min)…")
                    print("Instalando Blender (una sola vez por sesión, ≈1 min)…"); estado["blender"] = mr.instalar_blender()
                print(f"Generando mapa {'3D' if tipo == '3d' else '2D'} de {dd_prov.label}…")
                fondo = cp_fondo.value if dd_fondo.value == "propio" else dd_fondo.value
                arch = generar_una(prov, tipo, dd_dem.value, dd_cal.value, dd_int.value, sl_az.value, dd_pal.value, dd_cur.value, sl_gro.value,
                                   t_tit.value.strip() or None, t_sub.value.strip() or None, t_aut.value.strip() or None, fondo,
                                   progreso=prog, blender=estado["blender"], gpu=bool(estado["gpu"]), carpeta=carpeta,
                                   pueblos=(n_pue.value if cb_pueblos.value else 0), picos=(n_pic.value if cb_picos.value else 0),
                                   montanas=(3 if cb_mont.value else 0), rios=cb_rios.value, construida=cb_cons.value,
                                   forma=dd_forma.value, factor=sl_fac.value, phi=sl_phi.value, luz=dd_luz.value)
                from PIL import Image
                Image.MAX_IMAGE_PIXELS = None
                im = Image.open(arch[0]); im.thumbnail((1300, 1300)); vp = os.path.join(carpeta, "_vista.jpg"); im.convert("RGB").save(vp, quality=90); display(IPImage(vp))
                print(f"Listo en {(time.time() - t0) / 60:.1f} min: {', '.join(os.path.basename(a) for a in arch)}")
                refrescar_hist(); barra.bar_style = "success"; prog(1.0, f"Listo en {(time.time() - t0) / 60:.1f} min")
                if cb_desc.value: descargar(arch)
            except BaseException as e:
                if isinstance(e, KeyboardInterrupt): raise
                barra.bar_style = "danger"; etq.value = "<span style='font:12px sans-serif;color:#b00'>Falló (ver detalle abajo)</span>"
                print("Falló:", str(e)[:600] if isinstance(e, SystemExit) else repr(e)[:400])
                if not isinstance(e, SystemExit): traceback.print_exc()
        b_gen.disabled = False
    b_gen.on_click(generar)

    def redescargar(_):
        with out:
            if hist.value:
                base = os.path.splitext(os.path.join(carpeta, hist.value))[0]
                descargar([os.path.join(carpeta, hist.value), base + "_dem.tif", base + "_curvas.gpkg"])
    b_redesc.on_click(redescargar); refrescar_hist()
    panel = W.VBox([W.HTML("<h3>Mapas de relieve con curvas iluminadas (estilo Tanaka)</h3><div style='font:12px sans-serif;color:#555'>Elige la provincia, "
                           "el tipo de mapa, las curvas y las capas que quieras, y pulsa <b>Generar mapa</b>. Cada mapa trae también el DEM recortado en GeoTIFF y "
                           "las curvas de nivel en GeoPackage. Puedes repetir con otra provincia las veces que quieras.</div>"),
                    dd_prov, tb_tipo, dd_dem, dd_cal, caja_tanaka, caja_3d, dd_fondo, cp_fondo, t_tit, t_sub, t_aut, capas_caja, html_gpu,
                    W.HBox([cb_cpu, cb_desc]), b_gen, barra, etq, out, W.HBox([hist, b_redesc])])
    display(panel)
    return dict(provincia=dd_prov, tipo=tb_tipo, generar=generar, panel=panel,
                tanaka=dict(intervalo=dd_int, azimut=sl_az, paleta=dd_pal, curvas=dd_cur, grosor=sl_gro),
                estilo=dict(forma=dd_forma, exageracion=sl_fac, camara=sl_phi, luz=dd_luz, fondo=dd_fondo, color_propio=cp_fondo),
                textos=dict(titulo=t_tit, subtitulo=t_sub, autor=t_aut), calidad=dd_cal, dem=dd_dem,
                capas=dict(pueblos=cb_pueblos, n_pueblos=n_pue, picos=cb_picos, n_picos=n_pic, montanas=cb_mont, rios=cb_rios, construida=cb_cons))
