"""Spanish display texts del paquete `mail`: only `TEXTS`, no code."""

TEXTS: dict[str, str] = {
    # Prüfung (`vbkb check`) und Lücken der Einrichtung
    "mail.missing": "falta: {setting}",
    "mail.read_pointer_missing": (
        "Canal de correo: falta el puntero de lectura — créalo con: vbkb mail-read-pointer (lo "
        "recibido hasta entonces queda sin respuesta)"
    ),
    # Geheimnisse: wofür (in der Meldung über ein fehlendes Geheimnis)
    "mail.secret.imap_pass": "contraseña del correo entrante para preguntas por correo",
    "mail.secret.smtp_pass": "contraseña del correo saliente para preguntas por correo",
    "mail.secret.secret_code": (
        "código secreto que debe figurar en el texto de cada pregunta por correo"
    ),
    "mail.secret_missing": (
        "Falta el secreto {name} en el archivo de secretos {file} ({for_what}) — añade allí la "
        "línea `{name}=…`."
    ),
    "mail.secret_missing_without_file": (
        "Falta el secreto {name} ({for_what}): no hay ningún archivo de secretos en la "
        "configuración ({setting})."
    ),
    # Befehle: Kurztext in der Befehlsliste, Meldungen im Terminal
    "mail.cli.mail_check.help": (
        "Comprobar la conexión de un canal: correo entrante (solo lectura) y correo saliente (sin "
        "enviar nada)."
    ),
    "mail.cli.mail_read_pointer.help": (
        "Crear el puntero de lectura de un canal en el mensaje más reciente (--new: volver a crear "
        "uno existente); lo recibido hasta entonces queda sin respuesta."
    ),
    "mail.cli.not_enabled": "El módulo mail no está en {setting} — el canal está desactivado.",
    "mail.cli.not_readable": "Configuración no legible: {reason}",
    "mail.cli.busy": (
        "El canal de correo está trabajando ahora mismo (servicio) — inténtalo de nuevo en un "
        "minuto."
    ),
    "mail.cli.created": (
        "Puntero de lectura del canal de correo creado: mark={mark}. Lo recibido hasta entonces "
        "queda sin respuesta."
    ),
    "mail.cli.exists": (
        "El puntero de lectura del canal de correo ya existe (mark={mark}) — sin cambios. Solo se "
        "vuelve a crear con --new; las preguntas desde la última ejecución quedarían sin respuesta."
    ),
    "mail.cli.mailbox_not_reachable": "Canal de correo: {reason}",
    "mail.cli.incomplete": "El canal de correo no está configurado del todo — {reason}",
    "mail.cli.setup_missing": "El canal de correo no está configurado del todo — {gaps}",
    "mail.cli.incoming_ok": (
        "Correo entrante {host}: inicio de sesión correcto, carpeta {folder} abierta en solo "
        "lectura (validez {valid}, número más alto {uid})."
    ),
    "mail.cli.incoming_failed": "Correo entrante: {reason}",
    "mail.cli.outgoing_ok": (
        "Correo saliente {host}: inicio de sesión correcto (no se ha enviado nada)."
    ),
    "mail.cli.outgoing_failed": "Correo saliente {host}: {reason}",
    "mail.cli.without_fact": "sin indicar",
    # Explanations of the settings (config reference, `vbkb config-reference`)
    "config.mail.whitelist": (
        "Quién puede preguntar por correo: por entrada, la dirección del remitente (identificador, "
        "da igual mayúsculas o minúsculas) y un nombre. Obligatorio; además, el código secreto "
        "debe figurar en el texto del correo."
    ),
    "config.mail.whitelist.identifier": "Dirección de remitente de la persona autorizada.",
    "config.mail.whitelist.name": "Nombre de la persona autorizada, para las personas.",
    "config.mail.imap.host": "Correo entrante (IMAP), solo con cifrado directo; obligatorio.",
    "config.mail.imap.user": (
        "Usuario del correo entrante; obligatorio. La contraseña es IMAP_PASS."
    ),
    "config.mail.imap.port": "Puerto del correo entrante, con cifrado directo (normalmente 993).",
    "config.mail.imap.folder": "La única carpeta que se lee (solo lectura).",
    "config.mail.imap.deadline_s": "Tiempo máximo por conexión al correo entrante, en segundos.",
    "config.mail.smtp.host": (
        "Correo saliente (SMTP) para las respuestas, solo con cifrado directo; obligatorio."
    ),
    "config.mail.smtp.user": (
        "Usuario del correo saliente; obligatorio. La contraseña es SMTP_PASS."
    ),
    "config.mail.smtp.port": "Puerto del correo saliente, con cifrado directo (normalmente 465).",
    "config.mail.smtp.sender": (
        "Remitente de las respuestas; vacío = el usuario del correo saliente."
    ),
    "config.mail.smtp.deadline_s": "Tiempo máximo por envío, en segundos.",
    "config.mail.attachment_mb": (
        "Tamaño máximo en MB (1 MB = 1.000.000 bytes) de un archivo que se adjunta como original a "
        "una respuesta; los mayores no se envían."
    ),
    "config.mail.forwarding_prefix": (
        "Prefijos del asunto que marcan un correo reenviado (da igual mayúsculas o minúsculas). Si "
        "el correo original no va adjunto como archivo, la respuesta de archivo indica que solo se "
        "han archivado los adjuntos."
    ),
}
