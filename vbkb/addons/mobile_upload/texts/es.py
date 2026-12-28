"""Spanish display texts del paquete `mobile_upload`: only `TEXTS`, no code."""

TEXTS: dict[str, str] = {
    # Antworten an den Absender
    "mobile_upload.store": "Guardado: {path}",
    "mobile_upload.not_store": "No guardado: {name} — {reason}",
    "mobile_upload.locked": (
        "Este identificador está bloqueado para guardar; no se ha guardado nada."
    ),
    # Motivos por los que un archivo no se guarda
    "mobile_upload.reason.macro": "documento de Office con macros, nunca se acepta",
    "mobile_upload.reason.executable": "archivo ejecutable, nunca se acepta",
    "mobile_upload.reason.extension": "el tipo de archivo «{extension}» no está permitido",
    "mobile_upload.reason.none_extension": "archivo sin extensión, tipo de archivo desconocido",
    "mobile_upload.reason.none_office": "no es un documento de Office legible",
    "mobile_upload.reason.too_large": "mayor de {limit} MB",
    "mobile_upload.reason.upper_limit": "alcanzado el límite de {limit} archivos al día",
    "mobile_upload.reason.none_target": "la IA no ha indicado ningún destino",
    "mobile_upload.reason.too_long": "la IA no ha encontrado ningún destino en {seconds} s",
    "mobile_upload.reason.target": "el destino «{target}» no es válido: {reason}",
    "mobile_upload.reason.folder_missing": (
        "la carpeta «{rel_path}» no existe en ninguna unidad del servidor de datos (buscada en: "
        "{locations}); nunca se crean carpetas"
    ),
    "mobile_upload.reason.several_folders": (
        "la carpeta «{rel_path}» existe varias veces ({places}); vuelve a enviar el archivo e "
        "indica el lugar en el mensaje"
    ),
    "mobile_upload.reason.present": (
        "en el destino ya hay un archivo con este nombre ({path}); nunca se sobrescribe"
    ),
    "mobile_upload.reason.forbidden": "destino no permitido ({reason})",
    "mobile_upload.reason.write_permission": (
        "sin permiso de escritura en el servidor de datos ({reason})"
    ),
    "mobile_upload.none_volume": "(ninguna unidad configurada)",
    # Befehle: Kurztext in der Befehlsliste
    "mobile_upload.cli.storage_take_back.help": (
        "Bloquear un identificador para el envío desde el móvil y poner en cuarentena lo que ha "
        "guardado desde un momento dado (lo no modificado se retira, lo editado solo se lista)."
    ),
    # Commands: messages in the terminal
    "mobile_upload.cli.identifier_empty": (
        "No se ha indicado ningún identificador; no se ha bloqueado nada."
    ),
    "mobile_upload.cli.not_readable": "Configuración no legible: {reason}",
    "mobile_upload.cli.not_enabled": "El envío desde el móvil no está activado ({setting}).",
    "mobile_upload.cli.not_written": "Bloqueo no guardado, no se ha retirado nada: {reason}",
    "mobile_upload.cli.locked_new": (
        "Identificador {identifier} bloqueado para guardar ({setting})."
    ),
    "mobile_upload.cli.already_locked": (
        "El identificador {identifier} ya está bloqueado ({setting})."
    ),
    "mobile_upload.cli.remove": "CUARENTENA {path} → {new}",
    "mobile_upload.cli.change": (
        "MODIFICADO {path}: editado después de guardarlo, se queda donde está — revisar a mano"
    ),
    "mobile_upload.cli.missing": "FALTA {path}: ya no está en el servidor de datos",
    "mobile_upload.cli.summary": (
        "Retirada de {identifier} desde {since}: {out} a cuarentena ({folder}), {change} "
        "modificados, {missing} faltan."
    ),
    # Explanations of the settings (config reference, `vbkb config-reference`)
    "config.mobile_upload.file_type": (
        "Tipos de archivo que se pueden guardar desde fuera, como extensiones sin punto. Los tipos "
        "de programa conocidos y los archivos de Office con macros se rechazan aunque estén en "
        "esta lista; los archivos comprimidos (ZIP) no se descomprimen, y los programas que "
        "contengan pasan inadvertidos."
    ),
    "config.mobile_upload.max_mb": "Archivo más grande, en MB, que se guarda desde fuera.",
    "config.mobile_upload.per_day": (
        "Una persona puede guardar como máximo este número de archivos por día natural, contados "
        "por separado para correo y Telegram; 0 = ninguno."
    ),
    "config.mobile_upload.blocked_folders": (
        "Activado = desde fuera también se puede guardar en carpetas bloqueadas o excluidas de la "
        "lectura. Desactivado = el archivo no se guarda ahí y quien lo envía recibe la respuesta "
        "de que la carpeta no existe; el motivo real solo figura en el registro."
    ),
    "config.mobile_upload.locked": (
        "Direcciones de correo e identificadores de Telegram de los que ya no se guarda nada. Al "
        "retirar lo que guardó una persona, también se bloquea a esa persona, que entonces también "
        "aparece aquí."
    ),
    # Página de la interfaz de administración
    "admin.page.mobile_upload.title": "Envío desde el móvil",
    "admin.page.mobile_upload.intro": (
        "El personal puede enviar fotos y documentos por correo o Telegram y hacer que se guarden "
        "en un caso. Aquí limitas lo que se acepta."
    ),
    "admin.section.mobile_upload.limits.title": "Límites",
    "admin.section.mobile_upload.limits.text": (
        "Limita lo que llega al servidor de datos: tamaño, número y tipo de los archivos, y "
        "si se guarda en carpetas bloqueadas. No es un control de virus."
    ),
    "admin.section.mobile_upload.locked.title": "Personas bloqueadas",
    "admin.section.mobile_upload.locked.text": (
        "Por ejemplo, tras perder un teléfono: de estas personas ya no se guarda nada. Una entrada "
        "hecha a mano no retira lo que ya está guardado. Si todavía pueden hacer preguntas lo "
        "decide la lista de las páginas «Correo» y «Telegram»."
    ),
    "admin.label.mobile_upload.max_mb": "Archivo más grande",
    "admin.unit.mobile_upload.max_mb": "MB",
    "admin.label.mobile_upload.per_day": "Archivos por persona y día",
    "admin.unit.mobile_upload.per_day": "archivos",
    "admin.label.mobile_upload.file_type": "Tipos de archivo permitidos",
    "admin.label.mobile_upload.blocked_folders": "Guardar en carpetas bloqueadas",
    "admin.label.mobile_upload.locked": "Identificadores bloqueados",
}
