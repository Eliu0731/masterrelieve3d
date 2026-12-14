"""Curvas de nivel iluminadas al estilo de Kitiro Tanaka (1950), como metR::geom_contour_tanaka en el código de Milos Popovic.

Para cada tramo de curva se mira hacia dónde baja la ladera y se compara con la dirección de la luz:
- ladera de cara a la luz -> color claro; de espaldas -> color oscuro (mezcla lineal entre los dos según el coseno del ángulo);
- el grosor va con |coseno|: máximo donde la ladera mira de frente a la luz o le da la espalda, casi cero donde la luz la roza
  (en el código de Milos: range = c(0.01, 0.3)).
El relleno son franjas planas entre cortes (geom_contour_fill), coloreadas con la paleta a la altura del corte superior de cada franja
(así salen los colores del mapa de Toscana de Milos frente a su leyenda).
"""
import math
import numpy as np
from scipy import ndimage as ndi

# Grosor de las curvas como en el código de Milos: linewidth 0.01–0.3 de ggplot (mm) en un lienzo de 7 pulgadas
# donde el mapa ocupa ≈ 4/5 del ancho -> fracción del lado largo del mapa.
_PT = 72.27 / 25.4
GROSOR_MAX = 0.3 * _PT / (7 * 72 * 0.8)          # ≈ 0.0021 del lado del mapa
GROSOR_MIN = 0.01 * _PT / (7 * 72 * 0.8)


def suavizar(z, sigma_px):
    """Suavizado del DEM antes de trazar (como smooth = 0.8 de geom_contour_tanaka): curvas sin el ruido del DSM."""
    return ndi.gaussian_filter(z.astype(np.float32), max(0.0, sigma_px)) if sigma_px > 0 else z.astype(np.float32)


def franjas(zs, cortes, lut, limites):
    """Relleno por franjas (RGB float 0..255), con los bordes entre franjas suavizados (antialias analítico con el gradiente).
    lut: colores de la paleta; limites: (min, max) de la escala de color (el rango de alturas de la provincia, como Milos)."""
    c = np.asarray(cortes, np.float64); n = len(c) - 1
    lo, hi = limites
    t = np.clip((c - lo) / max(1e-6, hi - lo), 0, 1)
    col_c = lut[np.round(t * (len(lut) - 1)).astype(int)]                 # color de la paleta en cada corte
    col_f = np.vstack([col_c[:1], col_c[1:], col_c[-1:]])                  # franja k (entre c[k-1] y c[k]) = color de su corte superior
    k = np.clip(np.searchsorted(c, zs, side="right"), 0, n + 1)            # 0 = por debajo del primer corte; n+1 = por encima del último
    rgb = col_f[k].astype(np.float32)
    # antialias: a menos de medio píxel de un corte se mezcla con la franja vecina
    gy, gx = np.gradient(zs); g = np.maximum(np.hypot(gx, gy), 1e-6)
    e0 = c[np.clip(k - 1, 0, n)]; e1 = c[np.clip(k, 0, n)]
    d0 = np.where(k > 0, (zs - e0) / g, 9.0)
    d1 = np.where(k <= n, (e1 - zs) / g, 9.0)
    a0 = np.clip(0.5 - d0, 0, 0.5)[..., None]; a1 = np.clip(0.5 - d1, 0, 0.5)[..., None]
    rgb = rgb * (1 - a0 - a1) + col_f[np.clip(k - 1, 0, n + 1)] * a0 + col_f[np.clip(k + 1, 0, n + 1)] * a1
    return rgb, k


def tramos(zs, niveles, dentro=None):
    """Tramos de todas las curvas: (N, 2, 2) en coordenadas de píxel (columna, fila), con su nivel."""
    import contourpy
    gen = contourpy.contour_generator(z=zs.astype(np.float64), name="serial", line_type="Separate")
    seg, lev = [], []
    for lv in niveles:
        for l in gen.lines(float(lv)):
            if len(l) < 2: continue
            s = np.stack([l[:-1], l[1:]], 1); seg.append(s); lev.append(np.full(len(s), lv, np.float32))
    if not seg: return np.zeros((0, 2, 2)), np.zeros(0)
    seg = np.concatenate(seg); lev = np.concatenate(lev)
    if dentro is not None:                                                  # solo los tramos dentro de la provincia (con un poco de margen)
        m = (seg[:, 0] + seg[:, 1]) / 2
        r = np.clip(np.round(m[:, 1]).astype(int), 0, dentro.shape[0] - 1); cc = np.clip(np.round(m[:, 0]).astype(int), 0, dentro.shape[1] - 1)
        ok = dentro[r, cc]; seg, lev = seg[ok], lev[ok]
    return seg, lev


def iluminacion(zs, seg, azimut=315.0):
    """Coseno entre la dirección en que baja la ladera (en el centro de cada tramo) y la dirección hacia la luz.
    azimut: de dónde viene la luz, en grados desde el norte en sentido horario (315 = noroeste, como sun.angle = 45 de Milos)."""
    gy, gx = np.gradient(zs)                                                # gx: sube hacia el este; gy: sube hacia el sur (filas)
    m = (seg[:, 0] + seg[:, 1]) / 2
    coords = [m[:, 1], m[:, 0]]
    gxm = ndi.map_coordinates(gx, coords, order=1, mode="nearest"); gym = ndi.map_coordinates(gy, coords, order=1, mode="nearest")
    # ladera abajo: (-gx) hacia el este y (+gy) hacia el norte; luz: (sin A, cos A) en (este, norte)
    a = math.radians(azimut)
    return ((-gxm) * math.sin(a) + gym * math.cos(a)) / np.maximum(np.hypot(gxm, gym), 1e-9)


def dibujar_curvas(w, h, seg, cosv, claro, oscuro, lado, grosor=1.0):
    """Capa RGBA (uint8, h×w) con las curvas iluminadas, dibujada con antialias (matplotlib/Agg)."""
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.collections import LineCollection
    fig = Figure(figsize=(w / 72, h / 72), dpi=72); fig.patch.set_alpha(0)
    ax = fig.add_axes([0, 0, 1, 1]); ax.set_xlim(-0.5, w - 0.5); ax.set_ylim(h - 0.5, -0.5); ax.axis("off"); ax.patch.set_alpha(0)
    if len(seg):
        cosv = np.clip(np.nan_to_num(cosv), -1, 1)
        t = ((cosv + 1) / 2)[:, None]
        col = np.clip((np.asarray(oscuro, float)[None] * (1 - t) + np.asarray(claro, float)[None] * t) / 255.0, 0, 1)
        anchos = lado * (GROSOR_MIN + (GROSOR_MAX - GROSOR_MIN) * np.abs(cosv)) * grosor       # en px (1 pt = 1 px a 72 ppp)
        orden = np.argsort(np.abs(cosv))                                    # los tramos gruesos encima
        lc = LineCollection(seg[orden], colors=np.column_stack([col[orden], np.ones(len(orden))]), linewidths=anchos[orden],
                            capstyle="round", joinstyle="round", antialiased=True)
        ax.add_collection(lc)
    cv = FigureCanvasAgg(fig); cv.draw()
    return np.asarray(cv.buffer_rgba()).copy()


def componer_mapa(zs, frac, cortes_, lut_, limites, claro, oscuro, azimut=315.0, grosor=1.0, curvas=True):
    """Mapa Tanaka completo (RGBA uint8): franjas + curvas iluminadas, transparente fuera de la provincia (frac)."""
    h, w = zs.shape
    rgb, _ = franjas(zs, cortes_, lut_, limites)
    if curvas:
        niveles = [c for c in cortes_ if limites[0] < c < limites[1] + 1e-6]
        seg, _ = tramos(zs, niveles, frac > 0.02)
        cosv = iluminacion(zs, seg, azimut)
        capa = dibujar_curvas(w, h, seg, cosv, claro, oscuro, max(w, h), grosor).astype(np.float32) / 255
        a = capa[..., 3:4]
        rgb = rgb * (1 - a) + capa[..., :3] * 255 * a
        print(f"  curvas: {len(niveles)} niveles, {len(seg):,} tramos".replace(",", "."))
    return np.dstack([np.clip(rgb, 0, 255), np.clip(frac, 0, 1) * 255]).astype(np.uint8)
