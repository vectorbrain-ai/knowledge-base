"""Spanish display texts del paquete `ai_claude`: only `TEXTS`, no code."""

TEXTS: dict[str, str] = {
    # Label in the choice of `vbkb ai-agent`
    "ai_claude.agent_label": "Claude Code – con suscripción de Claude",
    # Prüfmeldungen des Anschlusses (`vbkb check`)
    "ai_claude.check.new_login": (
        "ejecuta `claude setup-token` como el usuario del funcionamiento continuo{account}, adopta "
        'el token con `setx CLAUDE_CODE_OAUTH_TOKEN "<token>"` e introduce el día con `vbkb set '
        "{setting} AAAA-MM-DD`"
    ),
    "ai_claude.check.new_login_linux": (
        "ejecuta `claude setup-token` como el usuario del funcionamiento continuo{account}, "
        "escribe el token como la línea `CLAUDE_CODE_OAUTH_TOKEN=<token>` en un archivo bajo "
        "`~/.config/environment.d/` (por ejemplo `vbkb.conf`, legible solo por el usuario), "
        "ejecuta `systemctl --user daemon-reexec` y después `systemctl --user restart "
        "'vbkb-service*.service' 'vbkb-ai*.service'` (si no, los servicios en marcha no ven el "
        "token) e introduce el día con `vbkb set {setting} AAAA-MM-DD`"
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
        "{setting}: «{text}» no es un día (AAAA-MM-DD) — sin él no hay aviso previo antes de que "
        "caduque el inicio de sesión."
    ),
    "ai_claude.check.login_expired": (
        "El inicio de sesión de la IA ha caducado ({until}) — vuelve a iniciar sesión: {new_login}."
    ),
    "ai_claude.check.login_expires": (
        "El inicio de sesión de la IA caduca el {until} (quedan {days} días) — vuelve a iniciar "
        "sesión antes: {new_login}."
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
        "Modelo para escribir un expediente por primera vez, también para partes que faltan y para "
        "la pregunta de prueba de si la IA vuelve a responder."
    ),
    "config.ai_claude.initial_fill.effort": (
        "Esfuerzo (por ejemplo, low, medium o high) para escribir un expediente por primera vez, "
        "también para partes que faltan y para la pregunta de prueba de si la IA vuelve a "
        "responder."
    ),
    "config.ai_claude.update.model": "Modelo para actualizar un expediente existente.",
    "config.ai_claude.update.effort": (
        "Esfuerzo (por ejemplo, low, medium o high) para actualizar un expediente existente."
    ),
    "config.ai_claude.key_facts.model": (
        "Modelo para los datos clave de un expediente a partir de los datos de los documentos."
    ),
    "config.ai_claude.key_facts.effort": (
        "Esfuerzo (por ejemplo, low, medium o high) para los datos clave de un expediente a partir "
        "de los datos de los documentos."
    ),
    "config.ai_claude.parties.model": (
        "Modelo para las partes de un caso a partir de las menciones."
    ),
    "config.ai_claude.parties.effort": (
        "Esfuerzo (por ejemplo, low, medium o high) para las partes de un caso a partir de las "
        "menciones."
    ),
    "config.ai_claude.findings.model": (
        "Modelo para clasificar las contradicciones abiertas según el texto de filtro de la "
        "empresa."
    ),
    "config.ai_claude.findings.effort": (
        "Esfuerzo (por ejemplo, low, medium o high) para clasificar las contradicciones abiertas "
        "según el texto de filtro de la empresa."
    ),
    "config.ai_claude.calibration.model": (
        "Modelo para la calibración, es decir, las propuestas para las listas de palabras."
    ),
    "config.ai_claude.calibration.effort": (
        "Esfuerzo (por ejemplo, low, medium o high) para la calibración, es decir, las propuestas "
        "para las listas de palabras."
    ),
    "config.ai_claude.documents.model": (
        "Modelo para las palabras clave y los datos de cada documento."
    ),
    "config.ai_claude.documents.effort": (
        "Esfuerzo (por ejemplo, low, medium o high) para las palabras clave y los datos de cada "
        "documento."
    ),
    "config.ai_claude.check.model": (
        "Modelo para comprobar un texto ajeno; solo lo usan los complementos."
    ),
    "config.ai_claude.check.effort": (
        "Esfuerzo (por ejemplo, low, medium o high) para comprobar un texto ajeno; solo lo usan "
        "los complementos."
    ),
    "config.ai_claude.inquiry.model": (
        "Modelo para las respuestas a partir de los expedientes, en las que la IA solo lee; solo "
        "lo usan los complementos."
    ),
    "config.ai_claude.inquiry.effort": (
        "Esfuerzo (por ejemplo, low, medium o high) para las respuestas a partir de los "
        "expedientes, en las que la IA solo lee; solo lo usan los complementos."
    ),
    "config.ai_claude.token_create": (
        "Día del inicio de sesión de la IA en este equipo (AAAA-MM-DD); vacío = sin aviso previo."
    ),
    "config.ai_claude.token_valid_days": (
        "El inicio de sesión de la IA es válido durante este número de días."
    ),
    "config.ai_claude.token_early_warning_days": (
        "Se avisa este número de días antes de que caduque el inicio de sesión; 0 = sin aviso "
        "previo."
    ),
    "config.ai_claude.login_account": (
        "Dirección de correo de la cuenta de la IA; los mensajes sobre el inicio de sesión la "
        "nombran, para que quede claro a qué cuenta se refieren. Vacío = los mensajes no nombran "
        "ninguna cuenta."
    ),
    "config.ai_claude.program": (
        "El programa Claude Code: un nombre se busca en la ruta de búsqueda, una ruta debe existir "
        "como archivo."
    ),
    "config.ai_claude.folder": (
        "En esta carpeta busca el equipo de escaneo el archivo de inicio de sesión de Claude Code. "
        "Pertenece al usuario con el que trabaja el equipo de escaneo."
    ),
    # Page of the admin interface
    "admin.page.ai_claude.title": "Claude Code",
    "admin.page.ai_claude.intro": "Funciona con una suscripción de Claude.",
    "admin.section.ai_claude.models.title": "Modelo y esfuerzo por tarea",
    "admin.section.ai_claude.models.text": (
        "No todas las tareas necesitan el modelo más potente. Los modelos más potentes y un "
        "esfuerzo mayor trabajan más a fondo, pero consumen más cuota. Los valores por defecto son "
        "nuestra recomendación. Para escribir un expediente por primera vez, los datos clave, las "
        "partes y las palabras clave de cada documento, cada valor por defecto es el ajuste más "
        "económico que dio un resultado correcto en nuestros casos de prueba."
    ),
    "admin.row.ai_claude.models.initial_fill": "Escribir un expediente por primera vez",
    "admin.row.ai_claude.models.update": "Actualizar un expediente",
    "admin.row.ai_claude.models.key_facts": "Datos clave",
    "admin.row.ai_claude.models.parties": "Partes",
    "admin.row.ai_claude.models.findings": "Clasificar las contradicciones",
    "admin.row.ai_claude.models.documents": "Palabras clave y datos de cada documento",
    "admin.row.ai_claude.models.calibration": "Calibración",
    "admin.row.ai_claude.models.check": "Comprobar un texto ajeno",
    "admin.row.ai_claude.models.inquiry": "Respuestas a partir de los expedientes",
    "admin.column.ai_claude.models.model": "Modelo",
    "admin.column.ai_claude.models.effort": "Esfuerzo",
    "admin.section.ai_claude.login.title": "Inicio de sesión",
    "admin.section.ai_claude.login.text": (
        "La IA tiene la sesión iniciada con una cuenta, y ese inicio de sesión caduca en algún "
        "momento. Con la fecha, el equipo de escaneo puede avisar a tiempo, antes de que la IA se "
        "detenga."
    ),
    "admin.label.ai_claude.login_account": "Cuenta",
    "admin.label.ai_claude.token_create": "Sesión iniciada el",
    "admin.label.ai_claude.token_valid_days": "El inicio de sesión es válido durante",
    "admin.unit.ai_claude.token_valid_days": "días",
    "admin.label.ai_claude.token_early_warning_days": "Avisar antes",
    "admin.unit.ai_claude.token_early_warning_days": "días",
    "admin.label.ai_claude.program": "Programa Claude Code",
    "admin.label.ai_claude.folder": "Carpeta de Claude del usuario",
}
