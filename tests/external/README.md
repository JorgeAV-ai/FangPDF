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

Otras dos, mucho mayores, van con `bulk.py`, que baja cada PDF, lo dibuja con los cinco motores, lo juzga y lo borra:

- `crawl10k`: otros 10.000 PDF de la misma colección de internet, de ZIP distintos. La lista, con origen y huella, es
  `crawl10k.json.gz`.
- `verapdf`: los 2.906 PDF de [veraPDF-corpus](https://github.com/veraPDF/veraPDF-corpus), de un commit fijo.

```bash
uv run tests/external/bulk.py run          # descarga unos 10 GB, pero no los guarda; sigue donde se quedó
uv run tests/external/bulk.py report       # vuelve a contar, sin dibujar
uv run tests/external/bulk.py get 2423148  # trae a data/crawl10k un PDF de la lista
```

Solo se quedan en `data/crawl10k` los PDF que salen mal o van lentos. Con un motor nuevo hay que empezar de cero (`--again`),
y los resultados guardados no cambian hasta que se han probado todos. `--first 50` prueba solo los 50 primeros.

## Qué se mide

De cada PDF se dibujan la primera página, la segunda, la del medio y la última, con un tope de 45 s y 4 GB por proceso.

- **Final del proceso:** `ok`, `error` (limpio), `crash`, `hang` o `memory`.
- **Dibujo:** una página solo se juzga si coinciden tres de PDFium, MuPDF, Poppler y PDFKit; a PDFium lo juzgan los otros tres.
  Puede salir `good`, `wrong`, `blank`, `missing` o `unjudged`.
- **Quizá incompletas:** el motor corta las páginas muy lentas sin avisar, así que se anotan los PDF de 15 s o más.

Los tiempos no sirven para comparar velocidad: hay varios procesos a la vez. Los resultados quedan en `results/`.

Los porcentajes de los dos motores no se comparan tal cual, porque cada uno tiene otros jueces y otras páginas juzgadas.
`wrong` es una señal, no una sentencia: líneas finas y suavizado también cruzan el umbral, así que hay que mirarlas con `show`.

En `crawl10k` y `verapdf` se anotan además las instrucciones, los ciclos y la memoria de FastPDF y PDFium. A PDFium lo arranca
Python, y eso cuesta unos 0,31 G de ciclos por PDF que hay que descontar. Cada PDF tiene una línea en `results/*.jsonl.gz`.

## Lo que queda de `crawl10k` y `verapdf`

Los resultados son del 27 de diciembre de 2026, con los motores que dice cada fichero, anteriores a varios arreglos. Las
páginas marcadas se miraron una a una a 4 veces su tamaño, y casi todas coinciden con algún otro motor. Seguían sin coincidir
con ninguno, con el motor de ese día:

- `crawl10k`: `1275124`, `2349970`, `2423148`, `4091111`, `4210538`, `4381894` y `7453018`. En la página 6 de `2061497` falta
  además una foto que PDFium y MuPDF sí dibujan.
- `verapdf`: dos páginas con fuentes no incrustadas.

Ya están arregladas las 3 páginas en blanco de `5777530`, las letras DFKai de `1184524` y `2224848` y las 10 páginas en blanco
de `verapdf`.
