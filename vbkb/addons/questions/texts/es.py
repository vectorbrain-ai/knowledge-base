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
    # Feste Antworttexte, wenn ihre Einstellung (gleicher Schlüssel) leer ist
    "questions.texts.timeout": (
        "No se ha podido responder a tu pregunta — ha tardado más de {minutes} minutos. Por favor, "
        "concrétala, por ejemplo a un solo caso."
    ),
    "questions.texts.not_answerable": "No se ha podido responder a tu pregunta.",
    "questions.texts.drive_unavailable": (
        "La unidad no está disponible en este momento, por favor vuelve a preguntar más tarde."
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
        "El correo reenviado en sí no se archiva, solo sus adjuntos. Para incluirlo en el "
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
        "Encargo para la IA por pregunta; se rellenan {{question}}, {{company}} (company.name), "
        "{{memory}} (machine.memory) y {{language}} (la frase que indica el idioma de la "
        "respuesta). No incluyas el formato de respuesta: el programa lo añade por sí mismo."
    ),
    "config.questions.answer_time_s": (
        "Tiempo de cálculo de la IA por pregunta, en segundos; después, el aviso «demasiado "
        "compleja»."
    ),
    "config.questions.deadline_ai_min": (
        "Minutos durante los que se reintenta un mensaje desde su primer fallo mientras la IA "
        "no esté accesible; después, «no se puede responder»."
    ),
    "config.questions.deadline_drive_min": (
        "Minutos durante los que se reintenta un mensaje desde su primer fallo mientras el "
        "servidor de datos o la unidad no estén accesibles; después, el aviso fijo de que la "
        "unidad no está disponible."
    ),
    "config.questions.deadline_blockade_min": (
        "Minutos durante los que se reintenta un mensaje desde su primer fallo cuando el envío "
        "queda atascado (correo o Telegram no accesibles), el mensaje no se puede recuperar o se "
        "produce otro error; después, «no se puede responder» u omitido. La IA y la unidad tienen "
        "sus propios plazos."
    ),
    "config.questions.texts.timeout": (
        "Respuesta cuando la IA supera el tiempo de respuesta; {{minutes}} = tiempo de respuesta "
        "en minutos. Vacío = el texto en el idioma configurado."
    ),
    "config.questions.texts.not_answerable": (
        "Respuesta cuando no se ha podido responder a un mensaje dentro del plazo. Vacío = el "
        "texto en el idioma configurado."
    ),
    "config.questions.texts.too_long": (
        "Respuesta a un mensaje de voz demasiado largo. Vacío = el texto en el idioma configurado."
    ),
    "config.questions.texts.nothing_understood": (
        "Respuesta a un mensaje de voz en el que no se ha reconocido nada. Vacío = el texto en el "
        "idioma configurado."
    ),
    "config.questions.texts.not_retrievable": (
        "Respuesta a un mensaje (mensaje de voz o archivo) que no se ha podido recuperar. Vacío = "
        "el texto en el idioma configurado."
    ),
    "config.questions.texts.understood": (
        "Línea antes de cada respuesta a un mensaje de voz; {{text}} = el texto reconocido. Vacío "
        "= el texto en el idioma configurado."
    ),
    "config.questions.texts.forwarding_not_store": (
        "Línea bajo la respuesta de archivo cuando un correo se reenvió de forma normal (no como "
        "adjunto): solo se archivan sus adjuntos, no el correo en sí. Vacío = el texto en el "
        "idioma configurado."
    ),
    "config.questions.citation_pattern": (
        "Expresiones regulares, cada una para una línea: a partir de la primera línea en la que "
        "coincide una de ellas, el resto del mensaje cuenta como cita y se corta; [] = no cortar "
        "nada. La configuración por defecto (del archivo de idioma) reconoce encabezados en "
        "español, alemán e inglés («El … escribió:», «-----Mensaje original-----», «De:», "
        "«Enviado:», «Am … schrieb …:», «-- Ursprüngliche …», «On … wrote:», «-----Original "
        "Message-----», «>»), sea cual sea el idioma de la instalación."
    ),
    "config.questions.send.enabled": (
        "Enviar a quien pregunta, si lo pide, originales del archivo de documentos; desactivado = "
        "solo texto."
    ),
    "config.questions.send.per_day": (
        "Como máximo este número de archivos enviados por identificador y día."
    ),
    "config.questions.send.selection_min": (
        "Minutos durante los que una respuesta con el número de una lista de varios resultados "
        "envía ese archivo."
    ),
    # Página de administración (vbkb admin)
    "config.questions.admin_idle_min": (
        "Minutos sin uso tras los que se cierra la administración (vbkb admin)."
    ),
    "questions.cli.admin.help": (
        "Abrir la administración de los canales en el navegador (solo en este ordenador)."
    ),
    "questions.cli.admin.no_browser": "No abrir ningún navegador, solo mostrar la dirección.",
    "questions.cli.admin.port": (
        "Escuchar en este puerto (por defecto: uno libre); para el reenvío por SSH."
    ),
    "questions.cli.admin.config": "Usar la configuración de este lugar en vez de la habitual.",
    "questions.cli.admin.show_help": "Mostrar esta ayuda.",
    "questions.admin.title": "Administración — preguntas desde fuera",
    "questions.admin.only_here": (
        "Solo accesible en este ordenador. Se cierra tras {minutes} minutos sin uso."
    ),
    "questions.admin.no_channel": (
        "No hay ningún canal activado (features.addons: mail o telegram, junto con questions)."
    ),
    "questions.admin.stop": "Cerrar administración",
    "questions.admin.stopped": "La administración está cerrada. Puedes cerrar esta ventana.",
    "questions.admin.settings": "Ajustes",
    "questions.admin.save": "Guardar",
    "questions.admin.remove": "quitar",
    "questions.admin.secrets": "Contraseñas y claves",
    "questions.admin.secret_note": "Los valores solo se escriben, nunca se muestran.",
    "questions.admin.secret_set": "definida",
    "questions.admin.secret_missing": "sin definir",
    "questions.admin.secret_button": "Definir",
    "questions.admin.actions": "Acciones",
    "questions.admin.check": "Comprobar conexión",
    "questions.admin.read_pointer": "Crear puntero de lectura",
    "questions.admin.read_pointer_confirm": (
        "Todo lo recibido hasta ahora queda sin responder. ¿Crear el puntero de lectura?"
    ),
    "questions.admin.read_pointer_new": "también si ya existe uno (crear de nuevo)",
    "questions.admin.yes": "Sí, crear",
    "questions.admin.cancel": "Cancelar",
    "questions.admin.look_up": "Consultar remitentes desconocidos",
    "questions.admin.unknown": "Remitentes desconocidos",
    "questions.admin.unknown_none": "No hay remitentes desconocidos anotados.",
    "questions.admin.identifier": "Identificador",
    "questions.admin.name": "Nombre",
    "questions.admin.last": "Visto por última vez",
    "questions.admin.count": "Mensajes",
    "questions.admin.release": "Autorizar",
    "questions.admin.not_a_number": "{setting}: no es un número: {value}",
    "questions.admin.idle_end": "Sin uso desde hace {minutes} minutos — administración cerrada.",
    "questions.admin.no_secrets_file": (
        "La configuración no indica un archivo de secretos ({setting}) — no se pueden definir "
        "contraseñas."
    ),
    "questions.admin.no_access": "Sin acceso. Abre la administración con vbkb admin.",
    "questions.admin.not_found": "No encontrado.",
    "questions.admin.not_readable": "No se puede leer la configuración: {reason}",
    "questions.admin.aborted": "Acción cancelada: {reason}. Compruébalo e inténtalo de nuevo.",
    "questions.admin.unknown_channel": "Canal desconocido: {channel}",
    "questions.admin.changed_meanwhile": (
        "No se ha guardado nada: la configuración ha cambiado entretanto. La página muestra ahora "
        "el estado nuevo — vuelve a introducir los cambios."
    ),
    "questions.admin.not_saved": "No se ha guardado nada: {reason}",
    "questions.admin.reason": "página de administración",
    "questions.admin.unchanged": "Sin cambios.",
    "questions.admin.saved": "Guardado: {keys}.",
    "questions.admin.secret_unknown": "{name} no pertenece a este canal — no se ha definido nada.",
    "questions.admin.secret_done": "{name} definida.",
    "questions.admin.no_output": "Terminado con código {code}, sin mensaje.",
    "questions.admin.running": (
        "Administración en marcha — solo accesible en este ordenador: {address}"
    ),
    "questions.admin.end_hint": (
        "Cerrar: botón en la página, Ctrl+C aquí o {minutes} minutos sin uso."
    ),
}
