# FastPDF

Convierte PDF en imágenes desde Python, con un motor escrito en [Blood](https://blood-lang.org)
y derivado de [Sangría](https://github.com/Nsttt/sangria).

```python
import fastpdf

fastpdf.page_count("informe.pdf")
fastpdf.render_pdf("informe.pdf", "salida", dpi=150)
fastpdf.render_pdf("informe.pdf", "salida", pages=[0, 2], format="jpeg")
```

`render_pdf` crea un archivo por página (`informe-0001.png`, …), reemplaza los que ya
existan y devuelve sus rutas. Los índices de `pages` empiezan en 0. Para PDF protegidos, usa `password=`.

## Desarrollo

Requiere Python 3.10 o posterior y Clang 16 o posterior.

```bash
uv venv
uv pip install -e . --group dev
.venv/bin/pytest
```

La instalación compila el motor con `tools/build_engine.sh`, que la primera vez descarga Blood 0.0.21
en `engine/.toolchain`. Tras cambiar el motor, vuelve a ejecutar ese script. Los tests del motor se
pasan desde `engine` con `blood test`.

## Notas

- El motor dibuja hasta 10 páginas a la vez, en un proceso aparte: si falla con un PDF dañado,
  `render_pdf` lanza `FastPDFError` y tu programa sigue.
- Para usar otro ejecutable del motor, define `FASTPDF_ENGINE` con su ruta.
- `engine/` conserva la licencia MIT de Sangría; ver [engine/UPSTREAM.md](engine/UPSTREAM.md).
