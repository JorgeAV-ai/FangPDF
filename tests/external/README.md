# PDF ajenos

Pasa FastPDF y PDFium por PDF que no ha escrito este proyecto, para ver si aguanta y si dibuja bien.

```bash
brew install mupdf-tools poppler
uv run tests/external/run.py fetch    # unos 1,6 GB en tests/external/data, fuera de Git
uv run tests/external/run.py run
```

Necesita macOS, [uv](https://docs.astral.sh/uv/) y las herramientas de Xcode. `run` guarda lo que dibuja cada motor, así que
al cambiar el nuestro solo se repite FastPDF. `report` vuelve a contar sin dibujar y `show ID PÁGINA` deja en `data/show` el
dibujo de FastPDF, PDFium, MuPDF, Poppler y PDFKit, en ese orden.

## Colecciones

- `pdfium`: los tests de [PDFium](https://pdfium.googlesource.com/pdfium) y de
  [pdfium_tests](https://pdfium.googlesource.com/pdfium_tests), de commits fijos.
- `crawl`: 1.000 PDF de internet sorteados de
  [CC-MAIN-2021-31-PDF-UNTRUNCATED](https://digitalcorpora.org/corpora/file-corpora/cc-main-2021-31-pdf-untruncated/), distintos de
  los de pdf-arena. `crawl.json` guarda el origen y la huella de cada uno.

Los PDF son de sus autores y pueden ser dañinos: no se suben al repositorio, y cada motor los abre sin red y sin poder escribir
fuera de su carpeta temporal.

## Qué se mide

De cada PDF se dibujan la primera página, la segunda, la del medio y la última, con un tope de 45 s y 4 GB por proceso.

- **Final del proceso:** `ok`, `error` (limpio), `crash`, `hang` o `memory`.
- **Dibujo:** una página solo se juzga si coinciden tres de PDFium, MuPDF, Poppler y PDFKit; a PDFium lo juzgan los otros tres.
  Puede salir `good`, `wrong`, `blank`, `missing` o `unjudged`.
- **Quizá incompletas:** el motor corta las páginas muy lentas sin avisar, así que se anotan los PDF de 15 s o más.

Los tiempos no sirven para comparar velocidad: hay varios procesos a la vez. Los resultados quedan en `results/`.

Los porcentajes de los dos motores no se comparan tal cual, porque cada uno tiene otros jueces y otras páginas juzgadas.
`wrong` es una señal, no una sentencia: líneas finas y suavizado también cruzan el umbral, así que hay que mirarlas con `show`.
