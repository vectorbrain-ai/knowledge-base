"""Spanish display texts del paquete `mobile_upload`: only `TEXTS`, no code."""

TEXTS: dict[str, str] = {
    # Antworten an den Absender
    "mobile_upload.store": "Archivado: {path}",
    "mobile_upload.not_store": "No archivado: {name} — {reason}",
    "mobile_upload.locked": (
        "Este identificador está bloqueado para archivar; no se ha archivado nada."
    ),
    # Motivos por los que un archivo no se archiva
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
        "archivado desde un momento dado (lo no modificado se retira, lo editado solo se lista)."
    ),
    # Commands: messages in the terminal
    "mobile_upload.cli.identifier_empty": (
        "No se ha indicado ningún identificador; no se ha bloqueado nada."
    ),
    "mobile_upload.cli.not_readable": "Configuración no legible: {reason}",
    "mobile_upload.cli.not_enabled": "El envío desde el móvil no está activado ({setting}).",
    "mobile_upload.cli.not_written": "Bloqueo no guardado, no se ha retirado nada: {reason}",
    "mobile_upload.cli.locked_new": (
        "Identificador {identifier} bloqueado para archivar ({setting})."
    ),
    "mobile_upload.cli.already_locked": (
        "El identificador {identifier} ya está bloqueado ({setting})."
    ),
    "mobile_upload.cli.remove": "CUARENTENA {path} → {new}",
    "mobile_upload.cli.change": (
        "MODIFICADO {path}: editado después de archivarlo, se queda donde está — revisar a mano"
    ),
    "mobile_upload.cli.missing": "FALTA {path}: ya no está en el servidor de datos",
    "mobile_upload.cli.summary": (
        "Retirada de {identifier} desde {since}: {out} a cuarentena ({folder}), {change} "
        "modificados, {missing} faltan."
    ),
    # Explanations of the settings (config reference, `vbkb config-reference`)
    "config.mobile_upload.file_type": (
        "Tipos de archivo (extensiones sin punto) que se pueden archivar desde el móvil. Los "
        "archivos de Office con macros y los ejecutables nunca se aceptan, aunque figuren aquí; "
        "los ZIP nunca se descomprimen."
    ),
    "config.mobile_upload.max_mb": "Tamaño máximo en MB de un archivo enviado desde el móvil.",
    "config.mobile_upload.per_day": (
        "Como máximo este número de envíos por identificador y día natural (0: ninguno)."
    ),
    "config.mobile_upload.locked": (
        "Identificadores cuyos adjuntos nunca se archivan (por ejemplo, tras perder el móvil); "
        "`vbkb storage-take-back` los añade."
    ),
}
