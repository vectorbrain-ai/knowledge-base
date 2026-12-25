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
        "Falta el secreto {name} ({for_what}) — establécelo en la administración con «Establecer» "
        "o añade la línea `{name}=…` al archivo {file}."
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
    "mail.cli.not_enabled": "El complemento mail no está en {setting} — el canal está desactivado.",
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
        "El puntero de lectura del canal de correo ya existe (mark={mark}) — sin cambios. Si se "
        "vuelve a crear, las preguntas desde la última ejecución quedan sin respuesta."
    ),
    "mail.cli.exists_command": "Para volver a crearlo: vbkb mail-read-pointer --new",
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
        "Quién puede preguntar por correo, además del código secreto en el correo: por entrada, la "
        "dirección del remitente y un nombre; en la dirección no importan mayúsculas ni "
        "minúsculas. Sin ninguna entrada no se recoge ningún correo."
    ),
    "config.mail.whitelist.identifier": "Dirección desde la que llegan las preguntas.",
    "config.mail.whitelist.name": "Nombre de la persona, solo como orientación.",
    "config.mail.imap.host": (
        "Servidor del correo entrante (IMAP); obligatorio. La conexión siempre va cifrada "
        "directamente."
    ),
    "config.mail.imap.user": "Nombre de usuario del correo entrante; obligatorio.",
    "config.mail.imap.port": "Puerto del correo entrante, cifrado directamente; normalmente 993.",
    "config.mail.imap.folder": (
        "Carpeta del buzón de la que se leen las preguntas. En ella no se cambia nada."
    ),
    "config.mail.imap.deadline_s": (
        "El equipo de escaneo espera como máximo este número de segundos una respuesta del "
        "servidor de correo entrante."
    ),
    "config.mail.smtp.host": (
        "Servidor del correo saliente (SMTP) para las respuestas; obligatorio. La conexión siempre "
        "va cifrada directamente."
    ),
    "config.mail.smtp.user": "Nombre de usuario del correo saliente; obligatorio.",
    "config.mail.smtp.port": "Puerto del correo saliente, cifrado directamente; normalmente 465.",
    "config.mail.smtp.sender": (
        "Dirección del remitente de las respuestas; vacío = el nombre de usuario del correo "
        "saliente."
    ),
    "config.mail.smtp.deadline_s": (
        "El equipo de escaneo espera como máximo este número de segundos una respuesta del "
        "servidor de correo saliente."
    ),
    "config.mail.attachment_mb": (
        "Archivo original más grande, en MB, que se adjunta a una respuesta. Los más grandes no se "
        "envían."
    ),
    "config.mail.forwarding_prefix": (
        "Si el asunto empieza por uno de estos prefijos, el correo cuenta como reenviado; no "
        "importan mayúsculas ni minúsculas. Si el correo original no va adjunto como archivo, la "
        "respuesta a un envío dice que solo se guardan los adjuntos."
    ),
    # Página de la interfaz de administración
    "admin.page.mail.title": "Correo",
    "admin.page.mail.intro": (
        "El personal escribe su pregunta a un buzón propio y recibe la respuesta por correo. Para "
        "ello, el equipo de escaneo necesita el correo entrante para recoger las preguntas y el "
        "correo saliente para responderlas."
    ),
    "admin.section.mail.allowed.title": "Quién puede preguntar",
    "admin.section.mail.allowed.text": (
        "La dirección de un remitente se puede falsificar. Por eso deben cumplirse dos cosas: la "
        "dirección está en la lista y el código secreto está en el texto del correo."
    ),
    "admin.section.mail.incoming.title": "Correo entrante",
    "admin.section.mail.incoming.text": (
        "El buzón al que se envían las preguntas. El equipo de escaneo solo lee en él."
    ),
    "admin.section.mail.outgoing.title": "Correo saliente",
    "admin.section.mail.outgoing.text": (
        "El servidor por el que se envían las respuestas. A menudo es el mismo proveedor que el "
        "del correo entrante."
    ),
    "admin.section.mail.attachments.title": "Adjuntos",
    "admin.section.mail.attachments.text": (
        "Hasta qué tamaño se adjunta un archivo original a una respuesta. Muchos buzones no "
        "aceptan correos muy grandes."
    ),
    "admin.section.mail.actions.title": "Comprobar y empezar",
    "admin.section.mail.actions.text": (
        "La comprobación inicia sesión con los valores guardados y muestra si funciona en los dos "
        "servidores; no se envía nada. Al final creas una vez el puntero de lectura: solo se "
        "responde a lo que llega después."
    ),
    "admin.confirm.mail.read_pointer": (
        "Todo lo recibido hasta ahora queda sin respuesta. ¿Crear el puntero de lectura?"
    ),
    "admin.secret.geheimcode": "Código secreto en el texto del correo",
    "admin.secret.imap_pass": "Contraseña del correo entrante",
    "admin.secret.smtp_pass": "Contraseña del correo saliente",
    "admin.label.mail.whitelist": "Personas autorizadas",
    "admin.label.mail.whitelist.identifier": "Dirección de correo",
    "admin.label.mail.whitelist.name": "Nombre",
    "admin.label.mail.imap.host": "Servidor",
    "admin.label.mail.imap.user": "Nombre de usuario",
    "admin.label.mail.imap.port": "Puerto",
    "admin.label.mail.imap.folder": "Carpeta",
    "admin.label.mail.imap.deadline_s": "Plazo máximo",
    "admin.unit.mail.imap.deadline_s": "segundos",
    "admin.label.mail.smtp.host": "Servidor",
    "admin.label.mail.smtp.user": "Nombre de usuario",
    "admin.label.mail.smtp.port": "Puerto",
    "admin.label.mail.smtp.sender": "Remitente",
    "admin.label.mail.smtp.deadline_s": "Plazo máximo",
    "admin.unit.mail.smtp.deadline_s": "segundos",
    "admin.label.mail.attachment_mb": "Archivo más grande en una respuesta",
    "admin.unit.mail.attachment_mb": "MB",
    "admin.label.mail.forwarding_prefix": "Prefijos de correos reenviados",
}
