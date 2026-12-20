"""Spanish display texts del paquete `ai_claude`: only `TEXTS`, no code."""

TEXTS: dict[str, str] = {
    # Label in the choice of `vbkb ai-agent`
    "ai_claude.agent_label": "Claude Code – con suscripción de Claude",
    # Prüfmeldungen des Anschlusses (`vbkb check`)
    "ai_claude.check.new_login": (
        "ejecuta `claude setup-token` como el usuario del funcionamiento continuo{account}, adopta "
        'el token con `setx CLAUDE_CODE_OAUTH_TOKEN "<token>"` e introduce el día con `vbkb set '
        "{setting} YYYY-MM-DD`"
    ),
    "ai_claude.check.new_login_linux": (
        "ejecuta `claude setup-token` como el usuario del funcionamiento continuo{account}, "
        "escribe el token como la línea `CLAUDE_CODE_OAUTH_TOKEN=<token>` en un archivo bajo "
        "`~/.config/environment.d/` (por ejemplo `vbkb.conf`, legible solo por el usuario), "
        "ejecuta `systemctl --user daemon-reexec` y después `systemctl --user restart "
        "vbkb-service vbkb-ai` (si no, los servicios en marcha no ven el token) e introduce el "
        "día con `vbkb set {setting} YYYY-MM-DD`"
    ),
    "ai_claude.check.new_login_account": " (cuenta {account})",
    "ai_claude.check.program_missing": (
        "Programa de la IA no encontrado ({setting}: {program}) — así no puede iniciarse ninguna "
        "sesión de IA; instala Claude Code o introduce la ruta con `vbkb set {setting} <ruta>`."
    ),
    "ai_claude.check.login_missing": (
        "Falta el inicio de sesión de la IA en este equipo (ni CLAUDE_CODE_OAUTH_TOKEN ni {file}) "
        "— {new_login}."
    ),
    "ai_claude.check.day_invalid": (
        "{setting}: «{text}» no es un día (YYYY-MM-DD) — sin él no hay aviso previo antes de que "
        "caduque el inicio de sesión."
    ),
    "ai_claude.check.login_expired": (
        "El inicio de sesión de la IA ha caducado ({until}) — vuelve a iniciar sesión: {new_login}."
    ),
    "ai_claude.check.login_expires": (
        "El inicio de sesión de la IA caduca el {until} (quedan {days} días) — vuelve a iniciar "
        "sesión antes: {new_login}."
    ),
    "ai_claude.check.settings_unreadable": (
        "Ajustes de Claude {file}: no se pueden comprobar ({error}) — no se sabe si una regla de "
        "permisos anula la protección contra escritura de la sesión del expediente."
    ),
    "ai_claude.check.rule_allows_write": (
        "Ajustes de Claude {file}: la regla de permisos «{rule}» permite escribir en la memoria "
        "({memory}) — la protección contra escritura de la sesión del expediente queda anulada; "
        "elimina allí la regla."
    ),
    # Gründe einer gescheiterten Sitzung (`call`) — Störung „KI angehalten“, Meldungsfenster
    "ai_claude.reason.program_missing": "No se ha encontrado el programa {program}",
    "ai_claude.reason.start_failed": "No se ha podido iniciar {program}: {reason}",
    "ai_claude.reason.login_expired": "Inicio de sesión de la IA caducado{account}: {notice}",
    "ai_claude.reason.login_account": " (cuenta {account})",
    "ai_claude.reason.limit": "Límite: {notice}",
    "ai_claude.reason.overload": "Sobrecarga: {notice}",
    "ai_claude.reason.without_text": "error sin texto",
    "ai_claude.reason.no_answer": "sin respuesta (código de salida {return_value})",
    "ai_claude.reason.no_answer_notice": (
        "sin respuesta (código de salida {return_value}): {notice}"
    ),
    # Explanations of the settings (config reference, `vbkb config-reference`)
    "config.ai_claude.initial_fill.model": (
        "Modelo para la carga inicial de un expediente (también recarga y «Hola»)."
    ),
    "config.ai_claude.initial_fill.effort": (
        "Nivel de razonamiento para la carga inicial de un expediente (también recarga y «Hola») "
        "(low, medium, high)."
    ),
    "config.ai_claude.update.model": "Modelo para la actualización de un expediente.",
    "config.ai_claude.update.effort": (
        "Nivel de razonamiento para la actualización de un expediente (low, medium, high)."
    ),
    "config.ai_claude.key_facts.model": (
        "Modelo para los datos clave a partir de los datos de los documentos."
    ),
    "config.ai_claude.key_facts.effort": (
        "Nivel de razonamiento para los datos clave a partir de los datos de los documentos (low, "
        "medium, high)."
    ),
    "config.ai_claude.parties.model": "Modelo para los partes a partir de las menciones.",
    "config.ai_claude.parties.effort": (
        "Nivel de razonamiento para los partes a partir de las menciones (low, medium, high)."
    ),
    "config.ai_claude.calibration.model": "Modelo para la calibración.",
    "config.ai_claude.calibration.effort": (
        "Nivel de razonamiento para la calibración (low, medium, high)."
    ),
    "config.ai_claude.documents.model": (
        "Modelo para las palabras clave y los datos de cada documento."
    ),
    "config.ai_claude.documents.effort": (
        "Nivel de razonamiento para las palabras clave y los datos de cada documento (low, medium, "
        "high)."
    ),
    "config.ai_claude.check.model": (
        "Modelo para la comprobación de un texto de terceros (sin herramientas)."
    ),
    "config.ai_claude.check.effort": (
        "Nivel de razonamiento para la comprobación de un texto de terceros (sin herramientas) "
        "(low, medium, high)."
    ),
    "config.ai_claude.inquiry.model": "Modelo para la consulta a la memoria (solo lectura).",
    "config.ai_claude.inquiry.effort": (
        "Nivel de razonamiento para la consulta a la memoria (solo lectura) (low, medium, high)."
    ),
    "config.ai_claude.token_create": (
        "Día del inicio de sesión de la IA en este equipo (YYYY-MM-DD); vacío = sin aviso previo."
    ),
    "config.ai_claude.token_valid_days": (
        "El inicio de sesión de la IA es válido durante este número de días."
    ),
    "config.ai_claude.token_early_warning_days": (
        "Se avisa este número de días antes de que caduque el inicio de sesión."
    ),
    "config.ai_claude.login_account": (
        "Dirección de correo de la cuenta de IA que nombra un inicio de sesión caducado; vacío = "
        "ninguna."
    ),
    "config.ai_claude.program": (
        "El programa Claude Code: un nombre se busca en la ruta de búsqueda, una ruta debe existir "
        "como archivo."
    ),
    "config.ai_claude.folder": (
        "Carpeta con los ajustes de Claude y el archivo de inicio de sesión del usuario con el que "
        "se ejecuta el servicio."
    ),
    "config.ai_claude.computer_settings": (
        "Ajustes de Claude para todos los usuarios de este equipo; vacío = ninguno."
    ),
}
