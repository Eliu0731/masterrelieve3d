"""Mapas de relieve con curvas de nivel iluminadas (estilo Tanaka) por provincia de RD, en 2D y en 3D con Blender.

    import mapa_relieve as mr
    mr.generar("La Vega", tipo="2d")                                                     # franjas + curvas iluminadas, en segundos
    mr.generar("La Vega", tipo="3d", blender=mr.instalar_blender(), gpu=True)            # el mismo mapa extruido en escalones, con Blender/Cycles

Réplica en Python de tanaka-elevation-maps de Milos Popovic (R: metR::geom_contour_tanaka + rayshader::plot_gg):
paleta dem_poster, cortes cada «intervalo» desde floor(min/50)*50, luz del noroeste (sun.angle = 45), grosor 0.01–0.3, cámara a 60°.
La composición también sigue la suya: título centrado arriba, leyenda «Elevación» a la derecha, norte y escala abajo a la izquierda y
créditos abajo a la derecha. Encima del mapa se pueden poner pueblos, picos, montañas, ríos y la huella construida (capas.py, capas_geo.py).
Junto a cada mapa se escriben el GeoTIFF del DEM recortado a la provincia y las curvas de nivel en GeoPackage.
"""
import json, math, os, shutil, subprocess, sys, tarfile
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy import ndimage as ndi
Image.MAX_IMAGE_PIXELS = None
AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)
import relieve as rl
import tanaka as tk
import capas as cc

BLENDER_URL = "https://download.blender.org/release/Blender4.2/blender-4.2.3-linux-x64.tar.xz"
FUENTES = {"Regular": "FiraSans-Regular.ttf", "Medium": "FiraSans-Medium.ttf", "Light": "FiraSans-Light.ttf"}
# HDRI del código de Milos: «Venice Sunrise» de Poly Haven (CC0), girado 90°
HDRI_URL = "https://dl.polyhaven.org/file/ph-assets/HDRIs/hdr/2k/venice_sunrise_2k.hdr"
# Fondos a elegir (como en uso_cobertura); también vale "#rrggbb" o (r, g, b). Con fondo oscuro el texto pasa a claro.
MAX_VERTICES = 3.5e6                                                    # vértices de la malla 3D (en GPU sobra)
FONDOS = {"blanco": (255, 255, 255), "crema": (245, 240, 228), "gris claro": (231, 231, 228), "arena": (236, 226, 205),
          "gris oscuro": (44, 46, 50), "azul noche": (20, 29, 44), "negro": (12, 12, 14)}


def fuente(peso, px):
    try: return ImageFont.truetype(os.path.join(AQUI, "fuentes", FUENTES.get(peso, FUENTES["Regular"])), max(8, int(px)))
    except Exception:
        try: return ImageFont.truetype("DejaVuSans.ttf", max(8, int(px)))
        except Exception: return ImageFont.load_default()


def tema(fondo=None, defecto="blanco"):
    """Colores del lienzo según el fondo: fondo, tinta (texto principal) y suave (texto secundario)."""
    f = fondo if fondo not in (None, "", "auto") else defecto
    if isinstance(f, str):
        s = f.strip().lower()
        if s in FONDOS: rgb = FONDOS[s]
        elif s.startswith("#") and len(s) == 7: rgb = tuple(int(s[i:i + 2], 16) for i in (1, 3, 5))
        else:
            try:
                from matplotlib.colors import to_rgb                          # nombres de color en inglés ("ivory"…) o "#rgb"
                rgb = tuple(int(round(255 * v)) for v in to_rgb(s))
            except Exception: raise ValueError(f"Fondo «{f}» no reconocido. Usa uno de {list(FONDOS)}, '#rrggbb' o (r, g, b).")
    else: rgb = tuple(int(v) for v in f)[:3]
    if 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2] < 128:
        return dict(fondo=rgb, oscuro=True, tinta=(240, 238, 232), suave=(176, 172, 164))
    return dict(fondo=rgb, oscuro=False, tinta=(20, 20, 20), suave=(90, 90, 90))


# ---------------------------------------------------------------- Blender
def instalar_blender(destino="blender_portable"):
    """Descarga Blender 4.2 LTS portable (Linux) y devuelve la ruta al ejecutable. Útil en Google Colab."""
    exe = os.path.join(destino, "blender-4.2.3-linux-x64", "blender")
    if os.path.exists(exe): return exe
    os.makedirs(destino, exist_ok=True); tar = os.path.join(destino, "b.tar.xz")
    subprocess.run(["curl", "-sL", "-o", tar, BLENDER_URL], check=True)
    with tarfile.open(tar) as t: t.extractall(destino)
    os.remove(tar); return exe


def _comando_blender(params, blender):
    script = os.path.join(AQUI, "render_bl.py")
    blender = blender or os.environ.get("BLENDER") or shutil.which("blender")
    if blender: return [blender, "-b", "--python", script, "--", params]
    try:
        import bpy  # noqa: F401
        return [sys.executable, script, params]
    except ImportError:
        raise SystemExit("No encuentro Blender. En Colab:  blender = instalar_blender()  y  generar(..., blender=blender).\n"
                         "En tu PC:  pip install bpy  o instala Blender y pasa blender=r'C:\\...\\blender.exe'.")


def bajar_hdri(carpeta="trabajo_relieve", url=HDRI_URL):
    """Descarga el HDRI de iluminación (una vez; queda en caché). Devuelve la ruta, o None si no se pudo bajar."""
    destino = os.path.join(carpeta, "hdri", os.path.basename(url))
    if os.path.exists(destino) and os.path.getsize(destino) > 10000: return os.path.abspath(destino)
    try:
        import httpx
        os.makedirs(os.path.dirname(destino), exist_ok=True)
        r = httpx.get(url, timeout=300, follow_redirects=True, headers=rl.UA); r.raise_for_status()
        open(destino, "wb").write(r.content); return os.path.abspath(destino)
    except Exception as e:
        print("  (no se pudo bajar el HDRI de Poly Haven:", repr(e)[:120], "; se usa la luz de sol)"); return None


def informar_dispositivo(salida_blender, pedida_gpu=False):
    """Imprime con qué renderizó Blender (GPU o CPU), a partir de la línea «DISPOSITIVO:» que escribe render_bl.py."""
    lin = next((l for l in (salida_blender or "").splitlines() if l.startswith("DISPOSITIVO:")), None)
    disp = lin.split(":", 1)[1].strip() if lin else "desconocido (Blender no lo informó)"
    print(f"Render de Blender con: {disp}")
    if pedida_gpu and not disp.startswith("GPU"):
        print("AVISO: se pidió GPU pero Blender renderizó por CPU. Revisa que la sesión de Colab tenga GPU T4 y vuelve a ejecutar desde la celda 1.")
    return disp


# ---------------------------------------------------------------- datos
def preparar(provincia, dem="cop30", res=None, intervalo="auto", trabajo="trabajo_relieve", progreso=None):
    """Límite IGN + rejilla + DEM + cortes de las curvas. Devuelve un dict con todo lo que usan los mapas."""
    P = progreso or (lambda f, t="": None)
    P(0.03, "Leyendo el límite de la provincia (IGN)…")
    res = int(res or rl.RES_DEM.get(str(dem), 30)); provincia = rl.nombre_oficial(provincia)
    geom = rl.limite(provincia); R = rl.rejilla(geom, res); nombre = rl.slug(provincia)
    print(f"{rl.bonito(provincia)}: {R['W'] * R['RES'] / 1000:.0f}×{R['H'] * R['RES'] / 1000:.0f} km, rejilla {R['W']}×{R['H']} a {R['RES']:.0f} m")
    frac = rl.mascara(geom, R); dentro = frac > 0.5
    P(0.08, f"Descargando el relieve ({rl.nombre_dem(dem)}; la primera vez tarda, luego queda en caché)…")
    z = rl.dem(R, dem, trabajo, nombre, progreso=P)
    v = z[dentro] if dentro.any() else z.ravel()
    lo, hi = float(np.nanmin(v)), float(np.nanmax(v))
    iv = rl.intervalo_auto(lo, hi) if intervalo in (None, "auto", 0) else float(intervalo)
    cortes = rl.cortes(lo, hi, iv)
    print(f"alturas de {lo:.0f} a {hi:.0f} m; curvas cada {iv:g} m ({len(cortes) - 1} franjas)")
    return dict(provincia=provincia, nombre=nombre, geom=geom, R=R, frac=frac, dentro=dentro, z=z, dem=dem,
                limites=(lo, hi), intervalo=iv, cortes=cortes)


def _redimensionar(a, w, h, metodo):
    return np.asarray(Image.fromarray(np.ascontiguousarray(a, dtype=np.float32), "F").resize((w, h), metodo), np.float32)


def _a_tamano(D, lado):
    """(z, frac, m/px) remuestreados para que el lado largo del mapa mida `lado` px (reduce con BOX, amplía con BICUBIC)."""
    R = D["R"]; f = lado / max(R["W"], R["H"]); w, h = max(2, round(R["W"] * f)), max(2, round(R["H"] * f))
    m = Image.BOX if f < 1 else Image.BICUBIC
    return _redimensionar(D["z"], w, h, m), np.clip(_redimensionar(D["frac"], w, h, Image.BOX if f < 1 else Image.BILINEAR), 0, 1), R["RES"] / f


def _sigma_px(D, cs):
    """Suavizado de las curvas: ~1.5 píxeles del DEM (como smooth = 0.8 de metR), expresado en píxeles del mapa."""
    return max(0.8, 1.5 * D["R"]["RES"] / cs)


def textura(D, lado, paleta="dem_poster", azimut=315, grosor=1.0, curvas="milos", extender=0):
    """Mapa Tanaka (RGBA) de la provincia a `lado` px y sus m/px. extender > 0: los colores siguen hasta `extender` px fuera del
    límite (para las paredes del 3D) y la transparencia empieza allí."""
    z, frac, cs = _a_tamano(D, lado)
    zs = tk.suavizar(z, _sigma_px(D, cs))
    claro, oscuro = rl.colores_curvas(paleta, curvas)
    if extender:                                                       # alturas de fuera = las del borde más cercano de la provincia
        fuera = frac < 0.5
        if fuera.any() and not fuera.all():
            zs = zs[tuple(ndi.distance_transform_edt(fuera, return_distances=False, return_indices=True))]
        alfa = np.clip(ndi.maximum_filter(frac, size=2 * int(extender) + 1), 0, 1)
    else: alfa = frac
    rgba = tk.componer_mapa(zs, frac, D["cortes"], rl.lut(paleta), D["limites"], claro, oscuro, azimut, grosor, curvas != "no")
    rgba[..., 3] = (alfa * 255).astype(np.uint8)
    return Image.fromarray(rgba, "RGBA"), cs


# ---------------------------------------------------------------- composición (como el mapa de Toscana de Milos)
def _metros_bonitos(objetivo):
    """Longitud total de la barra de escala (4 tramos iguales, como annotation_scale), la mayor que no pase de `objetivo` metros."""
    tramos = [50, 100, 250, 500, 1000, 1250, 2500, 5000, 10000, 12500, 25000]
    t = max([x for x in tramos if 4 * x <= objetivo] or [tramos[0]])
    return 4 * t, t


def _flecha_norte(dr, cx, y, r, S, tinta, fondo):
    """Flecha norte de orientación (como north_arrow_fancy_orienteering): círculo, aguja partida en blanco y negro y la N encima."""
    g = max(2, int(3 * S)); cy = y + r
    dr.ellipse([cx - r, cy - r, cx + r, cy + r], outline=tinta, width=g)
    ap, ab = (cx, cy - 1.35 * r), (cx, cy + 0.85 * r); iz, de = (cx - 0.42 * r, cy + 0.85 * r), (cx + 0.42 * r, cy + 0.85 * r)
    dr.polygon([ap, iz, ab], fill=fondo, outline=tinta, width=g)
    dr.polygon([ap, ab, de], fill=tinta, outline=tinta, width=g)
    dr.text((cx, cy - 1.45 * r), "N", font=fuente("Regular", 70 * S), fill=tinta, anchor="ms")


def componer(mapa, m_px, titulo, subtitulo, D, paleta, pie, fondo=None, encima=None):
    """Lienzo final: `mapa` (RGBA, transparente fuera de la provincia) con título centrado arriba, leyenda «Elevación» a la derecha,
    flecha norte y escala abajo a la izquierda (sobre el hueco del mapa si está vacío) y créditos abajo a la derecha."""
    Tm = tema(fondo); FON, TIN, SUA = Tm["fondo"], Tm["tinta"], Tm["suave"]
    mw, mh = mapa.size; S = max(mw, mh) / 4000.0
    al = np.asarray(mapa)[..., 3] > 80
    F = lambda p, s: fuente(p, s * S)
    pad = int(170 * S); top = int((300 + (110 if subtitulo else 0)) * S)
    # leyenda: barra continua de la altura mínima a la máxima, con los cortes como etiquetas (como scale_fill_gradientn de Milos)
    lo, hi = D["limites"]; cortes = [c for c in D["cortes"] if lo - 1e-6 <= c <= hi + 1e-6]
    paso = max(1, math.ceil(len(cortes) / 12)); marcas = cortes[::paso]
    ft, fl = F("Regular", 70), F("Regular", 56)
    tmp = ImageDraw.Draw(Image.new("RGB", (10, 10)))
    bw, bh = int(80 * S), int(min(0.55 * mh, 1500 * S))
    tl = "Elevación (m)"
    lw = int(max(tmp.textlength(tl, font=ft), bw + 30 * S + max([tmp.textlength(f"{c:,.0f}".replace(",", "."), font=fl) for c in marcas] or [0])))
    der = pad + lw + int(60 * S)
    # norte + escala: dentro del mapa (abajo a la izquierda) si ese rincón está vacío; si no, en una franja debajo
    nr = int(75 * S); total, tramo = _metros_bonitos(0.25 * mw * m_px); lp = tramo / m_px
    bloque_w, bloque_h = int(4 * lp + 260 * S), int(2.6 * nr + 230 * S)
    y0b = mh - bloque_h
    hueco = float(al[max(0, y0b):mh, 0:min(mw, bloque_w)].mean()) < 0.01 if mh > 0 else False
    bot = int(200 * S) if hueco else int(bloque_h + 150 * S)
    izq = pad
    CW, CH = izq + mw + der, top + mh + bot
    img = Image.new("RGBA", (CW, CH), FON + (255,)); img.alpha_composite(mapa, (izq, top))
    if encima is not None: img.alpha_composite(encima, (izq, top))
    img = img.convert("RGB"); dr = ImageDraw.Draw(img)
    # título y subtítulo, centrados sobre el mapa
    cxm = izq + mw / 2
    dr.text((cxm, 110 * S), titulo, font=F("Regular", 130), fill=TIN, anchor="mt")
    if subtitulo: dr.text((cxm, 110 * S + 175 * S), subtitulo, font=F("Light", 62), fill=SUA, anchor="mt")
    # leyenda (a la derecha, centrada en vertical)
    lx = izq + mw + int(60 * S); ly = top + (mh - bh) / 2
    dr.text((lx + bw / 2 if tmp.textlength(tl, font=ft) < bw * 2 else lx, ly - 40 * S), tl, font=ft, fill=TIN, anchor="ls")
    lut = rl.lut(paleta)
    t = np.linspace(1, 0, bh)                                          # arriba la más alta
    grad = lut[np.round(t * (len(lut) - 1)).astype(int)][:, None, :].repeat(bw, 1)
    img.paste(Image.fromarray(np.clip(grad, 0, 255).astype(np.uint8)), (int(lx), int(ly))); dr = ImageDraw.Draw(img)
    for c in marcas:
        y = ly + (1 - (c - lo) / max(1e-6, hi - lo)) * (bh - 1)
        dr.text((lx + bw + 30 * S, y), f"{c:,.0f}".replace(",", "."), font=fl, fill=TIN, anchor="lm")
    # norte y escala (abajo a la izquierda)
    bx = izq + 20 * S; by = (top + mh - bloque_h) if hueco else (top + mh + 90 * S)
    _flecha_norte(dr, bx + nr + 10 * S, by + 0.6 * nr + 60 * S, nr, S, TIN, FON)
    sy, sh = by + bloque_h - 120 * S, 36 * S
    for k in range(4):
        dr.rectangle([bx + k * lp, sy, bx + (k + 1) * lp, sy + sh], fill=TIN if k % 2 == 0 else FON, outline=TIN, width=max(2, int(3 * S)))
    et = f"{total / 1000:g} km" if total >= 1000 else f"{total} m"
    dr.text((bx + 4 * lp + 25 * S, sy + sh / 2), et, font=F("Regular", 56), fill=TIN, anchor="lm")
    # créditos (abajo a la derecha)
    tam = 48; libre = CW - 2 * pad - ((bx + 4 * lp + 280 * S) if not hueco else 0)
    while tam > 24 and dr.textlength(pie, font=F("Light", tam)) > max(libre, 0.5 * CW): tam -= 1
    dr.text((CW - pad, CH - 70 * S), pie, font=F("Light", tam), fill=SUA, anchor="rs")
    return img


def _textos(D, titulo, subtitulo, autor, extras=()):
    titulo = titulo or f"{rl.bonito(D['provincia'])}: modelo digital de elevación"
    if subtitulo is None: subtitulo = f"Curvas de nivel iluminadas cada {D['intervalo']:g} m"
    pie = (f"Fuente: {rl.nombre_dem(D['dem'])}" + "".join(f"; {e}" for e in extras) + f" | Límite: {rl.FUENTE_LIMITE}"
           + (f" | {autor}" if autor else "") + f" | {rl.INSPIRACION}")
    return titulo, subtitulo, pie


# ---------------------------------------------------------------- mapas
def mapa_2d(D, lado=4000, paleta="dem_poster", azimut=315, grosor=1.0, curvas="milos"):
    """Mapa Tanaka en 2D: RGBA, metros por píxel y esquina superior izquierda en UTM (x, y)."""
    img, cs = textura(D, lado, paleta, azimut, grosor, curvas)
    return img, cs, (D["R"]["X0"], D["R"]["Y1"])


def _malla(D, max_vertices=None):
    """Rejilla de la malla 3D: (z suavizado, csx, csy) con los vértices en los centros de los píxeles extremos de la rejilla del DEM."""
    max_vertices = max_vertices or MAX_VERTICES; R = D["R"]; f = math.sqrt(max_vertices / (R["W"] * R["H"]))
    wm = max(2, int(round((R["W"] - 1) * min(f, 3.0))) + 1)
    hm = max(2, int(round((R["H"] - 1) * (wm - 1) / (R["W"] - 1))) + 1)
    rr, cc_ = np.meshgrid(np.linspace(0, R["H"] - 1, hm), np.linspace(0, R["W"] - 1, wm), indexing="ij")
    csx = (R["W"] - 1) * R["RES"] / (wm - 1); csy = (R["H"] - 1) * R["RES"] / (hm - 1)
    zs = tk.suavizar(D["z"], 1.5)
    z = ndi.map_coordinates(zs, [rr, cc_], order=1, mode="nearest").astype(np.float32)
    fr = ndi.map_coordinates(D["frac"], [rr, cc_], order=1, mode="nearest").astype(np.float32)
    return z, fr, csx, csy


def mapa_3d(D, trabajo, paleta="dem_poster", azimut=315, grosor=1.0, curvas="milos", lado_textura=4000, ancho=1800, muestras=16, gpu=False,
            blender=None, forma="escalones", factor=1.0, phi=60, luz="sol", hdri=None, hdri_fuerza=1.5, render_existente=None, fondo_capas=None):
    """Render de Blender (Cycles) del mapa Tanaka extruido, como plot_gg + render_highquality de rayshader en el código de Milos.
    forma: "escalones" (cada franja sube a la altura de su corte, como plot_gg con geom_contour_fill) o "continuo" (el relieve suavizado).
    factor: multiplica la exageración automática. phi: inclinación de la cámara (60 como Milos; 90 = cenital). luz: "sol" (desde el azimut de las
    curvas) o "hdri" («Venice Sunrise» de Poly Haven, como Milos). fondo_capas(img_textura, X0, Y1, m_px): dibuja ríos/edificios sobre la textura.
    Devuelve (RGBA recortado, m/px en horizontal, función UTM (x, y) -> píxel del recorte)."""
    carp = os.path.abspath(os.path.join(trabajo, D["nombre"] + "_bl")); os.makedirs(carp, exist_ok=True)
    R = D["R"]; lo, hi = D["limites"]; c = D["cortes"]; iv = D["intervalo"]
    # malla y alturas
    z, fr, csx, csy = _malla(D)
    dentro = fr > 0.5
    if forma == "escalones":
        k = np.clip(np.searchsorted(c, z, side="right"), 1, len(c) - 1)
        hz = c[k].astype(np.float32)                                   # cada franja a la altura de su corte superior (el de su color)
        base = float(c[1]) - 0.35 * iv
    else:
        hz = z.copy(); base = lo - 0.35 * iv
    Lm = max(R["W"], R["H"]) * R["RES"]
    ex = float(np.clip(0.10 * Lm / max(100.0, hi - lo), 1.0, 30.0)) * factor
    hz = np.where(dentro, hz, base)
    hz = ((hz - base) * ex).astype(np.float32)
    np.save(f"{carp}/height.npy", hz)
    # textura: el mapa 2D con los colores extendidos un poco fuera del límite (las paredes del borde quedan opacas)
    ext = max(2, int(round(2.5 * max(csx, csy) / (Lm / lado_textura))))
    tex, cs_t = textura(D, lado_textura, paleta, azimut, grosor, curvas, extender=ext)
    if fondo_capas: tex = fondo_capas(tex, R["X0"], R["Y1"], cs_t)
    tex.save(f"{carp}/color.png")
    # cámara: ortográfica, desde el sur, phi grados sobre el horizonte. Coordenadas de pantalla: sx = x, sy = y·sen(phi) + z·cos(phi)
    hm, wm = hz.shape; sp, cp = math.sin(math.radians(phi)), math.cos(math.radians(phi))
    zona = ndi.binary_dilation(dentro, iterations=2)
    yy = (hm - 1 - np.arange(hm))[:, None] * csy; xx = np.arange(wm)[None, :] * csx
    sy = yy * sp + hz * cp
    xs_z = np.broadcast_to(xx, hz.shape)[zona]; sy_z = sy[zona]
    sx0, sx1 = float(xs_z.min()), float(xs_z.max()); sy0, sy1 = float(sy_z.min()), float(sy_z.max())
    sy0 -= 0.02 * (sy1 - sy0)                                           # algo de sitio para la sombra del borde de abajo
    mrg = 0.04 * max(sx1 - sx0, sy1 - sy0)
    FW, FH = (sx1 - sx0) + 2 * mrg, (sy1 - sy0) + 2 * mrg
    rx = int(ancho) if FW >= FH else int(round(ancho * FW / FH)); ry = int(round(rx * FH / FW))
    cxs, cys = (sx0 + sx1) / 2, (sy0 + sy1) / 2
    m_px = FW / rx
    if luz == "hdri" and not hdri: hdri = bajar_hdri(trabajo)
    print(f"3D: {'escalones' if forma == 'escalones' else 'relieve continuo'}, exageración ×{ex:.1f}, cámara a {phi:g}°; "
          f"luz: {'HDRI ' + os.path.basename(hdri) if hdri else f'sol desde {azimut:g}°'}; malla {wm}×{hm}; render {rx}×{ry} px, {muestras} muestras")
    out_png = f"{carp}/render.png"
    par = dict(carpeta=carp, salida=out_png, csx=csx, csy=csy, muestras=muestras, gpu=gpu, suave=(forma != "escalones"), suelo_z=-0.002 * Lm,
               azimut=azimut, elevacion_sol=35, sol=3.2, ambiente=0.55,
               camara=dict(phi=phi, ortho=max(FW, FH), cx=cxs, cy=cys, distancia=4 * Lm + 10 * float(hz.max()), rx=rx, ry=ry))
    if hdri: par.update(hdri=hdri, hdri_fuerza=hdri_fuerza, hdri_giro=90)
    json.dump(par, open(f"{carp}/params.json", "w"))
    if render_existente: out_png = render_existente
    else:
        r = subprocess.run(_comando_blender(f"{carp}/params.json", blender), capture_output=True, text=True)
        if r.returncode or not os.path.exists(out_png):
            print(r.stdout[-1500:], r.stderr[-2500:]); raise SystemExit("falló el render de Blender")
        informar_dispositivo(r.stdout, gpu)
    rimg = Image.open(out_png).convert("RGBA")
    # sombra del suelo sin borde de cuadro + recorte a lo que tiene contenido
    a = np.asarray(rimg).copy(); al = a[..., 3].astype(np.float32) / 255; hh, ww = al.shape; m = int(0.04 * max(hh, ww))
    ramp = lambda n: np.clip(np.minimum(np.arange(n), np.arange(n)[::-1]) / max(1, m), 0, 1) ** 2
    al = np.where(al > 0.95, al, np.clip((al - 0.012) / 0.988, 0, 1) * ramp(hh)[:, None] * ramp(ww)[None, :])
    a[..., 3] = (al * 255).astype(np.uint8)
    ys_, xs_ = np.nonzero(al > 0.03); mg = int(0.01 * max(hh, ww)); oy = ox = 0
    if len(xs_):
        oy, ox = max(0, ys_.min() - mg), max(0, xs_.min() - mg)
        a = a[oy:ys_.max() + mg + 1, ox:xs_.max() + mg + 1]
    Xc0 = R["X0"] + R["RES"] / 2; Yc_top = R["Y1"] - R["RES"] / 2; Yc_bot = Yc_top - (hm - 1) * csy
    # que la pantalla de Blender y esta proyección coincidan: px = (sx - (cx - FW/2)) / m_px, py = ((cy + FH/2) - sy) / m_px
    zfun = lambda X, Y: float(ndi.map_coordinates(hz, [[(Yc_top - Y) / csy], [(X - Xc0) / csx]], order=1, mode="nearest")[0])

    def proyectar(X, Y):
        x, y = X - Xc0, Y - Yc_bot; s_y = y * sp + zfun(X, Y) * cp
        return (x - (cxs - FW / 2)) / m_px - ox, ((cys + FH / 2) - s_y) / m_px - oy
    return Image.fromarray(a, "RGBA"), m_px, proyectar


def generar(provincia, tipo="2d", dem="cop30", res=None, intervalo="auto", azimut=315, paleta="dem_poster", curvas="milos", grosor=1.0,
            titulo=None, subtitulo=None, autor=None, fondo=None, lado=4000, ancho=1800, muestras=16, gpu=False, blender=None,
            forma="escalones", factor=1.0, phi=60, luz="sol", carpeta="salidas_relieve", trabajo="trabajo_relieve", exportar=True,
            progreso=None, mostrar=True, pueblos=0, picos=0, montanas=0, rios=False, construida=False, carpeta_datos="datos_capas"):
    """Genera el mapa de la provincia y devuelve [imagen, GeoTIFF del DEM recortado, GeoPackage de las curvas].
    tipo: "2d" (rápido, sin Blender) o "3d" (Blender/Cycles). dem: "cop30", "gem15", "terrarium" o GeoTIFF propios.
    intervalo: equidistancia de las curvas en m ("auto" ≈ 10 franjas, como los 200 m de Milos en Toscana). azimut: de dónde viene la luz
    (315 = noroeste, como Milos). paleta: ver relieve.PALETAS. curvas: "milos" (claro y oscuro de la paleta), "bn" (blanco y negro) o "no".
    grosor: multiplica el grosor de las curvas. fondo: "blanco", "crema", "gris claro", "arena", "gris oscuro", "azul noche", "negro" o "#rrggbb".
    Solo 3D: forma ("escalones" o "continuo"), factor de exageración, phi (inclinación de la cámara), luz ("sol" o "hdri").
    Capas opcionales: pueblos (cuántos), picos (cuántos), montanas (cuántas sierras), rios y construida (sí/no)."""
    P = progreso or (lambda f, t="": None)
    autor = autor or rl.AUTOR
    os.makedirs(carpeta, exist_ok=True)
    D = preparar(provincia, dem, res, intervalo, trabajo, P)
    hay = cc.hay_capas(pueblos, picos, montanas, rios, construida)
    fnt = lambda negrita, px: fuente("Medium" if negrita else "Regular", px)
    extras = cc.fuentes_capas(pueblos, picos, montanas, rios, construida) if hay else []
    if tipo == "2d":
        P(0.45, "Trazando las franjas y las curvas iluminadas…")
        mapa, m_px, esq = mapa_2d(D, lado, paleta, azimut, grosor, curvas)
        encima = None
        if hay:
            P(0.80, "Dibujando pueblos, picos, montañas y ríos…")
            encima = cc.dibujar(Image.new("RGBA", mapa.size, (0, 0, 0, 0)), D["geom"], esq[0], esq[1], m_px, max(mapa.size) / 4000.0, fnt,
                                carpeta_datos, D["nombre"], pueblos, picos, montanas, rios, construida)
        sal = os.path.join(carpeta, f"relieve_{D['nombre']}_2d.jpg")
    else:
        fondo_capas = None
        if rios or construida:
            P(0.40, "Dibujando ríos y huella construida sobre la textura…")
            def fondo_capas(tex, X0, Y1, m_tex):                          # mismo grosor final que en el 2D (u relativo al lado de la textura)
                return cc.dibujar(tex, D["geom"], X0, Y1, m_tex, max(tex.size) / 4000.0, fnt, carpeta_datos, D["nombre"],
                                  0, 0, 0, rios, construida, que="fondo")
        P(0.45, "Trazando la textura y renderizando con Blender (GPU)…" if gpu else "Trazando la textura y renderizando con Blender…")
        mapa, m_px, proyectar = mapa_3d(D, trabajo, paleta, azimut, grosor, curvas, lado_textura=max(lado, 2 * ancho), ancho=ancho, muestras=muestras,
                                        gpu=gpu, blender=blender, forma=forma, factor=factor, phi=phi, luz=luz, fondo_capas=fondo_capas)
        encima = None
        if pueblos or picos or montanas:
            P(0.85, "Dibujando pueblos, picos y montañas sobre el render…")
            encima = cc.dibujar(Image.new("RGBA", mapa.size, (0, 0, 0, 0)), D["geom"], 0, 0, m_px, max(mapa.size) / 4000.0, fnt, carpeta_datos,
                                D["nombre"], pueblos, picos, montanas, False, False, que="rotulos", proyectar=proyectar)
        sal = os.path.join(carpeta, f"relieve_{D['nombre']}_3d.jpg")
    P(0.90, "Componiendo título, leyenda, norte, escala y créditos…")
    t, st, pie = _textos(D, titulo, subtitulo, autor, extras)
    img = componer(mapa, m_px, t, st, D, paleta, pie, fondo, encima)
    img.save(sal, quality=93); print("listo:", sal, img.size)
    arch = [sal]
    if exportar:
        P(0.95, "Guardando el GeoTIFF del DEM y las curvas en GeoPackage…")
        base = os.path.splitext(sal)[0]
        arch.append(rl.exportar_dem(D["z"], D["dentro"], D["R"], base + "_dem.tif"))
        try:
            g = rl.exportar_curvas(tk.suavizar(D["z"], 1.5), D["R"], D["geom"], [c for c in D["cortes"] if D["limites"][0] < c <= D["limites"][1]],
                                   base + "_curvas.gpkg")
            if g: arch.append(g)
        except Exception as e:
            print("  (no se pudieron guardar las curvas:", repr(e)[:150], ")")
    if mostrar:
        try:
            from IPython.display import display; display(img.resize((img.width // 4, img.height // 4), Image.LANCZOS))
        except Exception: pass
    P(1.0, "Listo"); return arch


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(); ap.add_argument("provincia"); ap.add_argument("--tipo", default="2d", choices=["2d", "3d"])
    ap.add_argument("--dem", default="cop30"); ap.add_argument("--intervalo", default="auto"); ap.add_argument("--azimut", type=float, default=315)
    ap.add_argument("--paleta", default="dem_poster", choices=list(rl.PALETAS)); ap.add_argument("--curvas", default="milos", choices=["milos", "bn", "no"])
    ap.add_argument("--grosor", type=float, default=1.0); ap.add_argument("--fondo"); ap.add_argument("--lado", type=int, default=4000)
    ap.add_argument("--gpu", action="store_true"); ap.add_argument("--blender"); ap.add_argument("--ancho", type=int, default=1800)
    ap.add_argument("--muestras", type=int, default=16); ap.add_argument("--forma", default="escalones", choices=["escalones", "continuo"])
    ap.add_argument("--factor", type=float, default=1.0); ap.add_argument("--phi", type=float, default=60); ap.add_argument("--luz", default="sol", choices=["sol", "hdri"])
    ap.add_argument("--pueblos", type=int, default=0); ap.add_argument("--picos", type=int, default=0); ap.add_argument("--montanas", type=int, default=0)
    ap.add_argument("--rios", action="store_true"); ap.add_argument("--construida", action="store_true")
    a = ap.parse_args()
    generar(a.provincia, a.tipo, a.dem, intervalo=(a.intervalo if a.intervalo == "auto" else float(a.intervalo)), azimut=a.azimut, paleta=a.paleta,
            curvas=a.curvas, grosor=a.grosor, fondo=a.fondo, lado=a.lado, ancho=a.ancho, muestras=a.muestras, gpu=a.gpu, blender=a.blender,
            forma=a.forma, factor=a.factor, phi=a.phi, luz=a.luz, mostrar=False, pueblos=a.pueblos, picos=a.picos, montanas=a.montanas,
            rios=a.rios, construida=a.construida)
