# lint-voz-es

Revisa un texto en español y te marca las frases que delatan que lo escribió una IA, con la línea exacta y una sugerencia para cada una.

Lo que detecta, entre otras cosas:

- Guiones largos usados como separador.
- Antítesis de molde: `no es X, sino Y`, `no solo X, sino también Y`, `en vez de`.
- Jerga de consultor (`cuello de botella`, `sin rodeos`) y frases de folleto (`marca la diferencia`, `al siguiente nivel`).
- Moralejas y resúmenes de cierre (`En resumen`, `esa es la lección`).
- Arranques vacíos (`Aquí está la clave`, `Seamos claros`) y restos de chatbot (`Espero que te sirva`).
- Flechas, palabras infladas (`crucial`, `potenciar`, `ecosistema`) y énfasis repetido.

## Instalación

Un solo archivo y nada que instalar: solo usa la librería estándar de Python 3.

```bash
git clone https://github.com/SantiagoAgudelo369/lint-voz-es
cd lint-voz-es
```

## Uso

```bash
python lint_voz.py archivo.md
python lint_voz.py --texto "No es solo una herramienta, sino una revolución."
python lint_voz.py --modo mensaje archivo.txt    # DM, WhatsApp, comentario
python lint_voz.py --modo guion archivo.txt      # texto para leer en voz alta
python lint_voz.py --modo publicar archivo.txt   # post, perfil, página
python lint_voz.py --lote archivo.txt            # varios textos separados por una línea en blanco o ---
```

Sale con código 1 si encuentra marcas duras, así que sirve como chequeo antes de publicar o dentro de un hook. Los avisos suaves no cambian el código de salida.

Para citar una frase prohibida sin que salte, enciérrala en `comillas invertidas` o marca la línea con `<!-- lint-voz: off -->`.

## Desde Python

```python
from lint_voz import revisar, avisos
for h in revisar(texto, modo="publicar"):
    print(h["linea"], h["que"], h["sugerencia"])
```

## Licencia

MIT (archivo LICENSE).

*English: a linter for Spanish text that flags the patterns that give away AI-written prose (em dashes, "not X but Y" contrasts, consultant jargon, closing morals, chatbot leftovers).*
