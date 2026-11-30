"""Copia grupos de páginas sem rasterizar os comprovantes."""

from pathlib import Path
import sys

from pypdf import PdfReader, PdfWriter


arquivo = Path(sys.argv[1])
paginas_por_lote = int(sys.argv[2])
paginas = PdfReader(arquivo).pages
total = len(paginas)

if total > paginas_por_lote:
    for inicio in range(0, total, paginas_por_lote):
        lote = PdfWriter()
        for indice in range(inicio, min(inicio + paginas_por_lote, total)):
            lote.add_page(paginas[indice])
        with (arquivo.parent / f'lote-{inicio}.pdf').open('wb') as saida:
            lote.write(saida)

print(total)
