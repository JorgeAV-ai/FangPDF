# FangPDF

Convierte PDF en imágenes desde Python, con un motor escrito en [Blood](https://blood-lang.org)
y derivado de [Sangría](https://github.com/Nsttt/sangria). No usa PDFium ni ninguna otra biblioteca de PDF.

```python
import fangpdf

fangpdf.page_count("informe.pdf")
fangpdf.render_pdf("informe.pdf", "salida", dpi=150)
fangpdf.render_pdf("informe.pdf", "salida", pages=[0, 2], format="jpeg")
```

`render_pdf` crea un archivo por página (`informe-0001.png`, …), reemplaza los que ya
existan y devuelve sus rutas. Los índices de `pages` empiezan en 0. Para PDF protegidos, usa `password=`.

También desde la terminal:

```bash
fangpdf informe.pdf salida --dpi 150
fangpdf informe.pdf salida --pages 1,3-5,8- --format jpeg
```

Aquí las páginas empiezan en 1, y el comando escribe la ruta de cada imagen. Con `--password` pregunta la contraseña.

Solo escribe archivos PNG o JPEG: no devuelve las imágenes en memoria ni extrae texto.

Si algo falla:

- `FangPDFError`: el PDF no se puede abrir, falta la contraseña o no es la correcta, o alguna página no se puede dibujar. En ese
  último caso las demás páginas sí se guardan, aunque no se devuelvan sus rutas.
- `IndexError`: se pide una página que no existe. No se dibuja ninguna.
- `FileNotFoundError`: el archivo no existe.

## Resultados

45.194 PDF ajenos, muchos de ellos dañados, medidos el 30 de diciembre de 2026 en un Mac con M4 Pro. De cada uno se dibujan
la primera página, la segunda, la del medio y la última:

| | FangPDF | PDFium | MuPDF |
|---|---|---|---|
| Tiempo por PDF, mediana | **6,7 ms** | 27,2 ms | 24,0 ms |
| Ciclos de CPU, en total | **2.966 G** | 5.207 G | 5.464 G |
| Memoria máxima por PDF, media | 9,0 MB | 12,7 MB | 9,0 MB |
| PDF de los que no sale ninguna página | **346** | 617 | 454 |
| Cierres, cuelgues o más de 4 GB | **0** | 8 | 6 |

El tiempo, los ciclos y la memoria salen de los 44.452 PDF que los tres dibujan enteros. Cada PDF se abre en un proceso nuevo,
con tres a la vez, y cuenta la mejor de dos pasadas; el tiempo incluye arrancar el motor y guardar las imágenes en PNG
(las de PDFium y MuPDF, con zlib al nivel más rápido). FangPDF dibuja varias páginas a la vez y ellos de una en una: por eso
la ventaja en tiempo es mayor que en ciclos.

- **No ganamos en todos:** 2.241 de esos PDF gastan más ciclos que con PDFium y 2.795 más que con MuPDF. En memoria empatamos
  con MuPDF.
- **Jugamos en casa:** FangPDF se ha ido corrigiendo con PDF de estas mismas colecciones.
- **No mide si el dibujo es correcto**, solo si sale.
- **De los 346 quedan fuera 28 PDF** en los que se pidieron páginas que FangPDF no reconoce. Los 5 que se pudieron repetir salen
  al pedir solo las que reconoce; los otros 23 los dibujaba el motor del 28 de diciembre y no se han repetido con este.

De dónde salen los PDF, cómo se prueba y qué páginas salen distintas: [tests/external/README.md](tests/external/README.md).

## Instalación

Requiere Python 3.10 o posterior. Los paquetes de la [última versión](https://github.com/JorgeAV-ai/FangPDF/releases/latest) llevan
el motor ya compilado; instala en tu entorno el de tu sistema:

```bash
# macOS 15 o posterior con Apple Silicon, donde está más optimizado
uv pip install https://github.com/JorgeAV-ai/FangPDF/releases/download/v0.1.4/fangpdf-0.1.4-py3-none-macosx_15_0_arm64.whl

# Linux x86_64 con glibc 2.28 o posterior
uv pip install https://github.com/JorgeAV-ai/FangPDF/releases/download/v0.1.4/fangpdf-0.1.4-py3-none-manylinux_2_28_x86_64.whl

# Linux ARM64 con glibc 2.28 o posterior
uv pip install https://github.com/JorgeAV-ai/FangPDF/releases/download/v0.1.4/fangpdf-0.1.4-py3-none-manylinux_2_28_aarch64.whl
```

No funciona en Windows ni en Mac con Intel.

### Desde el código

Requiere además Clang 16 o posterior:

```bash
git clone https://github.com/JorgeAV-ai/FangPDF.git
cd FangPDF
uv venv
uv pip install -e . --group dev
.venv/bin/pytest
```

La instalación compila el motor con `tools/build_engine.sh`, que la primera vez descarga Blood 0.0.21
en `engine/.toolchain`. Tras cambiar el motor, vuelve a ejecutar ese script. Sus tests se pasan con `tools/test_engine.sh`.

El flujo [wheels](.github/workflows/wheels.yml) de GitHub Actions compila y prueba los paquetes. Se lanza a mano o al subir una
etiqueta `v*`, y los deja en los resultados de la ejecución; a la release se suben aparte.

## Carpetas

- `python/fangpdf`: el paquete de Python.
- `engine`: el motor. Su diseño está en [engine/DESIGN.md](engine/DESIGN.md).
- `tests`: las pruebas del paquete y, en `tests/external`, las que usan PDF ajenos.
- `tools`: la compilación y los tests del motor.

## Notas

- El motor dibuja hasta 6 páginas a la vez, en un proceso aparte: si falla con un PDF dañado,
  `render_pdf` lanza `FangPDFError` y tu programa sigue.
- Para usar otro ejecutable del motor, define `FANGPDF_ENGINE` con su ruta.

## Licencia

FangPDF usa la [licencia Apache 2.0](LICENSE). `engine/` conserva la licencia MIT de Sangría; ver
[engine/UPSTREAM.md](engine/UPSTREAM.md) y [engine/THIRD-PARTY.md](engine/THIRD-PARTY.md).
