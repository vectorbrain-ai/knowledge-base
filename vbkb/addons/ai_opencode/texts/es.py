"""Spanish display texts of the package `ai_opencode`: only `TEXTS`, no code."""

TEXTS: dict[str, str] = {
    # Label in the choice of `vbkb ai-agent`
    "ai_opencode.agent_label": "opencode – cualquier modelo: clave de API, local o gratis",
    # Hint on free models (setup questions, check)
    "ai_opencode.free_hint": (
        "Los modelos con -free en el nombre y los proveedores gratuitos envían tus datos a un "
        "servidor ajeno: úsalos solo con datos de prueba."
    ),
    # Setup questions (`vbkb ai-agent`)
    "ai_opencode.questions.ask": (
        "Modelo para todos los tipos de tarea (proveedor/modelo, Enter lo mantiene)"
    ),
    "ai_opencode.questions.invalid": "Escribe el modelo como proveedor/modelo, sin espacios.",
    "ai_opencode.questions.written": "Guardado: {values}",
    "ai_opencode.questions.unchanged": "Modelo sin cambios.",
    "ai_opencode.questions.nothing_written": "No se ha escrito nada: {reason}",
    "ai_opencode.questions.not_chosen": "esta configuración no usa el conector de opencode",
    "ai_opencode.questions.later": (
        'Para cambiarlo más tarde: {example} <proveedor/modelo> --reason "…" — un modelo por '
        "tipo de tarea con ai_opencode.<tipo de tarea>.model; se aplica a partir de la próxima "
        "ronda."
    ),
    # Check notices (`vbkb check`)
    "ai_opencode.check.program_missing": (
        "No se ha encontrado el programa {program}: instala opencode o indica su ruta con "
        'vbkb set {setting} <ruta> --reason "…"'
    ),
    "ai_opencode.check.no_model_all": (
        "No hay ningún modelo configurado: no se inicia ninguna sesión de IA. Configura uno con "
        'vbkb set {setting} <proveedor/modelo> --reason "…"'
    ),
    "ai_opencode.check.no_model": (
        "No hay ningún modelo configurado para: {task_types}; estas sesiones de IA no se inician. "
        'Configura uno con vbkb set {setting} <proveedor/modelo> --reason "…" o por tipo de '
        "tarea con ai_opencode.<tipo de tarea>.model"
    ),
    "ai_opencode.check.free_model": "Modelo gratuito configurado ({models}): {hint}",
    "ai_opencode.check.managed": (
        "Se ha encontrado una configuración central de opencode ({place}): puede anular el límite "
        "de escritura de las sesiones de IA"
    ),
    "ai_opencode.check.managed_rules": (
        "La configuración central de opencode {place} fija permisos o agentes: puede anular el "
        "límite de escritura de las sesiones de IA; elimina esas entradas allí"
    ),
    "ai_opencode.check.environment": (
        "Definido en el entorno: {variables}. Las sesiones de IA lo vacían, pero en otros "
        "sitios puede anular la configuración de opencode"
    ),
    "ai_opencode.check.user_file_unreadable": (
        "No se puede leer la configuración global de opencode; no se aplican las entradas de "
        "proveedores: {reason}"
    ),
    "ai_opencode.check.agents_skills": (
        "Las skills de {folder} también se cargan en las sesiones de IA: guarda las skills en "
        "otro sitio, por ejemplo en la carpeta de configuración de opencode"
    ),
    # Reasons of a failed session (`call`) — fault "AI stopped", notice board
    "ai_opencode.reason.no_model": (
        "No hay ningún modelo configurado: configura uno con "
        '`vbkb set {setting} <proveedor/modelo> --reason "…"`'
    ),
    "ai_opencode.reason.program_missing": "No se ha encontrado el programa {program}",
    "ai_opencode.reason.start_failed": "No se ha podido iniciar {program}: {reason}",
    "ai_opencode.reason.limit": "Límite: {notice}",
    "ai_opencode.reason.unreachable": "Proveedor no disponible: {notice}",
    "ai_opencode.reason.no_route": "Modelo no disponible: {notice}",
    "ai_opencode.reason.login": "El proveedor ha rechazado el inicio de sesión: {notice}",
    "ai_opencode.reason.error": "Error de la IA: {notice}",
    "ai_opencode.reason.deadline": "Plazo de {deadline_s} s superado",
    "ai_opencode.reason.cut_off": "La IA no ha terminado su respuesta (opencode: {word})",
    "ai_opencode.reason.no_answer": "sin respuesta (código de salida {return_value})",
    "ai_opencode.reason.no_answer_notice": (
        "sin respuesta (código de salida {return_value}): {notice}"
    ),
    # Explanations of the settings (config reference, `vbkb config-reference`)
    "config.ai_opencode.model": (
        "Modelo para todos los tipos de tarea, tal como lo nombra opencode (proveedor/modelo); "
        "vacío = no se inicia ninguna sesión de IA."
    ),
    "config.ai_opencode.initial_fill.model": (
        "Modelo para la carga inicial de un expediente (también recarga y «Hola»); vacío = "
        "ai_opencode.model."
    ),
    "config.ai_opencode.update.model": (
        "Modelo para la actualización de un expediente; vacío = ai_opencode.model."
    ),
    "config.ai_opencode.key_facts.model": (
        "Modelo para los datos clave a partir de los datos de los documentos; vacío = "
        "ai_opencode.model."
    ),
    "config.ai_opencode.parties.model": (
        "Modelo para los partes a partir de las menciones; vacío = ai_opencode.model."
    ),
    "config.ai_opencode.calibration.model": (
        "Modelo para la calibración; vacío = ai_opencode.model."
    ),
    "config.ai_opencode.documents.model": (
        "Modelo para las palabras clave y los datos de cada documento; vacío = ai_opencode.model."
    ),
    "config.ai_opencode.check.model": (
        "Modelo para la comprobación de un texto de terceros (sin herramientas); vacío = "
        "ai_opencode.model."
    ),
    "config.ai_opencode.inquiry.model": (
        "Modelo para la consulta a la memoria (solo lectura); vacío = ai_opencode.model."
    ),
    "config.ai_opencode.program": (
        "El programa opencode: un nombre se busca en la ruta de búsqueda, una ruta debe existir "
        "como archivo."
    ),
}
