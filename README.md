# FastPDF

Convierte PDF en imágenes desde Python, con un motor escrito en [Blood](https://blood-lang.org)
y derivado de [Sangría](https://github.com/Nsttt/sangria). No usa PDFium ni ninguna otra biblioteca de PDF.

```python
import fastpdf

fastpdf.page_count("informe.pdf")
fastpdf.render_pdf("informe.pdf", "salida", dpi=150)
fastpdf.render_pdf("informe.pdf", "salida", pages=[0, 2], format="jpeg")
```

`render_pdf` crea un archivo por página (`informe-0001.png`, …), reemplaza los que ya
existan y devuelve sus rutas. Los índices de `pages` empiezan en 0. Para PDF protegidos, usa `password=`.

## Resultados

Suma de 932 PDF ajenos, medida el 29 de diciembre de 2026 en un Mac con M4 Pro:

| | FastPDF | PDFium |
|---|---|---|
| Ciclos de CPU | 254 G | unos 500 G |
| Memoria máxima de cada PDF, sumada | 15,6 GB | unos 31 GB |

A PDFium lo arranca Python; su parte ya está descontada, pero es una estimación. No ganamos en todos: 17 de esos PDF gastan
más ciclos que con PDFium, y 8 más memoria.

El 28 de diciembre, el motor de ese día abrió o rechazó con un error limpio unos 43.000 PDF ajenos, muchos de ellos dañados,
sin ningún cierre, cuelgue ni exceso de memoria. Cómo se prueba y qué páginas salen distintas:
[tests/external/README.md](tests/external/README.md).

## Instalación

Requiere Python 3.10 o posterior, Clang 16 o posterior y uno de estos sistemas:

- macOS 15 o posterior con Apple Silicon, donde está más optimizado.
- Linux x86_64 o ARM64.

```bash
uv venv
uv pip install -e . --group dev
.venv/bin/pytest
```

La instalación compila el motor con `tools/build_engine.sh`, que la primera vez descarga Blood 0.0.21
en `engine/.toolchain`. Tras cambiar el motor, vuelve a ejecutar ese script. Los tests del motor se
pasan desde `engine` con `blood test`.

## Carpetas

- `python/fastpdf`: el paquete de Python.
- `engine`: el motor. Su diseño está en [engine/DESIGN.md](engine/DESIGN.md).
- `tests`: las pruebas del paquete y, en `tests/external`, las que usan PDF ajenos.
- `tools`: la compilación del motor.

## Notas

- El motor dibuja hasta 6 páginas a la vez, en un proceso aparte: si falla con un PDF dañado,
  `render_pdf` lanza `FastPDFError` y tu programa sigue.
- Para usar otro ejecutable del motor, define `FASTPDF_ENGINE` con su ruta.

## Licencia

FastPDF usa la [licencia Apache 2.0](LICENSE). `engine/` conserva la licencia MIT de Sangría; ver
[engine/UPSTREAM.md](engine/UPSTREAM.md) y [engine/THIRD-PARTY.md](engine/THIRD-PARTY.md).
