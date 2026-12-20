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
        "Falta el secreto {name} en el archivo de secretos {file} ({for_what}) — añade allí la "
        "línea `{name}=…`."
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
        "El módulo telegram no está en {setting} — el canal está desactivado."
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
        "El puntero de lectura del canal de Telegram ya existe (mark={mark}) — sin cambios. Solo "
        "se vuelve a crear con --new; las preguntas desde la última ejecución quedarían sin "
        "respuesta."
    ),
    "telegram.cli.not_reachable": "Canal de Telegram: {reason}",
    "telegram.cli.incomplete": "El canal de Telegram no está configurado del todo — {reason}",
    "telegram.cli.setup_missing": "El canal de Telegram no está configurado del todo — {gaps}",
    "telegram.cli.bot_ok": "Telegram: el bot @{name} responde (no se ha leído ni confirmado nada).",
    "telegram.cli.key_reject": "Telegram: clave del bot rechazada ({reason})",
    "telegram.cli.bot_failed": "Telegram: {reason}",
    "telegram.cli.unknown": "desconocido: {identifier} ({name})",
    "telegram.cli.unknown_figure": (
        "{figure} remitente(s) desconocido(s) anotado(s) — autorizar con: vbkb release telegram "
        "<identifier> <name>"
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
        "Quién puede preguntar por Telegram: por entrada, el identificador de Telegram (cifras, "
        "como texto entre comillas) y un nombre. Obligatorio; los compañeros nuevos se añaden con "
        "vbkb telegram-look-up y vbkb release."
    ),
    "config.telegram.whitelist.identifier": (
        "Identificador de Telegram de la persona autorizada (cifras, como texto)."
    ),
    "config.telegram.whitelist.name": "Nombre de la persona autorizada, para las personas.",
    "config.telegram.deadline_s": "Tiempo máximo por llamada a Telegram, en segundos.",
    "config.telegram.language.max_duration_s": (
        "Duración máxima en segundos de un mensaje de voz que se procesa; los más largos reciben "
        "el aviso «demasiado largo», sin descargarse."
    ),
    "config.telegram.language.language": (
        "Idioma del reconocimiento de voz (fijo, sin detección automática)."
    ),
    "config.telegram.language.model": "Modelo del reconocimiento de voz.",
    "config.telegram.language.beam": "Amplitud de búsqueda del reconocimiento de voz.",
    "config.telegram.language.pause_detect": (
        "Detección de pausas del reconocimiento de voz (evita texto inventado en los silencios)."
    ),
    "config.telegram.attachment_mb": (
        "Tamaño máximo en MB (1 MB = 1.000.000 bytes) de un archivo que acompaña a una respuesta "
        "como original; los mayores no se envían (Telegram acepta como máximo 50 MB de los bots)."
    ),
}
