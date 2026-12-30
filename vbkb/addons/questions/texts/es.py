"""Spanish display texts of the package `questions`: `TEXTS` and `DEFAULTS`, no code."""

# Default of the citation pattern, one expression per line: Spanish quote heads ("El … escribió:"
# on a single line only, "-----Mensaje original-----", the header lines "De:" and "Enviado:"),
# then German and English ones as in the other languages (mixed mail is recognized), and ">".
DEFAULTS: dict[str, object] = {
    "questions.citation_pattern": [
        "^\\s*El\\s.*\\sescribió\\s*:\\s*$",
        "^\\s*-{2,}\\s*Mensaje original",
        "^\\s*(?:De|Enviado)\\s*:",
        "^\\s*Am\\s.*\\sschrieb\\s.*:\\s*$",
        "^\\s*-{2,}\\s*Ursprüngliche",
        "^\\s*On\\s.*\\swrote\\s*:\\s*$",
        "^\\s*-{2,}\\s*Original Message",
        "^\\s*>",
    ],
}

TEXTS: dict[str, str] = {
    # Gap of the setup
    "questions.missing": "falta: {setting}",
    # Datum für Menschen
    "questions.date": "{time:%d/%m/%Y}",
    # Verschicken von Originalen: Antworten an den Absender
    "questions.hit": "Adjunto: {name} del {date} — {origin}",
    "questions.origin_case": "{type} {case}, carpeta {folder}",
    "questions.origin_folder": "Carpeta {folder}",
    "questions.several": (
        "Coinciden varios archivos, así que no se adjunta ninguno. Responde solo con el número y "
        "se te enviará ese archivo (válido durante {minutes} minutos):"
    ),
    "questions.several_line": "{number}. {name} — {date} — {folder}",
    "questions.none": (
        "No se ha encontrado ningún archivo que coincida, no se adjunta nada. Buscado en: "
        "{locations}"
    ),
    "questions.none_line": "- {rel_path}: {reason}",
    "questions.partly": "No se puede enviar:",
    "questions.none_volume": "(ninguna unidad configurada)",
    "questions.upper_limit": (
        "Hoy ya se te han enviado {count} archivos; no se envían más de {limit} al día. No se "
        "adjunta nada."
    ),
    # Warum ein Pfad der KI nicht gilt
    "questions.reason.empty": "ruta vacía",
    "questions.reason.absolute": "ruta absoluta — solo rutas desde la raíz del servidor de datos",
    "questions.reason.up": "«..» en la ruta",
    "questions.reason.outside": "fuera del servidor de datos",
    "questions.reason.missing": "no existe",
    "questions.decimal_mark": ",",
    "questions.reason.too_large": "demasiado grande ({mb} MB, límite {limit} MB para este canal)",
    "questions.sending_off": "Por esta vía no se envían archivos.",
    # Feste Antworttexte, wenn ihre Einstellung (gleicher Schlüssel) leer ist
    "questions.texts.timeout": (
        "No se ha podido responder a tu pregunta — ha tardado más de {minutes} minutos. Por favor, "
        "concrétala, por ejemplo a un solo caso."
    ),
    "questions.texts.not_answerable": "No se ha podido responder a tu pregunta.",
    "questions.texts.drive_unavailable": (
        "La unidad no está disponible en este momento, por favor vuelve a preguntar más tarde."
    ),
    "questions.texts.drive_not_filed": (
        "No se ha guardado nada: una unidad del servidor de datos no está disponible en este "
        "momento. Por favor, vuelve a enviar tu mensaje con los archivos más tarde."
    ),
    "questions.texts.ai_not_filed": (
        "No se ha guardado nada: la IA no ha podido procesar tu mensaje. Por favor, vuelve a "
        "enviarlo con los archivos más tarde."
    ),
    "questions.texts.too_long": (
        "Tu mensaje de voz era demasiado largo y no se ha procesado. Por favor, sé más breve — "
        "una pregunta por mensaje."
    ),
    "questions.texts.nothing_understood": (
        "No se ha entendido nada en tu mensaje de voz. Por favor, grábalo de nuevo, a ser posible "
        "sin ruido de fondo."
    ),
    "questions.texts.not_retrievable": (
        "No se ha podido recuperar tu mensaje y no se ha procesado. Por favor, envíalo de nuevo."
    ),
    "questions.texts.understood": "Entendido: «{text}»",
    "questions.texts.forwarding_not_store": (
        "El correo reenviado en sí no se guarda. Para incluirlo en el "
        "expediente, reenvíalo de nuevo con «Reenviar como datos adjuntos»."
    ),
    # Prüfung (`vbkb check`)
    "questions.pattern_invalid": (
        "{setting}[{place}] no es una expresión regular válida: «{expression}» ({reason}) — "
        "corrígela, por favor"
    ),
    "questions.job_with_form": (
        "{setting} todavía indica un formato de respuesta (JSON o «files»). El programa añade el "
        "formato de respuesta por sí mismo — quítalo del texto, por favor"
    ),
    # Explanations of the settings (config reference, `vbkb config-reference`)
    "config.questions.job": (
        "Encargo para la IA en cada pregunta; en {{question}}, {{company}}, {{memory}} y "
        "{{language}} el programa pone la pregunta, el nombre de la empresa, la carpeta de la "
        "memoria y el idioma de la respuesta. El formato de respuesta no va aquí: lo añade el "
        "propio programa."
    ),
    "config.questions.answer_time_s": (
        "La IA puede trabajar este número de segundos en una respuesta; después se comunica a la "
        "persona que ha tardado demasiado. En un envío desde el móvil, el tiempo vale para la "
        "búsqueda de la carpeta adecuada."
    ),
    "config.questions.deadline_ai_min": (
        "Durante este número de minutos desde el primer fallo se vuelve a intentar un mensaje "
        "mientras no se puede acceder a la IA. Después se comunica a la persona que no se ha "
        "podido responder a la pregunta o que no se han guardado sus archivos."
    ),
    "config.questions.deadline_drive_min": (
        "Se aplica cuando una respuesta debe llevar archivos originales o hay que guardar "
        "archivos enviados y no se puede acceder al servidor de datos: se vuelve a intentar "
        "durante este número de minutos desde el primer fallo. Después se comunica a la persona "
        "que la unidad no está disponible o que no se ha guardado nada."
    ),
    "config.questions.deadline_blockade_min": (
        "Durante este número de minutos desde el primer fallo se vuelve a intentar un mensaje "
        "cuando el envío se atasca, no se puede recoger el mensaje o se produce otro error. "
        "Después se omite; a la persona solo se le comunica si no se pudo recoger o si un mensaje "
        "de voz no se pudo convertir en texto."
    ),
    "config.questions.texts.timeout": (
        "Respuesta cuando la IA tarda más de lo permitido; {{minutes}} = tiempo de cálculo "
        "permitido en minutos. Vacío = el texto en el idioma configurado."
    ),
    "config.questions.texts.not_answerable": (
        "Respuesta cuando no se ha podido responder a una pregunta, por ejemplo porque no se pudo "
        "acceder a la IA durante demasiado tiempo. Vacío = el texto en el idioma configurado."
    ),
    "config.questions.texts.too_long": (
        "Respuesta a un mensaje de voz demasiado largo. Vacío = el texto en el idioma configurado."
    ),
    "config.questions.texts.nothing_understood": (
        "Respuesta a un mensaje de voz en el que no se ha reconocido nada. Vacío = el texto en el "
        "idioma configurado."
    ),
    "config.questions.texts.not_retrievable": (
        "Respuesta a un mensaje de voz o archivo que no se pudo recoger de Telegram. Vacío = el "
        "texto en el idioma configurado."
    ),
    "config.questions.texts.understood": (
        "Línea antes de cada respuesta a un mensaje de voz; {{text}} = el texto reconocido. Vacío "
        "= el texto en el idioma configurado."
    ),
    "config.questions.texts.forwarding_not_store": (
        "Línea debajo de cada respuesta a un correo con adjuntos reenviado de la forma normal, "
        "aunque no se haya guardado ninguno. El propio correo no se guarda. Vacío = el texto en "
        "el idioma configurado."
    ),
    "config.questions.citation_pattern": (
        "Expresiones regulares, cada una para una línea: desde la primera línea que coincide con "
        "una de ellas, el resto del mensaje cuenta como cita y se corta. Lista vacía ([]) = no "
        "cortar nada; el valor por defecto reconoce correos en alemán y en inglés."
    ),
    "config.questions.send.enabled": (
        "Activado = quien pide un documento recibe con la respuesta el archivo original del "
        "servidor de datos. Desactivado = solo texto."
    ),
    "config.questions.send.per_day": (
        "Una persona recibe como máximo este número de archivos por día natural, contados por "
        "separado para correo y Telegram; 0 = ninguno."
    ),
    "config.questions.send.selection_min": (
        "Si coinciden varios archivos, la persona recibe una lista numerada. Durante este número "
        "de minutos basta con responder con el número para recibir el archivo."
    ),
    # Página de la interfaz de administración
    "admin.page.questions.title": "Preguntas y respuestas",
    "admin.page.questions.intro": (
        "El personal puede enviar una pregunta desde fuera, y la IA responde a partir de la "
        "memoria de la empresa. Aquí está lo que vale tanto para correo como para Telegram. Las "
        "cuentas se configuran en las páginas «Correo» y «Telegram»."
    ),
    "admin.section.questions.answers.title": "Respuestas",
    "admin.section.questions.answers.text": (
        "Cuánto tiempo puede trabajar la IA en una respuesta y si, a petición, envía también el "
        "archivo original."
    ),
    "admin.section.questions.unreachable.title": "Cuando algo no está accesible",
    "admin.section.questions.unreachable.text": (
        "Si algo falla por poco tiempo, el equipo de escaneo vuelve a intentarlo en vez de "
        "rendirse enseguida. Pasado el tiempo fijado aquí, se comunica a la persona, salvo si el "
        "envío se atasca o se produce otro error. Mientras un mensaje espera, los posteriores del "
        "mismo canal también esperan."
    ),
    "admin.section.questions.texts.title": "Textos de respuesta propios",
    "admin.section.questions.texts.text": (
        "Frases que recibe el personal en casos especiales, sobre todo cuando no se ha podido "
        "responder a una pregunta. Vacío significa que se usa el texto incluido."
    ),
    "admin.section.questions.technical.title": "Técnico",
    "admin.section.questions.technical.text": (
        "El encargo con el que la IA responde a cada pregunta y cómo se reconocen las citas de "
        "correos anteriores. Cámbialo solo con cuidado."
    ),
    "admin.label.questions.answer_time_s": "Tiempo de cálculo por pregunta",
    "admin.unit.questions.answer_time_s": "segundos",
    "admin.label.questions.send.enabled": "Enviar archivos originales a petición",
    "admin.label.questions.send.per_day": "Archivos por persona y día",
    "admin.unit.questions.send.per_day": "archivos",
    "admin.label.questions.send.selection_min": "La elección de una lista es válida durante",
    "admin.unit.questions.send.selection_min": "minutos",
    "admin.label.questions.deadline_ai_min": "IA no accesible",
    "admin.unit.questions.deadline_ai_min": "minutos",
    "admin.label.questions.deadline_drive_min": "Servidor de datos no accesible",
    "admin.unit.questions.deadline_drive_min": "minutos",
    "admin.label.questions.deadline_blockade_min": "Envío atascado u otro error",
    "admin.unit.questions.deadline_blockade_min": "minutos",
    "admin.label.questions.texts.timeout": "Tiempo superado",
    "admin.label.questions.texts.not_answerable": "No se puede responder",
    "admin.label.questions.texts.too_long": "Mensaje de voz demasiado largo",
    "admin.label.questions.texts.nothing_understood": "No se ha entendido nada",
    "admin.label.questions.texts.not_retrievable": "No se puede recoger",
    "admin.label.questions.texts.understood": "Línea antes de la respuesta a un mensaje de voz",
    "admin.label.questions.texts.forwarding_not_store": "Nota sobre un correo reenviado",
    "admin.label.questions.job": "Encargo para la IA",
    "admin.label.questions.citation_pattern": "Patrones de búsqueda para citas",
}
