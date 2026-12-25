"""Spanish display texts del paquete `telegram`: only `TEXTS`, no code."""

TEXTS: dict[str, str] = {
    # Prüfung (`vbkb check`) und Lücken der Einrichtung
    "telegram.missing": "falta: {setting}",
    "telegram.read_pointer_missing": (
        "Canal de Telegram: falta el puntero de lectura — créalo con: vbkb telegram-read-pointer "
        "(lo recibido hasta entonces queda sin respuesta)"
    ),
    "telegram.speech_recognition_not_installed": (
        "Canal de Telegram: reconocimiento de voz no instalado — los mensajes de voz quedan "
        "pendientes hasta el plazo y luego cuentan como «no se puede responder»; se instala con: "
        "uv sync --extra telegram"
    ),
    # Geheimnisse: wofür (in der Meldung über ein fehlendes Geheimnis)
    "telegram.secret.key": "clave del bot para preguntas por Telegram",
    "telegram.secret_missing": (
        "Falta el secreto {name} ({for_what}) — establécelo en la administración con «Establecer» "
        "o añade la línea `{name}=…` al archivo {file}."
    ),
    "telegram.secret_missing_without_file": (
        "Falta el secreto {name} ({for_what}): no hay ningún archivo de secretos en la "
        "configuración ({setting})."
    ),
    # Befehle: Kurztext in der Befehlsliste
    "telegram.cli.telegram_check.help": (
        "Comprobar la conexión del canal de Telegram: consulta al bot, no lee nada."
    ),
    "telegram.cli.telegram_read_pointer.help": (
        "Crear el puntero de lectura del canal de Telegram en el mensaje más reciente (--new: "
        "volver a crear uno existente); lo recibido hasta entonces queda sin respuesta."
    ),
    "telegram.cli.telegram_look_up.help": (
        "Consultar en Telegram quién ha escrito sin estar en la lista; los anota, no responde ni "
        "confirma nada."
    ),
    "telegram.cli.release.help": (
        "Poner un identificador de Telegram con un nombre en la lista (telegram.whitelist) y "
        "quitarlo de la lista de vigilancia; surte efecto a partir de la próxima ejecución."
    ),
    # Commands: messages in the terminal
    "telegram.cli.not_enabled": (
        "El complemento telegram no está en {setting} — el canal está desactivado."
    ),
    "telegram.cli.not_readable": "Configuración no legible: {reason}",
    "telegram.cli.work_just": (
        "El canal de Telegram está trabajando ahora mismo (servicio) — inténtalo de nuevo en un "
        "minuto."
    ),
    "telegram.cli.created": (
        "Puntero de lectura del canal de Telegram creado: mark={mark}. Lo recibido hasta entonces "
        "queda sin respuesta."
    ),
    "telegram.cli.exists": (
        "El puntero de lectura del canal de Telegram ya existe (mark={mark}) — sin cambios. Si se "
        "vuelve a crear, las preguntas desde la última ejecución quedan sin respuesta."
    ),
    "telegram.cli.exists_command": "Para volver a crearlo: vbkb telegram-read-pointer --new",
    "telegram.cli.not_reachable": "Canal de Telegram: {reason}",
    "telegram.cli.incomplete": "El canal de Telegram no está configurado del todo — {reason}",
    "telegram.cli.setup_missing": "El canal de Telegram no está configurado del todo — {gaps}",
    "telegram.cli.bot_ok": "Telegram: el bot @{name} responde (no se ha leído ni confirmado nada).",
    "telegram.cli.key_reject": "Telegram: clave del bot rechazada ({reason})",
    "telegram.cli.bot_failed": "Telegram: {reason}",
    "telegram.cli.unknown": "desconocido: {identifier} ({name})",
    "telegram.cli.unknown_figure": "Remitentes desconocidos anotados: {figure}.",
    "telegram.cli.unknown_command": (
        "Para autorizar: vbkb release telegram <identificador> <nombre>"
    ),
    "telegram.cli.without_name": "sin nombre",
    "telegram.cli.identifier_invalid": (
        "No es un identificador de Telegram: {identifier!r} — solo cifras."
    ),
    "telegram.cli.name_empty": "Falta el nombre — se muestra junto al identificador.",
    "telegram.cli.already_release": (
        "{identifier} ya está en la lista — no se añade una segunda entrada."
    ),
    "telegram.cli.release": (
        "{identifier} ({name}) autorizado. Surte efecto a partir de la próxima ejecución."
    ),
    "telegram.cli.not_written": "Lista no guardada: {reason}",
    # Explanations of the settings (config reference, `vbkb config-reference`)
    "config.telegram.whitelist": (
        "Quién puede preguntar por Telegram: por entrada, el identificador de Telegram y un "
        "nombre. Sin ninguna entrada no se responde a ninguna pregunta."
    ),
    "config.telegram.whitelist.identifier": "Identificador de Telegram de la persona, solo cifras.",
    "config.telegram.whitelist.name": "Nombre de la persona, solo como orientación.",
    "config.telegram.deadline_s": (
        "El equipo de escaneo espera a Telegram como máximo este número de segundos en cada "
        "llamada."
    ),
    "config.telegram.language.max_duration_s": (
        "Mensaje de voz más largo, en segundos, que se convierte en texto. Si dura más, se "
        "comunica a la persona que era demasiado largo."
    ),
    "config.telegram.language.language": (
        "Idioma en el que se habla, como código, por ejemplo «de» o «en». No se detecta "
        "automáticamente."
    ),
    "config.telegram.language.model": (
        "Modelo con el que el equipo de escaneo convierte la voz en texto. Se descarga de internet "
        "la primera vez que se usa, y eso tarda un poco."
    ),
    "config.telegram.language.beam": (
        "El reconocimiento de voz sigue en paralelo este número de lecturas posibles; con más es "
        "más minucioso y tarda más."
    ),
    "config.telegram.language.pause_detect": (
        "Activado = las pausas se saltan, para que el reconocimiento de voz no invente texto "
        "durante el silencio."
    ),
    "config.telegram.attachment_mb": (
        "Archivo original más grande, en MB, que se envía con una respuesta; los más grandes no se "
        "envían. Telegram acepta de un bot 50 MB como máximo."
    ),
    # Página de la interfaz de administración
    "admin.page.telegram.title": "Telegram",
    "admin.page.telegram.intro": (
        "El personal pregunta en la aplicación de Telegram, por escrito o con un mensaje de voz. "
        "Para ello, la empresa crea un bot propio en Telegram. El equipo de escaneo recoge allí "
        "las preguntas y responde en el mismo chat."
    ),
    "admin.section.telegram.allowed.title": "Quién puede preguntar",
    "admin.section.telegram.allowed.text": (
        "Cualquiera puede escribir al bot, pero solo reciben respuesta las personas de la lista. "
        "Quien es nuevo le envía un mensaje de texto. Después consultas aquí en Telegram quién ha "
        "escrito, la persona aparece entre los remitentes desconocidos y la autorizas."
    ),
    "admin.section.telegram.connection.title": "Conexión",
    "admin.section.telegram.connection.text": (
        "Telegram te da la clave cuando creas el bot. Trátala como una contraseña."
    ),
    "admin.section.telegram.voice.title": "Mensajes de voz",
    "admin.section.telegram.voice.text": (
        "El propio equipo de escaneo convierte la voz en texto. Los mensajes largos tardan más."
    ),
    "admin.section.telegram.actions.title": "Comprobar y empezar",
    "admin.section.telegram.actions.text": (
        "La comprobación consulta al bot con la clave guardada y no lee ningún mensaje. Al final, "
        "cuando ya haya alguien en la lista, creas una vez el puntero de lectura: solo se responde "
        "a lo que llega después."
    ),
    "admin.confirm.telegram.read_pointer": (
        "Todo lo recibido hasta ahora queda sin respuesta. ¿Crear el puntero de lectura?"
    ),
    "admin.secret.telegram_token": "Clave del bot",
    "admin.label.telegram.whitelist": "Personas autorizadas",
    "admin.label.telegram.whitelist.identifier": "Identificador",
    "admin.label.telegram.whitelist.name": "Nombre",
    "admin.label.telegram.deadline_s": "Plazo máximo por llamada",
    "admin.unit.telegram.deadline_s": "segundos",
    "admin.label.telegram.attachment_mb": "Archivo más grande en una respuesta",
    "admin.unit.telegram.attachment_mb": "MB",
    "admin.label.telegram.language.max_duration_s": "Mensaje de voz más largo",
    "admin.unit.telegram.language.max_duration_s": "segundos",
    "admin.label.telegram.language.language": "Idioma",
    "admin.label.telegram.language.model": "Modelo del reconocimiento de voz",
    "admin.label.telegram.language.beam": "Amplitud de búsqueda",
    "admin.label.telegram.language.pause_detect": "Detectar pausas",
}
