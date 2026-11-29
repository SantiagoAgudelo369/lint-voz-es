# -*- coding: utf-8 -*-
"""lint_voz: detecta en textos en español las marcas que delatan que los escribió una IA.

Revisa la prosa: guiones largos, antítesis de molde ("no es X, sino Y"), jerga de consultor,
moralejas de cierre, arranques vacíos, frases de folleto, flechas, palabras infladas y
restos de chatbot. Trae modos para mensajes, guiones para leer en voz alta y textos para
publicar, y un modo de lote que avisa cuando varios textos arrancan igual o repiten frases.

Uso:
    python lint_voz.py archivo.md
    python lint_voz.py --texto "lo que sea"
    python lint_voz.py --modo mensaje archivo.txt   DM, WhatsApp, comentario
    python lint_voz.py --modo guion archivo.txt     texto para decir en voz alta
    python lint_voz.py --modo publicar archivo.txt  post, perfil, pagina
    python lint_voz.py --lote archivo.txt           varios textos separados por
                                                    una linea en blanco o ---
Salida: hallazgos DUROS (exit 1) y AVISOS (no cambian el exit; pesan cuando se
juntan varios). Desde codigo: revisar(texto) devuelve los duros; avisos(texto) y
lote(textos) dan lo demas. Para citar una frase prohibida sin que salte, envolverla en
`comillas invertidas` o marcar la linea con  <!-- lint-voz: off -->
"""
import argparse
import io
import re
import sys

# Cada regla: (clave, regex, explicacion, sugerencia)
REGLAS = [
    ("pegar-figurado", r"\b(?:me|te|le|nos|les)\s+peg(?:a|ó|o|an|aron|aba)\b|\bpeg(?:a|an|ó|aron)\s+(?:distinto|duro|fuerte|doble|m[aá]s|bajito|diferente)\b|\bque\s+m[aá]s\s+peg(?:a|an)\b|\besa\s+pega\b|\besto\s+(?:me\s+)?pega\b|\bque\s+me\s+pegaron\b",
     "'me pegó', 'pega distinto' y parecidos: muletilla de texto de IA",
     "Decir qué pasó en concreto (me gustó, me dio risa, me acordé de algo), sin 'pegar'."),
    ("guion-largo", r"[—–]",
     "Guion largo o medio",
     "Coma, dos puntos, parentesis, o cortar en dos frases."),

    # el agente de WhatsApp es un ejemplo y nunca resume lo que hace.

    ("punto-medio", r"\s\u00b7\s",
     "Punto medio ( · ) como separador",
     "Delata IA. Coma, salto de línea o dos frases."),

    ("lo-de", r"\b(?:me\s+gust[oó]|vi|me\s+qued[eé]\s+con|me\s+encant[oó]|le[ií])\s+lo\s+de\b|(?:^|[.,;:!?]\s*)lo\s+de\s+(?:que|la|el|los|las|tu|su|mostrar|hacer)\b",
     "Elogio con 'lo de...'",
     "Molde de IA. Decir directo qué te gustó, con tus palabras."),

    ("paralelo-lo-que", r"\blo\s+que\s+[^.,;:?!]{1,40}\s+y\s+lo\s+que\s+(?:no|se\s+rompe|falla)\b",
     "Paralelo 'lo que X y lo que no'",
     "Frase de eslogan. Decir una cosa concreta."),

    ("solo-alguien-como-tu", r"que\s+solo\s+(?:alguien\s+como\s+)?t[uú]\s+(?:me\s+)?(?:puede|podr[ií]a)",
     "Frase hecha 'solo alguien como tú'",
     "Frase de IA. Preguntar directo."),

    ("yo-tambien-molde", r"\byo\s+(?:tambi[eé]n|estoy\s+igual|estoy\s+en\s+las\s+mismas)\b",
     "'Yo también' de plantilla",
     "Es el molde elogio + yo también + pregunta. Quitarlo o contar algo concreto tuyo."),

    ("guion-doble", r"(?<![-\w])--(?![-\w])|-{3,}",
     "Guiones como separador",
     "Quitarlo o usar un salto de linea."),

    ("flecha", r"(?:->|=>|→)",
     "Flecha en el texto",
     "Rotulo en palabras ('Que busco:', 'Como repregunto:')."),

    ("antitesis", r"\bno\s+(?:es|son|fue|fueron|se\s+trata\s+de)\b[^.;\n]{2,70}?[,;]?\s*(?:sino|es)\b",
     "Antitesis 'no es X, sino Y'",
     "Afirmar directo, sin la mitad negativa."),

    # parten la antitesis en dos frases: "No es cumplimiento. Es dar largas."
    ("antitesis-dos-frases",
     r"\bno\s+(?:es|son|era|eran|fue|se\s+trata\s+de)\s+[^.!?\n]{2,60}[.!?]\s+"
     r"(?:es|son|era|eran|fue|se\s+trata\s+de)\s+\w+",
     "Antitesis en dos frases: 'No es X. Es Y.'",
     "Decir solo la segunda mitad."),

    ("no-solo-sino",
     r"\bno\s+(?:es\s+|son\s+|se\s+trata\s+)?(?:s[oó]lo|solamente|[uú]nicamente)\b(?:\s+de)?[^.!?\n]{2,80}?"
     r"(?:\bsino\b|\btambi[eé]n\b|[,;]\s*(?:es|son)\b)",
     "'No solo X, sino Y'",
     "Decir Y. Si X también importa, va en su propia frase."),

    ("mas-que",
     r"\b(?:es|son|fue)\s+(?:mucho\s+)?m[aá]s\s+que\s+(?:un|una|solo|s[oó]lo|simplemente)\b|"
     r"(?:^|[.!?]\s+)m[aá]s\s+que\s+[^.,\n]{2,50},\s*(?:es|son)\b",
     "'Es más que un X' o 'Más que X, es Y'",
     "Decir qué es, sin compararlo con lo que no es."),

    ("antitesis-coma",
     r",\s*no\s+(?:por\s+)?(?:un|una|el|la|los|las|de|a|en)?\s*"
     r"(?!\w*(?:[\u00e1\u00e9\u00ed\u00f3\u00fa]|aba|abas|\u00eda|\u00edas)\b)"
     r"(?!(?:es|son|era|eran|fue|hay|va|van|puede|pueden|tiene|tienen|"
     r"importa|funciona|sirve|pasa|cambia|alcanza|existe|aplica)\b)"
     r"\w+\.",
     "Antitesis de cierre 'X, no Y.'",
     "Cortar la mitad negativa."),

    ("antitesis-envezde", r"\ben\s+vez\s+de\b|\ben\s+lugar\s+de\b",
     "Contraste 'en vez de'",
     "Decir solo lo que si es."),

    ("jerga", r"\b(?:sin\s+rodeos|techo\s+de\s+crecimiento|cuello\s+de\s+botella|"
              r"la\s+aritm[eé]tica|dolores?\s+operativos?|el\s+dolor\s+vivido|"
              r"hip[oó]tesis\s+de\s+escritorio|se[nñ]al\s+en\s+contra|verbatim|"
              r"revealed\s+preference|anclar|falsificar|accionable|"
              r"poner\s+en\s+valor|de\s+cara\s+a|"
              r"mueven?\s+la\s+aguja|mover\s+la\s+aguja|doble\s+sombrero)\b",
     "Jerga de consultor",
     "La palabra normal que usaria una persona hablando."),

    ("contraste-real",
     r"\bpero\s+(?:el|la|lo|los|las)\s+(?:\w+\s+){0,2}?reale?s?\b",
     "Contraste 'X, pero lo real es Y'",
     "Decir solo lo que pasa, sin oponerlo a otra cosa."),


    ("moraleja", r"(?:vamos\s+bien|lo\s+hiciste|esa\s+es\s+la\s+lecci[oó]n|"
                 r"al\s+final\s+del\s+d[ií]a|la\s+moraleja|lecci[oó]n\s+aprendida|"
                 r"y\s+eso\s+es\s+lo\s+que\s+(?:importa|cuenta))",
     "Moraleja o frase de cierre",
     "Terminar cuando se acabo la informacion."),


    ("calentamiento",
     r"\baqu[ií]\s+(?:est[aá]|viene|va)\s+(?:la\s+clave|lo\s+(?:bueno|importante|interesante|clave|mejor)|"
     r"el\s+(?:truco|detalle|secreto|punto))\b|"
     r"\bseamos\s+(?:claros|honestos|sinceros|realistas|francos)\b|\bhablemos\s+claro\b|\bvamos\s+al\s+grano\b|"
     r"\bsin\s+m[aá]s\s+pre[aá]mbulos?\b|\bspoiler\s*:|\bd[eé]jame\s+(?:explicarte|contarte|ser\s+claro)\b|"
     r"(?:^|[.!?\n]\s*)(?:y\s+)?lo\s+mejor(?:\s+de\s+todo)?\s*:|"
     r"¿\s*(?:el\s+resultado|la\s+clave|lo\s+mejor|la\s+mejor\s+parte|el\s+problema|la\s+soluci[oó]n|"
     r"el\s+truco|el\s+secreto|la\s+respuesta|por\s+qu[eé]\s+(?:importa|funciona))\s*\?",
     "Arranque en vacio o pregunta que se contesta sola ('Aquí está la clave', '¿El resultado?', 'Y lo mejor:')",
     "Borrar el arranque y empezar por el dato."),

    ("auto-aplauso",
     r"\b(?:y\s+)?es[ot]o?\s+importa\s*[.!]|"
     r"\b(?:ese|esa|eso)\s+es\s+(?:exactamente\s+|justo\s+|precisamente\s+)?(?:el\s+punto|la\s+clave|la\s+diferencia|el\s+secreto)\b|"
     r"\bah[ií]\s+est[aá]\s+(?:la\s+clave|la\s+diferencia|el\s+detalle|la\s+magia|el\s+secreto|el\s+truco)\b|"
     r"\bas[ií]\s+de\s+(?:simple|sencillo|f[aá]cil|claro)\b|\bl[eé]el[oa]\s+(?:otra\s+vez|de\s+nuevo|dos\s+veces)\b|"
     r"\bes\s+la\s+parte\s+que\s+(?:todos|nadie|casi\s+nadie)\b|\b(?:y\s+ah[ií]|eso\s+lo)\s+cambia\s+todo\b",
     "Frase que aplaude lo que se acaba de decir ('Y eso importa', 'Así de simple')",
     "Borrarla. No trae información."),

    ("cierre-resumen",
     r"(?:^|[.!?\n]\s*)(?:en\s+resumen|en\s+definitiva|en\s+conclusi[oó]n|en\s+pocas\s+palabras|"
     r"al\s+fin\s+y\s+al\s+cabo|a\s+fin\s+de\s+cuentas|en\s+s[ií]ntesis)\b",
     "Cierre que repite lo ya dicho",
     "Terminar en el último dato."),

    ("folleto",
     r"\ben\s+el\s+mundo\s+(?:actual|de\s+hoy)\b|\ben\s+la\s+era\s+(?:digital|de\s+la\s+(?:ia|inteligencia\s+artificial))\b|"
     r"\ben\s+un\s+mundo\s+(?:donde|cada\s+vez)\b|\bal\s+(?:siguiente|pr[oó]ximo)\s+nivel\b|"
     r"\bcambi(?:a|an|ar|[oó])\s+las\s+reglas\s+del\s+juego\b|\bun\s+antes\s+y\s+un\s+despu[eé]s\b|"
     r"\bmarc(?:a|an|ar|[oó])\s+la\s+diferencia\b|\bsum[eé]rgete\b|\badentr[eé]monos\b|"
     r"\bdesbloque(?:a|ar|e)\s+(?:tu|el|todo)\b|\bel\s+poder\s+de\s+la\b|\bsin\s+fisuras\b|\bde\s+vanguardia\b|"
     r"\bde\s+[uú]ltima\s+generaci[oó]n\b|\bsoluci[oó]n\s+integral\b|\b(?:juega|desempe[nñ]a)\s+un\s+papel\b|"
     r"\bpapel\s+(?:crucial|fundamental|clave)\b|\bes\s+un\s+testimonio\s+de\b|\bse\s+erige\s+como\b|"
     r"\bno\s+es\s+ning[uú]n\s+secreto\b|\bcabe\s+(?:destacar|mencionar|se[nñ]alar)\b|"
     r"\b(?:es\s+importante|vale\s+la\s+pena)\s+(?:destacar|mencionar|se[nñ]alar)\b|\bgame\s*changer\b",
     "Frase de folleto que los modelos repiten",
     "Decir el hecho concreto, con su número si lo hay."),

    ("enfasis-repetido",
     r"\bsin\s+[^\s.,]+\.\s+sin\s+[^\s.,]+\.|\bsin\s+[^.!?\n]{2,25}\.\s+solo\s+[^.!?\n]{2,30}\.|"
     r"\bcero\s+[^\s.,]+[.,]\s+cero\s+[^\s.,]+|"
     r"\bm[aá]s\s+[^\s.,]+,\s+m[aá]s\s+[^\s.,]+(?:,|\s+y)\s+m[aá]s\s+[^\s.,]+",
     "Énfasis en serie ('Sin X. Sin Y.', 'cero X, cero Y', 'más A, más B y más C')",
     "Una frase completa con lo que sí pasa."),

    ("residuo-chat",
     r"[¡!]\s*(?:claro(?:\s+que\s+s[ií])?|por\s+supuesto|excelente\s+pregunta|buena\s+pregunta|gran\s+pregunta)\s*!|"
     r"\bespero\s+que\s+(?:esto\s+)?(?:te|le|les)\s+(?:sirva|ayude|sea\s+(?:de\s+)?[uú]til)\b|"
     r"\bte\s+gustar[ií]a\s+que\s+(?:te|lo|la|profundice|ampl[ií]e|agregue)\b|"
     r"\bsi\s+(?:quieres|deseas|gustas|lo\s+prefieres),?\s+(?:puedo|te\s+(?:puedo|preparo|armo))\b|"
     r"\bno\s+dudes\s+en\b|\bcomo\s+(?:modelo\s+de\s+lenguaje|inteligencia\s+artificial),",
     "Resto de conversación con un chatbot",
     "Quitarlo. El texto es para quien lo lee, no para quien lo pidió."),
]

# ---- Reglas que solo aplican segun para que es el texto ----

_VINETA = r"(?m)^[ \t]*(?:[-*•▪◦‣▶►✅✔☑➡👉🔹🔸📌💡⚡🎯🔥✨🚀]|\d{1,2}[.)])[ \t]+\S"

# elogio con frase hecha, consejo que nadie pidió y pregunta de entrevistador.
_IA_LOOP_DM = (
    r"dice mucho|me (?:parece|pareci[oó]) (?:clave|de lo m[aá]s|muy)|me qued[eé] pensando|"
    r"me (?:qued[oó]|dej[oó]) (?:sonando|pensando|dando vueltas)|me llam[oó] (?:la atenci[oó]n|que)|"
    r"es un (?:caso|detalle|tema) muy|no es poca cosa|es clave|ah[ií] se cae|"
    r"(?:c[oó]mo|qu[eé]) (?:decides|haces|manejas|llevas|logras|organizas|eliges|miras) t[uú]\b|"
    r"por d[oó]nde (?:arrancas|empiezas)|qu[eé] es lo primero que (?:miras|les respondes)|"
    r"lo (?:que )?m[aá]s (?:cuesta|se repite|se subestima) (?:en|es)|seguro te llega|"
    r"ahorra (?:vueltas|idas|varios mensajes|chats)|baja (?:las faltas|bastante|esa barrera)|sostiene (?:el|la)|"
    r"se te siente|me gust[oó] leerte|de d[oó]nde te nace|qu[eé] fue lo que tanto|me encant[oó] c[oó]mo|"
    r"se antoja de una|desde cu[aá]ndo lo necesitas")
# cuando felicita a un conocido (Cinthya por Forbes, Mariana por la maestria).

REGLAS_MODO = {
    # DM, WhatsApp, comentario, respuesta a una persona
    "mensaje": [
        ("vineta-en-mensaje", _VINETA,
         "Viñetas o lista numerada en un mensaje a una persona",
         "Un solo mensaje en frases corridas."),
        ("formato-en-mensaje", r"(?m)\*\*[^*\n]+\*\*|^#{1,6}\s+\S",
         "Negrita o título de markdown en un mensaje",
         "Texto plano."),
        ("molde-dm", _IA_LOOP_DM,
         "Frase del molde de DM (elogio hecho, consejo que nadie pidió, pregunta de entrevistador)",
         "Saludo, un hecho de la persona y una pregunta fácil de dato."),
        ("apertura-de-aprobacion",
         r"(?m)^\s*[¡!]?(?:as[ií]\s+es\b|exact[oa]\b|totalmente\b|tal\s+cual\b|buen(?:[ií]simo)?\s+punto\b|"
         r"qu[eé]\s+buen[ao]\b|me\s+encanta\b|interesante\b|excelente\b|brutal\b|100\s*%)",
         "Abre aprobando ('Totalmente', 'Qué bueno', 'Excelente')",
         "Empezar por lo que se va a decir."),
        ("colchon",
         r"no\s+s[eé]\s+si\s+te\s+(?:sirva|interese)|\bperd[oó]n\s+por\b|creo\s+que\s+tal\s+vez|"
         r"\beres\s+(?:incre[ií]ble|lo\s+m[aá]ximo|una\s+crack)",
         "Colchón o elogio vacío",
         "Decirlo directo."),
    ],
    # texto que se va a decir en voz alta (video, audio, llamada)
    "guion": [
        ("revelacion-con-dos-puntos",
         r"\b(?:lo\s+mejor|lo\s+peor|la\s+clave|el\s+resultado|el\s+truco|la\s+diferencia|el\s+problema|"
         r"la\s+soluci[oó]n|la\s+raz[oó]n|ojo)\s*:",
         "Revelación con dos puntos: nadie habla así",
         "Decirlo de corrido, como se lo contarías a alguien."),
        ("lo-que-mas", r"\blo\s+que\s+m[aá]s\s+(?:te|le|les|nos|me)\s+\w+",
         "'Lo que más te...'",
         "Nombrar la cosa: qué casa, qué servicio, cuánta plata."),
        ("no-se-puede-decir", r"[()\[\]]|;|\s/\s",
         "Paréntesis, punto y coma o barra: en voz alta no existen",
         "Partir en dos frases."),
    ],
    # post, perfil, pagina, correo de venta
    "publicar": [
        ("vineta-tipografica", r"(?m)^[ \t]*[•▪◦‣▶►✅✔☑➡👉🔹🔸📌💡⚡🎯🔥✨🚀][ \t]*\S",
         "Viñeta de símbolo o de emoji",
         "Frases corridas, o una lista simple si de verdad es una lista."),
        ("rotulo-de-caja",
         r"(?m)^[ 	>*_-]*(?:ojo|importante|nota|tip|pro\s+tip|recuerda|c[oó]mo\s+leerlo|en\s+corto|dato\s+clave|"
         r"qu[eé]\s+hace|qu[eé]\s+sali[oó]|para\s+llevar)\s*[:.][*_]*[ 	]+\S",
         "Rótulo de caja de aviso ('Ojo:', 'Importante:', 'Cómo leerlo.')",
         "Contarlo dentro del texto, en el orden de la historia."),
    ],
}

_PAL = r"[^\W\d_]"  # una letra, con tildes

# Avisos: (clave, regex, explicacion, sugerencia). Sueltos son normales en una persona; pesan juntos.
AVISOS = [
    ("fragmentos-pegados",
     r"(?:^|(?<=[.!?])\s+|\n)(" + _PAL + r"{3,}(?:\s+[^\s.!?,;:]+){0,2}[.!]\s+" + _PAL + r"{3,}(?:\s+[^\s.!?,;:]+){0,2}[.!])(?=\s|$)",
     "Dos frases cortadas seguidas ('Rápido. Simple.')",
     "Una frase completa con sujeto y verbo."),
    ("sinceridad-anunciada",
     r"\bla\s+verdad\s+es\s+que\b|\blo\s+cierto\s+es\s+que\b|\bpara\s+ser\s+(?:honesto|sincero|franco)\b|"
     r"\b(?:honestamente|sinceramente|francamente),",
     "Anuncia sinceridad antes de decir algo",
     "Decirlo sin el anuncio."),
    ("lo-que-mas", r"\blo\s+que\s+m[aá]s\s+(?:te|le|les|nos)\s+\w+",
     "'Lo que más te...': suena a cartel",
     "Nombrar la cosa concreta."),
    ("otra-forma-de-decirlo", r"\ben\s+otras\s+palabras\b|\bdicho\s+de\s+otro\s+modo\b|\bes\s+decir,",
     "Repite la idea con otras palabras",
     "Dejar la versión más clara y borrar la otra."),
]

PALABRAS_IA = (r"\b(?:crucial(?:es)?|fundamental(?:es)?|potenci(?:a|ar|an)|impuls(?:a|ar|an)|optimiz(?:a|ar|an)|"
               r"robust[oa]s?|integral(?:es)?|ecosistemas?|sinergias?|panorama|innovador(?:a|es|as)?|"
               r"transformador(?:a|es|as)?|revolucionari[oa]s?|estrat[eé]gic[oa]s?|fluid[oa]s?|"
               r"aprovech(?:a|ar|an)|garantiz(?:a|ar|an)|facilit(?:a|ar|an)|permite[n]?)\b")


def enmascarar(texto):
    """Reemplaza por espacios lo que NO es prosa, conservando las posiciones.

    Sin esto el linter marca el frontmatter YAML, los separadores de tabla
    markdown y los ejemplos de codigo, y el ruido hace que uno lo deje de usar.
    Para citar la regla prohibida sin que salte, envolver en `comillas
    invertidas` o marcar la linea con  <!-- lint-voz: off -->
    """
    # Comentarios HTML: son andamiaje, no prosa. Pueden abarcar varias lineas,
    # asi que se enmascaran antes de recorrer. Sin esto salta en cada
    # la quitaba antes de que el recorrido la buscara, así que ninguna línea
    # marcada se saltaba. Se anotan primero las líneas que la traen.
    marcadas = {i for i, ln in enumerate(texto.split("\n")) if "lint-voz: off" in ln}
    texto = re.sub(
        r"<!--.*?-->",
        lambda m: "".join("\n" if c == "\n" else " " for c in m.group(0)),
        texto, flags=re.DOTALL)
    lineas = texto.split("\n")
    dentro_yaml = False
    dentro_code = False
    for i, ln in enumerate(lineas):
        st = ln.strip()
        if i == 0 and st == "---":
            dentro_yaml = True
            lineas[i] = " " * len(ln)
            continue
        if dentro_yaml:
            if st == "---":
                dentro_yaml = False
            lineas[i] = " " * len(ln)
            continue
        if st.startswith("```"):
            dentro_code = not dentro_code
            lineas[i] = " " * len(ln)
            continue
        if dentro_code:
            lineas[i] = " " * len(ln)
            continue
        if i in marcadas or "lint-voz: off" in ln:
            lineas[i] = " " * len(ln)
            continue
        # regla horizontal de markdown: --- o *** solos en su linea
        if st and set(st) <= set("-*_") and len(st) >= 3:
            lineas[i] = " " * len(ln)
            continue
        # separador de tabla markdown:  |---|---|
        if st.startswith("|") and set(st) <= set("|-: "):
            lineas[i] = " " * len(ln)
            continue
        # codigo inline entre comillas invertidas
        if "`" in ln:
            out, dentro = [], False
            for ch in ln:
                if ch == "`":
                    dentro = not dentro
                    out.append(" ")
                else:
                    out.append(" " if dentro else ch)
            lineas[i] = "".join(out)
    return "\n".join(lineas)


# "30->22", "1h->3h", "27 s -> 2 s" es notacion de cambio de estado, no la
# mania tipografica de la flecha en prosa. Se exenta para que el aviso no se
# llene de ruido.
TRANSICION_NUM = re.compile(
    r"\d+\s*[a-z%]{0,4}\s*(?:->|=>|\u2192)\s*\d+", re.IGNORECASE)


def _buscar(reglas, texto, exentos=()):
    hallazgos = []
    for clave, patron, que, sugerencia in reglas:
        for m in re.finditer(patron, texto, re.IGNORECASE):
            if clave == "flecha" and any(
                    a <= m.start() and m.end() <= b for a, b in exentos):
                continue
            ini = max(0, m.start() - 60)
            fin = min(len(texto), m.end() + 60)
            ctx = texto[ini:fin].replace("\n", " ")
            linea = texto.count("\n", 0, m.start()) + 1
            hallazgos.append({
                "clave": clave, "que": que, "sugerencia": sugerencia,
                "linea": linea, "match": m.group(0).strip(), "ctx": ctx,
            })
    return hallazgos


def revisar(texto, modo=None):
    """Hallazgos DUROS. Sin modo, las reglas que valen para cualquier texto . Con modo, se suman las de ese uso."""
    texto = enmascarar(texto)
    exentos = [m.span() for m in TRANSICION_NUM.finditer(texto)]
    hallazgos = _buscar(REGLAS, texto, exentos)
    if modo:
        hallazgos += _buscar(REGLAS_MODO.get(modo, []), texto)
    hallazgos.sort(key=lambda h: h["linea"])
    return hallazgos


def _frases(texto):
    return [f.strip() for f in re.split(r"(?<=[.!?])\s+|\n+", texto) if len(f.strip().split()) >= 1 and re.search(_PAL, f)]


def _palabras(t):
    return re.findall(_PAL + r"+", t.lower())


def _aviso(clave, que, sugerencia, match="", linea=1):
    return {"clave": clave, "que": que, "sugerencia": sugerencia, "linea": linea, "match": match, "ctx": match}


def avisos(texto, modo=None):
    """Senales blandas y de forma. Una sola no dice nada; tres o mas en un texto corto, si."""
    crudo = texto
    texto = enmascarar(texto)
    out = _buscar(AVISOS, texto)
    if modo == "guion":  # en guion 'lo que mas' ya sale como duro
        out = [h for h in out if h["clave"] != "lo-que-mas"]
    pal = _palabras(texto)
    n = len(pal)
    frases = _frases(texto)

    # listas de tres por todas partes
    triples = re.findall(r"\b" + _PAL + r"+(?:\s+" + _PAL + r"+)?,\s+" + _PAL + r"+(?:\s+" + _PAL + r"+)?\s+[ye]\s+" + _PAL + r"+", texto)
    if len(triples) >= 3 or (len(triples) >= 2 and n < 120):
        out.append(_aviso("siempre-tres", "%d listas de tres cosas" % len(triples),
                          "La vida da dos motivos o cinco. Romper la simetría.", triples[0]))

    # vocabulario que los modelos usan de mas
    ia = re.findall(PALABRAS_IA, texto, re.IGNORECASE)
    if len(ia) >= 4 and n and len(ia) * 100.0 / n >= 1.5:
        out.append(_aviso("palabras-de-modelo", "%d palabras que los modelos sobreusan en %d" % (len(ia), n),
                          "Cambiarlas por la palabra que usaría hablando.", ", ".join(sorted(set(w.lower() for w in ia))[:8])))

    # tres frases seguidas que arrancan igual
    ini = [(_palabras(f) or [""])[0] for f in frases]
    for i in range(len(ini) - 2):
        if ini[i] and ini[i] == ini[i + 1] == ini[i + 2] and len(ini[i]) > 1:
            out.append(_aviso("mismo-arranque", "Tres frases seguidas empiezan con '%s'" % ini[i],
                              "Unir dos o empezar una por la acción.", frases[i][:60]))
            break

    # todas las frases del mismo largo (los modelos de 2026: comas, puntos y frases de 8 a 20 palabras)
    largos = [len(_palabras(f)) for f in frases if len(_palabras(f)) >= 1]
    if len(largos) >= 8:
        medias = sum(1 for x in largos if 8 <= x <= 20)
        if medias * 100.0 / len(largos) >= 85 and min(largos) > 4:
            out.append(_aviso("frases-parejas", "%d de %d frases miden entre 8 y 20 palabras y ninguna es corta" % (medias, len(largos)),
                              "Meter una frase de 3 o 4 palabras y una larga."))

    # parrafos calcados
    parrafos = [len(_palabras(p)) for p in re.split(r"\n\s*\n", texto) if len(_palabras(p)) >= 12]
    if len(parrafos) >= 4:
        m = sum(parrafos) / float(len(parrafos))
        desv = (sum((x - m) ** 2 for x in parrafos) / len(parrafos)) ** 0.5
        if m and desv / m < 0.18:
            out.append(_aviso("parrafos-parejos", "%d párrafos casi del mismo largo (%d palabras)" % (len(parrafos), round(m)),
                              "Que el largo lo decida lo que hay para decir."))

    # lista de rotulos en negrita: "**Rapidez:** ...", "**Orden:** ..." (la forma de lista que mas usan los modelos)
    rot = re.findall(r"(?m)^[ \t]*(?:[-*•]\s+)?\*\*[^*\n]{2,40}(?:[:.]\*\*|\*\*\s*[:.])", texto)
    if len(rot) >= 3:
        out.append(_aviso("lista-de-rotulos", "%d renglones abren con un rótulo en negrita" % len(rot),
                          "Contarlo en frases, o dejar la lista sin rótulos.", rot[0].strip()))

    # negrita como adorno
    negritas = re.findall(r"\*\*[^*\n]{2,60}\*\*", texto)
    if len(negritas) >= 6 and n and len(negritas) * 100.0 / n >= 2:
        out.append(_aviso("negrita-de-adorno", "%d negritas en %d palabras" % (len(negritas), n),
                          "Dejar en negrita lo único que no se puede saltar."))

    # titulo con Mayuscula En Cada Palabra (calco del ingles)
    for m in re.finditer(r"(?m)^#{1,6}\s+((?:[A-ZÁÉÍÓÚÑ][a-záéíóúñ]+\s+){2,}[A-ZÁÉÍÓÚÑ][a-záéíóúñ]+)\s*$", enmascarar(crudo)):
        out.append(_aviso("titulo-a-la-inglesa", "Título con mayúscula en cada palabra",
                          "En español solo la primera palabra y los nombres propios.", m.group(1),
                          crudo.count("\n", 0, m.start()) + 1))
        break

    # emoji abriendo varios renglones
    emo = re.findall(r"(?m)^[ \t]*(?:[#>*-]+[ \t]*)?[\u2600-\u27BF\U0001F300-\U0001FAFF]", texto)
    if len(emo) >= 3 and modo in ("mensaje", "publicar", "guion"):
        out.append(_aviso("emoji-de-rotulo", "%d renglones abren con emoji" % len(emo),
                          "Quitar los emojis de rótulo."))

    if modo == "guion":
        largas = [f for f in frases if len(_palabras(f)) > 26]
        if largas:
            out.append(_aviso("frase-sin-aire", "%d frase(s) de más de 26 palabras: no se dicen de un aliento" % len(largas),
                              "Partirlas.", largas[0][:70]))
    out.sort(key=lambda h: h["linea"])
    return out


def partir_lote(texto):
    partes = re.split(r"\n\s*(?:-{3,}|={3,})\s*\n|\n\s*\n", texto.strip())
    return [p.strip() for p in partes if p.strip()]


def lote(textos):
    """El loop propiamente dicho: varios textos que salen juntos (DMs, respuestas, posts,
    titulares) y se parecen entre si en el arranque, el largo o las frases."""
    textos = [t for t in textos if t and t.strip()]
    n = len(textos)
    out = []
    if n < 3:
        return out
    limite = max(2, int(n / 3.0 + 0.999))

    def cuenta(valores):
        c = {}
        for v in valores:
            if v:
                c[v] = c.get(v, 0) + 1
        return sorted(c.items(), key=lambda kv: -kv[1])

    def sin_saludo(t):  # "Hola Luz," no cuenta como arranque repetido: asi saluda el
        return re.sub(r"^\s*[¡!]?\s*(?:hola|buenas|buen[oa]s?\s+(?:d[ií]as|tardes|noches)|hey|ey)\b[^,.:!?\n]{0,25}[,.:!]?\s*", "", t, flags=re.I)

    arr = cuenta((_palabras(sin_saludo(t)) or [""])[0] for t in textos)
    arr = [a for a in arr if a[0] != "vi"]
    if arr and arr[0][1] > limite:
        out.append(_aviso("lote-mismo-arranque", "%d de %d textos arrancan con '%s'" % (arr[0][1], n, arr[0][0]),
                          "Que no más de un tercio empiece igual."))
    arr2 = cuenta(" ".join(_palabras(sin_saludo(t))[:2]) for t in textos)
    if arr2 and arr2[0][1] >= 3 and arr2[0][1] > limite and len(arr2[0][0].split()) == 2:
        out.append(_aviso("lote-mismo-arranque", "%d de %d textos arrancan con '%s'" % (arr2[0][1], n, arr2[0][0]),
                          "Cambiar la entrada de la mayoría."))

    tri = {}
    for i, t in enumerate(textos):
        p = _palabras(t)
        for g in set(" ".join(p[k:k + 3]) for k in range(len(p) - 2)):
            tri.setdefault(g, set()).add(i)
    rep = sorted(((g, len(s)) for g, s in tri.items() if len(s) >= 3 and len(s) > limite), key=lambda kv: -kv[1])
    vacias = set("a al de del el en la las lo los que y con para por se su un una es no me te".split())
    rep = [(g, c) for g, c in rep if sum(1 for w in g.split() if w not in vacias) >= 2]
    for g, c in rep[:4]:
        out.append(_aviso("lote-frase-repetida", "'%s' sale en %d de %d textos" % (g, c, n),
                          "Decirlo distinto o quitarlo de la mayoría."))

    largos = [len(_palabras(t)) for t in textos]
    m = sum(largos) / float(n)
    desv = (sum((x - m) ** 2 for x in largos) / n) ** 0.5
    if n >= 4 and m >= 6 and desv / m < 0.2:
        out.append(_aviso("lote-mismo-largo", "Los %d textos miden casi lo mismo (%d palabras, de %d a %d)" % (n, round(m), min(largos), max(largos)),
                          "Mezclar: uno de 3 a 6 palabras, uno de una frase, uno de dos."))

    nfr = cuenta(str(len(_frases(t))) for t in textos)
    if n >= 5 and nfr[0][1] >= n * 0.8 and nfr[0][0] != "1":
        out.append(_aviso("lote-misma-forma", "%d de %d textos tienen %s frases" % (nfr[0][1], n, nfr[0][0]),
                          "Variar cuántas frases lleva cada uno."))
    preg = sum(1 for t in textos if t.rstrip().endswith("?"))
    if n >= 5 and preg >= n * 0.9:
        out.append(_aviso("lote-todos-preguntan", "%d de %d textos cierran con pregunta" % (preg, n),
                          "Si son respuestas o posts, que varios cierren afirmando. En primeros mensajes es normal."))
    return out


def _imprimir(titulo, hallazgos):
    print("%d %s:\n" % (len(hallazgos), titulo))
    actual = None
    for h in hallazgos:
        if h["clave"] != actual:
            actual = h["clave"]
            print("[%s] %s" % (h["clave"].upper(), h["que"]))
            print("   arreglo: %s" % h["sugerencia"])
        if h["match"]:
            print("   L%-4d %r" % (h["linea"], h["match"]))
        if h["ctx"] and h["ctx"] != h["match"]:
            print("         ...%s..." % h["ctx"])
    print("")


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass
    ap = argparse.ArgumentParser()
    ap.add_argument("archivo", nargs="?")
    ap.add_argument("--texto")
    ap.add_argument("--modo", choices=sorted(REGLAS_MODO))
    ap.add_argument("--lote", action="store_true", help="el archivo trae varios textos separados por linea en blanco o ---")
    ap.add_argument("--solo-duros", action="store_true")
    args = ap.parse_args()

    if args.texto:
        texto = args.texto
    elif args.archivo:
        texto = io.open(args.archivo, encoding="utf-8").read()
    else:
        texto = sys.stdin.read()

    duros = revisar(texto, args.modo)
    blandos = [] if args.solo_duros else avisos(texto, args.modo)
    del_lote = lote(partir_lote(texto)) if args.lote else []

    if not duros and not blandos and not del_lote:
        print("LIMPIO. Sin marcadores de IA.")
        return 0
    if duros:
        _imprimir("marcador(es) encontrado(s)", duros)
    if del_lote:
        _imprimir("parecido(s) entre los textos del lote", del_lote)
    if blandos:
        _imprimir("aviso(s) (sueltos son normales; pesan si se juntan)", blandos)
        if len(blandos) >= 3 and not duros:
            print("Tres avisos o más en un mismo texto: léelo en voz alta antes de mandarlo.")
    return 1 if (duros or del_lote) else 0


if __name__ == "__main__":
    sys.exit(main())
