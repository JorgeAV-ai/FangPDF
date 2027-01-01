# PDF ajenos

Pasa FangPDF y PDFium por PDF que no ha escrito este proyecto, para ver si aguanta y si dibuja bien.

```bash
brew install mupdf-tools poppler
uv run tests/external/run.py fetch    # unos 1,6 GB en tests/external/data, fuera de Git
uv run tests/external/run.py run
```

Necesita macOS, [uv](https://docs.astral.sh/uv/) y las herramientas de Xcode. `run` guarda lo que dibuja cada motor, así que
al cambiar el nuestro solo se repite FangPDF. `report` vuelve a contar sin dibujar y `show ID PÁGINA` deja en `data/show` el
dibujo de FangPDF, PDFium, MuPDF, Poppler y PDFKit, en ese orden.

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
- `stressful1` a `stressful6`: los seis paquetes del [Stressful PDF Corpus](https://labs.pdfa.org/stressful-corpus/), unos
  32.500 PDF adjuntos a los avisos de fallos de otros programas. Son 21 GB: cada uno se lee según baja y se comprueba su
  SHA-512, y solo se prueban si se nombran. **Puede haber PDF maliciosos**: se abren sin red y sin poder escribir fuera de su
  carpeta temporal. De lo que hay en los paquetes solo se usan los PDF, y se guardan hasta 2 GB de los que salen mal.

```bash
uv run tests/external/bulk.py run          # descarga unos 10 GB, pero no los guarda; sigue donde se quedó
uv run tests/external/bulk.py report       # vuelve a contar, sin dibujar
uv run tests/external/bulk.py get 2423148  # trae a data/crawl10k un PDF de la lista
```

Solo se quedan en `data/crawl10k` los PDF que salen mal o van lentos. Con un motor nuevo hay que empezar de cero (`--again`),
y los resultados guardados no cambian hasta que se han probado todos. `--first 50` prueba solo los 50 primeros.

## Las cuatro fases, tras cada tanda de cambios

`phases.py` pasa lo que hay guardado en `data/` por el motor de antes y por el de ahora, sin descargar nada, y dice qué acaba de
otra forma y qué dibujos cambian, píxel a píxel:

| Fase | Qué pasa |
|---|---|
| 1 | `pdfium` y `crawl` |
| 2 | `verapdf` y lo guardado de `crawl10k` |
| 3 | lo guardado de `stressful1` a `stressful6` |
| 4 | imágenes JPEG 2000 frente a OpenJPEG, y archivos dañados al azar |

```bash
uv run tests/external/phases.py MOTOR_DE_ANTES
uv run tests/external/phases.py MOTOR_DE_ANTES --only 1 3
```

Después vuelve a dibujar cada fase, un PDF cada vez y turnándose los motores, y da la suma de segundos, MB y ciclos de antes y
de ahora, cuántos PDF gastan más o menos y cuáles son los que más empeoran. Los que se apartan más de un 10 % se repiten seis
veces y cuentan el menor tiempo y la mediana de memoria y ciclos, porque una sola pasada varía más que eso. En la fase 4 son las
imágenes JPEG 2000, cada una en un PDF, y 400 PDF estropeados siempre igual. Todo queda en `results/cost1.json` a `cost4.json`.

De `crawl10k` y de los seis paquetes solo están guardados los PDF que salieron mal o fueron lentos, que son los más útiles
aquí. Para volver a pasar las colecciones enteras está `bulk.py`.

## Qué se mide

De cada PDF se dibujan la primera página, la segunda, la del medio y la última, con un tope de 45 s y 4 GB por proceso.

- **Final del proceso:** `ok`, `error` (limpio), `crash`, `hang` o `memory`.
- **Dibujo:** una página solo se juzga si coinciden tres de PDFium, MuPDF, Poppler y PDFKit; a PDFium lo juzgan los otros tres.
  Puede salir `good`, `wrong`, `blank`, `missing` o `unjudged`.
- **Quizá incompletas:** el motor corta las páginas muy lentas sin avisar, así que se anotan los PDF de 15 s o más.

Los tiempos no sirven para comparar velocidad: hay varios procesos a la vez. Los resultados quedan en `results/`, fuera de Git.

Los porcentajes de los dos motores no se comparan tal cual, porque cada uno tiene otros jueces y otras páginas juzgadas.
`wrong` es una señal, no una sentencia: líneas finas y suavizado también cruzan el umbral, así que hay que mirarlas con `show`.

En `crawl10k` y `verapdf` se anotan además las instrucciones, los ciclos y la memoria de FangPDF y PDFium. A PDFium lo arranca
Python, y eso cuesta unos 0,31 G de ciclos por PDF que hay que descontar. Cada PDF tiene una línea en `results/*.jsonl.gz`.

## Lo que queda de las colecciones grandes

Los resultados son del 28 de diciembre de 2026: `crawl10k` con el motor `a7867b4dad2fb42b`, y `verapdf` y `stressful1` a
`stressful6` con el siguiente, `6d92b1fe053e1791`. En total hay 729 páginas marcadas: 181 en `crawl10k`, 5 en `verapdf` y 543 en los
seis paquetes. Las 5 de `verapdf` no se han vuelto a mirar con este motor. Las otras 724 se redibujaron con el
segundo: en 654 coincidimos con algún otro motor, una ya no se puede juzgar y 69 no coinciden con ninguno, 8 de ellas de `crawl10k`.

`judged_for_both` deja fuera casi todas las marcadas: si PDFium es uno de los tres que coinciden contra nosotros, a él no se le
puede juzgar. No sirve para decir quién dibuja mejor.

## JPEG 2000

`jpx.py` compara nuestro decodificador con OpenJPEG, que es también el de PDFium, muestra a muestra. Necesita además
`brew install openjpeg pkgconf`.

```bash
uv run tests/external/jpx.py extract    # las imágenes de los PDF de data/, a data/jpx/real
uv run tests/external/jpx.py variants   # otras hechas con opj_compress y opciones poco usadas, a data/jpx/made
uv run tests/external/jpx.py compare    # --reduce N para las versiones reducidas
```

El 28 de diciembre de 2026, con OpenJPEG 2.5.4:

| | Archivos | Decodifican los dos | Iguales | A 1 nivel de 255 | A más |
|---|---|---|---|---|---|
| Reales | 744 | 712 | 190 | 515 | 7 |
| Fabricadas | 705 | 702 | 564 | 119 | 19 |

- **Reales a más de 1:** seis tienen mal la caja que asigna la paleta (`cmap`), y entregamos los índices, a los que el PDF da
  color. La otra se separa un escalón en una imagen de 4 bits.
- **Reales que solo abre uno:** nosotros, 16 que OpenJPEG rechaza por esa misma caja o por la numeración de sus trozos. OpenJPEG,
  una de 20.852 × 13.807 píxeles que pasa de nuestro límite si se pide entera; reducida la abrimos.
- **Fabricadas a más de 1:** 17 llevan región de interés (`-ROI`). De las 188 sin pérdida se conoce la imagen de partida: hay 7 que
  OpenJPEG no recupera y nosotros sí, y ninguna al revés. En otras 6 los dos dan lo mismo y no es la de partida.
- **Tiempo:** OpenJPEG tarda 3,5 veces más en la imagen real mediana. En 40 de las mayores, 10,5 s con un hilo y 5,6 s con 14,
  frente a 0,95 s, y gasta 817 MB frente a 415 MB. En las fabricadas, que son diminutas, van a la par.

## Archivos dañados al azar

`fuzz.py` estropea PDF pequeños de todas las colecciones, o las imágenes de `jpx.py`, y busca cierres, cuelgues y excesos de
memoria. Cada caso se repite con su número, y los que fallan quedan en `data/fuzz`.

```bash
uv run tests/external/fuzz.py pdf --seconds 60 --seed 1
uv run tests/external/fuzz.py jpx --seconds 60 --seed 1
```

El mismo día, unas 125.000 variantes de PDF dieron un cierre (un contenido que acaba en `BI`) y un gasto de 2,4 GB (un fax de
2.147.483.647 píxeles de ancho sin datos). Los dos están corregidos y con su prueba, y las 88.600 siguientes no dieron ninguno
más. 232.000 variantes de imágenes no dieron ningún fallo.
