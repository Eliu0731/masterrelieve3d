# Relieve con curvas iluminadas (estilo Tanaka) – provincias de RD

[![Abrir en Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/Eliu0731/masterrelieve3d/blob/main/masterrelieve3d_colab.ipynb)

Mapas por provincia del **relieve de la República Dominicana** con **curvas de nivel iluminadas** (técnica de Tanaka). Cada franja de altura lleva su color. Las curvas salen claras en las laderas que miran a la luz y oscuras en las que le dan la espalda, y son más gruesas cuanto más de frente o de espaldas a la luz están. El relieve es Copernicus GLO-30 por defecto y los límites son los oficiales del IGN. Sigue el mismo diseño de trabajo que [3dCobertura](https://github.com/Eliu0731/3dCobertura) y [zonasdevida](https://github.com/Eliu0731/zonasdevida): un cuaderno de Colab con un panel, Blender en GPU y créditos con el autor.

Es una réplica en Python del trabajo de Milos Popovic, [tanaka-elevation-maps](https://github.com/milos-agathon/tanaka-elevation-maps). Ese trabajo está escrito en R con `metR::geom_contour_tanaka` y `rayshader::plot_gg`.

Hay dos tipos de mapa, con la misma composición que el de Milos:
- **Título** centrado arriba.
- **Leyenda** «Elevación (m)» a la derecha.
- **Flecha norte y barra de escala** abajo a la izquierda.
- **Créditos** abajo a la derecha.

Los dos tipos son:
- **3D con Blender** (`mapa_relieve.mapa_3d`): el mapa 2D se usa como textura de una malla y se renderiza con Cycles. La cámara es ortográfica e inclinada (60°, como `phi = 60`).
  - **Forma**: cada franja sube a la altura de su corte en **escalones**, como `plot_gg` sobre `geom_contour_fill`. También puede ser el **relieve continuo** suavizado.
  - **Exageración**: es automática y se puede ajustar.
  - **Luz**: puede ser un **sol** desde el mismo lado que las curvas, con sombra sobre el suelo. Otra opción es el **HDRI «Venice Sunrise»** de Poly Haven (CC0) girado 90°, como en el código de Milos.
- **2D rápido** (`mapa_relieve.mapa_2d`): franjas y curvas iluminadas, en segundos y sin GPU.

**Capas opcionales**, en el 2D y en el 3D (casillas del panel, o argumentos de `generar`):
- **pueblos**: los más poblados, con cuántos;
- **picos**: las cimas más altas con su altura, con cuántos;
- **montañas**: nombres de sierras y cordilleras;
- **ríos**;
- **huella construida**: edificios.

Vienen de GeoNames, OpenStreetMap y Overture Maps (`capas_geo.py`, el mismo módulo de zonasdevida). Se descargan una vez por provincia y se guardan en `datos_capas/`. Si una capa no se puede descargar, el mapa sale sin ella. En el 3D, los ríos y la huella construida se pintan sobre la textura del terreno, y los rótulos se colocan sobre el render en su posición proyectada.

Junto a cada mapa se escriben dos archivos:
- el **DEM recortado** a la provincia en **GeoTIFF** (`_dem.tif`, float32, EPSG:32619, sin datos fuera del límite);
- las **curvas de nivel** del mapa en **GeoPackage** (`_curvas.gpkg`, capa `curvas_nivel`, campo `elevacion_m`).

## Uso
**Colab:** abre `masterrelieve3d_colab.ipynb` con el botón de arriba y ejecuta las celdas **1 a 3** en orden:
1. Instalar.
2. Cargar el paquete (clona este repositorio).
3. **Panel para generar mapas** (`panel_relieve.mostrar()`), con su barra de progreso.

En el panel se elige:
- la provincia (las 32);
- el tipo (3D o 2D);
- el relieve (Copernicus 30 m, GEM-15 o Terrarium);
- la calidad;
- las **curvas iluminadas**: intervalo (automático ≈ 10 franjas, o fijo de 10 a 500 m), de dónde viene la luz (315° = noroeste, como Milos), paleta, color de las curvas (claro y oscuro de la paleta, como Milos, o blanco y negro) y grosor;
- en el 3D: forma (escalones o continuo), exageración, inclinación de la cámara y luz (sol o HDRI);
- el **fondo**: blanco, crema, gris claro, arena, gris oscuro, azul noche, negro o un color propio; con fondo oscuro el texto pasa a claro;
- título, subtítulo, elaboración y las **capas**.

No hace falta ninguna cuenta.

El 3D usa **siempre la GPU** cuando la sesión la tiene, sin casilla que activar, y por eso el cuaderno se abre con **GPU T4**. Blender prueba OptiX y luego CUDA. Al renderizar, la salida muestra «Render de Blender con: GPU OPTIX (…)» o avisa si fue por CPU. Si la sesión no tiene GPU, el 3D se detiene antes de instalar Blender y explica cómo cambiar a T4 (Entorno de ejecución → Cambiar tipo de entorno → GPU T4). Para seguir por CPU a propósito, marca «Permitir CPU». El 2D no necesita GPU.

**Python:**
```python
import mapa_relieve as mr
mr.generar("La Vega", tipo="2d")                                           # devuelve [imagen, _dem.tif, _curvas.gpkg]
mr.generar("La Vega", tipo="3d", blender=mr.instalar_blender(), gpu=True,
           ancho=3000, muestras=32, intervalo=200, azimut=315, paleta="dem_poster",
           forma="escalones", factor=1.0, phi=60, luz="hdri",
           pueblos=6, picos=4, montanas=3, rios=True, fondo="crema")
mr.generar("Azua", tipo="2d", dem="gem15", curvas="bn", fondo="#f0ead8", titulo="Azua", autor="@otra_persona")
```
**Terminal:**
```
python mapa_relieve.py "La Vega" --tipo 2d --intervalo 200 --pueblos 6 --picos 4 --rios
```
Otras opciones: `--paleta dem_screen`, `--curvas bn`, `--azimut 300`, `--fondo crema`, `--tipo 3d --gpu --forma continuo --factor 1.5 --phi 45 --luz hdri`.

Instalar dependencias: `pip install -r requirements.txt`. Blender se descarga con `mapa_relieve.instalar_blender()` (Blender 4.2 LTS, ~350 MB, una vez). También se puede usar el módulo `bpy` (`pip install bpy`).

## Cómo se replica el mapa de Milos
- **Relieve**: Copernicus GLO-30 (AWS, por defecto), GEM-15 de Google (15 m) o AWS Terrain Tiles (SRTM). Se remuestrea a una rejilla UTM 19N (EPSG:32619) alrededor de la provincia y queda en caché en `trabajo_relieve/`.
- **Cortes**: desde `floor(min/50)*50`, cada *intervalo* metros, igual que `seq(floor(min/50)*50, max, by = 200)`. En automático se elige el intervalo redondo que da unas 10 franjas. Cada franja toma el color de su corte superior, como `geom_contour_fill`, y la escala va del mínimo al máximo de la provincia.
- **Paleta**: `hypso.colors2(12, "dem_poster")` de tidyterra, colores 3 a 8 (verde, amarillo, ocre, marrón, rojo, granate), interpolada en Lab. Hay otras paletas de cpt-city: dem_poster completa (hasta el blanco de las cumbres), dem_screen, dem_print y wiki-2.0.
- **Curvas iluminadas** (`tanaka.py`, como `metR::geom_contour_tanaka`):
  - **Luz**: `sun.angle = 45` de Milos equivale a una luz desde el noroeste, azimut 315°.
  - **Color**: en cada tramo de curva se calcula el coseno entre la dirección en que baja la ladera y la dirección hacia la luz. El color mezcla el claro (`lighten(pal[2], .15)`) y el oscuro (`darken(pal[5], .25)`) según ese coseno.
  - **Grosor**: va de 0.01 a 0.3 según su valor absoluto, a escala del mapa.
  - **Suavizado**: el DEM se suaviza ligeramente antes de trazar las curvas, como `smooth = 0.8`.
  - **Trazado**: las curvas se dibujan con antialias (matplotlib).
- **3D**: el mismo mapa 2D es la textura de una malla de hasta ~3.5 millones de vértices. Las alturas son las de las franjas (escalones) o las del relieve suavizado, con exageración automática. La cámara es ortográfica e inclinada.
- **Límites**: `provincias.gpkg` del IGN (campo `TOPONIMIA`).

## Créditos
Los mapas llevan «Fuente: <DEM> | Límite: IGN | @elisaurysuárez | Inspirado en Milos Popovic». Con capas activas se añaden, tras el DEM, «poblados y cimas: GeoNames», «ríos: OpenStreetMap» o «edificios: Overture Maps/OpenStreetMap».

El autor por defecto es **@elisaurysuárez** (`relieve.AUTOR`). Para otro nombre en un mapa, escríbelo en «Elaboración» del panel o pasa `autor=`. Para cambiarlo siempre, usa `relieve.AUTOR = "…"`.

## Archivos
- `masterrelieve3d_colab.ipynb`: cuaderno (instalar, cargar, panel).
- `panel_relieve.py`: panel de ipywidgets.
- `mapa_relieve.py`: preparación, mapas 2D y 3D, composición final, exportación y ayuda de Blender.
- `tanaka.py`: franjas de color y curvas iluminadas.
- `relieve.py`: límite, rejilla, descarga del DEM, paletas, cortes y exportación a GeoTIFF y GeoPackage.
- `render_bl.py`: escena de Blender (se ejecuta dentro de Blender).
- `capas.py`: dibujo de pueblos, picos, montañas, ríos y huella construida.
- `capas_geo.py`: descarga y caché de esos datos.
- `gem15.py`: lectura del DTM GEM-15.
- `fuentes/`: Fira Sans (licencia OFL).
- `provincias.gpkg`: límites provinciales del IGN.
