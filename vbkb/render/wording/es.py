"""Spanish wording of the core: `NAME` and `TEXTS`, no code."""

# The name of the language in the (English) job to the AI.
NAME = "Spanish"

# Defaults of settings that depend on the language (key = setting, `registry.default_value`).
# Every setting marked in the registry stands here; a company value overrides it.
DEFAULTS: dict[str, object] = {
    "features.facts.months": [
        "enero",
        "febrero",
        "marzo",
        "abril",
        "mayo",
        "junio",
        "julio",
        "agosto",
        "septiembre",
        "octubre",
        "noviembre",
        "diciembre",
    ],
    # Date forms besides ISO (fixed in the code): "3 de marzo de 2026", "3 mar 2026"; D/M/YYYY
    # ("3/3/2026", "03/03/2026", day first); D-M-YYYY ("3-3-2026").
    "features.facts.date_patterns": [
        r"(?<![\d.])(?P<day>\d{1,2})(?:\s+de)?\s+(?P<month_name>{month_name})\b\.?(?:\s+de)?,?\s+"
        r"(?P<year>\d{4})(?!\d)",
        r"(?<![\d/])(?P<day>\d{1,2})/(?P<month>\d{1,2})/(?P<year>\d{4})(?![\d/])",
        r"(?<![\d\-])(?P<day>\d{1,2})-(?P<month>\d{1,2})-(?P<year>\d{4})(?![\d\-])",
    ],
    # Between the start and the end of a period without a year at its start; dashes always count.
    "features.facts.range_words": ["a", "al", "hasta", "hasta el"],
    "features.facts.keywords": ["Plazo", "Cita", "Total", "Importe", "Fecha"],
    "features.facts.total_from": ["Oferta propia"],
    "features.facts.own_roles": ["Empresa propia"],
    "features.facts.without_fingerprint": ["Varios"],
    "features.facts.legal_forms": [
        "sociedad limitada unipersonal",
        "sociedad cooperativa",
        "sociedad limitada",
        "sociedad anónima",
        "S.L.U.",
        "S.Coop.",
        "S.L.",
        "S.A.",
        "y",
    ],
    "structure.office_words": [
        "plantilla",
        "plantillas",
        "oficina",
        "personal",
        "vacaciones",
        "archivo",
        "varios",
        "test",
    ],
    "structure.template_words": ["plantilla", "modelo"],
    "features.parties.postal_code_pattern": r"\d{5}",
    "dossier.misc_caption": "Varios",
    "ai.skill_initial_fill": "{tag}-primera-redaccion",
    "ai.skill_refresh": "{tag}-actualizacion",
    "dossier.value_lists": [{"name": "roles", "values": ["Cliente", "Empresa propia"]}],
    # The project page (sections): only titles and captions are
    # translated; the instructions are the job to the AI and stay English.
    "dossier.page": [
        {
            "title": "Editado por el equipo de escaneo",
            "source": "script",
            "script": "edit",
        },
        {
            "title": "A. Datos clave",
            "source": "facts",
            "snippet": [
                {
                    "part": "key_data",
                    "instruction": (
                        "Key data of the case: project, scope, numbers, dates and amounts."
                    ),
                    "fields": [
                        {
                            "name": "project",
                            "type": "text",
                            "caption": "Proyecto",
                            "instruction": (
                                "Name of the project, from the folder name and the documents."
                            ),
                        },
                        {
                            "name": "scope",
                            "type": "text",
                            "caption": "Alcance",
                            "instruction": (
                                "What our own company delivers and does in this case, in one "
                                "sentence."
                            ),
                        },
                        {
                            "name": "numbers",
                            "type": "entries",
                            "caption": "Números",
                            "instruction": (
                                "Numbers of the case: whose number it is and what it reads."
                            ),
                            "subfields": [
                                {
                                    "name": "whose",
                                    "type": "text",
                                },
                                {
                                    "name": "number",
                                    "type": "text",
                                },
                            ],
                        },
                        {
                            "name": "dates",
                            "type": "entries",
                            "caption": "Fechas",
                            "instruction": (
                                "Dates of the case (validity of the quote, delivery, handover),"
                                " one occasion per line with date or period."
                            ),
                            "subfields": [
                                {
                                    "name": "what",
                                    "type": "text",
                                },
                                {
                                    "name": "date",
                                    "type": "date",
                                },
                                {
                                    "name": "period",
                                    "type": "period",
                                },
                                {
                                    "name": "moved_from",
                                    "type": "date",
                                },
                            ],
                        },
                        {
                            "name": "amounts",
                            "type": "entries",
                            "caption": "Importes",
                            "instruction": (
                                "Every version of the quote, the order, additions and the final"
                                " invoice, each with its sum; instalments not one by one."
                            ),
                            "subfields": [
                                {
                                    "name": "what",
                                    "type": "text",
                                },
                                {
                                    "name": "date",
                                    "type": "date",
                                },
                                {
                                    "name": "sum",
                                    "type": "text",
                                },
                            ],
                        },
                    ],
                },
                {
                    "part": "place",
                    "instruction": (
                        "Where the work of the case is carried out, if it has a place."
                    ),
                    "fields": [
                        {
                            "name": "location",
                            "type": "text",
                            "caption": "Localidad",
                        },
                        {
                            "name": "postcode",
                            "type": "text",
                            "caption": "Código postal",
                        },
                        {
                            "name": "address",
                            "type": "text",
                            "caption": "Dirección",
                            "instruction": "Street and house number or description.",
                        },
                    ],
                },
            ],
        },
        {
            "title": "B. De qué se trata",
            "source": "ai",
            "snippet": [
                {
                    "part": "about_what",
                    "instruction": "What the case is about, in one to three sentences.",
                    "fields": [
                        {
                            "name": "summary",
                            "type": "text",
                        },
                    ],
                },
            ],
        },
        {
            "title": "C. Partes",
            "source": "facts",
            "snippet": [
                {
                    "part": "parties",
                    "update": False,
                    "instruction": (
                        "Short version: who takes part in the case in which role, the most "
                        "important first. The full list with sources is on the parties page and"
                        " is not copied here."
                    ),
                    "fields": [
                        {
                            "name": "parties",
                            "type": "entries",
                            "subfields": [
                                {
                                    "name": "roles",
                                    "type": "values",
                                    "caption": "Rol",
                                    "value_list": "roles",
                                },
                                {
                                    "name": "company",
                                    "type": "text",
                                    "caption": "Empresa",
                                },
                                {
                                    "name": "note",
                                    "type": "text",
                                    "caption": "Nota",
                                    "instruction": "Short note on the entry, if needed.",
                                },
                            ],
                        },
                    ],
                },
            ],
        },
        {
            "title": "D. Inventario de archivos y carpetas",
            "source": "script",
            "script": "inventory",
        },
        {
            "title": "E. Estado / Puntos abiertos",
            "source": "ai",
            "snippet": [
                {
                    "part": "status",
                    "instruction": "Current state of the case and the open points.",
                    "fields": [
                        {
                            "name": "state",
                            "type": "texts",
                            "caption": "Estado",
                        },
                        {
                            "name": "open_points",
                            "type": "texts",
                            "caption": "Puntos abiertos",
                        },
                    ],
                },
            ],
        },
        {
            "title": "F. Vínculos",
            "source": "ai",
            "links": True,
            "snippet": [
                {
                    "part": "links",
                    "instruction": (
                        "Relations to other cases (follow-up and related cases, the quote of a "
                        "project and vice versa) and cross-references such as shared "
                        "identifiers or project numbers of other parties, one line each with a "
                        "short reason. No documents - they are all in the document index."
                    ),
                    "fields": [
                        {
                            "name": "links",
                            "type": "entries",
                            "subfields": [
                                {
                                    "name": "case",
                                    "type": "case",
                                    "caption": "Caso",
                                },
                                {
                                    "name": "identifier",
                                    "type": "text",
                                    "caption": "Identificador",
                                    "instruction": (
                                        "Shared identifier or project number of another party."
                                    ),
                                },
                                {
                                    "name": "reason",
                                    "type": "text",
                                    "caption": "Motivo",
                                    "instruction": "Short reason for the relation.",
                                },
                            ],
                        },
                    ],
                },
            ],
        },
        {
            "title": "Otros",
            "source": "script",
            "script": "further",
        },
    ],
    # Fields of the parties list; the instructions stay English (job to the AI).
    "features.parties.fields": [
        {
            "name": "role",
            "type": "values",
            "value_list": "roles",
            "instruction": "Role(s) in the case.",
            "caption": "Rol",
        },
        {
            "name": "company",
            "type": "text",
            "instruction": "Name of the company or person.",
            "caption": "Empresa",
        },
    ],
}

TEXTS: dict[str, str] = {
    # --- Start page: heartbeat and incidents --------------------------------------------------
    "state.last": "Última actualización {time}",
    "state.quiet": "El equipo de escaneo no ha informado desde {time}.",
    "state.missing": "No se ha encontrado ninguna señal de vida del equipo de escaneo",
    "incident.none": "Sin incidencias",
    "incident.without_state": "Sin detalles sin señal de vida",
    "incident.open": "{title} · desde {time}",
    "incident.fix": "resuelto: {title} · {period}",
    "incident.with_reason": "{title} ({reason})",
    "incident.case_failed": "{folder}: no importado, falló dos veces ({reason}) · desde {time}",
    "incident.not_written": "{what} no escrito ({reason}) · {time}",
    "incident.case_fix": "resuelto: {folder}: no importado, falló dos veces ({reason}) · {period}",
    "incident.without_reason": "sin detalles",
    "incident.ledger_not_readable": (
        "Libro de registro ilegible ({error}) — incidencias incompletas"
    ),
    # What the tick writes, as "<what> not written"
    "heartbeat.overview": "Señal de vida del resumen",
    "heartbeat.inbox": "Señal de vida en el buzón",
    # --- Fault titles -------------------------------------------------------------------------
    "fault.precheck": "No se puede acceder a {affected}",
    "fault.logout": "IA desconectada de la sesión",
    "fault.halted": "IA detenida",
    "fault.ai_from": "IA desactivada",
    "fault.quota": "Calculadora de cuota averiada",
    "fault.connector": "El conector de la IA notifica una avería",
    "fault.round": "Ronda del servicio fallida",
    "fault.encryption": "Sospecha de cifrado (ransomware)",
    "fault.mail": "Alerta: correo no enviado",
    "fault.daemon": "Daemon del complemento detenido",
    "daemon.crashed": "Complemento {addon}: el daemon {daemon} se ha bloqueado",
    "daemon.stuck": "Complemento {addon}: el daemon {daemon} atascado desde {time}",
    # --- Alert mails --------------------------------------------------------------------------
    "alert.subject": "[Base de conocimiento{company}] Equipo de escaneo: {preamble}{title}",
    "alert.preamble.new": "",
    "alert.preamble.reminder": "Recordatorio: ",
    "alert.preamble.all_clear": "resuelto: ",
    "alert.title.precheck": "no se puede acceder a {affected}",
    "alert.reminder": "La avería persiste.",
    "alert.text.precheck": (
        "Desde {time} el equipo de escaneo no puede acceder a {affected}:\n{reason}\n\nMientras "
        "tanto no ingiere nada y reintenta cada pocos minutos; en cuanto todo vuelva a estar "
        "accesible, continúa por sí mismo. Revisa la unidad, la red o el servidor."
    ),
    "alert.text.logout": (
        "La IA del equipo de escaneo tiene la sesión cerrada desde {time} ({reason}). Hasta que se "
        "vuelva a iniciar sesión, no se crean páginas de caso ni palabras clave; la importación "
        "sigue funcionando. El administrador puede iniciar sesión de nuevo en el equipo de escaneo."
    ),
    "alert.text.halted": (
        "La IA del equipo de escaneo está detenida desde {time} ({reason}). Haz que alguien "
        "compruebe si la IA está accesible y tiene saldo; si el motivo menciona el inicio de "
        "sesión, hay que volver a iniciarla."
    ),
    "alert.text.ai_from": (
        "IA desactivada: han fallado tres expedientes seguidos — revísalo y ejecuta después `vbkb "
        "ai-run --ai-reenable`.\nMotivo: {reason}\nDesde {time}."
    ),
    "alert.text.quota": (
        "La calculadora de cuota falla desde {time} ({reason}): la IA no escribe expedientes por "
        "sí sola; las peticiones del personal y la importación siguen funcionando. Haz que alguien "
        "revise el equipo de escaneo."
    ),
    "alert.text.connector": "Desde {time} el conector de la IA notifica una avería:\n{reason}",
    "alert.text.round": "La ronda del servicio falla desde {time}:\n{reason}",
    "alert.text.encryption": (
        "{reason}\nDesde {time}. El equipo de escaneo solo lo notifica; lo que se derive de ello "
        "depende de la empresa."
    ),
    "alert.text.mail": "Desde {time} la alerta no puede enviar correo:\n{reason}",
    "alert.text.daemon": (
        "Un daemon de un complemento no se está ejecutando desde {time}:\n{reason}\n\nEl equipo de "
        "escaneo lo reinicia en cada ciclo; los detalles están en el registro del daemon, en la "
        "carpeta de registros."
    ),
    "alert.display": "Estado del conector de la IA:\n{display}",
    "alert.fix": "Resuelto: {title} ({period}).",
    "alert.fix.quota": ("La calculadora de cuota vuelve a funcionar; la IA trabaja de nuevo sola."),
    "alert.fuss": (
        "El equipo de escaneo envía este correo por sí mismo. Los ajustes de la alerta están en la "
        "configuración, en features.alert."
    ),
    "alert.test.title": "Correo de prueba",
    "alert.test.text": (
        "Correo de prueba de la alerta: el envío funciona. Con la alerta activada, el equipo de "
        "escaneo notifica estos eventos:\n{triggers}"
    ),
    "alert.test.trigger": "- {title}: {when}",
    "alert.test.precheck": (
        "no se puede acceder a la memoria de la empresa, al libro de registro o a una unidad"
    ),
    "alert.test.immediately": "de inmediato",
    "alert.test.to_min": "tras {count} minutos seguidos",
    "alert.test.to_h": "tras {count} horas seguidas",
    "alert.test.disabled": "desactivada",
    "alert.test.enabled": "La alerta está activada.",
    "alert.test.is_from": "La alerta está desactivada; no se envía correo hasta que se active.",
    # --- Places of the start check ------------------------------------------------------------
    "place.memory": "la memoria de la empresa",
    "place.ledger": "el libro de registro de la carpeta de trabajo",
    "place.volume": "la unidad {type}",
    "place.and": " y ",
    # --- Start check: error lines "<place>: <state> (<path>) — <reason>" ---------------------
    "start_check.memory": "Memoria de la empresa",
    "start_check.work_dir": "Carpeta de trabajo",
    "start_check.log_folder": "Carpeta de registros",
    "start_check.volume": "Unidad {type}",
    "start_check.not_reachable": "no accesible",
    "start_check.not_writable": "no escribible",
    "start_check.none_folder": "no es una carpeta",
    "start_check.volume_empty": "vacía",
    "start_check.volume_without_folders": "no contiene subcarpetas",
    "start_check.ledger_unreadable": "libro de registro ilegible",
    # --- Overall check (`vbkb check`): missing secret, foreign check failed ---------------------
    "secret.missing": (
        "Falta el secreto {name} ({for_what}): establécelo en la administración con «Establecer» o "
        "añade la línea `{name}=…` al archivo {file}."
    ),
    "secret.missing_without_file": (
        "Falta el secreto {name} ({for_what}): no hay ningún archivo de secretos indicado en la "
        "configuración ({setting})."
    ),
    "secret.for_what_alert": "envío de avisos de avería",
    "check.connector_not_possible": "Conector de IA {name}: comprobación no posible ({reason})",
    "check.addon_not_possible": "Complemento {name}: comprobación no posible ({reason})",
    "check.required_missing": "Falta un valor obligatorio: {name}",
    "check.path_incomplete": (
        "{name} no es una ruta completa: «{text}» — indícala con unidad o raíz"
    ),
    "check.volume_in_memory": (
        "La fuente de datos {type} ({path}) está dentro de la memoria ({memory}) o es la misma "
        "carpeta: así la memoria se lee a sí misma. Usa carpetas distintas; la memoria puede estar "
        "dentro de la fuente de datos, pero no al revés."
    ),
    "check.volume_in_volume": (
        "La fuente de datos {inner} ({inner_path}) está dentro de la fuente de datos {outer} "
        "({outer_path}): sus archivos pueden leerse dos veces. Añade la carpeta en «Carpetas "
        "excluidas» de {outer}."
    ),
    "check.volume_same_name": (
        "Las unidades {first} y {second} se llaman igual: «{name}». En la búsqueda pueden faltar "
        "carpetas con el mismo nombre o archivos sueltos de la segunda. Pon un nombre propio a la "
        "segunda, {second}."
    ),
    "check.quota_missing": (
        "No se ha elegido calculadora de cuota (ai.quota está vacío) — IA desactivada"
    ),
    "check.quota_unloadable": (
        "La calculadora de cuota {name} no se puede cargar — IA desactivada (motivo en el registro)"
    ),
    "check.quota_unfit": "La calculadora de cuota {name} no encaja ({reason}) — IA desactivada",
    "check.addon_path_relative": (
        "features.addon_paths: «{path}» debe ser una ruta absoluta — la entrada no se usa"
    ),
    "check.addon_path_missing": (
        "features.addon_paths: la carpeta {path} no existe — la entrada no se usa"
    ),
    "check.addon_twice": (
        "El complemento {name} está en varias carpetas de complementos ({places}) — no se carga"
    ),
    "check.no_language_file": "le falta el archivo de idioma para {language}",
    # --- Reading: analyses, series, quote search ----------------------------------------------
    "reader.dimension": "{width}×{height} pulgadas",
    "reader.large_format": "escaneo de gran formato ({dimension}) - sin OCR",
    "reader.large_format_page": "página {page}: escaneo de gran formato ({dimension}) - sin OCR",
    "reader.ocr_pages_cut": (
        "Solo se han leído las primeras {limit} de {count} páginas escaneadas (ajuste «Páginas por "
        "escaneo»)"
    ),
    "reader.pages_late": (
        "Páginas no leídas por falta de tiempo: {pages} (ajuste «Plazo máximo por página "
        "escaneada»)"
    ),
    "reader.pages_failed": "Páginas no leídas por errores: {pages}",
    "reader.scanned_pages_failed": (
        "No se han podido leer páginas escaneadas (posiblemente afectadas: {pages})"
    ),
    "reader.attachment_without_name": "Adjunto",
    "series.remark.without_text": "muestra sin texto",
    "series.remark.partial": "muestra solo parcialmente con texto",
    "series.remark.outlier": "archivo suelto junto a una serie",
    "quote_search.ref": "procede de {predecessor} — notas allí",
    "quote_search.hint": "según la búsqueda de ofertas, de uno de: {entries}",
    "quote_search.back_ref": "encargado como {successor}",
    # --- Notice board: requested reading ------------------------------------------------------
    "deep_scan.title_requested": "Caso {number}: lectura solicitada · en espera",
    "deep_scan.title_running": "Se está leyendo el caso {number} · desde {time}",
    "deep_scan.title_finished": "Caso {number} leído",
    "deep_scan.title_not_possible": "Caso {number}: lectura no posible",
    "deep_scan.text_requested": "El equipo de escaneo importará todo en los próximos minutos.",
    "deep_scan.text_running": "Esto tarda unos minutos.",
    "deep_scan.finished_count": "{count} documentos importados.",
    # --- Full-text sheet (analysis in the dossier) --------------------------------------------
    "deep_scan.title": "Documento – {name} ({dossier})",
    "deep_scan.source": "Fuente: `{rel_path}`",
    "deep_scan.full_text": "Texto completo",
    "human_task.notes": "Notas",
    "human_task.block_open": "Cambios en el expediente",
    "human_task.block_adopt": "Cambios en el expediente — incorporados",
    "human_task.block_end": "<!-- Fin de los cambios -->",
    "human_task.placeholder": (
        "%%Marcador — guarda aquí los análisis detallados de los documentos de esta subcarpeta. "
        "Resumen: [[_Project]].%%"
    ),
    "deep_scan.not_readable_sentence": "No hay texto de este archivo. Motivo: {reason}.",
    "deep_scan.just_not_readable": (
        "Este archivo no se puede leer ahora mismo (por ejemplo, está abierto), por lo que no hay "
        "texto de él. Se volverá a intentar en la próxima pasada."
    ),
    "deep_scan.page_late": "No alcanzó el tiempo (ajuste «Plazo máximo por página escaneada»).",
    "deep_scan.once_more_hint": "Dile a tu IA «vuelve a intentarlo para el proyecto {number}».",
    # --- Archives: warnings in the table of contents ------------------------------------------
    "archives.encrypted": "{count} archivo(s) cifrado(s), no leído(s)",
    "archives.links": "{count} enlace(s) en el archivo comprimido, no leído(s)",
    "archives.not_readable": "Archivo comprimido ilegible ({reason})",
    # --- Notice board: shared by reading and dossier ------------------------------------------
    "request.gives_it_not": "El caso {number} no existe.",
    "request.error": (
        "Se ha producido un error durante la importación. Informa al administrador. (Técnico: "
        "{technology})"
    ),
    "request.title_several_folder": "Varias carpetas",
    "request.several_folder": "Hay varias carpetas para {number}: {folder} — sé más concreto.",
    # Special cases in the technical part of a dossier request
    "request.none_dossier": (
        "No hay expediente para la carpeta {folder}, solo el texto completo de sus documentos"
    ),
    "request.not_ingest": (
        "{folder} no se ha podido importar (unidad o archivos no legibles en este momento)"
    ),
    # --- Notice board: preparing a dossier ----------------------------------------------------
    "dossier.title_wait": "Expediente {number} en preparación · en espera",
    "dossier.title_running": "Expediente {number} en preparación · en curso desde {time}",
    "dossier.title_finished": "Expediente {number} listo",
    "dossier.title_empty": "El expediente {number} sigue vacío",
    "dossier.title_not_possible": "Expediente {number} no posible",
    "dossier.title_ai_not_reachable": "Expediente {number} · en espera, IA no accesible ahora",
    "dossier.title_logout": (
        "Expediente {number} · en espera, IA del equipo de escaneo sin sesión (avería)"
    ),
    "dossier.title_ai_disabled": "Expediente {number} · en espera, IA desactivada (avería)",
    "dossier.text_wait": "El expediente se preparará en los próximos minutos.",
    "dossier.text_running": "El expediente se está preparando ahora mismo.",
    "dossier.text_finished": "Ya puedes consultar sobre el caso.",
    "dossier.text_empty": "Aún no hay documentos en la carpeta. Inténtalo de nuevo más tarde.",
    "dossier.ai_not_reachable": "La IA no responde ahora mismo. Continuará por sí sola.",
    "dossier.logout": (
        "La IA del equipo de escaneo tiene la sesión cerrada; esperar no ayuda. Pregunta a tu IA: "
        "«¿Cómo vuelvo a iniciar sesión en el equipo de escaneo?»"
    ),
    "dossier.logout_confirmation": "La confirmación llega a {account}.",
    "dossier.ai_disabled": (
        "La IA del equipo de escaneo está desactivada; la petición queda pendiente. Informa al "
        "administrador."
    ),
    "dossier.twice_failed": (
        "La IA no ha logrado preparar el expediente en dos intentos — {cause}. Informa al "
        "administrador; lo revisará en el equipo de escaneo."
    ),
    "dossier.line_of_dossier": "El expediente dice: {line}",
    "dossier.not_possible_without_reason": (
        "No se ha podido preparar el expediente. Informa al administrador."
    ),
    "dossier.title_quota": "Expediente {number} · en espera de cuota de IA",
    "dossier.title_quota_until": "Expediente {number} · en espera de cuota de IA hasta {time}",
    "dossier.quota": "Después continuará por sí solo. No tienes que hacer nada.",
    # --- Free folder made of the files directly in a volume -----------------------------------
    "free_folder.loose_files": "{volume} (archivos sueltos)",
    # --- Web pages in the recorded form -------------------------------------------------------
    "web.create": "creado {time}",
    "web.back": "← Volver al resumen",
    "web.start_page.title": "Base de conocimiento — Inicio",
    # Heading of the start page when `company.page_title` is empty
    "company.page_title": "Base de conocimiento",
    "web.start_page.subline": "Resumen del equipo de escaneo",
    "web.start_page.operation": "Funcionamiento",
    "web.start_page.activity_title": "Registro de actividad",
    "web.start_page.activity_text": (
        "Lo que ha hecho el equipo de escaneo últimamente (últimos {days} días)"
    ),
    "web.activity.title": "Registro de actividad",
    "web.activity.subline": "Lo que hizo el equipo de escaneo · últimos {days} días",
    "web.activity.timeline": "Cronología",
    "web.activity.search": "Buscar caso …",
    "web.activity.case_new": "Creado",
    "web.activity.case_supplement": "Ampliado",
    "web.activity.figure_new": "casos nuevos",
    "web.activity.figure_supplement": "casos actualizados",
    "web.dossier.start": "← Inicio",
    "web.dossier.reiter_project": "📄 Resumen del proyecto",
    "web.dossier.reiter_files": "🗂 Archivos ({count})",
    "web.dossier.documents": "Documentos — acceso directo ({count} archivos, sin duplicados)",
    "web.dossier.search": "Buscar archivo o palabra clave …",
    "web.dossier.stem_folder": "· Carpeta raíz ·",
    "web.dossier.series": "{count} × {pattern} (serie)",
    "web.dossier.in_archive": "{name} (en {archive})",
    "web.dossier.path": "⧉ Ruta",
    "web.dossier.fusszeile": (
        "Los enlaces a archivos apuntan a las carpetas de origen · PDF/imágenes en línea, Office "
        "directamente en la aplicación, «⧉ Ruta» copia la ruta de Windows"
    ),
    # --- Web pages: overview, lists, general, dossier -----------------------------------------
    "web.start_page.faults": "Averías",
    "web.start_page.cases": "{count} casos · con búsqueda",
    "web.start_page.a_case": "1 caso · con búsqueda",
    "web.start_page.folders": "{count} carpetas",
    "web.start_page.a_folder": "1 carpeta",
    "web.start_page.locked_a": "1 carpeta bloqueada",
    "web.start_page.locked_more": "{count} carpetas bloqueadas",
    "web.list.num": "N.º",
    "web.list.name": "Nombre",
    "web.list.filed_under": "Archivado en",
    "web.list.documents": "N.º docs.",
    "web.list.incorporated": "Importado hasta",
    "web.list.search": "Buscar {fields} …",
    "web.list.search_and": " o ",
    "web.activity.nothing": "No hubo trabajo en este periodo.",
    "web.general.title": "General",
    "web.general.name": "Nombre",
    "web.general.documents": "Documentos",
    "web.general.state": "Situación a",
    "web.general.not_readable": "Ilegibles ({count})",
    "web.general.once_more": "Dile a tu IA «vuelve a intentarlo para el proyecto {name}»",
    "web.dossier.reiter_parties": "Partes",
    "web.dossier.incorporated_until": "importado hasta {date}",
    "web.dossier.still_not": "Documentos desde {date} aún no importados",
    "web.dossier.without_keywords": "aún sin palabras clave",
    "web.dossier.none_directory": (
        "Este caso no tiene índice de palabras clave. Aun así, puedes buscar en su texto completo."
    ),
    "web.dossier.nachzuegler_a": (
        "1 documento no está en el índice de palabras clave. Aun así, puedes buscar en su texto "
        "completo."
    ),
    "web.dossier.nachzuegler_more": (
        "{count} documentos no están en el índice de palabras clave. Aun así, puedes buscar en "
        "su texto completo."
    ),
    "web.index_ref": "[[INDEX|Resumen del proyecto (INDEX)]]",
    # --- Project page `_Project.md`: status, placeholders, boxes ------------------------------
    "case_page.status": "Estado",
    "case_page.filed_under": "Archivado en",
    "case_page.skeleton": "Aún sin preparar — la IA no ha rellenado este expediente.",
    "case_page.still_not_captured": "aún sin registrar",
    "case_page.excluded": "Caso excluido ({date})",
    "case_page.excluded_text": (
        "La carpeta ya no se lee. Esta página, las partes y las notas se conservan."
    ),
    "case_page.box.findings": "Contradicciones abiertas ({count})",
    "case_page.box.findings_see_also": "véase también {document}",
    "case_page.box.findings_further_one": (
        "Hay 1 hallazgo más registrado. Tu IA te lo muestra si se lo pides."
    ),
    "case_page.box.findings_further_more": (
        "Hay {count} hallazgos más registrados. Tu IA te los muestra si se lo pides."
    ),
    "case_page.box.missing": "Falta",
    "case_page.box.missing_entry": "falta: {entry}",
    "case_page.box.from_notes": "Tomado de las notas",
    "case_page.box.not_adopt": "No incorporado ({count})",
    "case_page.period_from": "desde {date}",
    "case_page.period_until": "hasta {date}",
    # --- Suspected encryption -----------------------------------------------------------------
    "suspicion.warning": (
        "Sospecha de cifrado (ransomware): el {share} % de los últimos {last} archivos leídos es "
        "ilegible ({count})"
    ),
    # --- Sweep and poll: result of a run (output on the scan computer) ------------------------
    "run.sweep": "Barrido",
    "run.poll": "Sondeo",
    "run.finished": (
        "{what} terminado: {was_read} leídos, {failed} fallidos, {overlooked} omitidos."
    ),
    "run.interrupted": (
        "{what} terminado antes de tiempo: {was_read} leídos, {failed} fallidos, {overlooked} "
        "omitidos. La siguiente ronda continúa enseguida, el resto sigue pendiente."
    ),
    "run.twice_failed": "falló dos veces en este estado",
    "run.not_assigned": "sin asignar ({reason})",
    "run.read_error": "error de lectura en {reason}",
    "run.failed": "Ejecución fallida: {reason}",
    "run.skipped": "{reason} — omitido.",
    "run.start_check_failed": "Comprobación de inicio fallida:\n{lines}",
    "run.occupied": "Ya hay un proceso de importación en ejecución",
    "run.occupied_by": "Ya hay un proceso de importación en ejecución ({holder})",
    # --- Ingest by hand (`vbkb run --case`): result (output on the scan computer) --------------
    "run.case.occupied": "{occupied} — no se ha leído nada, sin reintento.",
    "run.case.not_read": "No leído: {reason}",
    "run.case.unknown": "No existe el caso {search}.",
    "run.case.ambiguous": "Hay varias carpetas para {search}: {names} — sé más concreto.",
    "run.case.not_assigned": "{named}: sin asignar ({reason}) — no se ha leído nada.",
    "run.case.read_error": "{named}: error de lectura en {reason} — no leído.",
    "run.case.failed": "{named}: no leído ({reason})",
    "run.case.twice_failed": "{named}: falló dos veces en este estado — no leído.",
    "run.case.was_read": "{named}: leído — {dossier}",
    # --- Dossier assignment: reason for “not assigned” ----------------------------------------
    "assignment.keys_unreadable": "Claves de expediente ilegibles ({reason})",
    "assignment.key_taken": "Clave ya ocupada por {owner}",
    # --- Service: end (output on the scan computer) -------------------------------------------
    "service.lock_failed": "No se ha podido obtener el bloqueo del servicio ({reason})",
    "service.occupied": "[Servicio] ya en ejecución ({holder}) — este inicio termina.",
    "service.finished": "Servicio terminado tras {count} rondas.",
    # Prefix of the fault line when the config of the round is not usable
    "service.config": "Configuración",
    "heartbeat.page": "Página {name}",
    "heartbeat.occurrences": "Menciones en {name}",
    "heartbeat.document_index": "Índice de documentos de {name}",
    "heartbeat.sidecar": "Lista de registros e imágenes de {name}",
    "heartbeat.web_page": "Página web de {name}",
    "heartbeat.dossier_structure": "Estructura del expediente",
    "heartbeat.customization": "Personalización",
    "heartbeat.web_output": "Salida web",
    "heartbeat.clean_up": "Limpieza",
    "heartbeat.quote_search": "Búsqueda de ofertas",
    "heartbeat.findings": "Hallazgos de los puestos de trabajo",
    "heartbeat.folder_directory": "Directorio de carpetas",
    # --- Reconcile: end (output on the scan computer) -----------------------------------------
    "reconcile.notice.failed": "Conciliación fallida: {reason}",
    "reconcile.notice.finished": (
        "Conciliación hecha: {hits} coincidencias, {new} nuevas — {location}"
    ),
    # --- Permissions check (output on the scan computer) --------------------------------------
    "permissions.notice.off": (
        "La comprobación periódica de permisos está desactivada; a mano siempre se puede hacer."
    ),
    "permissions.notice.not_due": (
        "Aún no toca la comprobación de permisos: el informe más reciente es del {last}; intervalo"
        " en días: {days}."
    ),
    "permissions.notice.config": (
        "La comprobación de permisos no es posible, no se ha comprobado nada. La configuración"
        " {config} no se puede usar: {reason}"
    ),
    "permissions.notice.config_by_interval": (
        "La comprobación de permisos no es posible: la configuración {config} no se puede usar. El"
        " motivo lo indica `vbkb permissions` al ejecutarlo a mano."
    ),
    "permissions.notice.failed_by_interval": (
        "La comprobación de permisos se ha interrumpido. El motivo lo indica `vbkb permissions` al"
        " ejecutarlo a mano."
    ),
    "permissions.notice.volume_out_of_reach": (
        "La comprobación de permisos ha terminado sin informe: una de las unidades indicadas no"
        " está accesible o está vacía. Cuál es lo indica `vbkb permissions` al ejecutarlo a mano."
    ),
    "permissions.notice.memory_out_of_reach": (
        "La comprobación de permisos ha terminado sin informe: una memoria no existe o no está"
        " accesible. Cuál es lo indica `vbkb permissions` al ejecutarlo a mano."
    ),
    "permissions.notice.no_log_folder": (
        "No se ha guardado ningún informe: la carpeta de registro {folder} no existe o no está"
        " accesible."
    ),
    "permissions.notice.log_folder_in_memory": (
        "No se ha guardado ningún informe: la carpeta de registro {folder} está dentro de una"
        " memoria o se importa en una. Allí otras personas podrían leer el informe."
    ),
    "permissions.notice.report_written": "Informe completo: {file}",
    "permissions.notice.report_not_written": (
        "El informe completo no se ha escrito: {place} ({reason})"
    ),
    "permissions.report.violations": "Infracciones: {count}.",
    "permissions.report.changes": "Lugares donde cambian los permisos: {count}.",
    "permissions.report.not_checkable": "No comprobable: {count}.",
    "permissions.report.place_unknown": (
        "No se ha podido averiguar si la carpeta de registro {folder} se importa en una memoria."
        " En ese caso, otras personas podrían leer allí este informe."
    ),
    "permissions.report.area": "{config} (memoria: {memory})",
    "permissions.report.one_folder": "{name}: en 1 carpeta",
    "permissions.report.folders": "{name}: en {count} carpetas",
    "permissions.report.several": "{count} carpetas",
    "permissions.report.timing": (
        "Duración para {path}: {folders} carpetas en {seconds} s, {each} ms por carpeta."
    ),
    "permissions.report.ways_out": (
        "Opciones para las subcarpetas con permisos más estrictos: excluir la carpeta de la"
        " importación; quitar allí el permiso de lectura al usuario de escaneo; compartir la"
        " memoria solo con quienes pueden abrir todo lo importado; llevar el contenido a una"
        " carpeta principal propia con un área propia. El programa no convierte en área las"
        " carpetas bloqueadas dentro de una unidad compartida."
    ),
    "permissions.report.changes_heading": "Aquí cambian los permisos",
    "permissions.report.changes_hint": (
        "Comprueba si estas carpetas deben entrar en una memoria y vuelve a ejecutar la"
        " comprobación cuando la memoria esté creada."
    ),
    "permissions.report.limits": (
        "Se han comprobado carpetas, no los permisos de archivos sueltos; de la memoria y de las"
        " carpetas de trabajo y de registro, solo la carpeta misma. Se han comparado las cuentas y"
        " los grupos indicados, no quién pertenece a un grupo; los permisos de los recursos"
        " compartidos no se tienen en cuenta. «Nada encontrado» no es una prueba: solo la da un"
        " usuario ajeno que no puede abrir la carpeta."
    ),
    "permissions.verdict.violation": "Infracción",
    "permissions.verdict.nothing": "nada encontrado",
    "permissions.verdict.not_checkable": "no comprobable",
    "permissions.verdict.not_read": "no se importa",
    "permissions.verdict.changed": "permisos distintos de los de la carpeta superior",
    "permissions.question.1": "1. ¿Llega el usuario de escaneo?",
    "permissions.question.2": "2. ¿Acaba cada carpeta en la memoria correspondiente?",
    "permissions.question.3": (
        "3. ¿Solo puede abrir la memoria quien también puede abrir el original?"
    ),
    "permissions.label.volume": "Unidad ({type})",
    "permissions.label.volumes": "Unidades",
    "permissions.label.memory": "Memoria",
    "permissions.label.work_dir": "Carpeta de trabajo",
    "permissions.label.log_folder": "Carpeta de registro",
    "permissions.label.log_archive": "Registros antiguos",
    "permissions.label.exchange": "Buzón",
    "permissions.label.sessions": "Registros de sesiones de la IA",
    "permissions.label.folder": "Carpeta",
    "permissions.label.other": "todos los demás usuarios",
    "permissions.reason.no_volumes": "No hay unidades indicadas.",
    "permissions.reason.no_source": (
        "No hay ninguna fuente de datos para «{type}»; la unidad no se importa."
    ),
    "permissions.reason.missing": "La carpeta no existe o no está accesible.",
    "permissions.reason.missing_created": (
        "La carpeta aún no existe o no está accesible; la importación la crea."
    ),
    "permissions.reason.empty": "La unidad está vacía. ¿Está montado el recurso compartido?",
    "permissions.reason.refused": "El usuario de escaneo no puede abrir la carpeta.",
    "permissions.reason.error": "La carpeta no se puede leer: {reason}",
    "permissions.reason.not_writable": "El usuario de escaneo no puede escribir aquí.",
    "permissions.reason.write_mount": (
        "Montaje de tipo {kind}: desde aquí no se puede averiguar si está permitido escribir."
    ),
    "permissions.reason.write_unknown": "No se ha podido averiguar si está permitido escribir.",
    "permissions.reason.only_by_name": (
        "La unidad está vacía o no está accesible; solo se ha comparado la ruta indicada."
    ),
    "permissions.reason.reads": "También importa: {label} {path} (de {config}).",
    "permissions.reason.reads_unknown": (
        "No se ha podido averiguar si esta unidad también importa {label} {path} (de {config}); la"
        " carpeta está vacía, no está accesible o no muestra su identificador."
    ),
    "permissions.reason.lies_in": "Está dentro de: {label} {path} (de {config}).",
    "permissions.reason.reads_by_link": (
        "A través del enlace {link} también importa: {label} {path} (de {config})."
    ),
    "permissions.reason.link_unknown": (
        "No se ha podido averiguar si el enlace {link} lleva a una carpeta de las áreas."
    ),
    "permissions.reason.upload": (
        "Desde fuera se puede guardar allí, aunque la carpeta esté bloqueada: {label} {path} (de"
        " {config})."
    ),
    "permissions.reason.upload_unknown": (
        "No se ha podido averiguar si desde fuera se puede guardar allí: {label} {path} (de"
        " {config})."
    ),
    "permissions.reason.shares": (
        "Es la misma carpeta que, está dentro de o contiene: {label} {path} (de {config})."
    ),
    "permissions.reason.shares_unknown": (
        "No se ha podido averiguar si esta carpeta se solapa con {label} {path} (de {config}); una"
        " de las dos no está accesible."
    ),
    "permissions.reason.no_connector": (
        "El conector de IA {name} no está cargado; se desconoce su carpeta."
    ),
    "permissions.reason.sessions_not_named": (
        "El conector de IA {name} no indica dónde guarda los registros de sus sesiones."
    ),
    "permissions.reason.private": (
        "Solo debería poder abrirla el usuario de escaneo, pero también pueden: {who}."
    ),
    "permissions.reason.own_user_hidden": (
        "En este recurso compartido no se reconoce al usuario de escaneo; pueden abrir la carpeta:"
        " {who}."
    ),
    "permissions.reason.private_closed_above": (
        "También figuran: {who}. Pero la carpeta superior {above} no deja pasar a todos; no se"
        " puede averiguar quién llega realmente."
    ),
    "permissions.reason.original_closed_above": (
        "La carpeta superior {above} no deja pasar a todos; no se puede averiguar quién puede abrir"
        " realmente la unidad."
    ),
    "permissions.reason.memory_closed_above": (
        "{reason} Pero la carpeta {above}, por encima de la memoria, no deja pasar a todos; no se"
        " puede averiguar quién puede abrirla realmente."
    ),
    "permissions.reason.memory_rights": (
        "No se han podido leer los permisos de la memoria. {reason}"
    ),
    "permissions.reason.not_single": (
        "Por eso las carpetas que contiene no se han comprobado una por una."
    ),
    "permissions.reason.no_memory_yet": (
        "La memoria aún no existe o no está accesible. Cuando esté creada, vuelve a ejecutar la"
        " comprobación."
    ),
    "permissions.reason.same_below": (
        "Lo mismo vale para todas las carpetas que contiene con los mismos permisos."
    ),
    "permissions.reason.opened_by": "Pueden abrirla: {who}.",
    "permissions.reason.opened_by_none": (
        "Nadie puede abrirla, salvo el usuario de escaneo, el sistema y los administradores."
    ),
    "permissions.reason.refused_here": "Con acceso denegado expresamente: {who}.",
    "permissions.reason.uncovered": (
        "Llegan a la memoria, pero no pueden abrir esta carpeta: {who}."
    ),
    "permissions.reason.not_refused": (
        "Con acceso denegado expresamente aquí, pero no en la memoria, o allí sin efecto (la"
        " denegación va detrás de un permiso o vale solo para la propia carpeta): {who}."
    ),
    "permissions.reason.unknown_account": (
        "Una cuenta sin nombre puede ser el propio usuario de escaneo. En ese caso, añádelo"
        " también aquí por separado con permiso de lectura; lo que se siga notificando después es"
        " otra persona."
    ),
    "permissions.reason.exchange.uncovered": (
        "Llegan al buzón, pero no pueden abrir la memoria: {who}."
    ),
    "permissions.reason.exchange.not_refused": (
        "Con acceso denegado expresamente en la memoria, pero no en el buzón, o allí sin efecto"
        " (la denegación va detrás de un permiso o vale solo para la propia carpeta): {who}."
    ),
    "permissions.reason.exchange.closed_above": (
        "{reason} Pero la carpeta {above}, por encima del buzón, no deja pasar a todos; no se puede"
        " averiguar quién puede abrirlo realmente."
    ),
    "permissions.reason.exchange.doubt.kinds": (
        "El buzón y la memoria tienen tipos de cuentas distintos (locales y del servidor) y no se"
        " pueden comparar: {who}."
    ),
    "permissions.reason.exchange.doubt.creator_group": (
        "Por la entrada CREATOR GROUP (S-1-3-1), el grupo principal del usuario de escaneo también"
        " puede leer las carpetas nuevas del buzón; desde aquí no se sabe quién pertenece a él."
        " Quita la entrada en el buzón si no hace falta."
    ),
    "permissions.reason.exchange.doubt.order": (
        "Con acceso denegado en la memoria: {who}. En el buzón esta denegación va detrás de un"
        " permiso para otros; quien pertenece a ambos entra. Pon la denegación en la propia"
        " carpeta del buzón."
    ),
    "permissions.reason.exchange.doubt.files": (
        "Pueden ver el contenido de la memoria, pero el permiso no vale para sus archivos; no se"
        " puede averiguar si pueden abrirlos. Al buzón sí llegan: {who}."
    ),
    "permissions.reason.doubt.owner": (
        "Una entrada se refiere al propietario de la carpeta, que desde aquí no se conoce ({who})."
    ),
    "permissions.reason.doubt.kinds": (
        "La memoria y el original tienen tipos de cuentas distintos (locales y del servidor) y no"
        " se pueden comparar: {who}."
    ),
    "permissions.reason.doubt.creator_group": (
        "Por la entrada CREATOR GROUP (S-1-3-1), el grupo principal del usuario de escaneo también"
        " puede leer las carpetas nuevas de la memoria; desde aquí no se sabe quién pertenece a"
        " él. Quita la entrada en la memoria si no hace falta."
    ),
    "permissions.reason.doubt.order": (
        "Con acceso denegado aquí: {who}. En la memoria esta denegación va detrás de un permiso"
        " para otros; quien pertenece a ambos entra. Pon la denegación en la propia carpeta de la"
        " memoria."
    ),
    "permissions.reason.doubt.files": (
        "Pueden ver el contenido de esta carpeta, pero el permiso no vale para sus archivos; no se"
        " puede averiguar si pueden abrirlos. A la memoria sí llegan: {who}."
    ),
    "permissions.reason.closed_folder": (
        "El usuario de escaneo no puede abrir la carpeta. Su contenido falta en la memoria; su"
        " nombre puede aparecer en el directorio de carpetas."
    ),
    "permissions.reason.junction": "Enlace; el contenido de su destino no se ha comprobado.",
    "permissions.reason.rights.no_folder": "La carpeta no existe o no está accesible.",
    "permissions.reason.rights.refused": (
        "El usuario de escaneo no puede leer los permisos de esta carpeta."
    ),
    "permissions.reason.rights.file_system": (
        "Montaje de tipo {detail}: desde aquí no se pueden leer los permisos."
    ),
    "permissions.reason.rights.no_program": (
        "Falta el programa `getcifsacl`; sin él no se pueden leer los permisos de este recurso"
        " compartido."
    ),
    "permissions.reason.rights.server_list": (
        "El servidor no ha dado ninguna lista de permisos que se pueda evaluar."
    ),
    "permissions.reason.rights.extended_list": (
        "La carpeta tiene una lista de permisos ampliada, que no se evalúa."
    ),
    "permissions.reason.rights.entry": (
        "La lista de permisos tiene entradas que no se evalúan o no se ha podido interpretar."
    ),
    "permissions.reason.rights.error": "No se han podido leer los permisos: {detail}",
    # --- Structure test (output on the scan computer) -----------------------------------------
    "structure.notice.off": (
        "La prueba de estructura periódica está desactivada; a mano siempre se puede hacer."
    ),
    "structure.notice.not_due": (
        "Aún no toca la prueba de estructura: el informe más reciente es del {last}; intervalo en"
        " días: {days}."
    ),
    "structure.notice.finished": "Prueba de estructura terminada.",
    "structure.notice.impossible_by_interval": (
        "La prueba de estructura periódica no es posible con la configuración {config}. El motivo"
        " lo indica `vbkb structure` al ejecutarlo a mano."
    ),
    "structure.notice.volume_out_of_reach": (
        "Prueba de estructura no realizada: una de las unidades indicadas no está accesible o no"
        " tiene contenido. Cuál es lo indica `vbkb structure` al ejecutarlo a mano."
    ),
    "structure.notice.no_volume": (
        "Prueba de estructura imposible: en la configuración ({config}) falta una fuente de datos"
        " con unidad. Introduce ambas."
    ),
    "structure.notice.no_work_dir": (
        "Prueba de estructura no iniciada: la carpeta de trabajo aún no está configurada. Indica"
        " con `--report <archivo>` dónde debe guardarse el informe completo."
    ),
    "structure.notice.report_without_folder": (
        "Prueba de estructura no iniciada: la carpeta para el informe no existe: {folder}"
    ),
    "structure.notice.report_exists": (
        "Prueba de estructura no iniciada: {file} ya existe y no se sobrescribe. Indica un archivo"
        " nuevo con `--report`."
    ),
    "structure.notice.report_forbidden": (
        "Prueba de estructura no iniciada: {file} está en la memoria o en una de las unidades"
        " indicadas. El informe no puede guardarse ahí, indica otro lugar con `--report`."
    ),
    "structure.notice.report_not_writable": (
        "Prueba de estructura no iniciada: el informe no se puede escribir aquí: {place}"
        " ({reason}). Indica otro lugar con `--report`."
    ),
    "structure.notice.report_written": "Informe completo: {file}",
    "structure.notice.report_not_written": (
        "El informe completo no se ha escrito: {place} ({reason})"
    ),
    "structure.reason.junction": "enlace, no comprobado",
    "structure.report.note": (
        "Solo son avisos. Una sospecha puede ser errónea: acláralo con la empresa antes de mover "
        "nada."
    ),
    "structure.report.verdict.not_checkable": (
        "No comprobable: al menos una carpeta no se pudo leer."
    ),
    "structure.report.verdict.open": "Aún pendiente: algo faltaría o se leería mal.",
    "structure.report.verdict.explained": (
        "Todo está explicado. Confirma el resumen «Así archivas»."
    ),
    "structure.report.verdict.explained_without_cases": "Todo está explicado.",
    "structure.report.account": "Recuento: {files}, solo se han leído nombres, nada ha cambiado",
    "structure.report.one_file": "{count} archivo",
    "structure.report.files": "{count} archivos",
    "structure.report.one_case": "{count} caso",
    "structure.report.cases": "{count} casos",
    "structure.report.in_cases": "en expedientes ({cases})",
    "structure.report.in_free_folders": "solo para buscar, en carpetas habilitadas ({count})",
    "structure.report.outside": "sin importar, porque así está configurado",
    "structure.report.missing": "faltarían",
    "structure.report.outside_folders": (
        "Carpetas excluidas o solo a petición: {count}. Los archivos de las carpetas excluidas no "
        "están contados."
    ),
    "structure.report.section.filing": "Así archivas (¿es correcto?)",
    "structure.report.by_number": "reconocidos por el número",
    "structure.report.also_without_number": "con o sin número",
    "structure.report.without_numbers": "sin números",
    "structure.report.named_like": "se llaman como {examples}",
    "structure.report.example": "«{name}» ({count})",
    "structure.report.usual": "dentro suele haber {names}",
    "structure.report.placeholder.year": "[año]",
    "structure.report.placeholder.number": "[número]",
    "structure.report.no_common_structure": (
        "Sin estructura común: aquí la prueba detecta peor las carpetas mal colocadas."
    ),
    "structure.report.section.missing": "Faltaría",
    "structure.report.section.wrong": "Se importaría mal",
    "structure.report.section.look": "Échale un vistazo",
    "structure.report.many_places": "en muchos lugares",
    "structure.report.folders": "{count} carpetas: {names}",
    "structure.report.inside": "dentro: {names}",
    "structure.report.also": "entre otros lugares: {names}",
    "structure.report.more": "y {count} más, consulta el informe completo",
    "structure.report.limit": (
        "No se puede detectar: una sola subcarpeta o un archivo en el caso equivocado."
    ),
    "structure.sentence.same_name": (
        "Se llama como otra unidad que se lee antes. En la búsqueda pueden faltar carpetas con el "
        "mismo nombre o archivos sueltos de esta segunda unidad."
    ),
    "structure.sentence.loose_files": "Archivos sueltos que no están en ningún caso.",
    "structure.sentence.subfolder_beside": (
        "Se llama como una subcarpeta habitual, pero está junto a los casos."
    ),
    "structure.sentence.subfolder_beside_as_case": (
        "Se llama como una subcarpeta habitual, pero está junto a los casos y se importaría como "
        "un caso propio."
    ),
    "structure.sentence.unknown_collection_folder": (
        "Contiene casos, pero no está registrada como carpeta colectiva."
    ),
    "structure.sentence.unknown_collection_folder_deeper": (
        "Contiene casos, pero están más abajo de lo configurado."
    ),
    "structure.sentence.case_without_number": (
        "Por dentro tiene la estructura de un caso, pero el número no encaja."
    ),
    "structure.sentence.unknown_folder": "No encaja en ninguna regla y no parece un caso.",
    "structure.sentence.read_twice": "Los mismos archivos se importarían más de una vez.",
    "structure.sentence.not_given": (
        "Está junto a las unidades indicadas, pero no se ha indicado. Sus archivos no están "
        "contados."
    ),
    "structure.sentence.in_itself": "Mismo nombre que el caso en el que está la carpeta.",
    "structure.sentence.case_in_case": (
        "Probablemente es un caso propio, pero está dentro de otro e iría a su expediente."
    ),
    "structure.sentence.copy_in_case": (
        "Probablemente es la copia de otro caso: mismo nombre, pero está dentro de este e iría a "
        "su expediente."
    ),
    "structure.sentence.collection_folder_as_case": (
        "Se importaría como un solo caso, aunque dentro hay casos propios."
    ),
    "structure.sentence.collection_folder_as_case_deeper": (
        "Se importaría como un solo caso, aunque dentro hay casos propios."
    ),
    "structure.sentence.subfolder_as_case": (
        "Falta una carpeta para el caso, por eso las subcarpetas se convertirían en casos propios."
    ),
    "structure.sentence.case_as_free_folder": (
        "Parece un caso, pero solo se importaría como carpeta habilitada, sin expediente."
    ),
    "structure.sentence.copy_as_free_folder": (
        "Probablemente es la copia de un caso: mismo nombre, pero está en una carpeta habilitada."
    ),
    "structure.sentence.exists_twice": "Probablemente el mismo caso existe también en otro lugar.",
    "structure.sentence.level_too_high": (
        "Se llama como las carpetas de más abajo, así que probablemente está demasiado arriba."
    ),
    "structure.sentence.level_too_low": (
        "Se llama como las carpetas de más arriba, así que probablemente está demasiado abajo."
    ),
    "structure.sentence.no_case": (
        "Probablemente no es un caso, sino una carpeta de oficina o de plantilla, pero se "
        "importaría como caso."
    ),
    "structure.sentence.looks_different": (
        "Es distinta de los demás casos: ninguna subcarpeta habitual o un nombre escrito de otra "
        "forma."
    ),
    "structure.suggestion.same_name": (
        "Pon un nombre propio (name) a esta segunda unidad, no a la que se lee antes."
    ),
    "structure.suggestion.loose_files": (
        "Pon los archivos en el caso correspondiente, o déjalo así si es intencionado."
    ),
    "structure.suggestion.subfolder_beside": (
        "Si la carpeta está dentro de una carpeta colectiva, comprueba primero el número de "
        "niveles (depth) de esta. Si la configuración es correcta, devuelve el contenido al caso "
        "correcto, o excluye la carpeta si es común para todos."
    ),
    "structure.suggestion.subfolder_beside_as_case": (
        "Devuelve el contenido al caso correcto, o excluye la carpeta si es común para todos."
    ),
    "structure.suggestion.unknown_collection_folder": (
        "Regístrala como carpeta colectiva. Cámbiale el nombre solo si alguien se equivocó al "
        "teclearlo."
    ),
    "structure.suggestion.unknown_collection_folder_deeper": (
        "Comprueba primero el número de niveles (depth) de la carpeta colectiva de arriba. Si es "
        "correcto, saca los casos de la carpeta y ponlos junto a ella, o excluye la carpeta si no "
        "se deben importar."
    ),
    "structure.suggestion.case_without_number": (
        "Comprueba primero si el patrón de la configuración (number_pattern) admite esta forma de "
        "escribirlo. Corrige o añade el número solo si de verdad es erróneo o falta."
    ),
    "structure.suggestion.unknown_folder": (
        "Comprueba primero si el patrón (number_pattern) y las carpetas colectivas de la "
        "configuración encajan con tu forma de archivar. Si encajan, excluye la carpeta o "
        "impórtala como carpeta habilitada. Si a un caso solo le falta el número, añádelo."
    ),
    "structure.suggestion.read_twice": (
        "Compara las unidades de las fuentes de datos y acota una de ellas."
    ),
    "structure.suggestion.not_given": (
        "Indícala si también se debe importar, o déjalo así si es intencionado."
    ),
    "structure.suggestion.in_itself": (
        "Compara primero el contenido. Solo si la carpeta interior sobra, sube su contenido un "
        "nivel sin sobrescribir nada. Si no, déjalo así."
    ),
    "structure.suggestion.case_in_case": (
        "Devuélvela a su sitio, o déjalo así si es intencionado."
    ),
    "structure.suggestion.copy_in_case": (
        "Compara primero el contenido con el original. Solo si de verdad es lo mismo, basta con el "
        "original."
    ),
    "structure.suggestion.collection_folder_as_case": (
        "Regístrala como carpeta colectiva, o déjalo así si todo su contenido pertenece a un solo "
        "caso."
    ),
    "structure.suggestion.collection_folder_as_case_deeper": (
        "Comprueba primero el número de niveles (depth) de la carpeta colectiva de arriba. Si es "
        "correcto, saca los casos de la carpeta y ponlos junto a ella, o déjalo así si todo su "
        "contenido pertenece a un solo caso."
    ),
    "structure.suggestion.subfolder_as_case": (
        "Comprueba primero el número de niveles (depth) de la carpeta colectiva correspondiente "
        "en la configuración. Si es correcto, crea una carpeta para el caso y mueve dentro las "
        "subcarpetas habituales y los archivos sueltos, pero ningún caso propio."
    ),
    "structure.suggestion.case_as_free_folder": (
        "Muévela junto a los casos, o déjalo así si es intencionado."
    ),
    "structure.suggestion.copy_as_free_folder": (
        "Compara primero el contenido con el original. Solo si de verdad es lo mismo, basta con el "
        "original."
    ),
    "structure.suggestion.exists_twice": (
        "Compara primero el contenido. Solo si de verdad es lo mismo, conserva un único lugar. "
        "Si son casos distintos, déjalos así."
    ),
    "structure.suggestion.level_too_high": (
        "Devuélvela a su sitio, o déjalo así si es intencionado."
    ),
    "structure.suggestion.level_too_low": (
        "Devuélvela a su sitio, o déjalo así si es intencionado."
    ),
    "structure.suggestion.no_case": "Exclúyela si de verdad no es un caso.",
    "structure.suggestion.looks_different": "Échale un vistazo rápido.",
    # --- AI process: end, “AI back on” (output on the scan computer) --------------------------
    "ai_process.lock_failed": "No se ha podido obtener el bloqueo del proceso de IA ({reason})",
    "ai_process.occupied": "[Ronda de IA] ya en ejecución ({holder}) — este inicio termina.",
    "ai_process.finished": "Proceso de IA terminado tras {count} rondas.",
    "ai_process.not_disabled": "La IA no estaba desactivada.",
    "ai_process.reenabled": "La IA vuelve a estar activada. Estaba desactivada: {text}",
    # --- AI process: quota report (`vbkb ai-run --quota-report`) -------------------------------
    # --- Warning of `vbkb ai-quota` (framed by `quota_warning`) -------------------------------
    "ai_quota.warning": (
        "¡IMPORTANTE! ¡IMPORTANTE! ¡A partir de ahora este equipo consume tu saldo de IA si "
        "no tienes cuidado!!!"
    ),
    "ai_report.title": "Cuota de IA — a {time}",
    "ai_report.connector": "Conector de IA: {name}",
    "ai_report.connector_none": "Conector de IA: ninguno — IA desactivada",
    "ai_report.fault": "Avería {trigger}: {text}",
    "ai_report.no_display": "Sin indicación del conector.",
    "ai_report.sessions": "Sesiones en curso:",
    "ai_report.sessions_none": "Sesiones en curso: ninguna",
    "ai_report.session_since": " desde {time:%H:%M}",
    "ai_report.without_dossier": "sin expediente",
    "ai_report.requests": "Peticiones: {count}",
    "ai_report.requests_none": "Peticiones: ninguna",
    "ai_report.running_none": "En curso, aún sin preparar: ninguno",
    "ai_report.running_one": "En curso, aún sin preparar: 1 expediente, {size} KB de texto",
    "ai_report.running": "En curso, aún sin preparar: {count} expedientes, {size} KB de texto",
    "ai_report.refill_none": "Por completar: ninguno",
    "ai_report.refill_one": "Por completar: 1 expediente",
    "ai_report.refill": "Por completar: {count} expedientes",
    "ai_report.legacy": "Casos archivados: {filled} cargados, {open} abiertos; {forecast}",
    "ai_report.legacy_cutoff": (
        "Casos archivados: {filled} cargados, {open} abiertos, {only_text} solo con texto "
        "completo; {forecast}"
    ),
    "ai_report.abandoned": "Expedientes abandonados:",
    "ai_report.abandoned_none": "Expedientes abandonados: ninguno",
    "ai_report.forecast.nothing_open": "nada abierto",
    "ai_report.forecast.paused": "en pausa (ai.legacy_prepare está desactivado)",
    "ai_report.forecast.unknown": (
        "terminado en aprox.: no se puede estimar (sin primera redacción en {days} días)"
    ),
    "ai_report.forecast.day": "terminado en aprox. {days} día",
    "ai_report.forecast.days": "terminado en aprox. {days} días",
    # --- AI: connector declines before the start ----------------------------------------------
    "ai.wait": "en espera ({reason})",
    "ai.wait_until": "en espera hasta {time} ({reason})",
    "ai.quota_faulty": "Calculadora de cuota averiada ({error})",
    # --- AI: categories and work steps in plain words -----------------------------------------
    "ai.category.request": "Petición",
    "ai.category.maintenance": "Mantenimiento",
    "ai.category.legacy": "Casos archivados",
    "ai.step.initial_fill": "Primera redacción",
    "ai.step.update": "Actualización",
    "ai.step.refill": "Recarga",
    "ai.step.key_facts": "Datos clave",
    "ai.step.documents": "Palabras clave y datos",
    "ai.step.parties": "Partes",
    "ai.step.findings": "Clasificar las contradicciones",
    "ai.step.calibration": "Calibración",
    "ai.forecast_nothing": "nada abierto",
    "ai.forecast_unknown": (
        "terminado en aprox.: no se puede estimar (sin primera redacción en {days} días)"
    ),
    "ai.forecast_day": "terminado en aprox. 1 día",
    "ai.forecast_days": "terminado en aprox. {days} días",
    # --- AI: page "AI quota" (core part) and its card on the start page -----------------------
    "web.ai.title": "Cuota de IA",
    "web.ai.manifest": "Nivel, trabajo actual, lo que espera, casos archivados",
    "web.ai.subline": "Lo que usa la IA del equipo de escaneo y lo que viene después",
    "web.ai.condition_ok": "El proceso de IA está en marcha.",
    "web.ai.condition_running_not": "El proceso de IA no está en marcha — no se prepara nada.",
    "web.ai.without_connector": "IA desactivada: no hay conector de IA configurado (ai.connector).",
    "web.ai.running": "En curso ahora",
    "web.ai.running_none": "Ahora mismo no hay ninguna sesión de IA en curso.",
    "web.ai.since": "desde {time}",
    "web.ai.naechstes": "Siguiente",
    "web.ai.requests": "Peticiones",
    "web.ai.open": "{count} abiertas",
    "web.ai.size": "{kb} KB",
    "web.ai.wait": "en espera: {reason}",
    "web.ai.wait_until": "en espera hasta {time}: {reason}",
    "web.ai.maintenance": "Mantenimiento",
    "web.ai.parties": "{count} partes pendientes de actualizar",
    "web.ai.initial_fill_wait": "Casos archivados en espera: {reason}",
    "web.ai.initial_fill_wait_until": "Casos archivados en espera hasta {time}: {reason}",
    "web.ai.legacy": "Casos archivados",
    "web.ai.legacy_rests": (
        "Los casos archivados que nunca se han preparado se quedan como están; no se preparan por "
        "sí solos (ai.legacy_prepare está desactivado)."
    ),
    "web.ai.legacy_state": "{filled} cargados, {open} abiertos; {forecast}",
    "web.ai.legacy_state_cutoff": (
        "{filled} cargados, {open} abiertos, {only_text} solo con texto completo; {forecast}"
    ),
    "web.ai.connector": "Conector de IA: {name}",
    "web.ai.fusszeile": (
        "Arriba, el estado del equipo de escaneo; debajo, la indicación del conector de la IA. Se "
        "reescribe en cuanto algo cambia."
    ),
    # --- AI: fault text from the circuit breakers (names dossiers) ----------------------------
    "circuit_breaker.halted": "{dossier}: {reason}",
    "circuit_breaker.ai_from": "tres expedientes fallaron seguidos: {dossiers}",
    # --- AI: box "Taken from the notes" in the key facts --------------------------------------
    "key_facts.adopt": "{thing} — {source}",
    "key_facts.widerrufen": "Revocado: {thing} — {source}",
    "key_facts.source_change": "{who}, {time}",
    "key_facts.source_day_note": "Nota del {date}",
    "key_facts.source_note": "Nota",
    # --- Side sheets of the dossier: inventory, edit line, logs and images -------------------
    # Defaults of the list when `features.sidecar.*` is empty
    "side_sheets.sidecar.title": "Registros e imágenes",
    "side_sheets.sidecar.name_logs": "Registros",
    "side_sheets.sidecar.name_images": "Imágenes",
    "side_sheets.sidecar.name_identifier": "Identificador",
    # Sender of the entries in the notice window when `features.notices.sender` is empty
    "feedback.sender": "Equipo de escaneo",
    "side_sheets.inventory.hint": (
        "> [!note] Escrito por el script: el número de archivos por carpeta, las series como una "
        "cifra. Solo se muestran los dos primeros niveles de carpetas; las más profundas se "
        "cuentan en ellos. Todos los documentos individuales con palabras clave están en el "
        "[[_Document_Index]]."
    ),
    "side_sheets.inventory.total": "Total: {files} sueltos · {series}",
    "side_sheets.inventory.subfolders": "(incl. subcarpetas)",
    "side_sheets.file": "{count} archivo",
    "side_sheets.files": "{count} archivos",
    "side_sheets.series": "{count} series con {files}",
    "side_sheets.series_list": "{count} series con {files}",
    "side_sheets.not_readable": "### No legibles ({count})",
    "side_sheets.not_readable.error": "no se pudo leer",
    "side_sheets.not_readable.timeout": "tardó demasiado dos veces",
    "side_sheets.not_readable.crashed": "hizo fallar la lectura dos veces",
    "side_sheets.new_save": (
        "Ábrelo a mano en tu puesto de trabajo y guárdalo de nuevo; entonces se leerá otra vez."
    ),
    "side_sheets.edit.not_possible": "No es posible:",
    "side_sheets.edit.papers": (
        "la importación de documentos del {papers_from:%Y-%m-%d} falló dos veces el {at:%Y-%m-%d}"
    ),
    "side_sheets.edit.dossier": "la preparación del expediente falló dos veces el {at:%Y-%m-%d}",
    "side_sheets.edit.timeout": "la IA tardó demasiado.",
    "side_sheets.edit.error": "la sesión de la IA terminó con un error.",
    "side_sheets.edit.crashed": "la sesión de la IA se bloqueó.",
    "side_sheets.errors.one": (
        "Sin evaluar: 1 documento o nota. La evaluación de este caso falló dos veces "
        "({at:%Y-%m-%d}, {reason}) y por eso está en pausa. Faltan las palabras clave y los "
        "datos de ese documento o nota. Solicita una vez que se vuelva a leer el caso. Si después "
        "vuelve a aparecer esta línea, informa al administrador."
    ),
    "side_sheets.errors.many": (
        "Sin evaluar: {count} documentos o notas. La evaluación de este caso falló dos veces "
        "({at:%Y-%m-%d}, {reason}) y por eso está en pausa. Faltan las palabras clave y los "
        "datos de esos documentos o notas. Solicita una vez que se vuelva a leer el caso. Si "
        "después vuelve a aparecer esta línea, informa al administrador."
    ),
    "side_sheets.sidecar.hint": (
        "> [!note] Creado automáticamente en la importación — **no editar a mano** (se sobrescribe "
        "en cada ejecución). Una simple lista de los archivos que existen, sin contenido."
    ),
    "side_sheets.sidecar.state": "Estado a: {time}",
    "side_sheets.sidecar.empty": "No quedan {logs} ni {images} en el caso.",
    "side_sheets.sidecar.date": "(fecha {date})",
    "side_sheets.sidecar.without": "(sin {name})",
    # --- Document index of the dossier `_Document_Index.md` -----------------------------------
    "document_index.title": "Índice de documentos — {title}",
    "document_index.hint": (
        "> [!note] Creado automáticamente en la importación — **no editar a mano** (se sobrescribe "
        "en cada ejecución). Por línea: nombre — tipo · fecha · fase · palabras clave."
    ),
    "document_index.state": "Estado a: {time}",
    "document_index.figure.files": "Archivos: {count}",
    "document_index.figure.series_list": "Series: {count}",
    "document_index.figure.with": "con palabras clave: {count}",
    "document_index.figure.ai_without": "sin palabras clave de la IA: {count}",
    "document_index.figure.open": "palabras clave pendientes: {count}",
    "document_index.figure.without_facts": (
        "sin datos de la IA (por ejemplo, tipo, fecha, partes, importes): {count}"
    ),
    "document_index.figure.without_text": "sin texto: {count}",
    "document_index.stem_folder": "(carpeta raíz)",
    "document_index.without_text": "sin texto",
    "document_index.without_keywords": "sin palabras clave",
    "document_index.group": "{count} archivos sin texto (.{extension}): {names}",
    "document_index.group_more": "{names} y otros",
    "document_index.series": "Serie: {pattern}",
    "document_index.file": "{count} archivo",
    "document_index.files": "{count} archivos",
    # --- AI: page `_Parties.md` ------------------------------------------------------------
    "parties.title": "Partes — {case}",
    "parties.without_role": "Sin rol",
    # --- AI: calibration (output on the scan computer) ----------------------------------------
    "calibration.without_manifest": (
        "No hay manifiesto para este caso — impórtalo primero. No se consultó a la IA."
    ),
    "calibration.trigger": "Calibración en el caso {case}",
    "calibration.unknown_list": "lista desconocida",
    "calibration.none_term_list": "ninguna lista de términos a la que añada la calibración",
    "calibration.unreadable": "línea ilegible",
    "calibration.other_form": "línea sin la forma exigida; añádela a mano si hace falta",
    "calibration.several_terms": "varios términos en una línea (coma o punto y coma)",
    "calibration.empty": "vacío",
    "calibration.too_short": "demasiado corto (menos de {minimum} caracteres)",
    "calibration.duplicate": "ya está en la lista",
    # --- Nightly reconcile: sentence per check and extras of the hits -------------------------
    "reconcile.sentence.folder_without_dossier": (
        "No hay expediente para la carpeta {folder} — la búsqueda no encontrará este caso."
    ),
    "reconcile.sentence.two_dossiers": (
        "Hay dos expedientes para la carpeta {folder} ({dossiers}) — puede que las notas estén en "
        "el equivocado; la vista general solo muestra uno."
    ),
    "reconcile.sentence.dossier_without_folder": (
        "El expediente {dossier} ya no tiene carpeta en el servidor — muestra el último estado "
        "importado."
    ),
    "reconcile.sentence.remark_trotz_folder": (
        "El expediente {dossier} está marcado como excluido, pero la carpeta existe y no está "
        "bloqueada — su contenido falta en la memoria."
    ),
    "reconcile.sentence.deviates": (
        "El expediente {dossier} indica un número o una carpeta distintos de los del servidor — "
        "una búsqueda por el número correcto puede no encontrarlo."
    ),
    "reconcile.sentence.locked_with_content": (
        "El contenido de la carpeta bloqueada {folder} está en la memoria y se puede buscar."
    ),
    "reconcile.sentence.without_number": (
        "La carpeta {folder} no cumple la regla de nombres — no se importa."
    ),
    "reconcile.sentence.number_multiple": (
        "Hay {count} carpetas para el número {num} — una consulta por este número es ambigua."
    ),
    "reconcile.sentence.key_unreadable": (
        "El expediente {dossier} no tiene una clave legible — no se puede asignar a una carpeta y "
        "puede crearse un segundo expediente."
    ),
    "reconcile.sentence.error_notice_without_folder": (
        "El aviso de error de {folder} sigue ahí, pero la carpeta ya no existe — se puede eliminar."
    ),
    "reconcile.sentence.folder_time_impossible": (
        "La carpeta {folder} tiene una fecha imposible — la importación puede fallar por completo "
        "en ella."
    ),
    "reconcile.sentence.row_without_text": (
        "En el expediente {dossier} la serie de documentos {row} solo se cuenta, no se lee — "
        "previsto para planos e imágenes; en el caso de cartas, su texto falta en la búsqueda."
    ),
    "reconcile.sentence.two_bereiche": (
        "La carpeta {folder} existe en dos áreas ({types}) — se lee innecesariamente en cada ronda."
    ),
    "reconcile.sentence.archive_duplicate": (
        "En el expediente {dossier} un documento de {archive} puede mostrar el texto de otro."
    ),
    "reconcile.sentence.archive_unreadable": (
        "El contenido de {archive} falta en el expediente {dossier} — el archivo comprimido no se "
        "pudo leer durante la importación."
    ),
    "reconcile.sentence.free_folder_without_folder": (
        "Para el contenido de {dossier} en la memoria ya no hay una carpeta habilitada en el "
        "servidor — todavía se puede buscar."
    ),
    "reconcile.sentence.loose_files": (
        "En el área {type} hay archivos junto a los casos en lugar de dentro (archivos: {files}, "
        "lugares: {places}) — no se importan, la búsqueda no los encuentra."
    ),
    "reconcile.extra.at_the_top": "en el nivel superior",
    "reconcile.extra.more_places": "y {count} más",
    "reconcile.extra.rename_from": "probablemente renombrada desde {dossier}",
    "reconcile.extra.renamed_to": "probablemente renombrada a {folder}",
    "reconcile.extra.large_small": "igual salvo mayúsculas/minúsculas: {folder}",
    "reconcile.extra.number": "número del expediente {dossier}, según la carpeta {folder}",
    "reconcile.extra.folder": "carpeta del expediente {dossier}, según el servidor {folder}",
    "reconcile.extra.name": "nombre del expediente {dossier}, según la carpeta {folder}",
    "reconcile.extra.excluded": "excluido el {date}",
    "reconcile.extra.folder_delete": "carpeta eliminada el {date}",
    "reconcile.extra.key_missing": "falta la clave",
    "reconcile.extra.key_unreadable": "ilegible ({reason})",
    "reconcile.extra.row": "{folder} › {pattern}",
    # --- Nightly reconcile: "Fix" per check ---------------------------------------------------
    "reconcile.fix.folder_without_dossier": (
        "Normalmente la carpeta es nueva o fue renombrada. La IA del equipo de escaneo comprueba "
        "in situ si le corresponde un expediente antiguo y, previa consulta, hace importar la "
        "carpeta de nuevo."
    ),
    "reconcile.fix.two_dossiers": (
        "Previa consulta, la IA del equipo de escaneo fusiona in situ los dos expedientes en uno; "
        "se conservan las notas de ambos."
    ),
    "reconcile.fix.dossier_without_folder": (
        "Una persona del personal indica si la carpeta fue eliminada, renombrada o movida. Si el "
        "aviso nombra una carpeta, primero comprueba si se trata del mismo caso; si no, "
        "no copia nada allí. Si la carpeta tiene ahora un expediente nuevo, copia las "
        "entradas del archivo _Notes.md del expediente antiguo en el del nuevo."
    ),
    "reconcile.fix.remark_trotz_folder": (
        "Previa consulta, la IA del equipo de escaneo retira in situ la observación; en la próxima "
        "importación el contenido de la carpeta pasa al expediente."
    ),
    "reconcile.fix.deviates": (
        "Previa consulta, la IA del equipo de escaneo ajusta in situ el número y la carpeta del "
        "expediente a la carpeta del servidor de datos local."
    ),
    "reconcile.fix.locked_with_content": (
        "Previa consulta, la IA del equipo de escaneo elimina in situ de la memoria el contenido "
        "de la carpeta bloqueada. Si la carpeta se bloqueó por error, se levanta el bloqueo en su "
        "lugar."
    ),
    "reconcile.fix.without_number": (
        "Si la carpeta contiene varios casos, por ejemplo una carpeta de un año o de archivo, el "
        "administrador la añade en la página «Fuentes de datos», en «Carpetas colectivas»; "
        "entonces no se renombra. Si solo contiene un caso por error, una persona del personal "
        "sube ese caso un nivel. Si la propia carpeta es un caso, la renombra para que empiece "
        "por el número del caso. Si no debe leerse, corresponde a «Carpetas excluidas»."
    ),
    "reconcile.fix.number_multiple": (
        "Una persona del personal comprueba si una carpeta es una copia o si el número se asignó "
        "dos veces por error. Si las carpetas pertenecen a clientes o años distintos, no hay que "
        "hacer nada."
    ),
    "reconcile.fix.key_unreadable": (
        "Esto pasa al administrador: la clave del expediente debe restaurarse a mano antes de que "
        "la importación cree un segundo expediente."
    ),
    "reconcile.fix.error_notice_without_folder": (
        "Previa consulta, la IA del equipo de escaneo elimina in situ el aviso de error antiguo."
    ),
    "reconcile.fix.folder_time_impossible": (
        "Una persona del personal copia un archivo a la carpeta del servidor y lo borra de nuevo; "
        "la carpeta tendrá entonces la fecha de hoy. Si eso no ayuda, pasa al administrador."
    ),
    "reconcile.fix.row_without_text": (
        "Para planos e imágenes no hay nada que hacer. Si faltan cartas en la búsqueda, una "
        "persona del personal se lo dice a la IA; previa consulta, la IA hace leer la serie "
        "completa."
    ),
    "reconcile.fix.two_bereiche": (
        "Una persona del personal comprueba a qué área pertenece la carpeta y renombra o retira la "
        "otra."
    ),
    "reconcile.fix.archive_duplicate": (
        "Esto pasa al administrador: el archivo comprimido debe importarse de nuevo. Hasta "
        "entonces, abre el original antes de citar de este archivo."
    ),
    "reconcile.fix.archive_unreadable": (
        "Una persona del personal comprueba si el archivo comprimido del servidor está dañado o "
        "protegido con contraseña y guarda una versión legible; en la próxima importación su "
        "contenido pasa al expediente."
    ),
    "reconcile.fix.free_folder_without_folder": (
        "La carpeta está bloqueada o retirada, o su unidad ya no figura en la configuración. Si el "
        "contenido debe desaparecer, la IA del equipo de escaneo, previa consulta, guarda antes "
        "las notas y los archivos añadidos a mano y lo saca de la memoria. En la carpeta de "
        "trabajo, en «manifests», elimina también todos los archivos cuya primera línea nombra "
        "esta carpeta o una inferior; si no, el aviso vuelve a aparecer. Si fue un error, se "
        "levanta el bloqueo o se vuelve a registrar la unidad."
    ),
    "reconcile.fix.loose_files": (
        "Una persona del personal pone lo que pertenece a un caso en su carpeta; en la próxima "
        "importación entra en el expediente. Lo que no pertenece a ningún caso puede quedarse "
        "donde está; entonces solo está en el servidor."
    ),
    # --- Nightly reconcile: report ------------------------------------------------------------
    "reconcile.report.title": "Conciliación {date}",
    "reconcile.report.begin": "Inicio: {time}",
    "reconcile.report.end": "Fin: {time}",
    "reconcile.report.duration_server": "Duración carpetas del servidor: {seconds} s",
    "reconcile.report.duration_dossiers": "Duración expedientes: {seconds} s",
    "reconcile.report.folder": "Carpetas: {count}",
    "reconcile.report.dossiers": "Expedientes: {count}",
    "reconcile.report.account": (
        "Servidor: {case_files} archivos en {cases} casos, {free_files} en {free_folders} carpetas "
        "habilitadas; excluidas a propósito {outside} carpetas; quedan {loose} archivos sueltos y "
        "{unknown} carpetas desconocidas; aún sin importar {not_read} carpetas"
    ),
    "reconcile.report.account_limit": (
        "Sin números, cada carpeta cuenta como un caso; allí solo quedan archivos sueltos."
    ),
    "reconcile.report.not_check": "no comprobado: {what}",
    "reconcile.report.not_check_type": "{type} ({reason})",
    "reconcile.report.nothing": "—",
    "reconcile.report.ledger": "Lista de casos fallidos",
    "reconcile.report.unreadable": "Carpeta de recopilación ilegible: {type} {rel_path}",
    "reconcile.report.check": "{text} (comprobación de vbkb)",
    "reconcile.report.failed": "Falló la comprobación {identifiers} en {type} {name} ({reason})",
    "reconcile.report.dossier_folder": "Carpeta de expedientes no legible: {folder} ({reason})",
    "reconcile.report.manifests": "Manifiestos de las carpetas habilitadas no legibles ({reason})",
    "reconcile.report.overall_check": "Comprobación no posible ({reason})",
    "reconcile.report.important": "Importante",
    "reconcile.report.hints": "Indicaciones",
    "reconcile.report.fix": "Solución: {text}",
    "reconcile.report.since": "desde el {date}",
    "reconcile.report.summary": "Resumen",
    "reconcile.report.count": "{identifier}: {count} (nuevos {new})",
    "reconcile.report.none_findings": "sin hallazgos",
    # --- Start page: part "Night run" ---------------------------------------------------------
    "web.night_run.all": "Todos",
    "web.night_run.title": "Ejecución nocturna",
    "web.night_run.none_report": "Ejecución nocturna: aún no hay informe",
    "web.night_run.none_findings": "Ejecución nocturna: sin hallazgos",
    "web.night_run.outage": (
        "La ejecución nocturna no se realiza desde el {date} — los hallazgos son de ese día"
    ),
    "web.night_run.report_date": "Informe de {time}",
    "web.night_run.folder": "Carpetas: {count}",
    "web.night_run.dossiers": "Expedientes: {count}",
    "web.night_run.not_check": "no comprobado: {what} ({reason})",
    "web.night_run.effect": "Efecto",
    "web.night_run.only_important": "importante",
    "web.night_run.only_hint": "indicación",
    "web.night_run.all_findings": "todos",
    "web.night_run.new_since": "nuevos desde",
    "web.night_run.back_set": "Restablecer",
    "web.night_run.none_selection": "Sin hallazgos para esta selección",
    "web.night_run.important": "Importante",
    "web.night_run.hints": "Indicaciones",
    "web.night_run.group": "{identifier} · {count}",
    "web.night_run.group_new": "{identifier} · {count} · {new} nuevos",
    "web.night_run.new": "nuevo",
    "web.night_run.date": "{d}/{m}/{y}",
    "web.night_run.since": "desde el {date} ({duration})",
    "web.night_run.since_today": "desde hoy",
    "web.night_run.since_a_day": "desde hace 1 día",
    "web.night_run.since_days": "desde hace {count} días",
    "web.night_run.older_a": "1 hallazgo anterior (con más de {days} días)",
    "web.night_run.older_more": "{count} hallazgos anteriores (con más de {days} días)",
    # --- Docs in the memory -----------------------------------------------------------------
    "docs.missing": (
        "Faltan los documentos de ayuda en el programa: {source} — el paquete está incompleto, "
        "vuelve a entregarlo."
    ),
    "docs.memory_missing": (
        "La memoria no es accesible: {memory} — documentos de ayuda no guardados."
    ),
    # --- Commands: command list (`vbkb`, `vbkb --help`) ------------------------------------------
    "cli.list.header": "Uso: vbkb <comando> [argumentos]\n\nComandos:",
    "cli.list.addons": "Comandos de complementos:",
    "cli.run.help": (
        "Importar a mano: --case <n.º> exactamente este caso, --sweep todos, --poll los nuevos, "
        "modificados y activos."
    ),
    "cli.service.help": "Servicio: importar ronda tras ronda hasta que termine el proceso.",
    "cli.ai_run.help": (
        "Proceso de IA: preparar los expedientes ronda tras ronda; --once una ronda, "
        "--quota-report el estado, --ai-reenable volver a activar la IA."
    ),
    "cli.reconcile.help": (
        "Conciliación nocturna: carpetas del servidor frente a expedientes y `vbkb check`, "
        "escribir el informe."
    ),
    "cli.structure.help": (
        "Prueba de estructura antes de la primera importación: ¿qué faltaría? Solo lee nombres, no "
        "cambia nada."
    ),
    "cli.permissions.help": (
        "Comprobación de permisos: ¿quién puede abrir carpetas y memorias, y lee un área carpetas"
        " ajenas? No cambia nada."
    ),
    "cli.check.help": (
        "Comprobar configuración, complementos, conector de IA, programas y ubicaciones; no cambia "
        "nada."
    ),
    "cli.set.help": (
        'Fijar un valor de la configuración: <clave> <valor> --reason "…"; después comprobar. '
        "Con --preview solo muestra qué supone para los expedientes terminados."
    ),
    "cli.value.help": "Mostrar un valor de la configuración, exactamente una línea.",
    "cli.wake_times.help": (
        "Mostrar las horas de despertar del modo de ahorro de energía por día "
        "(para la instalación)."
    ),
    "cli.config_reference.help": (
        "Crear de nuevo la referencia de ajustes (tras un cambio en el programa)."
    ),
    "cli.test_mail.help": (
        "Enviar el correo de prueba de la alerta a todos los destinatarios, aunque esté "
        "desactivada."
    ),
    "cli.calibration.help": (
        "Dejar que la IA sugiera términos para las listas de términos: --case <n.º>, --dry solo "
        "mostrarlos."
    ),
    "cli.docs.help": (
        "Guardar en la memoria los documentos de ayuda del programa (instalación y actualización "
        "de complementos)."
    ),
    "cli.unknown_command": "Comando desconocido: {name}",
    "cli.addon_commands_unknown": "Comandos de complementos no conocidos: {reason}",
    # --- Commands: output -----------------------------------------------------------------------
    "cli.severity.hint": "Indicación",
    "cli.severity.warning": "Advertencia",
    "cli.severity.fault": "Avería",
    "cli.check.ok": "OK — {config}",
    "cli.check.count": "{count} hallazgo(s) — {config}",
    "cli.set.nothing_written": "no se escribió nada: {reason}",
    "cli.set.value_file_unreadable": "archivo de valor ilegible: {file} ({error})",
    "cli.set.done": "fijado: {setting} = {value}",
    "cli.set.setup_again": (
        "Ahora vuelve a ejecutar la instalación; si no, el equipo se despierta según "
        "el plan anterior."
    ),
    "cli.set.unchanged": "sin cambios: {setting} ya es {value}",
    "cli.set.preview": "vista previa, no se escribió nada: {setting} = {value}",
    "cli.set.orders": "encargo «volver a rellenar» en dossier.refill: {parts}",
    "cli.set.refill_how": (
        "Lo que se queda se puede volver a rellenar; eso consume cuota de IA. Para ello, fija con"
        " vbkb set el valor de dossier.refill: {value}"
    ),
    "cli.set.refill_later": (
        "Lo que se queda se puede volver a rellenar después; eso consume cuota de IA. Cómo, lo "
        "dice vbkb set al fijar el valor."
    ),
    "refill.group.quota": (
        "Esto lo vuelve a escribir la IA en los expedientes terminados y consume cuota de IA:"
    ),
    "refill.group.free": "Esto va sin IA, en cuanto se rehacen las páginas:",
    "refill.group.keep": (
        "Esto se queda como está en los expedientes terminados hasta que encargues «volver a "
        "rellenar»:"
    ),
    "refill.line": "{parts}: {text}",
    "refill.part.snippet": "«{title}» ({part})",
    "refill.part.header": "Cabecera del expediente",
    "refill.part.page": "Página del proyecto",
    "refill.reason.type": (
        "Un campo tiene otro tipo. Se vuelve a escribir en todos los expedientes terminados."
    ),
    "refill.reason.field_new": (
        "Un campo es nuevo o tiene otro nombre técnico. Se vuelve a escribir en todos los "
        "expedientes terminados."
    ),
    "refill.reason.field_moved": (
        "Un campo ha venido aquí desde otro lugar. Se vuelve a escribir en todos los expedientes "
        "terminados."
    ),
    "refill.reason.ordered": (
        "Has encargado «volver a rellenar». Se vuelve a escribir en todos los expedientes "
        "terminados."
    ),
    "refill.reason.new_part": (
        "El fragmento es nuevo. La IA lo rellena en todos los expedientes terminados."
    ),
    "refill.reason.first_facts": (
        "El fragmento sale ahora de los datos de cada documento. Se vuelve a escribir en todos "
        "los expedientes terminados."
    ),
    "refill.reason.with_facts": (
        "Se escribe también en todos los expedientes terminados, porque la IA vuelve a escribir "
        "otro fragmento «IA a partir de los datos»."
    ),
    "refill.reason.type_unfit": (
        "Un campo tiene otro tipo y el contenido anterior no encaja. Solo se vuelve a escribir en"
        " los expedientes en los que el campo está relleno."
    ),
    "refill.reason.terms_removed": (
        "Un término ya no está permitido. La IA vuelve a rellenar por sí sola los expedientes que"
        " lo contienen. Los demás se quedan como están."
    ),
    "refill.reason.instruction": "Ha cambiado la instrucción para la IA.",
    "refill.reason.value_list": "Han cambiado los términos permitidos.",
    "refill.reason.source": "Ha cambiado el origen.",
    "refill.reason.order": "Ha cambiado el orden.",
    "refill.reason.title": "Ha cambiado el título.",
    "refill.reason.caption": "Ha cambiado una etiqueta.",
    "refill.reason.in_header": "Ha cambiado lo que aparece también en la cabecera del expediente.",
    "refill.reason.field_removed": "Se ha quitado un campo. Desaparece de la página.",
    "refill.reason.part_removed": "Se ha quitado el fragmento. Desaparece de la página.",
    "refill.reason.page": (
        "Han cambiado la estructura, los textos fijos o los bloques del programa de la página."
    ),
    "refill.note.reads_documents": (
        "Es el primer fragmento «IA a partir de los datos». Para él, la IA lee primero los datos "
        "de todos los documentos de todos los expedientes. Eso consume mucha más cuota que el "
        "propio fragmento."
    ),
    "refill.note.facts_together": (
        "Cuando la IA vuelve a escribir en un expediente un fragmento «IA a partir de los datos»,"
        " vuelve a escribir allí todos los fragmentos de ese origen."
    ),
    "refill.note.emptied": (
        "Hasta que le toque a la IA, en esos lugares se queda el texto anterior. Si ya no encaja "
        "en la estructura, allí pone «aún sin registrar»."
    ),
    "refill.note.nothing": "Para los expedientes terminados no cambia nada.",
    "refill.note.invalid": (
        "La estructura todavía no es válida. Hasta que lo sea, el programa no rehace ninguna "
        "página de proyecto ni cumple ningún encargo «volver a rellenar»."
    ),
    "refill.note.waiting": (
        "Ya hay un encargo «volver a rellenar» para: {parts}. Si todavía no está hecho, esa parte "
        "se vuelve a escribir de todos modos."
    ),
    "cli.value.not_in_registry": (
        "vbkb value: no está en el registro de la configuración: {setting}"
    ),
    "cli.wake_times.continuous": (
        "Sin despertar: funcionamiento continuo (times.rest_days no contiene "
        "los siete días de la semana)."
    ),
    "cli.wake_times.never": (
        "Sin despertar: times.wake_every_h, times.wake_free_day_every_h y "
        "times.wake_night_every_h no dan ninguna hora (0 = no despertar nunca)."
    ),
    "cli.config_reference.written": "Referencia de ajustes escrita: {location}",
    "cli.config_reference.not_written": "Referencia de ajustes no escrita: {folder} ({reason})",
    "cli.config_reference.not_loaded": (
        "Referencia de ajustes de un complemento no escrita: {reason}"
    ),
    "cli.test_mail.sent": "Correo de prueba enviado a {recipient}",
    "cli.test_mail.not_sent": "Correo de prueba no enviado: {reason}",
    "cli.docs.stored": "Documentos de ayuda guardados: {target}",
    # --- Commands: `vbkb admin` ---
    "cli.admin.help": "Abrir la administración en el navegador (solo en este equipo).",
    "cli.admin.running": ("Administración en marcha — solo accesible en este equipo: {address}"),
    "cli.admin.end_hint": ("Cerrar: botón en la página, Ctrl+C aquí o {minutes} minutos sin uso."),
    "cli.admin.no_access": "Sin acceso. Abre la administración con vbkb admin.",
    "cli.admin.backup.restored": "Copia de seguridad del {time:%d/%m/%Y %H:%M:%S} restaurada",
    "cli.admin.backup.before": (
        "Automática, antes de restaurar la copia de seguridad del {time:%d/%m/%Y %H:%M:%S}"
    ),
    # --- Commands: `vbkb ai-agent` ---
    "cli.ai_agent.help": (
        "Elige el agente de IA que rellena los expedientes y luego responde a sus "
        "propias preguntas de configuración."
    ),
    "cli.ai_agent.list": "Agentes de IA:",
    "cli.ai_agent.entry": "  {number}. {name} — {label}",
    "cli.ai_agent.unavailable": "  {number}. {name}: no disponible ({reason})",
    "cli.ai_agent.current": "Agente de IA configurado: {name}",
    "cli.ai_agent.ask": "¿Qué agente de IA rellena los expedientes?",
    "cli.ai_agent.invalid": "Escribe uno de estos: {names}.",
    "cli.ai_agent.written": "Guardado: {values}",
    "cli.ai_agent.unchanged": "Agente de IA sin cambios.",
    "cli.ai_agent.nothing_written": "No se ha escrito nada: {reason}",
    "cli.calibration.ai_off": (
        "IA desactivada (ai.connector vacío o no se puede cargar) — sin calibración."
    ),
    "cli.calibration.failed": "La calibración falló: {error}",
    "cli.calibration.valid": "válido: {items}: {term}",
    "cli.calibration.reject": "rechazado: {items}: {term} — {reason}",
    "cli.calibration.dry": "ejecución de prueba: no se añadió nada",
    "cli.calibration.added": "añadido: {count} término(s) en {place}",
    "cli.calibration.several_folders": (
        "Hay varias carpetas para {search}: {names} — sé más concreto."
    ),
    # --- Commands: way back when the config is missing at the usual place --------------------
    "cli.config_missing.call": (
        "el restablecimiento de la ruta de instalación (parámetro -Reset Config, "
        "carpeta de configuración {configuration})"
    ),
    "cli.config_missing.folder_there": (
        "Falta la configuración: {config}. La carpeta de configuración {configuration} existe, "
        "solo falta {inside} en ella (¿eliminado o movido?). Si sigue en otro sitio, devuélvelo a "
        "su lugar previa consulta al administrador. En caso contrario, con el sí del "
        "administrador, recupera el estado entregado: {call} — si tampoco está la instalación, "
        "añade -MachineType scan. La carpeta existente se renombra, no se elimina. "
        "Después ejecuta la instalación de nuevo."
    ),
    "cli.config_missing.folder_missing": (
        "Falta la configuración: {config}, falta por completo la carpeta de configuración "
        "{configuration}. Normalmente solo fue renombrada o movida: busca en la carpeta de "
        "trabajo {work_dir} {name}*. Una carpeta con un sufijo ajeno (como -weg, -alt) suele ser "
        "la perdida: renómbrala de nuevo a {name} — no hace falta nada más, no restablezcas "
        "después. Una carpeta {name}.<fecha> es la copia de seguridad de un restablecimiento "
        "anterior: comunica la fecha al administrador, no la renombres tú mismo. Solo si no hay "
        "ninguna carpeta utilizable, recupera el estado entregado con el sí del administrador: "
        "{call} con -MachineType scan. Después ejecuta la instalación de nuevo."
    ),
    # --- Times --------------------------------------------------------------------------------
    "weekday.0": "lunes",
    "weekday.1": "martes",
    "weekday.2": "miércoles",
    "weekday.3": "jueves",
    "weekday.4": "viernes",
    "weekday.5": "sábado",
    "weekday.6": "domingo",
    "weekday_short.0": "lun",
    "weekday_short.1": "mar",
    "weekday_short.2": "mié",
    "weekday_short.3": "jue",
    "weekday_short.4": "vie",
    "weekday_short.5": "sáb",
    "weekday_short.6": "dom",
    "time.day": "{weekday}, {time:%d/%m/%Y, %H:%M}",
    "time.clock": "{day}",
    "time.period_same_day": "{begin} – {end:%H:%M}",
    "time.period": "{begin} – {end}",
    "time.date_time": "{time:%d/%m/%Y %H:%M}",
    "time.date": "{time:%d/%m/%Y}",
    "time.month": "{time:%m/%Y}",
    # --- Numbers ---------------------------------------------------------------------------------
    "number.decimal_mark": ",",
    "number.thousands_mark": ".",
    # --- Config reference: header, types and limits -------------------------------------------
    "config_reference.header_core": (
        "Todos los ajustes de la configuración con valor por defecto y explicación, generados a "
        "partir del registro; no editar a mano. Pon en la configuración solo lo que difiera del "
        "valor por defecto. `base` nombra el archivo con los valores para toda la empresa (un "
        "nombre sin ruta está junto a la configuración); los términos aprendidos están bajo "
        "`supplement` y se añaden a su lista."
    ),
    "config_reference.header_addon": (
        "Ajustes del complemento {name} con valor por defecto y explicación, generados a partir de "
        "su registro; no editar a mano. En la configuración están en su propia sección y solo "
        "surten efecto cuando el complemento está activado."
    ),
    "config_reference.type.text": "Texto",
    "config_reference.type.path": "Ruta (las variables de entorno como %NAME% se resuelven)",
    "config_reference.type.figure": "Número entero",
    "config_reference.type.decimal": "Número",
    "config_reference.type.switch": "Interruptor (true o false)",
    "config_reference.type.list": "Lista de textos",
    "config_reference.type.pattern": "Expresión regular (vacía = ninguna)",
    "config_reference.type.selection": "Selección",
    "config_reference.type.object": "Lista de objetos",
    "config_reference.type.figure_list": "Lista de números enteros",
    "config_reference.type.day": "Día (AAAA-MM-DD, vacío = ninguno)",
    "config_reference.type.data_list": "Lista de días (AAAA-MM-DD)",
    "config_reference.type.date_patterns": "Lista de expresiones regulares para una fecha",
    "config_reference.allowed": "permitido: {words}",
    "config_reference.fields_under": "campos bajo {place}",
    "config_reference.from_to": "{smallest:g} a {largest:g}",
    "config_reference.at_least": "al menos {smallest:g}",
    "config_reference.at_most": "como máximo {largest:g}",
    "config_reference.or_also": "{limits} o {values}",
    "config_reference.with_default": "{type}, por defecto {value}",
    "config_reference.overview.title": "Configuración",
    "config_reference.overview.intro": (
        "Todos los ajustes con su valor por defecto y su explicación: primero el núcleo, luego "
        "los campos de las listas de objetos y después cada complemento. Generado por "
        "`vbkb config-reference` a partir del programa; no lo edites a mano. En la configuración "
        "de una empresa solo va lo que difiere del valor por defecto. Pon un valor con "
        '`vbkb set <key> <value> --reason "…"` y muéstralo con `vbkb value <key>`. Lo mismo en '
        "JSON: `vbkb/config/config_reference.json` (Linux: `config_reference_linux.json`) y "
        "`config_reference.json` en la carpeta de cada complemento."
    ),
    "config_reference.overview.core": "Núcleo",
    "config_reference.overview.parts": "Campos de las listas de objetos",
    "config_reference.overview.addon": "Complemento `{name}`",
    "config_reference.overview.addon_note": (
        "Sus ajustes van en su propia sección de la configuración y solo tienen efecto si está "
        "activado."
    ),
    "config_reference.overview.key": "Clave",
    "config_reference.overview.field": "Campo",
    "config_reference.overview.default": "Por defecto",
    "config_reference.overview.explanation": "Explicación",
    "config_reference.overview.per_system": "Windows: {windows}<br>Linux: {linux}",
    "config_reference.customization.title": "Personalización de esta instalación",
    "config_reference.customization.intro": (
        "Así está configurada esta instalación. El equipo de escaneo reescribe esta página en "
        "cada ejecución en cuanto cambia la personalización. Nombra los complementos "
        "activados y cada ajuste que difiere de su valor por defecto; todos los demás están en "
        "su valor por defecto (ver Configuración). Algunos valores, por ejemplo las carpetas "
        "excluidas y los datos de remitente y de acceso, están solo en el equipo de escaneo y "
        "aquí aparecen únicamente como definidos, sin su valor."
    ),
    "config_reference.customization.addons": "Complementos activados",
    "config_reference.customization.no_addons": "Ninguno.",
    "config_reference.customization.settings": "Distinto del valor por defecto",
    "config_reference.customization.no_settings": (
        "Ninguno: todos los ajustes están en su valor por defecto."
    ),
    "config_reference.customization.value": "Valor",
    "config_reference.customization.not_shown": "definido, valor no mostrado",
    # Parts of the explanations below that the admin interface leaves out: it says them itself.
    "config_reference.hint.setup_again": (
        " Después de cambiarlo, vuelve a ejecutar la instalación; si no, el equipo se despierta "
        "según el plan anterior."
    ),
    "config_reference.hint.setup_again_mode": (
        " Después de cambiarlo, vuelve a ejecutar la instalación; si no, el equipo no se despierta "
        "o se despierta según el plan anterior."
    ),
    "config_reference.hint.weekdays": " (0 = lunes … 6 = domingo)",
    # --- Settings: explanations (config reference) --------------------------------------------
    "config.language": (
        "Idioma de todo lo que se muestra (páginas, correos, comandos); un idioma por instalación."
    ),
    "config.company.name": (
        "Nombre de tu propia empresa en páginas y tareas de IA, para que la IA no confunda tu "
        "propio membrete con el del cliente."
    ),
    "config.company.page_title": (
        "Aparece arriba en la página de inicio para el personal. Vacío = el texto en el idioma "
        "configurado."
    ),
    "config.company.tag": (
        "Va en primer lugar entre las etiquetas de todos los archivos generados; también es el "
        "prefijo de los nombres de las skills de la empresa."
    ),
    "config.machine.memory": (
        "Raíz de la memoria de la empresa (expedientes, páginas web, buzón); obligatorio."
    ),
    "config.machine.volumes": (
        "Para cada tipo de caso, la ruta de su fuente en este equipo; solo el tipo de las carpetas "
        "sin caso puede tener varios."
    ),
    "config.machine.work_dir": (
        "Datos de trabajo (manifiestos, textos, bloqueos); local, nunca en la memoria ni junto al "
        "programa o la configuración; obligatorio."
    ),
    "config.machine.exchange": (
        "Buzón de peticiones y señales de vida; vacío = dentro de la memoria."
    ),
    "config.machine.log_folder": (
        "Carpeta local del libro de registro y de los registros de las ejecuciones; obligatorio."
    ),
    "config.machine.log_max_mb": (
        "Con este tamaño se rota y comprime un archivo de registro; 0 = nunca."
    ),
    "config.machine.log_archive": (
        "Dónde se guardan los registros rotados, sin borrarlos nunca; vacío = en la carpeta de "
        "registros."
    ),
    "config.machine.secrets_file": "Ubicación del archivo con contraseñas y claves.",
    "config.machine.tesseract": "Programa de reconocimiento de texto (OCR) de páginas escaneadas.",
    "config.machine.tessdata": (
        "Carpeta de los datos de idioma del OCR; vacío = la que se incluye con el programa."
    ),
    "config.machine.pdftotext": "Programa que extrae el texto de los PDF.",
    "config.machine.soffice": (
        "Programa para archivos Word antiguos; vacío = quedan como lagunas señaladas."
    ),
    "config.machine.tar": (
        "Este programa abre RAR, 7z y tipos poco comunes de ZIP; los demás archivos ZIP y TAR los "
        "lee el propio equipo de escaneo (libarchive: `tar.exe` en Windows, `bsdtar` en Linux)."
    ),
    "config.machine.worker": "Lectores en paralelo al importar; 0 = todos los núcleos.",
    "config.machine.admin_idle_min": (
        "Minutos sin uso tras los que se cierra la administración (vbkb admin)."
    ),
    "config.storage.sources": (
        "Una fuente por tipo de caso con su regla de nombres; sin fuente no se registra nada."
    ),
    "config.storage.blocklist": (
        "Carpetas que nunca se importan; solo una persona puede añadir entradas."
    ),
    "config.structure.office_words": (
        "Solo para la prueba de estructura: avisa de las carpetas con estas palabras en el nombre. "
        "Cuenta la palabra entera; con * al final, también toda palabra que empiece así. Aun así "
        "se lee todo lo que no está excluido."
    ),
    "config.structure.template_words": (
        "Solo para la prueba de estructura: avisa de las carpetas con estas palabras en el nombre. "
        "Cuenta la palabra entera; con * al final, también toda palabra que empiece así. Aun así "
        "se lee todo lo que no está excluido."
    ),
    "config.structure.check_enabled": (
        "El equipo de escaneo repite por sí solo la prueba de estructura con el intervalo fijado. "
        "Lee todos los nombres de archivos y carpetas hasta el último nivel, y eso tarda mucho en "
        "un servidor de archivos grande. A mano siempre puedes hacer la prueba, aunque esto esté "
        "desactivado."
    ),
    "config.structure.check_every_days": (
        "La prueba de estructura se repite cuando el informe más reciente tiene esta cantidad de "
        "días. Elige mejor un intervalo largo: en un servidor de archivos grande la prueba tarda "
        "mucho."
    ),
    "config.times.quiet_window_start": (
        "Desde esta hora (0–23) se hace el trabajo pesado en funcionamiento continuo. En el modo "
        "de ahorro de energía, las horas de despertar de la noche la siguen mientras los casos "
        "archivados no tengan horario propio.{setup_again}"
    ),
    "config.times.quiet_window_end": (
        "Hasta esta hora (0–23) se hace el trabajo pesado en funcionamiento continuo; igual que el "
        "inicio = sin ventana nocturna, solo días de reposo y festivos. En el modo de ahorro de "
        "energía, las horas de despertar de la noche la siguen mientras los casos archivados no "
        "tengan horario propio.{setup_again}"
    ),
    "config.times.rest_days": (
        "Días de la semana que son ventana de reposo todo el día{weekdays}; los siete = modo de "
        "ahorro de energía.{setup_again_mode}"
    ),
    "config.times.holiday": (
        "Días (AAAA-MM-DD) que son ventana de reposo todo el día, como los días de reposo."
    ),
    "config.times.legacy_window_start": (
        "Desde esta hora (0–23) la IA trabaja en los casos archivados; igual que el final = sin "
        "horario propio, entonces vale la ventana de reposo con sus días de reposo. En el modo de "
        "ahorro de energía, si los casos archivados tienen horario propio, las horas de despertar "
        "de la noche también lo siguen.{setup_again}"
    ),
    "config.times.legacy_window_end": (
        "Hasta esta hora (0–23) la IA trabaja en los casos archivados; igual que el inicio = sin "
        "horario propio, entonces vale la ventana de reposo con sus días de reposo. En el modo de "
        "ahorro de energía, si los casos archivados tienen horario propio, las horas de despertar "
        "de la noche también lo siguen.{setup_again}"
    ),
    "config.times.legacy_rest_days": (
        "En estos días de la semana{weekdays} y en los festivos, el horario de los casos "
        "archivados, si está fijado, vale todo el día; los siete = las 24 horas. En el modo de "
        "ahorro de energía, el intervalo de despertar de los días libres vale en estos días de la "
        "semana, no en los festivos, aunque no se haya fijado un horario así.{setup_again}"
    ),
    "config.times.tick_s": (
        "El servicio espera estos segundos entre el final de una ronda y la siguiente, también en "
        "el modo de ahorro de energía. Si su señal de vida falta durante seis de estos intervalos, "
        "la página de inicio lo muestra en rojo; el tiempo de sueño previsto no cuenta."
    ),
    "config.times.daemon_stuck_min": (
        "Si el servicio de un complemento funciona más de estos minutos seguidos, cuenta como "
        "atascado. El equipo de escaneo notifica entonces una avería."
    ),
    "config.times.daemon_s": (
        "Los servicios de los complementos arrancan cada vez que pasan estos segundos, por ejemplo "
        "para recoger preguntas. Vale siempre, sin depender del intervalo entre rondas."
    ),
    "config.times.wake_every_h": (
        "En días laborables, de día pasan estas horas entre dos horas de despertar; 0 = no "
        "despertar nunca entonces. Solo se aplica en el modo de ahorro de energía; son días "
        "laborables todos los días salvo los días libres fijados para los casos "
        "archivados.{setup_again}"
    ),
    "config.times.wake_free_day_every_h": (
        "En los días libres fijados para los casos archivados, de día pasan estas horas entre dos "
        "horas de despertar; 0 = no despertar nunca entonces. Solo se aplica en el modo de ahorro "
        "de energía; los festivos cuentan aquí como cualquier otro día de la semana.{setup_again}"
    ),
    "config.times.wake_night_every_h": (
        "De noche pasan estas horas entre dos horas de despertar, todos los días y contando desde "
        "el comienzo de la noche; 0 = no despertar nunca de noche. Solo se aplica en el modo de "
        "ahorro de energía; la noche es el horario de los casos archivados o, si no hay tal "
        "horario, la ventana de reposo.{setup_again}"
    ),
    "config.times.wake_window_start": (
        "La primera hora de despertar de día, en días laborables y días libres; el intervalo "
        "fijado cuenta desde ella. Solo se aplica en el modo de ahorro de energía.{setup_again}"
    ),
    "config.times.wake_window_end": (
        "De día, el equipo solo se despierta antes de esta hora; igual que la primera hora de "
        "despertar = las 24 horas. Solo se aplica en el modo de ahorro de energía; si el tiempo "
        "pasa de medianoche, sigue valiendo el intervalo del día en que empezó.{setup_again}"
    ),
    "config.times.afterglow_min": (
        "El equipo sigue despierto estos minutos después de que un complemento termine su trabajo, "
        "por ejemplo para preguntas de seguimiento. Solo se aplica en el modo de ahorro de "
        "energía; en Linux, también en funcionamiento continuo."
    ),
    "config.times.active_days": (
        "Sin cambios durante estos días, un caso cuenta como archivado. La IA trabaja primero en "
        "los casos activos."
    ),
    "config.times.overview_days": (
        "Período del registro de actividad en la vista general para el personal, en días."
    ),
    "config.times.incident_days": (
        "Durante estos días, las incidencias resueltas siguen en verde en la vista general para "
        "el personal."
    ),
    "config.reconcile.report_keep": (
        "Se conservan tantos de los informes de conciliación más recientes; los más antiguos se "
        "borran."
    ),
    "config.reconcile.old_starting_at_days": (
        "Los hallazgos de conciliación con tantos días de antigüedad se muestran plegados en la "
        "página de inicio."
    ),
    "config.permissions.check_enabled": (
        "El equipo de escaneo compara periódicamente quién puede abrir las carpetas y las memorias "
        "de las áreas, y avisa de las diferencias. No cambia ningún permiso. Basta con activarlo "
        "en un área: siempre se comprueban todas. A mano siempre puedes hacer la comprobación, "
        "aunque esto esté desactivado."
    ),
    "config.permissions.check_every_days": (
        "La comprobación de permisos se repite cuando el informe más reciente tiene esta cantidad "
        "de días; 1 = cada día. Si está activada en varias áreas, vale el intervalo más corto."
    ),
    "config.suspicion.last": (
        "Se tienen en cuenta tantos de los últimos intentos de lectura, sea cuando sea; mientras "
        "haya menos, no se comprueba nada."
    ),
    "config.suspicion.share_percent": (
        "Si entre las últimas lecturas hay más intentos fallidos que este porcentaje, salta el "
        "aviso «Posible cifrado»."
    ),
    "config.ai.connector": (
        "El equipo de escaneo accede a la IA a través de este complemento; vacío = IA desactivada."
    ),
    "config.ai.quota": (
        "Este complemento decide cuándo puede empezar la IA. Por defecto, budget = un límite en "
        "dólares al día y al mes."
    ),
    "config.ai.legacy_prepare": (
        "La IA prepara por sí sola los casos archivados sin expediente. Si está desactivado, un "
        "caso así solo recibe un expediente cuando alguien lo pide, o cuando cambia algo en el "
        "caso y la IA llega a tiempo: después de un cambio solo le toca mientras cuenta como "
        "activo (por defecto, 7 días); luego vuelve a quedar archivado."
    ),
    "config.ai.legacy_prepare_from": (
        "Fecha límite para los expedientes: la IA no prepara por sí sola los casos archivados sin "
        "expediente cuyo archivo más reciente se modificó por última vez antes de este día. Su "
        "texto completo se conserva, pero no aparecen al buscar en todos los expedientes. La IA "
        "sigue poniendo al día los expedientes terminados. Si se añade un "
        "archivo de este día o posterior, el caso recibe un expediente. Cuenta la fecha de "
        "modificación del archivo, no el nombre de la carpeta. Vacío significa sin fecha límite. "
        "Solo tiene efecto mientras la IA prepara por sí sola los casos archivados."
    ),
    "config.ai.deadline_s": (
        "Si una sesión de IA tarda más de estos segundos, se interrumpe y cuenta como fallida."
    ),
    "config.ai.core_document_max_kb": (
        "La IA recibe como máximo estos KB de texto de los documentos clave por sesión. Lo que no "
        "cabe sigue en la sesión siguiente. Para modelos con una ventana de contexto pequeña, "
        "introduce 100 como máximo."
    ),
    "config.ai.skill_initial_fill": (
        "Skill que sigue la IA para redactar un expediente por primera vez; `{{tag}}` = etiqueta "
        "de la empresa. Por defecto: del archivo de idioma."
    ),
    "config.ai.skill_refresh": (
        "Skill que sigue la IA para actualizar un expediente; `{{tag}}` = etiqueta de la empresa. "
        "Por defecto: del archivo de idioma."
    ),
    "config.ai.new_check_min": (
        "Si una sesión de IA no puede empezar y no se indica ninguna hora, el equipo de escaneo "
        "vuelve a preguntar pasados estos minutos. Si el cálculo elegido permite varios "
        "expedientes a la vez, ya pregunta en cuanto termina uno de ellos."
    ),
    "config.ai.calibration.example.always_ingest": (
        "La IA ve estos ejemplos para «Carpetas que siempre se leen archivo por archivo» durante "
        "la calibración; vacío = los tres primeros de la lista."
    ),
    "config.ai.calibration.example.series_folder": (
        "La IA ve estos ejemplos para «Carpetas con datos en masa» durante la calibración; vacío = "
        "los tres primeros de la lista."
    ),
    "config.ai.calibration.example.never_series_file_word": (
        "La IA ve estos ejemplos para «Nombre de archivo: nunca una serie» durante la calibración; "
        "vacío = los tres primeros de la lista."
    ),
    "config.ai.calibration.example.series_file_word": (
        "La IA ve estos ejemplos para «Nombre de archivo: serie» durante la calibración; vacío = "
        "los tres primeros de la lista."
    ),
    "config.ai.calibration.example.core_documents": (
        "La IA ve estos ejemplos para «Documentos clave» durante la calibración; vacío = los tres "
        "primeros de la lista."
    ),
    "config.ai.calibration.example.protocol_folder": (
        "La IA ve estos ejemplos para «Carpetas con protocolos» durante la calibración; vacío = "
        "los tres primeros de la lista."
    ),
    "config.ai.calibration.example.image_folder": (
        "La IA ve estos ejemplos para «Carpetas de imágenes» durante la calibración; vacío = los "
        "tres primeros de la lista."
    ),
    "config.ai.calibration.example.own_tasks_extensions": (
        "Sin efecto: la calibración no propone nada para «Extensiones de productos propios»."
    ),
    "config.ai.calibration.example.mail_extensions": (
        "Sin efecto: la calibración no propone nada para «Extensiones de correos»."
    ),
    "config.ai.calibration.example.ignore_file_names": (
        "Sin efecto: la calibración no propone nada para «Archivos que nunca se registran»."
    ),
    "config.read.always_ingest": (
        "Los archivos de carpetas cuya ruta contiene una de estas partes de palabra nunca se "
        "agrupan en series."
    ),
    "config.read.series_folder": (
        "Si la ruta de una carpeta contiene una de estas partes de palabra, bastan menos archivos "
        "similares en ella para formar una serie."
    ),
    "config.read.never_series_file_word": (
        "Palabras en un nombre de archivo que impiden que el archivo forme parte de una serie."
    ),
    "config.read.series_file_word": (
        "Si el nombre del archivo contiene una de estas palabras, bastan menos archivos similares "
        "para formar una serie."
    ),
    "config.read.core_documents": (
        "Términos de los documentos clave por orden de rango; con ellos se construye el expediente."
    ),
    "config.read.protocol_folder": (
        "Partes de palabra de nombres de carpeta; los archivos de esas carpetas aparecen en la "
        "lista de protocolos e imágenes, si está activada."
    ),
    "config.read.image_folder": (
        "Nombres completos de carpeta; los archivos de esas carpetas aparecen en la lista de "
        "protocolos e imágenes, si está activada."
    ),
    "config.read.own_tasks_extensions": (
        "En los archivos con estas extensiones no se buscan partes; vacío = sin excepción."
    ),
    "config.read.mail_extensions": (
        "Extensiones de correos: nunca una serie, extracto con líneas de cabecera."
    ),
    "config.read.ignore_file_names": (
        "Nombres de archivo que nunca se registran (mayúsculas y minúsculas dan igual)."
    ),
    "config.read.own_tasks_folder": (
        "En las carpetas cuyo nombre empieza así no se buscan partes; vacío = sin excepción."
    ),
    "config.read.own_tasks_files": (
        "En los archivos cuyo nombre empieza así no se buscan partes; vacío = sin excepción."
    ),
    "config.read.phases": (
        "Si una de las partes de palabra está en la ruta de un archivo con texto, el índice de "
        "documentos muestra al lado la abreviatura de la fase. Cuenta la primera coincidencia."
    ),
    "config.read.series_enabled": (
        "Desactivado: cada archivo aparece por separado en el expediente. Útil cuando archivos con "
        "nombres similares tienen contenido distinto, por ejemplo en un despacho de abogados o una "
        "asesoría fiscal."
    ),
    "config.read.threshold_series": (
        "Si una carpeta tiene esta cantidad de archivos similares, el equipo de escaneo comprueba "
        "con una muestra si son una serie. Los tipos de archivo de los que no lee texto son una "
        "serie directamente."
    ),
    "config.read.threshold_series_folder": (
        "Esta cantidad de archivos similares basta en carpetas con datos en masa y con nombres de "
        "archivo que apuntan a una serie."
    ),
    "config.read.series_sample": (
        "La importación compara esta cantidad de archivos para comprobar si son el mismo "
        "formulario."
    ),
    "config.read.series_similar": (
        "Si los textos de la muestra se parecen menos que este valor (0–1), no es una serie; 0 = "
        "no descartar nunca. Si el nombre de la carpeta o del archivo apunta a una serie, lo sigue "
        "siendo de todos modos."
    ),
    "config.read.series_outlier_share": (
        "Por encima de esta proporción de archivos de serie, los archivos sueltos de la carpeta "
        "son atípicos."
    ),
    "config.read.ocr_language": "Idioma(s) del reconocimiento de texto, como deu o deu+pol.",
    "config.read.ocr_pages": (
        "De las páginas sin texto propio, el reconocimiento de texto lee como máximo esta cantidad "
        "por archivo; 0 = sin límite. Al aumentarla, solo se vuelven a leer los archivos cortados."
    ),
    "config.read.deadline_page_s": (
        "Si el reconocimiento de una página escaneada tarda más de estos segundos, la página se "
        "omite y se indica en la hoja de texto completo."
    ),
    "config.read.ocr_max_edge_inch": (
        "Si un borde de la primera página de un escaneo mide más de estas pulgadas, cuenta como "
        "plano y no se reconoce su texto."
    ),
    "config.read.scan_threshold_char": (
        "Si una página de PDF tiene menos caracteres reales que este valor, la lee el "
        "reconocimiento de texto."
    ),
    "config.read.text_max_char": (
        "De cada documento se lee esta cantidad de caracteres de texto; lo que viene después falta."
    ),
    "config.read.xlsx_max_lines": (
        "Si un libro de cálculo tiene más filas con contenido que este valor, no se lee, solo se "
        "anota como datos en masa."
    ),
    "config.read.plain_text_max_bytes": (
        "De un archivo de texto sin formato se leen como máximo estos bytes; el resto falta."
    ),
    "config.read.deadline_text_s": (
        "Si el extracto del texto de un PDF tarda más de estos segundos, se interrumpe."
    ),
    "config.read.deadline_soffice_s": (
        "Si la conversión de un archivo antiguo de Word tarda más de estos segundos, se interrumpe."
    ),
    "config.read.index_group_starting_at": (
        "En cada carpeta, a partir de esta cantidad, los archivos sin texto y con la misma "
        "extensión comparten una línea en lugar de tener una cada uno; 0 = nunca."
    ),
    "config.read.index_group_names": (
        "Nombrar tantos archivos por grupo en el índice de documentos."
    ),
    "config.dossier.page": (
        "Secciones de la página del caso por orden; la lista sustituye por completo a la "
        "predeterminada. Por defecto: del archivo de idioma."
    ),
    "config.dossier.header_fields": (
        "La IA rellena estos campos en la cabecera de cada expediente; son posibles los tipos "
        "text, value y date."
    ),
    "config.dossier.value_lists": (
        "Listas de términos permitidos a las que se refieren los campos de los tipos value y "
        "values. Por defecto: del archivo de idioma."
    ),
    "config.dossier.required_facts": (
        "Por tipo de caso, los términos que deben aparecer en los datos clave de un caso. Si falta "
        "uno, la página del caso lo indica."
    ),
    "config.dossier.misc": (
        "Cada parte del expediente recibe además este campo; vacío = sin campo Varios."
    ),
    "config.dossier.misc_caption": "Rótulo del campo Varios. Por defecto: del archivo de idioma.",
    "config.dossier.tags": (
        "Etiquetas de la cabecera de cada expediente, después de la etiqueta de la empresa."
    ),
    "config.dossier.list_columns": (
        "Columnas adicionales de las listas web, tomadas de la cabecera del expediente."
    ),
    "config.dossier.web_folder": "Carpeta de las páginas web en la memoria.",
    "config.dossier.field_type": (
        "Nombre del campo de cabecera que contiene el tipo de caso; las skills dependen de él, "
        "cámbialo solo junto con ellas."
    ),
    "config.dossier.findings_filter": (
        "Con tus propias frases: qué se resuelve solo, a partir de qué importe cuenta algo, qué "
        "temas son importantes. Vacío significa: se muestran todas. Tras un cambio, la IA vuelve a "
        "clasificar las contradicciones abiertas; para ello no lee documentos."
    ),
    "config.dossier.refill": (
        "Encargos para volver a rellenar una parte en todos los expedientes terminados. El equipo "
        "de escaneo anota allí la parte una vez y después la IA la escribe de nuevo poco a poco. "
        "Hasta entonces se queda el texto anterior. Esto consume cuota de IA. Una entrada ya hecha "
        "puede quedarse; un texto nuevo para la misma parte es un encargo nuevo. Si quitas una "
        "parte en la administración o con vbkb set, su entrada se quita también. Si cambias la "
        "estructura del expediente directamente en el archivo de configuración, tienes que añadir "
        "el encargo tú."
    ),
    "config.features.archives.enabled": (
        "El equipo de escaneo lee también el contenido de los archivos ZIP, RAR, 7z y TAR y de los "
        "adjuntos de correo. Si está desactivado, los archivos comprimidos aparecen en el índice "
        "de documentos solo con su nombre."
    ),
    "config.features.archives.depth": (
        "Los archivos comprimidos se abren hasta esta cantidad de niveles; el archivo exterior o "
        "el correo cuenta como el primero."
    ),
    "config.features.archives.deadline_s": (
        "Si el programa auxiliar para RAR, 7z y tipos poco comunes de ZIP tarda más de estos "
        "segundos, se interrumpe. Para los demás archivos ZIP y TAR no hay plazo máximo."
    ),
    "config.features.sidecar.enabled": (
        "Por caso, una lista de los archivos de protocolos e imágenes del expediente, sin "
        "contenido."
    ),
    "config.features.sidecar.file_name": "Nombre del archivo de la lista en el expediente.",
    "config.features.sidecar.title": "Título de la lista. Vacío = el texto del idioma configurado.",
    "config.features.sidecar.name_logs": (
        "Título de los protocolos. Vacío = el texto del idioma configurado."
    ),
    "config.features.sidecar.name_images": (
        "Título de las imágenes. Vacío = el texto del idioma configurado."
    ),
    "config.features.sidecar.group_folder": (
        "Parte del nombre de una carpeta de protocolos cuyos archivos se agrupan por identificador."
    ),
    "config.features.sidecar.identifier_pattern": (
        "Encuentra el identificador en el nombre del archivo (grupo 1 o la coincidencia entera)."
    ),
    "config.features.sidecar.name_identifier": (
        "Palabra para los archivos sin identificador dentro de un grupo. Vacío = el texto del "
        "idioma configurado."
    ),
    "config.features.folder_directory.enabled": (
        "Con cada pasada completa, el equipo de escaneo escribe un directorio de las carpetas del "
        "servidor de archivos; la IA del puesto de trabajo busca en él si no encuentra un caso de "
        "otra manera. Si está desactivado, el directorio se elimina."
    ),
    "config.features.folder_directory.depth": (
        "Las carpetas que no pertenecen a ningún caso figuran en el directorio de carpetas hasta "
        "esta cantidad de niveles."
    ),
    "config.features.parties.enabled": (
        "Para cada caso, el equipo de escaneo reúne los pasajes de los documentos que pueden "
        "nombrar partes y, de cada correo, la fecha, el remitente, el asunto y la ruta. Con todo "
        "ello, la IA hace la lista de partes del expediente."
    ),
    "config.features.parties.context_char": (
        "Caracteres antes y después de una mención que se toman también."
    ),
    "config.features.parties.postal_code_pattern": (
        "Expresión del código postal como ancla de una mención; vacío = solo direcciones de "
        "correo electrónico. Por defecto: del archivo de idioma."
    ),
    "config.features.parties.template": (
        "La lista de partes se hace con esta plantilla; vacío = sin plantilla, entonces la lista "
        "falla. Una ruta relativa se busca en la carpeta de trabajo, por encima de ella y en el "
        "perfil de usuario; `{{tag}}` = etiqueta de la empresa."
    ),
    "config.features.parties.case_genitive": (
        "Palabra para el caso en la tarea de IA, tal como se lee tras «del» (por defecto `case`)."
    ),
    "config.features.parties.fields": (
        "La lista contiene estos datos de cada parte; el rol es el primer campo del tipo values. "
        "Por defecto: del archivo de idioma."
    ),
    "config.features.facts.appointment_types": "Tipos de cita permitidos; vacío = todos.",
    "config.features.facts.roles": "Roles permitidos; vacío = todos.",
    "config.features.facts.document_type": "Tipos de documento permitidos; vacío = todos.",
    "config.features.facts.amount_type": "Tipos de importe permitidos; vacío = todos.",
    "config.features.facts.single_role": (
        "Si los documentos nombran varias empresas para uno de estos roles, cuenta como "
        "contradicción."
    ),
    "config.features.facts.own_roles": (
        "Las empresas con estos roles cuentan como la propia empresa y no figuran en la lista de "
        "datos. Por defecto: del archivo de idioma."
    ),
    "config.features.facts.legal_forms": (
        "Palabras que no cuentan al comparar nombres de empresa. Por defecto: del archivo de "
        "idioma."
    ),
    "config.features.facts.similar": (
        "A partir de este valor, dos nombres de empresa cuentan como la misma empresa."
    ),
    "config.features.facts.without_fingerprint": (
        "Si solo cambian datos de documentos de estos tipos o citas de estos tipos, el expediente "
        "no se renueva. Por defecto: del archivo de idioma."
    ),
    "config.features.facts.case": (
        "Palabra para el caso en la tarea de IA, tal como se lee tras «del» (por defecto `case of "
        "a company`)."
    ),
    "config.features.facts.reference": (
        "Indica a la IA qué debe anotar como referencia de cada documento; vacío = sin referencia. "
        "Tras un cambio, la IA vuelve a leer todos los documentos. Eso consume mucha cuota."
    ),
    "config.features.facts.hints": (
        "Particularidades de tu empresa, por ejemplo qué significa una abreviatura. Tras un "
        "cambio, la IA vuelve a leer todos los documentos. Eso consume mucha cuota."
    ),
    "config.features.facts.hint_dossier": (
        "Cómo debe redactar la IA y en qué debe fijarse. Vale para los expedientes que se escriban "
        "después."
    ),
    "config.features.facts.keywords": (
        "Palabras que en tu empresa definen un caso, por ejemplo «plazo» o «rescisión». El "
        "programa las busca en los documentos largos y le muestra a la IA esos pasajes. Palabras "
        "sueltas, no frases. Tras un cambio, la IA vuelve a leer los documentos clave largos y "
        "completa los datos clave. Los textos terminados de los expedientes se conservan "
        "hasta que encargues «volver a rellenar»."
    ),
    "config.features.facts.core_passages_char": (
        "Los pasajes con tus palabras clave suman como máximo estos caracteres por documento "
        "clave, al leer y al escribir el expediente; 0 = ningún pasaje. Más caracteres consumen "
        "más cuota. Tras un cambio, la IA vuelve a leer los documentos clave largos. Los textos "
        "terminados de los expedientes se conservan hasta que encargues «volver a rellenar»."
    ),
    "config.features.facts.core_passage_before_char": (
        "En los documentos clave, la IA ve también estos caracteres antes de la palabra clave. "
        "Tras un cambio, la IA vuelve a leer los documentos clave largos. Los textos terminados de "
        "los expedientes se conservan hasta que encargues «volver a rellenar»."
    ),
    "config.features.facts.core_passage_after_char": (
        "En los documentos clave, la IA ve también estos caracteres después de la palabra clave. "
        "Los pasajes más largos muestran más contexto, pero caben menos. Tras un cambio, la IA "
        "vuelve a leer los documentos clave largos. Los textos terminados de los expedientes se "
        "conservan hasta que encargues «volver a rellenar»."
    ),
    "config.features.facts.passages_char": (
        "Los pasajes con tus palabras clave suman como máximo estos caracteres en cada uno de los "
        "demás documentos; 0 = ningún pasaje. Más caracteres consumen mucha cuota, porque afecta a "
        "la mayoría de los documentos. Un cambio vale para los documentos que se lean después."
    ),
    "config.features.facts.total_from": (
        "Tipos de documento cuyo total se vuelve a buscar cuando falta. Por defecto: del archivo "
        "de idioma."
    ),
    "config.features.facts.date_patterns": (
        "Formas de fecha en el texto además de AAAA-MM-DD, cada una una expresión regular con los "
        "grupos `day`, `year` y `month` (número) o `month_name`; `{{month_name}}` representa los "
        "nombres de los meses y sus abreviaturas. Por defecto: del archivo de idioma."
    ),
    "config.features.facts.months": (
        "Nombres de meses con los que se reconocen las fechas en el texto. Por defecto: del "
        "archivo de idioma."
    ),
    "config.features.facts.range_words": (
        "Palabras entre el inicio y el fin de un periodo con las que se reconoce un inicio sin "
        "año, por ejemplo «15 al 17 de marzo de 2026». Los guiones valen siempre; vacío = solo "
        "guiones. Por defecto: del archivo de idioma."
    ),
    "config.features.quote_search.enabled": (
        "Para un sucesor, por ejemplo un pedido, el equipo de escaneo busca el antecesor, por "
        "ejemplo la oferta, y anota el enlace en los expedientes. Para ello deben estar indicados "
        "los dos tipos de caso."
    ),
    "config.features.quote_search.from": "Tipo de caso del antecesor.",
    "config.features.quote_search.to": "Tipo de caso del sucesor.",
    "config.features.quote_search.coverage": (
        "Esta proporción de los archivos del antecesor debe estar también en el sucesor (0–1)."
    ),
    "config.features.quote_search.min_rarely": (
        "Esta cantidad de los archivos comunes debe ser poco frecuente, para que no basten los "
        "archivos que están en muchos casos; 0 = no hace falta ninguno."
    ),
    "config.features.quote_search.rarely_limit": (
        "Si un archivo está en más casos que este valor, cuenta como archivo frecuente; 0 = todos "
        "son archivos frecuentes."
    ),
    "config.features.notices.enabled": (
        "Para cada petición, el equipo de escaneo escribe una respuesta que la IA del puesto de "
        "trabajo puede leer."
    ),
    "config.features.notices.folder": (
        "Aquí se guardan las respuestas para los puestos de trabajo; vacío = en el buzón."
    ),
    "config.features.notices.sender": (
        "Nombre del remitente de las respuestas. Vacío = el texto en el idioma configurado."
    ),
    "config.features.notices.retain_days": (
        "Las respuestas se borran pasados estos días. Lo que aún está en espera se queda mientras "
        "exista la petición."
    ),
    "config.features.alert.enabled": (
        "Las averías del equipo de escaneo llegan a los destinatarios por correo. Si está "
        "desactivado, no sale ningún aviso de avería por correo; la página de inicio muestra las "
        "averías de todos modos."
    ),
    "config.features.alert.recipient": (
        "Cada aviso de avería va a todas estas direcciones de correo; vacío = sin correo."
    ),
    "config.features.alert.halted_starting_at_h": (
        "Avisar de «IA detenida» solo cuando la IA lleve tantas horas seguidas inactiva; 0 = nunca."
    ),
    "config.features.alert.ai_from": (
        "Avisar de inmediato de «IA desactivada» (tres expedientes fallidos seguidos)."
    ),
    "config.features.alert.quota": "Avisar de inmediato de «calculadora de cuota averiada».",
    "config.features.alert.precheck_starting_at_min": (
        "Una comprobación inicial fallida solo se notifica cuando dura estos minutos seguidos; 0 = "
        "de inmediato. Así, un reinicio del servidor de archivos no genera ningún aviso."
    ),
    "config.features.alert.retry_h": (
        "Recordatorio cada tantas horas mientras dure la avería; 0 = solo una vez."
    ),
    "config.features.alert.all_clear": "Correo «resuelto: …» cuando termina una avería comunicada.",
    "config.features.alert.smtp.host": (
        "Los avisos de avería salen por este servidor de correo; sin él no se envía ninguno."
    ),
    "config.features.alert.smtp.port": "Puerto del servidor de correo.",
    "config.features.alert.smtp.encryption": (
        "Cifrado: ssl (cifrado desde el principio, normalmente puerto 465) o starttls (primero se "
        "conecta y luego se cifra, normalmente puerto 587)."
    ),
    "config.features.alert.smtp.user": (
        "El equipo de escaneo inicia sesión en el servidor de correo con este nombre de usuario; "
        "sin él no se envía ningún aviso de avería. La contraseña está solo en el archivo con "
        "contraseñas."
    ),
    "config.features.alert.smtp.sender": (
        "Dirección del remitente de los correos; vacío = el nombre de usuario."
    ),
    "config.features.alert.smtp.deadline_s": (
        "Si el servidor de correo no responde durante estos segundos, el envío cuenta como fallido "
        "y se repite más tarde."
    ),
    "config.features.addons": (
        "Junto al núcleo, el conector de IA y el cálculo de la cuota solo funcionan estos "
        "complementos; vacío = ninguno."
    ),
    "config.features.addon_paths": (
        "El equipo de escaneo busca complementos también aquí (rutas completas); vacío = solo los "
        "incluidos en el programa."
    ),
    "config.supplement.read.always_ingest": (
        "Estos términos valen además de la lista de la empresa «Carpetas que siempre se leen "
        "archivo por archivo»; los duplicados cuentan una vez."
    ),
    "config.supplement.read.series_folder": (
        "Estos términos valen además de la lista de la empresa «Carpetas con datos en masa»; los "
        "duplicados cuentan una vez."
    ),
    "config.supplement.read.never_series_file_word": (
        "Estos términos valen además de la lista de la empresa «Nombre de archivo: nunca una "
        "serie»; los duplicados cuentan una vez."
    ),
    "config.supplement.read.series_file_word": (
        "Estos términos valen además de la lista de la empresa «Nombre de archivo: serie»; los "
        "duplicados cuentan una vez."
    ),
    "config.supplement.read.core_documents": (
        "Estos términos valen además de la lista de la empresa «Documentos clave»; los duplicados "
        "cuentan una vez."
    ),
    "config.supplement.read.protocol_folder": (
        "Estos términos valen además de la lista de la empresa «Carpetas con protocolos»; los "
        "duplicados cuentan una vez."
    ),
    "config.supplement.read.image_folder": (
        "Estos términos valen además de la lista de la empresa «Carpetas de imágenes»; los "
        "duplicados cuentan una vez."
    ),
    "config.supplement.read.own_tasks_extensions": (
        "Estos términos valen además de la lista de la empresa «Extensiones de productos propios»; "
        "los duplicados cuentan una vez."
    ),
    "config.supplement.read.mail_extensions": (
        "Estos términos valen además de la lista de la empresa «Extensiones de correos»; los "
        "duplicados cuentan una vez."
    ),
    "config.supplement.read.ignore_file_names": (
        "Estos términos valen además de la lista de la empresa «Archivos que nunca se registran»; "
        "los duplicados cuentan una vez."
    ),
    "config.part.volume.type": "Tipo de caso cuyas carpetas están en esta unidad.",
    "config.part.volume.path": "Raíz de la unidad en este equipo.",
    "config.part.volume.name": (
        "Nombre de otra unidad de las carpetas sin caso; obligatorio a partir del segundo, no "
        "cambiar después."
    ),
    "config.part.source.type": (
        "Nombre del tipo de caso; aparece en el expediente, las páginas web y las tareas de IA."
    ),
    "config.part.source.dossier_folder": (
        "Carpeta de los expedientes de este tipo en la memoria; vacío = nombre del tipo."
    ),
    "config.part.source.page": (
        "Página web con la lista de los casos; vacío = a partir de la carpeta de expedientes."
    ),
    "config.part.source.icon": (
        "Icono del mosaico de la página de inicio; vacío = icono de carpeta."
    ),
    "config.part.source.number_pattern": (
        "Encuentra el número de caso (grupo `number`) y el nombre al inicio del nombre de la "
        "carpeta."
    ),
    "config.part.source.name_underscores": "Leer los guiones bajos del nombre como espacios.",
    "config.part.source.key_prefix": (
        "Prefijo antes del número si dos tipos pueden tener los mismos números; no cambiar después."
    ),
    "config.part.source.order": "Rango al listar y al asignar sin tipo.",
    "config.part.source.without_number": (
        "Carpetas sin número: `omit` (solo las comunica la conciliación), `as_case` (caso con el "
        "nombre completo) o `general` (a las carpetas sin caso)."
    ),
    "config.part.source.only_text": (
        "Cada carpeta de primer nivel es una unidad sin expediente, registrada solo como texto; "
        "como máximo una fuente así."
    ),
    "config.part.source.exclude": (
        "Carpetas que nunca se leen: rutas desde la raíz, `*` para exactamente un nombre de "
        "carpeta, `**` para cualquier número de niveles (`**/Personal`: toda carpeta llamada "
        "Personal, a cualquier profundidad)."
    ),
    "config.part.source.collection_folder": (
        "Reglas para carpetas cuyas subcarpetas son los casos (por ejemplo, una carpeta por año)."
    ),
    "config.part.collection_folder.pattern": (
        "Reconoce la carpeta colectiva por el comienzo de su nombre; el grupo `year` da el año "
        "para «A partir del año»."
    ),
    "config.part.collection_folder.depth": (
        "Los casos están tantos niveles por debajo de la carpeta colectiva."
    ),
    "config.part.collection_folder.only_known": (
        "Por sí solo se leen únicamente los casos que el equipo de escaneo ya conoce; los demás, "
        "solo a petición."
    ),
    "config.part.collection_folder.starting_at_year": (
        "Las carpetas colectivas de años anteriores solo se leen a petición; 0 = todos los años."
    ),
    "config.part.lock.type": "Tipo de caso de la unidad en la que está la carpeta bloqueada.",
    "config.part.lock.rel_path": "Ruta de la carpeta bloqueada desde la raíz de la unidad.",
    "config.part.lock.identifier": (
        "Identificador de carpeta del sistema de archivos; así el bloqueo se mantiene aunque se "
        "renombre."
    ),
    "config.part.phase.abbreviation": (
        "Esta abreviatura aparece junto al archivo en el índice de documentos."
    ),
    "config.part.phase.words": "Partes de palabra en la ruta que marcan esta fase.",
    "config.part.section.title": "Título de la sección en la página del caso.",
    "config.part.section.source": (
        "ai = escrita por la IA, facts = rellenada por la IA con los datos de los documentos, "
        "script = rellenada por el programa, fixed = texto fijo."
    ),
    "config.part.section.snippet": (
        "Para el origen ai y facts: las partes del expediente que forman la sección. Una parte "
        "nueva se añade más tarde en los expedientes ya terminados."
    ),
    "config.part.section.script": "Para el origen script: inventory, further o edit.",
    "config.part.section.text": "Para el origen fixed: este texto aparece en la sección.",
    "config.part.section.links": (
        "Los enlaces del expediente van debajo de esta sección (exactamente una)."
    ),
    "config.part.snippet.part": (
        "Nombre de archivo de esta parte del expediente, sin extensión; se permiten letras, "
        "cifras, _ y -."
    ),
    "config.part.snippet.instruction": (
        "Una o dos frases a la IA sobre lo que va en esta parte del expediente."
    ),
    "config.part.snippet.update": (
        "Reescribir en las actualizaciones; desactivado = solo en la primera redacción."
    ),
    "config.part.snippet.fields": (
        "Campos de esta parte del expediente. Si en la administración o con vbkb set se añade un "
        "campo o cambia el nombre de uno, la IA vuelve a escribir la parte en todos los "
        "expedientes terminados. Eso consume cuota de IA."
    ),
    "config.part.field.name": "Nombre del campo.",
    "config.part.field.type": (
        "text, texts, date, period, value, values, case o entries; en la cabecera del expediente, "
        "solo text, value o date."
    ),
    "config.part.field.value_list": (
        "Para los tipos value y values: nombre de la lista de valores con los términos permitidos."
    ),
    "config.part.field.instruction": "Instrucción para la IA sobre este campo.",
    "config.part.field.caption": (
        "Título del campo en la página; vacío = ninguno. La IA también lo recibe, para entender "
        "el campo."
    ),
    "config.part.field.header": "El campo aparece también en la cabecera del expediente.",
    "config.part.field.subfields": "Para el tipo entries: los campos por entrada.",
    "config.part.value_list.name": "Nombre de la lista de valores a la que se refieren los campos.",
    "config.part.value_list.values": (
        "Términos permitidos; cualquier otro hace fallar la sesión de IA."
    ),
    "config.part.required_facts.type": "Tipo de caso para el que se exigen estos datos.",
    "config.part.required_facts.facts": "Términos que deben aparecer en los datos clave.",
    "config.part.list_column.field": "Campo de cabecera del expediente que muestra la columna.",
    "config.part.list_column.title": "Título de la columna en la lista web.",
    "config.part.list_column.filter": "Columna con filtro de casilla; como máximo una.",
    "config.part.refill.part": (
        "Nombre de archivo del fragmento sin extensión, o header para la cabecera del expediente."
    ),
    "config.part.refill.mark": (
        "Cualquier texto, por ejemplo fecha y hora; un texto nuevo es un encargo nuevo."
    ),
    # --- Admin interface: pages, sections, names, units ----------------------------------------
    # Groups
    "admin.group.operation": "Funcionamiento",
    "admin.group.reading": "Lectura",
    "admin.group.dossiers": "Expedientes",
    "admin.group.on_the_road": "Desde fuera",
    "admin.group.support": "Soporte",
    "admin.group.system": "Sistema",
    # Page times
    "admin.page.times.title": "Horarios de funcionamiento",
    "admin.page.times.intro": (
        "El equipo de escaneo hace dos clases de trabajo: las tareas pequeñas, como peticiones y "
        "documentos nuevos, se hacen a cualquier hora. El trabajo pesado, como escribir los "
        "expedientes, se deja para las horas tranquilas. Aquí fijas cuáles son y si el equipo "
        "puede dormir entretanto."
    ),
    "admin.section.times.mode.title": "Modo de funcionamiento",
    "admin.section.times.mode.text": (
        "La decisión más importante de esta página. De ella depende lo que hacen los horarios de "
        "más abajo."
    ),
    "admin.section.times.week.title": "Cómo es la semana",
    "admin.section.times.week.text": (
        "La ventana de reposo, el horario de los casos archivados y, en el modo de ahorro de "
        "energía, las horas de despertar que resultan de los ajustes."
    ),
    "admin.section.times.quiet_window.title": "Ventana de reposo",
    "admin.section.times.quiet_window.text": (
        "Las horas tranquilas, casi siempre de noche y en fin de semana. En funcionamiento "
        "continuo se hace entonces el trabajo pesado: la pasada completa por el servidor de "
        "archivos y la escritura de los expedientes. En el modo de ahorro de energía, el equipo "
        "trabaja en cuanto está despierto; ahí la ventana de reposo solo fija cuándo se despierta "
        "de noche, y solo si los casos archivados no tienen horario propio."
    ),
    "admin.label.times.quiet_window_start": "Empieza a las",
    "admin.unit.times.quiet_window_start": "h",
    "admin.label.times.quiet_window_end": "Termina a las",
    "admin.unit.times.quiet_window_end": "h",
    "admin.label.times.rest_days": "Todo el día en estos días",
    "admin.label.times.holiday": "Festivos adicionales",
    "admin.section.times.archive_hours.title": "Horario de los casos archivados",
    "admin.section.times.archive_hours.text": (
        "Los casos archivados son casos en los que no ha cambiado nada desde hace algún tiempo. La "
        "IA también escribe expedientes para ellos, pero con menos prioridad. Aquí le das un "
        "horario propio para ellos. Si el inicio y el final son iguales, no hay tal horario y vale "
        "la ventana de reposo."
    ),
    "admin.label.times.legacy_window_start": "Empieza a las",
    "admin.unit.times.legacy_window_start": "h",
    "admin.label.times.legacy_window_end": "Termina a las",
    "admin.unit.times.legacy_window_end": "h",
    "admin.label.times.legacy_rest_days": "Días libres en los que vale las 24 horas",
    "admin.section.times.tick.title": "Intervalos",
    "admin.section.times.tick.text": (
        "Cada cuánto comprueba el equipo de escaneo si hay algo que hacer. Con intervalos más "
        "cortos reacciona antes, pero accede más al servidor de archivos."
    ),
    "admin.label.times.tick_s": "Intervalo entre dos rondas",
    "admin.unit.times.tick_s": "segundos",
    "admin.label.times.daemon_s": "Intervalo de los servicios de los complementos",
    "admin.unit.times.daemon_s": "segundos",
    "admin.label.times.daemon_stuck_min": "El servicio cuenta como atascado después de",
    "admin.unit.times.daemon_stuck_min": "minutos",
    # Page waking
    "admin.page.waking.title": "Despertar y dormir",
    "admin.page.waking.intro": (
        "En el modo de ahorro de energía, el equipo duerme y se despierta según un plan fijo. Cada "
        "vez que se despierta, busca documentos nuevos y peticiones, hace lo que toca y después "
        "puede volver a dormir. Mientras duerme, también esperan las peticiones del personal."
    ),
    "admin.section.waking.plan.title": "Cómo es la semana",
    "admin.section.waking.plan.text": (
        "Cuándo se despierta el equipo, según las horas de esta página y los horarios de "
        "funcionamiento. Solo se despierta en el modo de ahorro de energía. Ese modo lo eliges en "
        "los horarios de funcionamiento, en «Modo de funcionamiento»."
    ),
    "admin.section.waking.day.title": "De día",
    "admin.section.waking.day.text": (
        "Cuanto más corto es el intervalo, antes se atienden las peticiones del personal y más a "
        "menudo funciona el equipo. Se despierta desde la primera hora, con el intervalo fijado."
    ),
    "admin.label.times.wake_window_start": "Primer despertar a las",
    "admin.unit.times.wake_window_start": "h",
    "admin.label.times.wake_window_end": "No despertar más desde las",
    "admin.unit.times.wake_window_end": "h",
    "admin.label.times.wake_every_h": "En días laborables, cada",
    "admin.unit.times.wake_every_h": "horas",
    "admin.label.times.wake_free_day_every_h": "En días libres, cada",
    "admin.unit.times.wake_free_day_every_h": "horas",
    "admin.section.waking.night.title": "De noche",
    "admin.section.waking.night.text": (
        "De noche se trata del trabajo pesado y de los casos archivados. La noche es el horario de "
        "los casos archivados o, si no hay tal horario, la ventana de reposo."
    ),
    "admin.label.times.wake_night_every_h": "De noche, cada",
    "admin.unit.times.wake_night_every_h": "horas",
    "admin.section.waking.sleep.title": "Volver a dormir",
    "admin.section.waking.sleep.text": (
        "Es el sistema operativo el que pone el equipo a dormir, no este programa. En el modo de "
        "ahorro de energía, el programa solo lo mantiene despierto mientras hay trabajo. Aquí "
        "añades algo de tiempo tras el trabajo de un complemento, por ejemplo para que una "
        "pregunta de seguimiento a la IA no espere hasta el próximo despertar. Sin complementos de "
        "este tipo, el valor no cambia nada."
    ),
    "admin.label.times.afterglow_min": "Seguir despierto tras el trabajo de un complemento durante",
    "admin.unit.times.afterglow_min": "minutos",
    # Page ai
    "admin.page.ai.title": "Conector de IA",
    "admin.page.ai.intro": (
        "La IA lee los documentos y escribe con ellos los expedientes. Aquí eliges qué IA lo hace "
        "y con qué detalle trabaja. Cuánto puede consumir se fija en «Cuota»."
    ),
    "admin.section.ai.connector.title": "Conector",
    "admin.section.ai.connector.text": (
        "El programa a través del cual el equipo de escaneo accede a la IA. Sin IA sigue leyendo y "
        "la búsqueda funciona, pero no se crean expedientes escritos."
    ),
    "admin.label.ai.connector": "Conector de IA",
    "admin.section.ai.sessions.title": "Sesiones",
    "admin.section.ai.sessions.text": (
        "La IA trabaja en sesiones sueltas, por ejemplo una por expediente. Aquí están los límites "
        "de una sesión y si prepara por sí sola los casos archivados que aún no tienen un "
        "expediente escrito."
    ),
    "admin.label.ai.legacy_prepare": "Preparar por sí sola los casos archivados sin expediente",
    "admin.label.ai.legacy_prepare_from": "De ellos, solo casos con archivos a partir del",
    "admin.label.ai.deadline_s": "Plazo máximo por sesión",
    "admin.unit.ai.deadline_s": "segundos",
    "admin.label.ai.core_document_max_kb": "Extractos de los documentos clave por sesión",
    "admin.unit.ai.core_document_max_kb": "KB",
    "admin.label.ai.new_check_min": "Tras una negativa, volver a preguntar en",
    "admin.unit.ai.new_check_min": "minutos",
    "admin.label.ai.skill_initial_fill": "Skill para la primera redacción",
    "admin.label.ai.skill_refresh": "Skill para la actualización",
    # Page quota
    "admin.page.quota.title": "Cuota",
    "admin.page.quota.intro": (
        "La IA no está disponible sin límite: según el proveedor hay límites fijos o cada sesión "
        "cuesta dinero. Aquí fijas cuánto de ello toma el equipo de escaneo. Las peticiones del "
        "personal van siempre primero, luego los casos activos y al final los casos archivados."
    ),
    "admin.section.quota.calculator.title": "Cálculo",
    "admin.section.quota.calculator.text": (
        "Lo que decide si una sesión de IA puede empezar ahora. Qué cálculo conviene depende de "
        "cómo cobra tu proveedor."
    ),
    "admin.label.ai.quota": "Cálculo",
    # Page faults
    "admin.page.faults.title": "Avisos de avería",
    "admin.page.faults.intro": (
        "El equipo de escaneo se vigila a sí mismo: si accede al servidor de archivos, si la IA "
        "trabaja, si algo está atascado. La página de inicio lo muestra siempre. Aquí fijas quién "
        "recibe además un correo, y cuándo."
    ),
    "admin.section.faults.mail.title": "Aviso de avería por correo",
    "admin.section.faults.mail.text": (
        "Sin destinatario no sale ningún correo. Indica a alguien que también pueda ocuparse de "
        "ello."
    ),
    "admin.label.features.alert.enabled": "Avisar de averías por correo",
    "admin.label.features.alert.recipient": "Destinatarios",
    "admin.section.faults.reported.title": "De qué se avisa",
    "admin.section.faults.reported.text": (
        "Los cortes breves suelen resolverse solos. Con los tiempos de espera evitas que cada uno "
        "provoque un correo. De algunas cosas se avisa siempre de inmediato, por ejemplo cuando la "
        "IA tiene la sesión cerrada o hay sospecha de cifrado."
    ),
    "admin.label.features.alert.ai_from": "IA desactivada tras tres expedientes fallidos",
    "admin.label.features.alert.quota": "Calculadora de cuota averiada",
    "admin.label.features.alert.all_clear": "Aviso de resolución cuando se arregla",
    "admin.label.features.alert.halted_starting_at_h": "Avisar de IA detenida después de",
    "admin.unit.features.alert.halted_starting_at_h": "horas",
    "admin.label.features.alert.precheck_starting_at_min": (
        "Avisar de comprobación inicial fallida después de"
    ),
    "admin.unit.features.alert.precheck_starting_at_min": "minutos",
    "admin.label.features.alert.retry_h": "Recordar cada",
    "admin.unit.features.alert.retry_h": "horas",
    "admin.section.faults.mail_server.title": "Servidor de correo",
    "admin.section.faults.mail_server.text": (
        "El buzón de correo desde el que se envían los avisos de avería. Solo sirve para esto."
    ),
    "admin.label.features.alert.smtp.host": "Servidor",
    "admin.label.features.alert.smtp.port": "Puerto",
    "admin.label.features.alert.smtp.encryption": "Cifrado",
    "admin.label.features.alert.smtp.user": "Nombre de usuario",
    "admin.label.features.alert.smtp.sender": "Remitente",
    "admin.label.features.alert.smtp.deadline_s": "Plazo máximo por envío",
    "admin.unit.features.alert.smtp.deadline_s": "segundos",
    "admin.secret.stoermeldung_smtp_pass": "Contraseña",
    "admin.section.faults.encryption.title": "Sospecha de cifrado (ransomware)",
    "admin.section.faults.encryption.text": (
        "El ransomware hace ilegibles los archivos. Si fallan más intentos de lectura de lo "
        "normal, el equipo de escaneo da la alarma de inmediato. Es solo un indicio y no sustituye "
        "a la protección antivirus: los archivos que reciben una extensión desconocida al cifrarse "
        "no se detectan aquí. Un valor bajo avisa antes; uno demasiado bajo avisa también por unos "
        "pocos archivos dañados."
    ),
    "admin.label.suspicion.last": "Comprueba los últimos",
    "admin.unit.suspicion.last": "intentos de lectura",
    "admin.label.suspicion.share_percent": "Alarma si han fallado más del",
    "admin.unit.suspicion.share_percent": "%",
    # Page sources
    "admin.page.sources.title": "Fuentes de datos",
    "admin.page.sources.intro": (
        "Aquí le dices al equipo de escaneo dónde están tus documentos y cómo reconoce un caso. "
        "Sin una fuente no lee nada. No cambia nada en los originales del servidor de archivos."
    ),
    "admin.section.sources.case_types.title": "Tipos de caso",
    "admin.section.sources.case_types.text": (
        "Un tipo de caso es, por ejemplo, «Proyecto» u «Oferta». Para cada uno se indica aquí cómo "
        "se reconoce la carpeta de un caso, casi siempre por un número al principio de su nombre, "
        "y en qué lugar de la memoria está su expediente."
    ),
    "admin.label.storage.sources": "Fuentes",
    "admin.label.storage.sources.type": "Tipo de caso",
    "admin.label.storage.sources.dossier_folder": "Carpeta de los expedientes",
    "admin.label.storage.sources.page": "Página web",
    "admin.label.storage.sources.icon": "Icono",
    "admin.label.storage.sources.number_pattern": "Patrón de búsqueda del número",
    "admin.label.storage.sources.name_underscores": "Guiones bajos como espacios",
    "admin.label.storage.sources.key_prefix": "Prefijo",
    "admin.label.storage.sources.order": "Orden",
    "admin.label.storage.sources.without_number": "Carpetas sin número",
    "admin.label.storage.sources.only_text": "Solo texto, sin expediente",
    "admin.label.storage.sources.exclude": "Carpetas excluidas",
    "admin.label.storage.sources.collection_folder": "Carpetas colectivas",
    "admin.label.storage.sources.collection_folder.pattern": "Patrón de búsqueda del nombre",
    "admin.label.storage.sources.collection_folder.depth": "Niveles hasta el caso",
    "admin.label.storage.sources.collection_folder.only_known": "Solo casos conocidos",
    "admin.label.storage.sources.collection_folder.starting_at_year": "A partir del año",
    "admin.section.sources.volumes.title": "Unidades en este equipo",
    "admin.section.sources.volumes.text": (
        "Une cada tipo de caso con la carpeta donde lo encuentra este equipo. Si el servidor de "
        "archivos se traslada, la ruta se cambia aquí. Antes, pon al día la lista de bloqueo: el "
        "equipo de escaneo no reconoce en el nuevo lugar las carpetas que se renombraron o "
        "movieron después de bloquearlas, ni las que solo están indicadas con su identificador, y "
        "las leería."
    ),
    "admin.label.machine.volumes": "Unidades",
    "admin.label.machine.volumes.type": "Tipo de caso",
    "admin.label.machine.volumes.path": "Ruta",
    "admin.label.machine.volumes.name": "Nombre",
    "admin.section.sources.blocklist.title": "Lista de bloqueo",
    "admin.section.sources.blocklist.text": (
        "Para todo lo que no debe estar en la memoria de la empresa, como los expedientes de "
        "personal. Lo que hay en una carpeta bloqueada no se lee nunca."
    ),
    "admin.label.storage.blocklist": "Carpetas bloqueadas",
    "admin.label.storage.blocklist.type": "Tipo de caso",
    "admin.label.storage.blocklist.rel_path": "Carpeta",
    "admin.label.storage.blocklist.identifier": "Identificador de carpeta",
    "admin.section.sources.structure.title": "Prueba de estructura",
    "admin.section.sources.structure.text": (
        "La prueba de estructura comprueba, por los nombres de las carpetas, si tu forma de "
        "archivar encaja con las fuentes de datos. Una palabra solo cuenta como palabra entera; "
        "con * al final cuenta también el comienzo de una palabra: «factura*» coincide también "
        "con «facturación». Si quieres, la prueba se repite cada cierto número de días; a mano "
        "siempre puedes hacerla."
    ),
    "admin.label.structure.office_words": "Carpetas de oficina",
    "admin.label.structure.template_words": "Carpetas de plantilla",
    "admin.label.structure.check_enabled": "Comprobar periódicamente",
    "admin.label.structure.check_every_days": "Repetir después de",
    "admin.unit.structure.check_every_days": "días",
    # Page reading
    "admin.page.reading.title": "Lectura",
    "admin.page.reading.intro": (
        "Al leer, el equipo de escaneo recorre cada archivo de un caso, extrae el texto y "
        "clasifica: ¿qué es importante y qué son datos en masa? Aquí lo adaptas a las costumbres "
        "de tu empresa."
    ),
    "admin.section.reading.ocr.title": "Reconocimiento de texto",
    "admin.section.reading.ocr.text": (
        "Las páginas escaneadas son solo imágenes. El reconocimiento de texto las convierte en "
        "texto legible. Más páginas por escaneo significa más detalle, pero también más tiempo."
    ),
    "admin.label.read.ocr_language": "Idiomas",
    "admin.label.read.ocr_pages": "Páginas por escaneo",
    "admin.unit.read.ocr_pages": "páginas",
    "admin.label.read.deadline_page_s": "Plazo máximo por página escaneada",
    "admin.unit.read.deadline_page_s": "segundos",
    "admin.label.read.ocr_max_edge_inch": "Omitir como plano si un borde mide más de",
    "admin.unit.read.ocr_max_edge_inch": "pulgadas",
    "admin.label.read.scan_threshold_char": "Cuenta como escaneo por debajo de",
    "admin.unit.read.scan_threshold_char": "caracteres por página",
    "admin.section.reading.word_lists.title": "Listas de palabras de la empresa",
    "admin.section.reading.word_lists.text": (
        "Cada empresa llama a sus carpetas y archivos de otra manera. Con estas palabras, el "
        "equipo de escaneo aprende tus nombres, por ejemplo qué documentos son los más importantes "
        "de un caso. La primera columna la mantiene la empresa. La segunda la rellena la "
        "calibración: la IA mira un caso de ejemplo y propone palabras. No lo hace para las "
        "extensiones ni para los archivos que nunca se registran."
    ),
    "admin.row.reading.word_lists.always_ingest": (
        "Carpetas que siempre se leen archivo por archivo"
    ),
    "admin.row.reading.word_lists.series_folder": "Carpetas con datos en masa",
    "admin.row.reading.word_lists.never_series_file_word": "Nombre de archivo: nunca una serie",
    "admin.row.reading.word_lists.series_file_word": "Nombre de archivo: serie",
    "admin.row.reading.word_lists.core_documents": "Documentos clave",
    "admin.row.reading.word_lists.protocol_folder": "Carpetas con protocolos",
    "admin.row.reading.word_lists.image_folder": "Carpetas de imágenes",
    "admin.row.reading.word_lists.own_tasks_extensions": "Extensiones de productos propios",
    "admin.row.reading.word_lists.mail_extensions": "Extensiones de correos",
    "admin.row.reading.word_lists.ignore_file_names": "Archivos que nunca se registran",
    "admin.column.reading.word_lists.read": "Empresa",
    "admin.column.reading.word_lists.supplement": "Añadido por la calibración",
    "admin.column.reading.word_lists.example": "Ejemplos para la IA",
    "admin.section.reading.own_products.title": "Productos propios",
    "admin.section.reading.own_products.text": (
        "Documentos que escribe tu propia empresa. Quedan fuera de la búsqueda de partes; si no, "
        "tu empresa aparecería en todos los sitios."
    ),
    "admin.label.read.own_tasks_folder": "El nombre de la carpeta empieza por",
    "admin.label.read.own_tasks_files": "El nombre del archivo empieza por",
    "admin.label.read.phases": "Fases en el índice de documentos",
    "admin.label.read.phases.abbreviation": "Abreviatura",
    "admin.label.read.phases.words": "Palabras",
    "admin.section.reading.series.title": "Series",
    "admin.section.reading.series.text": (
        "Nadie necesita ver en el expediente cien protocolos de medición iguales, uno por uno. A "
        "partir de la cantidad fijada, el equipo de escaneo agrupa los archivos del mismo tipo en "
        "una serie. Aun así se leen todos, salvo las fotos y otros tipos de archivo de los que no "
        "puede extraer texto."
    ),
    "admin.label.read.series_enabled": "Reconocer series",
    "admin.label.read.threshold_series": "Serie a partir de",
    "admin.unit.read.threshold_series": "archivos",
    "admin.label.read.threshold_series_folder": "En una carpeta de series, ya a partir de",
    "admin.unit.read.threshold_series_folder": "archivos",
    "admin.label.read.series_sample": "Muestra por serie",
    "admin.unit.read.series_sample": "archivos",
    "admin.label.read.series_similar": "Similitud mínima",
    "admin.unit.read.series_similar": "(de 0 a 1)",
    "admin.label.read.series_outlier_share": (
        "Un archivo suelto cuenta como atípico si la proporción de series supera"
    ),
    "admin.unit.read.series_outlier_share": "(de 0 a 1)",
    "admin.section.reading.limits.title": "Límites",
    "admin.section.reading.limits.text": (
        "Protege de archivos sueltos enormes o dañados que, si no, lo retrasarían todo. Los dos "
        "últimos valores solo acortan lo que muestra el índice de documentos. Normalmente no hace "
        "falta cambiar nada aquí."
    ),
    "admin.label.read.text_max_char": "Texto por documento hasta",
    "admin.unit.read.text_max_char": "caracteres",
    "admin.label.read.xlsx_max_lines": "Hojas de cálculo de hasta",
    "admin.unit.read.xlsx_max_lines": "filas",
    "admin.label.read.plain_text_max_bytes": "De archivos de texto sin formato, como máximo",
    "admin.unit.read.plain_text_max_bytes": "bytes",
    "admin.label.read.deadline_text_s": "Plazo máximo por extracto de PDF",
    "admin.unit.read.deadline_text_s": "segundos",
    "admin.label.read.deadline_soffice_s": "Plazo máximo por archivo antiguo de Word",
    "admin.unit.read.deadline_soffice_s": "segundos",
    "admin.label.read.index_group_starting_at": "Agrupar en el índice de documentos a partir de",
    "admin.unit.read.index_group_starting_at": "archivos",
    "admin.label.read.index_group_names": "Nombres por grupo",
    "admin.unit.read.index_group_names": "elementos",
    # Page packed_files
    "admin.page.packed_files.title": "Archivos comprimidos y directorios",
    "admin.page.packed_files.intro": (
        "Aquí decides si el equipo de escaneo lee también lo que hay dentro de los archivos "
        "comprimidos y qué directorios y listas crea además."
    ),
    "admin.section.packed_files.packed_files.title": "Archivos comprimidos",
    "admin.section.packed_files.packed_files.text": (
        "Algunas cosas están dentro de archivos ZIP o de adjuntos de correo. Si está activado, el "
        "equipo de escaneo lee también su contenido."
    ),
    "admin.label.features.archives.enabled": "Mirar dentro de ZIP, RAR, 7z y adjuntos de correo",
    "admin.label.features.archives.depth": "Anidados hasta",
    "admin.unit.features.archives.depth": "niveles",
    "admin.label.features.archives.deadline_s": "Plazo máximo por archivo comprimido",
    "admin.unit.features.archives.deadline_s": "segundos",
    "admin.section.packed_files.folder_directory.title": "Directorio de carpetas",
    "admin.section.packed_files.folder_directory.text": (
        "Una lista de las carpetas del servidor de archivos, hasta llegar a cada caso; las "
        "carpetas bloqueadas no figuran en ella. Si la IA del puesto de trabajo no encuentra un "
        "caso por la vía normal, sigue buscando ahí."
    ),
    "admin.label.features.folder_directory.enabled": (
        "Escribir un directorio de las carpetas con cada pasada completa"
    ),
    "admin.label.features.folder_directory.depth": (
        "Profundidad de las carpetas no asignadas a un caso"
    ),
    "admin.unit.features.folder_directory.depth": "niveles",
    "admin.section.packed_files.sidecar.title": "Lista de protocolos e imágenes",
    "admin.section.packed_files.sidecar.text": (
        "A menudo hay demasiados protocolos y fotos para nombrarlos uno por uno en el expediente. "
        "Si quieres, cada caso recibe una lista aparte para ellos, solo con los nombres y sin "
        "contenido."
    ),
    "admin.label.features.sidecar.enabled": "Crear una lista por caso",
    "admin.label.features.sidecar.file_name": "Nombre de archivo",
    "admin.label.features.sidecar.title": "Título",
    "admin.label.features.sidecar.name_logs": "Título para los protocolos",
    "admin.label.features.sidecar.name_images": "Título para las imágenes",
    "admin.label.features.sidecar.group_folder": "Agrupar en la carpeta",
    "admin.label.features.sidecar.identifier_pattern": "Patrón de búsqueda del identificador",
    "admin.label.features.sidecar.name_identifier": "Palabra para archivos sin identificador",
    # Page dossier
    "admin.page.dossier.title": "Expediente",
    "admin.page.dossier.intro": (
        "Para cada caso, la IA escribe un expediente. Con él se hace la página del caso que lee tu "
        "personal. Aquí fijas lo que contiene y cómo se encuentra."
    ),
    "admin.section.dossier.page.title": "Página del caso",
    "admin.section.dossier.page.text": (
        "Las secciones aparecen en la página del caso en este orden. Algunas las escribe la IA, "
        "las demás las rellena el programa."
    ),
    "admin.label.dossier.page": "Secciones de la página",
    "admin.label.dossier.page.title": "Título",
    "admin.label.dossier.page.source": "Origen",
    "admin.label.dossier.page.snippet": "Contenido de la IA",
    "admin.label.dossier.page.snippet.part": "Nombre de archivo",
    "admin.label.dossier.page.snippet.instruction": "Instrucción a la IA",
    "admin.label.dossier.page.snippet.update": "Reescribir al actualizar",
    "admin.label.dossier.page.snippet.fields": "Campos",
    "admin.label.dossier.page.snippet.fields.name": "Nombre",
    "admin.label.dossier.page.snippet.fields.type": "Tipo",
    "admin.label.dossier.page.snippet.fields.value_list": "Lista de valores",
    "admin.label.dossier.page.snippet.fields.instruction": "Instrucción a la IA",
    "admin.label.dossier.page.snippet.fields.caption": "Rótulo",
    "admin.label.dossier.page.snippet.fields.header": "También en la cabecera del expediente",
    "admin.label.dossier.page.snippet.fields.subfields": "Subcampos",
    "admin.label.dossier.page.script": "Bloque del programa",
    "admin.label.dossier.page.text": "Texto fijo",
    "admin.label.dossier.page.links": "Enlaces debajo",
    "admin.label.dossier.list_columns": "Columnas adicionales en las listas",
    "admin.label.dossier.list_columns.field": "Campo de cabecera",
    "admin.label.dossier.list_columns.title": "Título",
    "admin.label.dossier.list_columns.filter": "Con filtro",
    "admin.section.dossier.header.title": "Cabecera del expediente",
    "admin.section.dossier.header.text": (
        "Datos fijos que debería tener cada expediente, como la persona de contacto o el importe "
        "del pedido. Si además son una columna en las listas, los casos se pueden ordenar por "
        "ellos y filtrar por una de las columnas. Una lista de valores permite solo ciertos "
        "términos, para que cada expediente no lo llame de otra manera."
    ),
    "admin.label.dossier.header_fields": "Campos de cabecera",
    "admin.label.dossier.header_fields.name": "Nombre",
    "admin.label.dossier.header_fields.type": "Tipo",
    "admin.label.dossier.header_fields.value_list": "Lista de valores",
    "admin.label.dossier.header_fields.instruction": "Instrucción a la IA",
    "admin.label.dossier.header_fields.caption": "Rótulo",
    "admin.label.dossier.header_fields.header": "También en la cabecera del expediente",
    "admin.label.dossier.header_fields.subfields": "Subcampos",
    "admin.label.dossier.value_lists": "Listas de valores",
    "admin.label.dossier.value_lists.name": "Nombre",
    "admin.label.dossier.value_lists.values": "Términos",
    "admin.label.dossier.required_facts": "Datos obligatorios por tipo de caso",
    "admin.label.dossier.required_facts.type": "Tipo de caso",
    "admin.label.dossier.required_facts.facts": "Datos",
    "admin.label.dossier.tags": "Etiquetas",
    "admin.section.dossier.misc.title": "Campo Varios",
    "admin.section.dossier.misc.text": (
        "Un campo adicional en cada parte del expediente que rellena la IA, pensado para cosas "
        "importantes que no encajan en ningún otro campo."
    ),
    "admin.label.dossier.misc_caption": "Rótulo",
    "admin.label.dossier.misc": "Nombre del campo",
    "admin.section.dossier.start_page.title": "Vista general para el personal",
    "admin.section.dossier.start_page.text": (
        "Lo que muestra la vista general para el personal. Ten cuidado con el primer valor: "
        "también decide qué caso cuenta como activo. La IA trabaja en los casos activos antes que "
        "en los archivados."
    ),
    "admin.label.times.active_days": "Un caso cuenta como activo tras un cambio en los últimos",
    "admin.unit.times.active_days": "días",
    "admin.label.times.overview_days": "El registro de actividad muestra",
    "admin.unit.times.overview_days": "días",
    "admin.label.times.incident_days": "Las incidencias resueltas siguen en verde durante",
    "admin.unit.times.incident_days": "días",
    "admin.section.dossier.technical.title": "Aspectos técnicos",
    "admin.section.dossier.technical.text": (
        "Nombres de los que dependen otras partes. Cámbialos solo junto con tu soporte."
    ),
    "admin.label.dossier.web_folder": "Carpeta de las páginas web",
    "admin.label.dossier.field_type": "Campo de cabecera del tipo de caso",
    "admin.label.dossier.findings_filter": "Qué contradicciones se muestran",
    "admin.label.dossier.refill": "Volver a rellenar",
    "admin.label.dossier.refill.part": "Parte del expediente",
    "admin.label.dossier.refill.mark": "Marca",
    "admin.section.dossier.terms.title": "Términos permitidos",
    "admin.section.dossier.terms.text": (
        "Sin indicaciones, la IA elige sus propios términos, y lo mismo se llama «cliente» en un "
        "sitio y «comprador» en otro. Con una lista usa solo esos términos. Si una de las cuatro "
        "primeras listas queda vacía, ahí se permite todo."
    ),
    "admin.label.features.facts.appointment_types": "Tipos de citas",
    "admin.label.features.facts.document_type": "Tipos de documento",
    "admin.label.features.facts.amount_type": "Tipos de importes",
    "admin.label.features.facts.roles": "Roles",
    "admin.label.features.facts.single_role": "Roles con una sola empresa",
    "admin.label.features.facts.own_roles": "Roles de tu propia empresa",
    "admin.section.dossier.hints.title": "Lo que importa en tu empresa",
    "admin.section.dossier.hints.text": (
        "Aquí indicas qué es lo importante en tus documentos. Debajo de cada campo se explica qué "
        "provoca un cambio."
    ),
    "admin.label.features.facts.keywords": "Palabras clave",
    "admin.label.features.facts.hints": "Indicaciones para leer los documentos",
    "admin.label.features.facts.hint_dossier": "Indicaciones para escribir el expediente",
    "admin.label.features.facts.reference": "Referencia por documento",
    "admin.label.features.facts.core_passages_char": "Documentos clave: espacio para pasajes",
    "admin.unit.features.facts.core_passages_char": "caracteres",
    "admin.label.features.facts.core_passage_before_char": "Documentos clave: antes de la palabra",
    "admin.unit.features.facts.core_passage_before_char": "caracteres",
    "admin.label.features.facts.core_passage_after_char": "Documentos clave: después de la palabra",
    "admin.unit.features.facts.core_passage_after_char": "caracteres",
    "admin.label.features.facts.passages_char": "Otros documentos: espacio para pasajes",
    "admin.unit.features.facts.passages_char": "caracteres",
    "admin.section.dossier.parties.title": "Lista de partes",
    "admin.section.dossier.parties.text": (
        "Una lista propia por proyecto, independiente de las secciones de la página del proyecto. "
        "El programa busca pasajes y la IA los convierte en entradas."
    ),
    "admin.label.features.parties.enabled": "Reunir pasajes que pueden nombrar partes",
    "admin.label.features.parties.fields": "Campos por parte",
    "admin.label.features.parties.fields.name": "Nombre",
    "admin.label.features.parties.fields.type": "Tipo",
    "admin.label.features.parties.fields.value_list": "Lista de valores",
    "admin.label.features.parties.fields.instruction": "Instrucción a la IA",
    "admin.label.features.parties.fields.caption": "Rótulo",
    "admin.label.features.parties.fields.header": "También en la cabecera del expediente",
    "admin.label.features.parties.fields.subfields": "Subcampos",
    "admin.label.features.parties.template": "Plantilla de la lista de partes",
    "admin.label.features.parties.context_char": "Texto alrededor de un pasaje encontrado",
    "admin.unit.features.parties.context_char": "caracteres",
    "admin.label.features.parties.postal_code_pattern": "Patrón de búsqueda del código postal",
    "admin.label.features.parties.case_genitive": "Palabra para el caso",
    "admin.section.dossier.predecessor.title": "Encontrar el antecesor",
    "admin.section.dossier.predecessor.text": (
        "De una oferta sale a menudo un pedido con número propio. El equipo de escaneo lo reconoce "
        "por los archivos comunes y enlaza el uno con el otro."
    ),
    "admin.label.features.quote_search.enabled": "Buscar el antecesor",
    "admin.label.features.quote_search.from": "Tipo del antecesor",
    "admin.label.features.quote_search.to": "Tipo del sucesor",
    "admin.label.features.quote_search.coverage": "Archivos comunes, como mínimo",
    "admin.unit.features.quote_search.coverage": "(de 0 a 1)",
    "admin.label.features.quote_search.min_rarely": "Archivos comunes poco frecuentes, como mínimo",
    "admin.unit.features.quote_search.min_rarely": "elementos",
    "admin.label.features.quote_search.rarely_limit": (
        "Un archivo cuenta como poco frecuente si está como máximo en"
    ),
    "admin.unit.features.quote_search.rarely_limit": "casos",
    "admin.section.dossier.recognition.title": "Comparar y volver a buscar",
    "admin.section.dossier.recognition.text": (
        "Cuándo dos nombres de empresa cuentan como el mismo, dónde se vuelve a buscar un total "
        "que falta y qué no renueva un expediente."
    ),
    "admin.section.dossier.patterns.title": "Patrones de búsqueda",
    "admin.section.dossier.patterns.text": (
        "Con ellos busca el propio programa en el texto, sin IA. Cada patrón dice para qué sirve. "
        "Puedes probar la fecha, el código postal y la dirección de correo con un texto tuyo. Los "
        "campos de los fragmentos no tienen patrones propios: los rellena la IA según su "
        "instrucción."
    ),
    "admin.section.dossier.lists.title": "Listas de valores",
    "admin.section.dossier.lists.text": (
        "Términos fijos entre los que elige la IA. Solo así aparece siempre la misma palabra y se "
        "puede buscar con seguridad."
    ),
    "admin.label.features.facts.total_from": "Buscar el total en",
    "admin.label.features.facts.legal_forms": "Formas jurídicas que se ignoran al comparar",
    "admin.label.features.facts.similar": "Misma empresa a partir de una similitud de",
    "admin.unit.features.facts.similar": "(de 0 a 1)",
    "admin.label.features.facts.without_fingerprint": (
        "Tipos de documento y de cita que no renuevan el expediente"
    ),
    "admin.label.features.facts.case": "Palabra para el caso",
    "admin.label.features.facts.months": "Nombres de los meses",
    "admin.label.features.facts.date_patterns": "Formas de fecha",
    "admin.label.features.facts.range_words": "Palabras para periodos",
    # Page notices
    "admin.page.notices.title": "Respuesta a las peticiones",
    "admin.page.notices.intro": (
        "El equipo de escaneo puede comunicar al puesto de trabajo qué ha pasado con una petición, "
        "por ejemplo que se ha leído un caso tal como se solicitó. Cuando el personal pregunta por "
        "ello a su IA, ella lee esta respuesta."
    ),
    "admin.section.notices.window.title": "Respuesta a las peticiones",
    "admin.section.notices.window.text": (
        "Si está desactivado, no hay respuesta. El puesto de trabajo no muestra entonces por qué "
        "ha fallado una petición."
    ),
    "admin.label.features.notices.enabled": "Escribir respuestas",
    "admin.label.features.notices.sender": "Nombre del remitente",
    "admin.label.features.notices.retain_days": "Los resultados se conservan durante",
    "admin.unit.features.notices.retain_days": "días",
    "admin.label.features.notices.folder": "Carpeta",
    # Page company
    "admin.page.company.title": "Empresa e idioma",
    "admin.page.company.intro": (
        "Datos básicos que aparecen en muchos sitios: en los expedientes, en las páginas web y en "
        "los encargos a la IA."
    ),
    "admin.section.company.company.title": "Empresa",
    "admin.section.company.company.text": (
        "El nombre de la empresa le dice a la IA quiénes somos «nosotros», para que no tome tu "
        "propio membrete por el cliente. El nombre, la etiqueta y el idioma se fijan una vez en la "
        "instalación."
    ),
    "admin.label.company.name": "Nombre de la empresa",
    "admin.label.company.page_title": "Título de la página de inicio",
    "admin.label.company.tag": "Etiqueta de la empresa",
    "admin.label.language": "Idioma",
    # Page machine
    "admin.page.machine.title": "Equipo y carpetas",
    "admin.page.machine.intro": (
        "Dónde guarda sus datos el equipo de escaneo y qué programas auxiliares usa. Se fija en la "
        "instalación y después cambia pocas veces."
    ),
    "admin.section.machine.locations.title": "Ubicaciones",
    "admin.section.machine.locations.text": (
        "Tres ubicaciones sin las que no funciona nada: la memoria con los expedientes, la carpeta "
        "de trabajo para datos intermedios y el libro de registro. Una ruta incorrecta lo detiene "
        "todo; por eso solo las cambia la instalación."
    ),
    "admin.label.machine.memory": "Memoria",
    "admin.label.machine.work_dir": "Carpeta de trabajo",
    "admin.label.machine.log_folder": "Libro de registro y registros",
    "admin.section.machine.more_locations.title": "Otras ubicaciones",
    "admin.section.machine.more_locations.text": (
        "Si los campos quedan vacíos, el equipo de escaneo usa sus ubicaciones habituales. Solo el "
        "archivo con contraseñas necesita una entrada propia."
    ),
    "admin.label.machine.exchange": "Buzón",
    "admin.label.machine.secrets_file": "Archivo con contraseñas",
    "admin.label.machine.log_archive": "Registros antiguos",
    "admin.label.machine.log_max_mb": "Empezar un registro nuevo a partir de",
    "admin.unit.machine.log_max_mb": "MB",
    "admin.section.machine.performance.title": "Rendimiento",
    "admin.section.machine.performance.text": (
        "Leer varios archivos a la vez es más rápido, pero carga el equipo. Limítalo si alguien "
        "más trabaja en el mismo equipo."
    ),
    "admin.label.machine.worker": "Lectores en paralelo al leer",
    "admin.unit.machine.worker": "(0 = todos los núcleos)",
    "admin.section.machine.programs.title": "Programas auxiliares",
    "admin.section.machine.programs.text": (
        "Programas que sacan texto de escaneos, PDF y archivos antiguos de Word y abren archivos "
        "comprimidos como RAR y 7z. Si falta uno, esos archivos quedan sin leer."
    ),
    "admin.label.machine.tesseract": "Reconocimiento de texto",
    "admin.label.machine.tessdata": "Datos de idioma del reconocimiento de texto",
    "admin.label.machine.pdftotext": "Texto de los PDF",
    "admin.label.machine.soffice": "Archivos antiguos de Word",
    "admin.label.machine.tar": "Abrir archivos comprimidos",
    "admin.section.machine.reconcile.title": "Conciliación nocturna",
    "admin.section.machine.reconcile.text": (
        "Cada noche, el equipo de escaneo compara si el servidor de archivos y los expedientes "
        "siguen coincidiendo, y escribe un informe sobre ello."
    ),
    "admin.label.reconcile.report_keep": "Informes que se conservan",
    "admin.unit.reconcile.report_keep": "elementos",
    "admin.label.reconcile.old_starting_at_days": "Plegar los hallazgos después de",
    "admin.unit.reconcile.old_starting_at_days": "días",
    "admin.section.machine.permissions.title": "Comprobación de permisos",
    "admin.section.machine.permissions.text": (
        "El equipo de escaneo compara quién puede abrir las carpetas y las memorias de las áreas, "
        "y avisa de las diferencias. No cambia ningún permiso. A mano siempre puedes hacer la "
        "comprobación; para que se haga periódicamente, basta con activarla en un área."
    ),
    "admin.label.permissions.check_enabled": "Comprobar periódicamente",
    "admin.label.permissions.check_every_days": "Repetir después de",
    "admin.unit.permissions.check_every_days": "días",
    "admin.section.machine.admin.title": "Administración",
    "admin.section.machine.admin.text": (
        "Esta interfaz solo funciona mientras hace falta. Si ya no la usa nadie, se cierra pasado "
        "el tiempo fijado."
    ),
    "admin.label.machine.admin_idle_min": "La administración se cierra después de",
    "admin.unit.machine.admin_idle_min": "minutos",
    # Page modules
    "admin.page.modules.title": "Complementos",
    "admin.page.modules.intro": (
        "El núcleo lee documentos y escribe expedientes. De las tareas adicionales se encargan "
        "complementos que activas y desactivas uno por uno. Si un complemento está desactivado, el "
        "resto sigue funcionando igual."
    ),
    "admin.section.modules.modules.title": "Complementos",
    "admin.section.modules.modules.text": "Lo que está activado además del núcleo.",
    "admin.label.features.addons": "Complementos activados",
    "admin.section.modules.folders.title": "Otras carpetas con complementos",
    "admin.section.modules.folders.text": "Para complementos que no vienen con el programa.",
    "admin.label.features.addon_paths": "Carpetas",
    # Page backups
    "admin.page.backups.title": "Copias de seguridad",
    "admin.page.backups.intro": (
        "Aquí guardas el estado actual de los ajustes y recuperas uno anterior. Con un comentario "
        "sabrás también más adelante por qué cambiaste algo."
    ),
    "admin.section.backups.backups.title": "Hacer copia de seguridad de los ajustes",
    "admin.section.backups.backups.text": (
        "Una copia de seguridad es una copia del archivo con los ajustes. Si este se basa en un "
        "segundo archivo de la misma carpeta, también se incluye. Otros archivos, las contraseñas, "
        "los expedientes y los documentos no forman parte de ella; también se quedan como están "
        "cuando se restaura una copia de seguridad."
    ),
    # The interface itself; double brackets: the page fills them, not the catalog
    "admin.ui.brand": "Base de conocimiento",
    "admin.ui.title": "Administración del equipo de escaneo",
    "admin.ui.navigation": "Áreas",
    "admin.ui.skip": "Saltar al contenido",
    "admin.ui.close": "Cerrar",
    "admin.ui.reload": "Recargar",
    "admin.ui.quoted": "«{{name}}»",
    "admin.ui.nav.open": "{{n}} sin guardar",
    "admin.ui.nav.off": "desactivado",
    "admin.ui.start.title": "Vista general",
    "admin.ui.start.intro": "Qué hace el equipo de escaneo en este momento y dónde se ajusta.",
    "admin.ui.plan.loading": "Se está calculando el plan.",
    "admin.ui.plan.refused": "Con estos valores no se puede calcular ningún plan.",
    "admin.ui.plan.failed": "El plan no se ha podido calcular en este momento.",
    "admin.ui.plan.outdated": "Abajo sigue el último plan válido; está desfasado.",
    "admin.ui.plan.continuous": "El equipo funciona todo el tiempo y no hay que despertarlo.",
    "admin.ui.plan.never": (
        "No hay ninguna hora de despertar fijada. El equipo no se despierta nunca."
    ),
    "admin.ui.plan.not_set_up": (
        "El despertar no está instalado en este equipo, por eso no se despierta. El plan muestra "
        "lo que prevén los ajustes."
    ),
    "admin.ui.plan.once": "El equipo se despierta una vez por semana.",
    "admin.ui.plan.times": "El equipo se despierta {{n}} veces por semana.",
    "admin.ui.plan.next": "La próxima vez: {{time}}.",
    "admin.ui.plan.saving": (
        "En el modo de ahorro de energía, cada día entero cuenta como día de reposo. De la ventana "
        "de reposo solo se muestran aquí las horas fijadas."
    ),
    "admin.ui.plan.archive_off": (
        "«{{name}}» está desactivado, por eso no se dibuja aquí el horario de los casos "
        "archivados. En esas horas, la IA sigue poniendo al día los casos archivados que ya tienen "
        "un expediente escrito."
    ),
    "admin.ui.plan.holiday": (
        "Los festivos adicionales no se dibujan. En ellos, la ventana de reposo y el horario de "
        "los casos archivados valen todo el día; el despertar sigue como siempre."
    ),
    "admin.ui.plan.picture": "Imagen de la semana, hora por hora. Lo mismo está abajo como texto.",
    "admin.ui.plan.quiet": "Ventana de reposo",
    "admin.ui.plan.archive": "Horario de los casos archivados",
    "admin.ui.plan.wake": "Despertar",
    "admin.ui.plan.now": "Ahora",
    "admin.ui.plan.day": "Día",
    "admin.ui.plan.as_text": "Plan de la semana como texto, horas de 0 a 24",
    "admin.ui.plan.none": "ninguna",
    "admin.ui.plan.all_day": "todo el día",
    "admin.ui.waking.continuous": (
        "El despertar solo existe en el modo de ahorro de energía. Ahora está elegido el "
        "funcionamiento continuo."
    ),
    "admin.ui.waking.change": "Cambiar el modo de funcionamiento",
    "admin.ui.waking.free_days": (
        "Para el despertar solo cuentan como libres los días de la semana que eliges como días "
        "libres en el horario de los casos archivados, aunque estos no tengan horario propio. Los "
        "días de reposo y los festivos no cuentan aquí."
    ),
    "admin.ui.waking.free_days_change": "Cambiar los días libres",
    "admin.ui.overview.loading": "La vista general se está cargando.",
    "admin.ui.overview.as_of": "Datos de: {{time}}.",
    "admin.ui.overview.renews": "La vista general se actualiza sola.",
    "admin.ui.overview.not_renewed": (
        "La vista general no se ha podido actualizar; abajo está el último estado. Se sigue "
        "intentando."
    ),
    "admin.ui.overview.none": "La vista general no se ha podido leer. Se sigue intentando.",
    "admin.ui.overview.saved": (
        "Aquí se muestra lo que está guardado. Tus cambios pendientes aún no están incluidos."
    ),
    "admin.ui.overview.problem.config_unusable": (
        "No se puede leer porque algo falla en la configuración."
    ),
    "admin.ui.overview.problem.memory_missing": (
        "No se puede acceder a la carpeta con los datos de la base de conocimiento."
    ),
    "admin.ui.overview.problem.pulse_missing": (
        "El equipo de escaneo aún no ha escrito ninguna señal de vida. Probablemente el servicio "
        "nunca ha funcionado aquí."
    ),
    "admin.ui.overview.problem.pulse_unreadable": (
        "La señal de vida del equipo de escaneo no se puede leer."
    ),
    "admin.ui.overview.problem.ledger_missing": (
        "Aún no hay libro de registro. El servicio lo crea cuando arranca por primera vez."
    ),
    "admin.ui.overview.problem.ledger_unreadable": (
        "El libro de registro no se puede leer en este momento. Puede estar bloqueado, incompleto "
        "o dañado."
    ),
    "admin.ui.overview.problem.ai_not_loaded": (
        "Hay un conector de IA elegido, pero no funciona, o no funciona su cálculo. El comando "
        "vbkb check dice por qué."
    ),
    "admin.ui.overview.problem.failed": "Esta parte no se ha podido leer.",
    "admin.ui.overview.problem.other": "Esta parte no está disponible por ahora.",
    "admin.ui.overview.condition.title": "Estado",
    "admin.ui.overview.condition.text": (
        "Si el equipo de escaneo trabaja. Para ello, el servicio escribe una señal de vida en cada "
        "ronda."
    ),
    "admin.ui.overview.alive.fine": "Funciona sin averías",
    "admin.ui.overview.alive.yes": "Está funcionando",
    "admin.ui.overview.alive.was": "Funcionaba la última vez",
    "admin.ui.overview.alive.see": "Algo no está en orden o no se puede leer; mira en: {{names}}.",
    "admin.ui.overview.alive.ai_not": (
        "El proceso de IA no está funcionando. Es normal poco después de arrancar el equipo. Si "
        "sigue así, comprueba si se ha iniciado."
    ),
    "admin.ui.overview.alive.no": "Sin señal de vida desde {{time}}",
    "admin.ui.overview.alive.no_text": (
        "Más de {{minutes}} minutos sin señal de vida cuentan como una caída; el tiempo de sueño "
        "previsto ya está incluido. Comprueba que el equipo está encendido y el servicio está "
        "funcionando."
    ),
    "admin.ui.overview.alive.last": "Última señal de vida",
    "admin.ui.overview.mode": "Modo de funcionamiento",
    "admin.ui.overview.waking.next": "Próximo despertar",
    "admin.ui.overview.waking.continuous": (
        "ninguno; en funcionamiento continuo, el equipo funciona todo el tiempo"
    ),
    "admin.ui.overview.waking.not_set_up": "ninguno; el despertar no está instalado en este equipo",
    "admin.ui.overview.waking.no_wake_time": "ninguno; no hay ninguna hora de despertar fijada",
    "admin.ui.overview.waking.other": "ninguno previsto",
    "admin.ui.overview.faults.title": "Averías",
    "admin.ui.overview.faults.text": (
        "Lo que no funciona en este momento y aún no se ha resuelto: primero las averías, luego "
        "los casos fallidos, siempre con lo más reciente delante."
    ),
    "admin.ui.overview.faults.none": "Ninguna avería abierta.",
    "admin.ui.overview.faults.last_sign": (
        "Esto es lo que se sabía con la última señal de vida. Lo que vino después no se conoce."
    ),
    "admin.ui.overview.faults.no_sign": (
        "No se sabe si el equipo trabaja en este momento. Por eso, esto puede estar desfasado."
    ),
    "admin.ui.overview.faults.begun": "Empezado: {{what}}, {{time}}. No se sabe si ha terminado.",
    "admin.ui.overview.faults.failed": "{{folder}}: no importado, falló dos veces, desde {{time}}.",
    "admin.ui.overview.faults.running": "En marcha ahora: {{what}}, desde {{time}}.",
    "admin.ui.overview.run.case": "importación de casos sueltos",
    "admin.ui.overview.run.poll": "búsqueda de documentos nuevos y modificados",
    "admin.ui.overview.run.sweep": "pasada completa por todos los casos",
    "admin.ui.overview.run.deep_scan": "lectura a petición",
    "admin.ui.overview.quota.title": "Cuota de la IA",
    "admin.ui.overview.quota.text": (
        "Cuánto se ha consumido de lo que permite tu proveedor o tu presupuesto. De ello depende "
        "que la IA empiece una sesión nueva."
    ),
    "admin.ui.overview.quota.off": "No hay ninguna IA conectada, por eso no se consume nada.",
    "admin.ui.overview.quota.empty": "Aún no hay ninguna medición.",
    "admin.ui.overview.quota.used": "{{percent}} %",
    "admin.ui.overview.quota.limit": "Límite de los casos archivados: {{percent}} %.",
    "admin.ui.overview.quota.until": "Empieza de nuevo: {{time}}.",
    "admin.ui.overview.quota.mark": (
        "La línea muestra el límite de los casos archivados; la barra, el consumo comunicado. Los "
        "casos archivados también pueden esperar antes de llegar a la línea, por ejemplo porque "
        "también cuentan las sesiones en marcha."
    ),
    "admin.ui.overview.quota.as_text": "Cálculo como texto",
    "admin.ui.overview.quota.change": "Ajustar la cuota",
    "admin.ui.overview.ai.title": "Trabajo de la IA",
    "admin.ui.overview.ai.text": (
        "En qué trabaja la IA y qué viene después. Las peticiones del personal van antes que todo "
        "lo demás; los casos archivados, al final."
    ),
    "admin.ui.overview.ai.ok": "El proceso de IA está funcionando.",
    "admin.ui.overview.ai.running_not": (
        "El proceso de IA no está funcionando. No se prepara nada hasta que vuelva a funcionar."
    ),
    "admin.ui.overview.ai.disabled": "La IA está desactivada.",
    "admin.ui.overview.ai.logout": "La IA tiene la sesión cerrada.",
    "admin.ui.overview.ai.halted": "La IA está detenida.",
    "admin.ui.overview.ai.other": "No se conoce el estado de la IA.",
    "admin.ui.overview.ai.none": (
        "No hay ningún conector de IA elegido. La lectura y la búsqueda funcionan de todos modos."
    ),
    "admin.ui.overview.ai.since": "desde {{time}}",
    "admin.ui.overview.ai.sessions": "Sesiones en marcha",
    "admin.ui.overview.ai.no_dossier": "sin expediente",
    "admin.ui.overview.ai.requests": "Peticiones en cola",
    "admin.ui.overview.ai.waits": "en espera:",
    "admin.ui.overview.ai.waits_until": "en espera hasta {{time}}:",
    "admin.ui.overview.ai.maintenance": "Casos activos",
    "admin.ui.overview.ai.parties": "Expedientes con partes pendientes de actualizar",
    "admin.ui.overview.ai.archives": "Casos archivados",
    "admin.ui.overview.ai.archives_of": "{{filled}} preparados, {{open}} abiertos",
    "admin.ui.overview.ai.archives_only_text": "{{n}} solo con texto completo",
    "admin.ui.overview.ai.archives_off": (
        "los casos archivados sin expediente no se preparan por sí solos"
    ),
    "admin.ui.overview.ai.change": "Ajustar la IA",
    "admin.ui.overview.modules.title": "Módulos",
    "admin.ui.overview.modules.text": "Lo que está activado además del núcleo.",
    "admin.ui.overview.modules.on": "activado",
    "admin.ui.overview.modules.off": "desactivado",
    "admin.ui.overview.changes.title": "Últimos cambios en los ajustes",
    "admin.ui.overview.changes.text": (
        "Lo que se ha cambiado aquí o con un comando, con lo más reciente delante. Los cambios "
        "hechos a mano en el archivo no figuran."
    ),
    "admin.ui.overview.changes.none": "Aún no se ha cambiado nada.",
    "admin.ui.overview.changes.when": "Cuándo",
    "admin.ui.overview.changes.reason": "Motivo",
    "admin.ui.search.label": "Buscar un ajuste",
    "admin.ui.search.placeholder": "Buscar un ajuste, por ejemplo festivos",
    "admin.ui.search.one": "1 resultado para «{{query}}»",
    "admin.ui.search.many": "{{n}} resultados para «{{query}}»",
    "admin.ui.search.hint": "Un clic lleva al ajuste.",
    "admin.ui.search.nothing": (
        "Prueba con otra palabra, por ejemplo despertar, idioma o archivados."
    ),
    "admin.ui.advanced.switch": "Avanzado",
    "admin.ui.advanced.one": "Mostrar 1 ajuste avanzado",
    "admin.ui.advanced.many": "Mostrar {{n}} ajustes avanzados",
    "admin.ui.section.needs": "Solo tiene efecto si «{{name}}» está activado.",
    "admin.ui.section.setup_again": (
        "Después de un cambio, vuelve a ejecutar la instalación; si no, el equipo no se despierta "
        "o se despierta según el plan anterior."
    ),
    "admin.ui.field.differs": "Distinto del valor por defecto",
    "admin.ui.field.reset": "volver al valor por defecto",
    "admin.ui.field.reset_of": "{{name}}: volver al valor por defecto",
    "admin.ui.field.default": "Por defecto: {{value}}",
    "admin.ui.field.add": "añadir",
    "admin.ui.field.add_to": "{{name}}: añadir",
    "admin.ui.field.remove": "Quitar {{name}}",
    "admin.ui.field.other_value": "Otro valor …",
    "admin.ui.field.no_number": "Aquí solo se puede poner un número.",
    "admin.ui.field.no_whole_number": "Aquí solo se puede poner un número entero.",
    "admin.ui.field.between": "Permitido: de {{smallest}} a {{largest}}.",
    "admin.ui.field.at_least": "Permitido: {{smallest}} o más.",
    "admin.ui.field.at_most": "Permitido: {{largest}} como máximo.",
    "admin.ui.field.also": "También permitido: {{values}}.",
    "admin.ui.field.kept": "Se mantiene el valor: {{value}}.",
    "admin.ui.field.two_readings": (
        "«{{value}}» se puede leer de dos maneras. Escribe los miles sin separador y, si hay tres "
        "decimales, añade un cero detrás."
    ),
    "admin.ui.field.as_above": "como arriba",
    "admin.ui.value.on": "activado",
    "admin.ui.value.off": "desactivado",
    "admin.ui.value.empty": "vacío",
    "admin.ui.value.entry": "1 entrada",
    "admin.ui.value.entries": "{{n}} entradas",
    "admin.ui.day.monday": "Lun",
    "admin.ui.day.tuesday": "Mar",
    "admin.ui.day.wednesday": "Mié",
    "admin.ui.day.thursday": "Jue",
    "admin.ui.day.friday": "Vie",
    "admin.ui.day.saturday": "Sáb",
    "admin.ui.day.sunday": "Dom",
    "admin.ui.option.de": "Alemán",
    "admin.ui.option.en": "Inglés (EE. UU.)",
    "admin.ui.option.en_gb": "Inglés (Reino Unido)",
    "admin.ui.option.es": "Español",
    "admin.ui.option.ssl": "cifrado desde el principio (SSL)",
    "admin.ui.option.starttls": "STARTTLS",
    "admin.ui.option.low": "bajo",
    "admin.ui.option.medium": "medio",
    "admin.ui.option.high": "alto",
    "admin.ui.option.omit": "omitir y avisar",
    "admin.ui.option.as_case": "mantener como caso",
    "admin.ui.option.general": "leer solo como texto",
    "admin.ui.entry.add": "Añadir entrada",
    "admin.ui.entry.add_to": "{{name}}: añadir entrada",
    "admin.ui.entry.new": "Entrada nueva",
    "admin.ui.entry.up": "subir",
    "admin.ui.entry.down": "bajar",
    "admin.ui.entry.remove": "Quitar entrada",
    "admin.ui.entry.added": "{{name}}: nuevo",
    "admin.ui.entry.removed": "{{name}}: eliminado",
    "admin.ui.entry.order": "Entradas en este orden: {{names}}",
    "admin.ui.mode.continuous.title": "Funcionamiento continuo",
    "admin.ui.mode.continuous.text": (
        "El equipo está siempre encendido. Necesario si las preguntas deben responderse de "
        "inmediato."
    ),
    "admin.ui.mode.saving.title": "Modo de ahorro de energía",
    "admin.ui.mode.saving.text": (
        "El equipo duerme y se despierta a horas fijas. Las preguntas esperan hasta el próximo "
        "despertar."
    ),
    "admin.ui.connector.none": "Sin IA",
    "admin.ui.connector.none_text": "Solo leer y buscar",
    "admin.ui.connector.suits": "Adecuado para {{name}}.",
    "admin.ui.connector.suggest": (
        "Para {{connector}} es adecuado el cálculo «{{name}}». Ahora vale «{{current}}»."
    ),
    "admin.ui.connector.take": "Cambiar a «{{name}}»",
    "admin.ui.module.on": "{{name}}: activado",
    "admin.ui.module.off": "{{name}}: desactivado",
    "admin.ui.module.switch": "Activar {{name}}",
    "admin.ui.module.shared": "Parte compartida. Se activa sola con {{names}}.",
    "admin.ui.module.stopped": "Activado, pero ahora no funciona:",
    "admin.ui.module.unusable": (
        "Esto no se puede usar por ahora. Si el motivo nombra un valor incorrecto, corrígelo en el "
        "archivo de configuración:"
    ),
    "admin.ui.secret.set": "establecido",
    "admin.ui.secret.missing": "sin establecer",
    "admin.ui.secret.unknown": "se desconoce; el archivo de secretos no se puede leer",
    "admin.ui.secret.placeholder": "establecer de nuevo",
    "admin.ui.secret.label": "{{name}}: establecer de nuevo",
    "admin.ui.secret.send": "Establecer",
    "admin.ui.secret.send_of": "Establecer {{name}}",
    "admin.ui.secret.hint": (
        "No se muestra nunca, solo se sustituye. «Establecer» lo guarda de inmediato, sin pasar "
        "por «Revisar y guardar»."
    ),
    "admin.ui.secret.no_file": (
        "Aún no se pueden establecer contraseñas porque no hay ningún archivo indicado para ellas. "
        "Primero indica uno y guarda."
    ),
    "admin.ui.secret.file_unsaved": (
        "El archivo con contraseñas está rellenado, pero aún no se ha guardado. Guarda primero; "
        "después se pueden establecer contraseñas."
    ),
    "admin.ui.secret.to_file": "Ir a «{{name}}» en la página «{{page}}»",
    "admin.ui.secret.waiting": (
        "Escrito, pero aún sin establecer: {{names}}. Para eso está el botón «Establecer» junto al "
        "campo."
    ),
    "admin.ui.secret.no_answer": (
        "La administración no ha respondido. No se sabe si el valor se ha establecido; escríbelo "
        "de nuevo."
    ),
    "admin.ui.action.check": "Comprobar conexión",
    "admin.ui.action.read_pointer": "Crear puntero de lectura",
    "admin.ui.action.read_pointer_new": "Volver a crear el puntero de lectura",
    "admin.ui.action.yes": "Sí",
    "admin.ui.action.cancel": "Cancelar",
    "admin.ui.action.running": "En marcha. Puede tardar un minuto.",
    "admin.ui.action.unsaved": "Valen los valores guardados. Tus cambios aún no se han guardado.",
    "admin.ui.action.no_answer": "La administración no ha respondido. No se sabe si ha funcionado.",
    "admin.ui.senders.title": "Remitentes desconocidos",
    "admin.ui.senders.none": "Ningún remitente desconocido.",
    "admin.ui.senders.identifier": "Identificador",
    "admin.ui.senders.name": "Nombre",
    "admin.ui.senders.name_of": "Nombre para {{identifier}}",
    "admin.ui.senders.last": "Visto por última vez",
    "admin.ui.senders.look_up": "Consultar en {{name}}",
    "admin.ui.senders.release": "Autorizar",
    "admin.ui.senders.release_of": "Autorizar {{identifier}}",
    "admin.ui.senders.no_name": "Escribe un nombre.",
    "admin.ui.senders.waiting": "Nombres escritos, pero aún sin autorizar: {{names}}.",
    "admin.ui.foot.one": "1 cambio aún sin guardar.",
    "admin.ui.foot.many": "{{n}} cambios aún sin guardar.",
    "admin.ui.foot.discard": "Descartar",
    "admin.ui.foot.review": "Revisar y guardar",
    "admin.ui.review.title": "Revisar los cambios",
    "admin.ui.review.setting": "Ajuste",
    "admin.ui.review.before": "Antes",
    "admin.ui.review.after": "Nuevo",
    "admin.ui.review.effect": "Tiene efecto a partir de la próxima ronda del equipo de escaneo.",
    "admin.ui.review.setup": (
        "Después hay que ejecutar una vez la instalación; si no, el equipo sigue despertándose "
        "según el plan anterior."
    ),
    "admin.ui.review.why": "Motivo del cambio; queda en el registro de cambios",
    "admin.ui.review.back": "Atrás",
    "admin.ui.review.save": "Guardar",
    "admin.ui.review.keep": "Recargar y conservar mis cambios",
    "admin.ui.review.lost": (
        "Estos cambios se han descartado porque el ajuste ya no existe: {{names}}."
    ),
    "admin.ui.review.nothing_left": (
        "Recargado. No queda nada por guardar; tus valores ya están en la configuración."
    ),
    "admin.ui.review.not_reloaded": (
        "No se ha podido recargar. Tus cambios siguen aquí; inténtalo de nuevo dentro de un "
        "momento."
    ),
    "admin.ui.review.unsure": (
        "No se sabe si se ha guardado algo. Recarga la página y compruébalo antes de volver a "
        "intentarlo."
    ),
    "admin.ui.dossiers.title": "Qué significa esto para los expedientes terminados",
    "admin.ui.dossiers.loading": (
        "Se están calculando las consecuencias para los expedientes terminados."
    ),
    "admin.ui.dossiers.unknown": (
        "En este momento no se puede calcular qué significan los cambios para los expedientes "
        "terminados."
    ),
    "admin.ui.saved": (
        "Guardado. Los cambios tienen efecto a partir de la próxima ronda del equipo de escaneo."
    ),
    "admin.ui.saved_setup": (
        "Ejecuta ahora una vez la instalación; si no, el equipo sigue despertándose según el plan "
        "anterior."
    ),
    "admin.ui.problem.title": "La configuración no se puede leer",
    "admin.ui.problem.text": (
        "El equipo de escaneo tampoco trabaja con ella. Corrige en el archivo el valor que se "
        "nombra abajo y luego recarga."
    ),
    "admin.ui.problem.kept": (
        "Tus cambios aún sin guardar ({{n}}) se conservan mientras esta página esté abierta."
    ),
    "admin.ui.gone.text": (
        "La administración no responde; probablemente ha terminado. Lo que has escrito sigue "
        "visible aquí, pero no está guardado. Abre de nuevo la administración y escríbelo allí."
    ),
    "admin.ui.gone.retry": "Intentar de nuevo",
    "admin.ui.gone.saving": (
        "La administración no ha respondido. No se sabe si se ha guardado algo. Abre de nuevo la "
        "administración y compruébalo allí."
    ),
    "admin.ui.stop.button": "Cerrar la administración",
    "admin.ui.stop.anyway": "Cerrar de todos modos",
    "admin.ui.stop.done": "La administración está cerrada",
    "admin.ui.stop.close": "Ya puedes cerrar esta página. El equipo de escaneo sigue trabajando.",
    "admin.ui.error.changed_meanwhile": (
        "La configuración ha cambiado entretanto. No se ha guardado nada."
    ),
    "admin.ui.error.no_reason": "Escribe un motivo.",
    "admin.ui.error.invalid": "No se ha guardado nada:",
    "admin.ui.error.invalid_value": "Este valor no es posible.",
    "admin.ui.error.read_only": "Este ajuste solo se muestra aquí.",
    "admin.ui.error.unknown_setting": "Este ajuste ya no existe.",
    "admin.ui.error.set_and_removed": "Este ajuste se iba a cambiar y restablecer a la vez.",
    "admin.ui.error.module_unusable": "Esto no podría funcionar después.",
    "admin.ui.error.config_unusable": (
        "La configuración no se podría leer después, o ya no se puede leer ahora."
    ),
    "admin.ui.error.aborted": "Se ha producido un error. Inténtalo de nuevo.",
    "admin.ui.error.bad_request": (
        "La administración no ha entendido la petición. Recarga la página."
    ),
    "admin.ui.error.too_large": "Es demasiado de una vez. Guarda en pasos más pequeños.",
    "admin.ui.error.no_access": (
        "Esta página pertenece a una administración que ya ha terminado. Ábrela de nuevo."
    ),
    "admin.ui.error.unknown_secret": "La administración no conoce esta contraseña.",
    "admin.ui.error.secret_refused": "El valor no se ha establecido.",
    "admin.ui.error.not_running": (
        "El complemento no está funcionando. Actívalo y guarda; después continúa aquí."
    ),
    "admin.ui.error.action_running": (
        "Ya hay otra acción en marcha. Inténtalo de nuevo cuando haya terminado."
    ),
    "admin.ui.error.unknown_action": "Esta acción no existe.",
    "admin.ui.error.bad_arguments": "Falta algo para esto.",
    "admin.ui.error.no_output": "No ha funcionado. El complemento no ha dado ningún motivo.",
    "admin.ui.backup.comment": "Comentario (opcional)",
    "admin.ui.backup.example": "Por ejemplo: más margen, porque por la noche sobraba demasiado",
    "admin.ui.backup.create": "Crear copia de seguridad",
    "admin.ui.backup.created": "Se ha creado la copia de seguridad.",
    "admin.ui.backup.unsaved": (
        "Solo se copia lo que está guardado. Tus cambios aún no se han guardado."
    ),
    "admin.ui.backup.reading": "Se están leyendo las copias de seguridad.",
    "admin.ui.backup.none": "Aún no hay ninguna copia de seguridad.",
    "admin.ui.backup.when": "Fecha y hora",
    "admin.ui.backup.note": "Comentario",
    "admin.ui.backup.comment_of": "Comentario de la copia de seguridad del {{time}}",
    "admin.ui.backup.comment_save": "Guardar comentario",
    "admin.ui.backup.comment_save_of": (
        "Guardar el comentario de la copia de seguridad del {{time}}"
    ),
    "admin.ui.backup.comment_saved": "El comentario está guardado.",
    "admin.ui.backup.waiting": (
        "Hay un comentario sin guardar, escrito para una copia de seguridad."
    ),
    "admin.ui.backup.folder": (
        "Las copias de seguridad están en la carpeta `{{folder}}`. La administración no borra "
        "ninguna; quita tú allí las que ya no necesites."
    ),
    "admin.ui.backup.base": (
        "Una parte de los ajustes está en el archivo `{{file}}`. Está en otra carpeta y puede "
        "servir para varios equipos. Por eso no se incluye en la copia de seguridad ni se restaura."
    ),
    "admin.ui.backup.restore": "Restaurar",
    "admin.ui.backup.restore_of": "Restaurar la copia de seguridad del {{time}}",
    "admin.ui.backup.first": "Tienes cambios sin guardar. Primero guárdalos o descártalos.",
    "admin.ui.backup.same": (
        "Esta copia de seguridad coincide con el estado actual. No hay nada que restaurar."
    ),
    "admin.ui.backup.no_value": (
        "Ningún ajuste recibe con esto otro valor. Solo cambia lo demás que hay en los archivos."
    ),
    "admin.ui.backup.files": "Se sustituyen estos archivos: {{names}}.",
    "admin.ui.backup.before": (
        "Antes se hace automáticamente una copia de seguridad de los ajustes que valen ahora."
    ),
    "admin.ui.backup.not_running": (
        "Después de restaurar, no funcionará todo lo que está activado en esta copia de seguridad. "
        "Puedes restaurarla de todos modos. El motivo:"
    ),
    "admin.ui.backup.restart": (
        "También cambia una ubicación. Solo vale cuando se haya reiniciado el servicio en el "
        "equipo de escaneo."
    ),
    "admin.ui.backup.refused": "No se ha restaurado nada:",
    "admin.ui.backup.unusable": "Esta copia de seguridad no se puede restaurar:",
    "admin.ui.backup.meanwhile": (
        "Los ajustes han cambiado entretanto. No se ha restaurado nada. Abajo está la comparación "
        "con el nuevo estado."
    ),
    "admin.ui.backup.unsure": (
        "No se sabe si se ha restaurado todo. Recarga la página y compruébalo antes de volver a "
        "intentarlo."
    ),
    "admin.ui.backup.gone": (
        "La administración no ha respondido. No se sabe si se ha restaurado algo. Abre de nuevo la "
        "administración y compruébalo allí."
    ),
    "admin.ui.backup.done": (
        "Se ha restaurado la copia de seguridad del {{time}}. Tiene efecto a partir de la próxima "
        "ronda del equipo de escaneo."
    ),
    "admin.ui.error.unknown_backup": "Esta copia de seguridad ya no existe.",
    "admin.ui.error.backup_unusable": "La copia de seguridad está dañada o incompleta.",
    "admin.ui.error.backup_failed": (
        "Se ha producido un error al leer o escribir las copias de seguridad."
    ),
    "admin.ui.error.restore_failed": "Se ha producido un error al restaurar.",
    "admin.ui.error.shape_invalid": (
        "El expediente dejaría de ser válido y las páginas de proyecto ya no se volverían a crear."
    ),
    "admin.ui.error.parties_invalid": "Los campos de la lista de partes dejarían de ser válidos.",
    # The editor of the dossier
    "admin.ui.editor.intro": (
        "Elige a la izquierda y cambia a la derecha. Las secciones, los fragmentos y los campos "
        "también se pueden arrastrar a su sitio."
    ),
    "admin.ui.editor.rest": "Más ajustes",
    "admin.ui.editor.fine": "Ajustes finos ({{n}})",
    "admin.ui.editor.right": "Lugar elegido",
    "admin.ui.editor.undo": "Deshacer",
    "admin.ui.editor.due": (
        "Después de guardar se revisan una vez todos los expedientes y se vuelven a crear sus "
        "páginas. Eso por sí solo no pone en marcha la IA."
    ),
    "admin.ui.editor.unfold": "Desplegar todo",
    "admin.ui.editor.fold": "Plegar todo",
    "admin.ui.editor.copy": "Copiar la estructura como texto",
    "admin.ui.editor.text.title": "Estructura del expediente",
    "admin.ui.editor.templates": "Plantillas",
    "admin.ui.editor.flawed": "Aquí falta algo",
    "admin.ui.editor.unnamed": "Sin nombre",
    "admin.ui.editor.new_entry": "Entrada nueva",
    "admin.ui.editor.instruction": "Instrucción a la IA",
    "admin.ui.editor.remove": "Quitar «{{name}}»",
    "admin.ui.editor.add.section": "Sección nueva",
    "admin.ui.editor.add.snippet": "Fragmento nuevo",
    "admin.ui.editor.add.field": "Campo nuevo",
    "admin.ui.editor.add.subfield": "Subcampo nuevo",
    "admin.ui.editor.add.list": "Lista de valores nueva",
    "admin.ui.editor.add.pattern": "Patrón de fecha nuevo",
    "admin.ui.editor.see.used": "Tiene efecto en:",
    "admin.ui.editor.see.used_when_on": "Solo tiene efecto cuando la lista está activada:",
    "admin.ui.editor.see.searched": "Se busca:",
    "admin.ui.editor.see.found": "Ayuda este patrón de búsqueda:",
    "admin.ui.editor.legend.section": "Sección",
    "admin.ui.editor.legend.section.text": "un título en la página del proyecto",
    "admin.ui.editor.legend.snippet": "Fragmento",
    "admin.ui.editor.legend.snippet.text": "un archivo que la IA escribe de una vez",
    "admin.ui.editor.legend.field": "Campo",
    "admin.ui.editor.legend.field.text": "un dato concreto dentro de él",
    "admin.ui.editor.legend.pattern": "Patrón de búsqueda",
    "admin.ui.editor.legend.pattern.text": "encuentra pasajes en el texto, sin IA",
    "admin.ui.editor.legend.program": "Programa",
    "admin.ui.editor.legend.program.text": "lo escribe el propio programa, sin IA",
    "admin.ui.editor.about.title": "¿Qué es un fragmento?",
    "admin.ui.editor.about.text": (
        "Un expediente se compone de fragmentos. Cada uno es un archivo pequeño sobre un tema, "
        "que la IA rellena con su propia instrucción. La página del proyecto los reúne bajo sus"
        " títulos."
    ),
    "admin.ui.editor.about.advice": (
        "Lo mejor es que cada fragmento responda a una sola pregunta. Lo que quieras encontrar "
        "con seguridad más tarde va en un campo con términos fijos o con fecha, no en texto "
        "libre."
    ),
    "admin.ui.editor.header.note": (
        "Estos datos están al principio de cada expediente. Para ordenar y filtrar las listas "
        "por ellos, añádelos en «{{columns}}»."
    ),
    "admin.ui.editor.parties.search": "Búsqueda de pasajes",
    "admin.ui.editor.parties.search.note": (
        "Así encuentra el programa los pasajes donde puede figurar una parte. El texto de "
        "alrededor va a la IA, y también la fecha, el remitente, el asunto y la ruta de todos los "
        "correos del caso."
    ),
    "admin.ui.editor.parties.off": (
        "La lista está desactivada. Lo que ajustes aquí solo tendrá efecto cuando la actives."
    ),
    "admin.ui.editor.reading.title": "Cómo lee la IA los documentos",
    "admin.ui.editor.reading.note": (
        "Antes de crear un expediente, la IA lee cada documento por separado y anota los datos."
        " Estos ajustes valen para los fragmentos «IA a partir de los datos». «Palabras clave», "
        "«Documentos clave: espacio para pasajes», «Documentos clave: antes de la palabra» y "
        "«Documentos clave: después de la palabra» valen también para los fragmentos «IA a partir "
        "de los documentos» y para la cabecera del expediente; «Indicaciones para escribir el "
        "expediente» vale solo ahí."
    ),
    "admin.ui.editor.section.title": "Título",
    "admin.ui.editor.section.source": "¿De dónde viene el contenido?",
    "admin.ui.editor.section.block": "Bloque del programa",
    "admin.ui.editor.section.links": "Enlaces a notas, índice de documentos y partes aquí",
    "admin.ui.editor.section.links.hint": (
        "Los muestra exactamente una sección. Si lo activas aquí, se desactiva en la otra."
    ),
    "admin.ui.editor.source.ai": "IA a partir de los documentos",
    "admin.ui.editor.source.facts": "IA a partir de los datos",
    "admin.ui.editor.source.script": "Programa",
    "admin.ui.editor.source.fixed": "Texto fijo",
    "admin.ui.editor.source.none": "Sin origen",
    "admin.ui.editor.source.ai.note": (
        "La IA escribe los fragmentos de esta sección mirando los documentos. Para ello solo lee "
        "los documentos clave. Cuáles son lo indicas en la página «Lectura», en «Listas de "
        "palabras de la empresa», fila «Documentos clave». Al principio la fila está vacía. "
        "Mientras no haya nada en ella, los fragmentos suelen quedarse vacíos."
    ),
    "admin.ui.editor.source.facts.note": (
        "La IA escribe los fragmentos de esta sección con los datos que antes ha anotado de "
        "cada documento."
    ),
    "admin.ui.editor.source.facts.limit": (
        "Aquí la IA solo conoce los datos sacados de los documentos: citas, partes, dirección, "
        "números, importes, plazos y condiciones, prestación, casi siempre con la fecha del "
        "documento. Un tema que no aparece ahí se queda vacío. Para eso, usa una sección "
        "«{{source}}» o una sección nueva propia."
    ),
    "admin.ui.editor.source.script.note": (
        "Esta sección la escribe el propio programa. No tiene campos."
    ),
    "admin.ui.editor.source.fixed.note": "Este texto es igual en todas las páginas de proyecto.",
    "admin.ui.editor.unused.one": (
        "Aun así, la configuración tiene 1 fragmento en esta sección. Con este origen no tiene "
        "efecto."
    ),
    "admin.ui.editor.unused.many": (
        "Aun así, la configuración tiene {{n}} fragmentos en esta sección. Con este origen no "
        "tienen efecto."
    ),
    "admin.ui.editor.block.edit": "Tratamiento por el equipo de escaneo",
    "admin.ui.editor.block.inventory": "Documentos y carpetas",
    "admin.ui.editor.block.further": "Más información",
    "admin.ui.editor.snippet.part": "Nombre de archivo",
    "admin.ui.editor.snippet.part.hint": (
        "Se permiten letras mayúsculas y minúsculas sin tilde ni eñe, cifras, guiones y guiones "
        "bajos, sin espacios. Con otro nombre de archivo es un fragmento nuevo: la IA lo rellena "
        "en todos los expedientes terminados."
    ),
    "admin.ui.editor.snippet.instruction.hint": (
        "Di qué debe figurar aquí y qué no. Una instrucción cambiada vale a partir de la "
        "próxima escritura; por sí sola no inicia nada."
    ),
    "admin.ui.editor.snippet.update": "Reescribir cuando haya documentos nuevos",
    "admin.ui.editor.snippet.update.hint": (
        "Desactivado: el fragmento se queda como se escribió la primera vez."
    ),
    "admin.ui.editor.field.caption": "Rótulo",
    "admin.ui.editor.field.type": "Tipo",
    "admin.ui.editor.field.list": "Lista de valores",
    "admin.ui.editor.field.new_list": "Lista de valores nueva",
    "admin.ui.editor.field.header": "También en la cabecera del expediente",
    "admin.ui.editor.field.header.hint": (
        "Para ordenar y filtrar las listas por él, añade el campo también en «{{columns}}»."
    ),
    "admin.ui.editor.field.name": "Nombre técnico",
    "admin.ui.editor.field.name.hint": (
        "Así se llama el campo en el archivo. Con otro nombre es un campo nuevo."
    ),
    "admin.ui.editor.field.instruction.hint": "Solo hace falta si el rótulo no basta.",
    "admin.ui.editor.type.text": "Texto",
    "admin.ui.editor.type.texts": "Varios textos",
    "admin.ui.editor.type.date": "Fecha",
    "admin.ui.editor.type.period": "Período",
    "admin.ui.editor.type.value": "Un término de una lista",
    "admin.ui.editor.type.values": "Varios términos de una lista",
    "admin.ui.editor.type.case": "Otro expediente",
    "admin.ui.editor.type.entries": "Tabla",
    "admin.ui.editor.type.none": "Sin tipo",
    "admin.ui.editor.find.title": "Qué se puede encontrar con seguridad",
    "admin.ui.editor.find.firm": (
        "Se encuentra con seguridad: aquí solo hay términos o formas fijas."
    ),
    "admin.ui.editor.find.free": "Texto libre: encontrarlo depende de cómo esté redactado.",
    "admin.ui.editor.find.table": "Una tabla: depende de sus subcampos.",
    "admin.ui.editor.find.certain": "Se encuentra con seguridad: {{names}}",
    "admin.ui.editor.find.wording": "Solo por la redacción: {{names}}",
    "admin.ui.editor.find.nothing": "nada",
    "admin.ui.editor.find.many": (
        "Este fragmento tiene {{n}} campos. A partir de unos cinco suele ser mejor dividirlo: "
        "la IA responde con más precisión y cambia menos al reescribirlo."
    ),
    "admin.ui.editor.stored.title": "Así queda en el archivo",
    "admin.ui.editor.lists.name": "Nombre de la lista",
    "admin.ui.editor.lists.terms": "{{n}} términos",
    "admin.ui.editor.lists.allowed": "Términos permitidos",
    "admin.ui.editor.lists.per_line": "Un término por línea.",
    "admin.ui.editor.lists.shared": (
        "Un término por línea. {{n}} campos usan esta lista; el cambio vale para todos."
    ),
    "admin.ui.editor.lists.used": "La usan: {{names}}. Por eso no se puede quitar.",
    "admin.ui.editor.lists.unused": "Ningún campo usa esta lista.",
    "admin.ui.editor.pattern.postal_code": "Código postal con localidad",
    "admin.ui.editor.pattern.postal_code.why": (
        "Donde hay un código postal con localidad suele haber una dirección, es decir, una posible "
        "parte."
    ),
    "admin.ui.editor.pattern.postal_code.note": (
        "Solo se puede ajustar el patrón del código postal. El programa busca siempre también "
        "la localidad que sigue."
    ),
    "admin.ui.editor.pattern.address": "Dirección de correo",
    "admin.ui.editor.pattern.fixed": "Este patrón es fijo en el programa y aquí solo se muestra.",
    "admin.ui.editor.pattern.date": "Patrón de fecha {{n}}",
    "admin.ui.editor.pattern.date.like": "Como «{{text}}»",
    "admin.ui.editor.pattern.date.examples": "3 de mayo de 2025\n13/05/2025\n13-05-2025",
    "admin.ui.editor.pattern.dates": "Fecha",
    "admin.ui.editor.pattern.dates.note": (
        "Así reconoce el programa las fechas en el texto. Una fecha como 2025-05-03 la encuentra "
        "siempre; todas las demás formas están aquí. En los datos de cada documento solo "
        "entran las citas cuya fecha se ha encontrado. En «IA a partir de los documentos» y en la "
        "cabecera del expediente, el programa no lo comprueba."
    ),
    "admin.ui.editor.pattern.for_dates": "para citas",
    "admin.ui.editor.pattern.for_parties": "para partes",
    "admin.ui.editor.pattern.whole": "Así busca el programa",
    "admin.ui.editor.pattern.try": "Probarlo con un texto",
    "admin.ui.editor.pattern.hits": "Coincidencias: {{n}}",
    "admin.ui.editor.pattern.read": "El programa lee «{{text}}» como {{date}}.",
    "admin.ui.editor.pattern.dropped": "«{{text}}» no es una fecha para el programa.",
    "admin.ui.editor.pattern.years": (
        "Como fecha solo cuentan los días que existen, de los años {{first}} a {{last}}."
    ),
    "admin.ui.editor.pattern.unread": "No se ha podido comprobar qué fechas lee el programa.",
    "admin.ui.editor.pattern.empty": "Sin patrón no se busca.",
    "admin.ui.editor.pattern.untranslatable": (
        "Este patrón no se puede probar en el navegador. O bien está incompleto, o bien "
        "contiene algo que solo entiende el programa. Al guardar se ve si es válido."
    ),
    "admin.ui.editor.pattern.sample": (
        "Ejemplo S.L., Calle Muestra 12, 28001 Madrid\n"
        "Correo: info@example.com\n"
        "Carta del 03/05/2025, reunión el 7 de junio de 2025"
    ),
    "admin.ui.editor.refill.button": "Volver a rellenar en todos los expedientes terminados",
    "admin.ui.editor.refill.note": (
        "La IA vuelve a escribir entonces esta parte en todos los expedientes terminados. Eso "
        "consume cuota. Hasta que le toque, allí se queda el texto anterior."
    ),
    "admin.ui.editor.refill.facts": (
        "Al hacerlo, vuelve a escribir todos los fragmentos con el origen «{{source}}», no solo "
        "este."
    ),
    "admin.ui.editor.refill.open": (
        "Anotado: después de guardar, esta parte se vuelve a rellenar en todos los expedientes "
        "terminados."
    ),
    "admin.ui.editor.refill.back": "No volver a rellenar",
    "admin.ui.editor.refill.ordered": "Último encargo: {{time}}",
    "admin.ui.editor.effect.new_snippet": (
        "Fragmento nuevo: después de guardar, la IA lo rellena en todos los expedientes "
        "terminados. Eso consume cuota."
    ),
    "admin.ui.editor.effect.new_snippet_facts": (
        "Fragmento nuevo: después de guardar, la IA vuelve a escribir en todos los expedientes "
        "terminados todas las partes hechas a partir de los datos, no solo esta. Eso consume "
        "cuota."
    ),
    "admin.ui.editor.effect.parties": (
        "Las entradas ya existentes de la lista de partes se quedan como están. El cambio vale "
        "para las partes que se encuentren a partir de ahora."
    ),
    "admin.ui.editor.flaw.no_section": "La página del proyecto no tiene ninguna sección.",
    "admin.ui.editor.flaw.no_links": (
        "Ninguna sección muestra los enlaces a notas, índice de documentos y partes. Actívalos en "
        "una sección."
    ),
    "admin.ui.editor.flaw.many_links": (
        "Varias secciones muestran los enlaces a notas, índice de documentos y partes. Solo puede "
        "haber una."
    ),
    "admin.ui.editor.flaw.no_title": "Falta el título.",
    "admin.ui.editor.flaw.no_source": "No se ha elegido de dónde viene el contenido.",
    "admin.ui.editor.flaw.no_snippet": "La sección necesita al menos un fragmento.",
    "admin.ui.editor.flaw.no_text": "Falta el texto fijo.",
    "admin.ui.editor.flaw.no_block": "No se ha elegido ningún bloque del programa.",
    "admin.ui.editor.flaw.block_twice": "Este bloque del programa ya está en otra sección.",
    "admin.ui.editor.flaw.no_instruction": "Falta la instrucción a la IA.",
    "admin.ui.editor.flaw.no_fields": "Hace falta al menos un campo.",
    "admin.ui.editor.flaw.no_name": "Falta el nombre.",
    "admin.ui.editor.flaw.name_twice": "El nombre «{{name}}» ya existe aquí.",
    "admin.ui.editor.flaw.header_twice": "«{{name}}» ya está en la cabecera del expediente.",
    "admin.ui.editor.flaw.program_name": (
        "El propio programa usa el nombre «{{name}}» en la cabecera del expediente. Un campo tuyo "
        "que se llame así nunca aparece allí. Dale otro nombre técnico."
    ),
    "admin.ui.editor.flaw.no_type": "Este tipo no es posible aquí.",
    "admin.ui.editor.flaw.no_subfields": "La tabla necesita al menos un subcampo.",
    "admin.ui.editor.flaw.no_list": "No se ha elegido ninguna lista de valores existente.",
    "admin.ui.editor.flaw.no_terms": "La lista de valores aún no tiene términos.",
    "admin.ui.editor.flaw.columns": (
        "Estas columnas se quedan vacías porque ningún campo de la cabecera tiene este nombre "
        "técnico: {{names}}. Nombres posibles: {{possible}}."
    ),
    "admin.ui.editor.flaw.part_letters": (
        "Solo se permiten letras sin tilde, cifras, guiones y guiones bajos."
    ),
    "admin.ui.editor.flaw.part_taken": (
        "El nombre de archivo «{{name}}» ya existe o lo usa el programa."
    ),
    "admin.ui.editor.move.to": "Mover a",
    "admin.ui.editor.move.button": "Mover",
    "admin.ui.editor.move.name_there": "«{{name}}» ya existe allí.",
    "admin.ui.editor.move.not_in_header": (
        "«{{name}}» no cabe en la cabecera del expediente: allí solo se admiten texto, fecha y "
        "un único término."
    ),
    "admin.ui.editor.said.added": "Entrada añadida.",
    "admin.ui.editor.said.columns": "Estas columnas de las listas se quedan vacías: {{names}}.",
    "admin.ui.editor.said.copied": "La estructura se ha copiado.",
    "admin.ui.editor.said.not_copied": "El navegador no ha permitido copiar.",
    "admin.ui.editor.said.moved": "«{{name}}» movido.",
    "admin.ui.editor.said.moved_field": (
        "«{{name}}» movido. Después de guardar, la IA vuelve a escribir la parte del nuevo lugar "
        "en todos los expedientes terminados; eso consume cuota. Del antiguo lugar el campo "
        "desaparece sin IA."
    ),
    "admin.ui.editor.said.moved_kept": (
        "«{{name}}» movido. En los expedientes terminados el contenido desaparece de su antiguo "
        "lugar en cuanto la IA vuelva a revisar la lista de partes de ese expediente. Se queda en "
        "el archivo."
    ),
    "admin.ui.editor.said.removed": "«{{name}}» quitado.",
    "admin.ui.editor.said.removed_field": (
        "«{{name}}» quitado. En los expedientes terminados desaparece de la página sin IA. El "
        "contenido se queda en el archivo hasta que la IA vuelva a escribir esta parte."
    ),
    "admin.ui.editor.said.removed_kept": (
        "«{{name}}» quitado. En los expedientes terminados desaparece de la página, pero el "
        "contenido se queda en el archivo."
    ),
    "admin.ui.editor.said.removed_party": (
        "«{{name}}» quitado. En los expedientes terminados desaparece en cuanto la IA vuelva a "
        "revisar la lista de partes de ese expediente. El contenido se queda en el archivo."
    ),
    "admin.ui.editor.said.snippet": "Fragmento «{{name}}» añadido.",
    "admin.ui.editor.said.snippet_renamed": (
        "Fragmento «{{name}}» añadido. Como había nombres ya ocupados, son nuevos: {{names}}"
    ),
    "admin.ui.editor.said.template": "Estructura «{{name}}» aplicada.",
    "admin.ui.editor.said.undone": "Se ha deshecho el último paso.",
    "admin.ui.editor.said.refill": "«{{name}}» queda anotado para volver a rellenarlo.",
    "admin.ui.editor.said.refill_back": (
        "Se ha retirado el encargo de volver a rellenar «{{name}}»."
    ),
    "admin.ui.editor.said.reset": "«{{name}}» vuelve a tener el valor por defecto.",
    "admin.ui.editor.guide.title": "Un fragmento nuevo en cinco pasos",
    "admin.ui.editor.guide.template": "O usa uno ya preparado:",
    "admin.ui.editor.guide.question": "1. ¿Qué pregunta debe responder el expediente?",
    "admin.ui.editor.guide.question.hint": (
        "Es solo una nota para ti, no se guarda. Por ejemplo: ¿qué métodos se usaron?"
    ),
    "admin.ui.editor.guide.topic": "2. ¿Cómo se llama el tema?",
    "admin.ui.editor.guide.topic.hint": "Una o dos palabras. De ahí sale el nombre de archivo.",
    "admin.ui.editor.guide.ask": "3. ¿Qué debe buscar la IA?",
    "admin.ui.editor.guide.ask.hint": (
        "Escríbelo como para un compañero nuevo, también lo que no debe incluirse."
    ),
    "admin.ui.editor.guide.fields": "4. ¿Qué datos lleva?",
    "admin.ui.editor.guide.field": "Rótulo del campo {{n}}",
    "admin.ui.editor.guide.rule": "Regla para la IA (opcional)",
    "admin.ui.editor.guide.rule.hint": "Por ejemplo: solo lo que se hizo de verdad.",
    "admin.ui.editor.guide.remove": "Omitir el campo {{n}}",
    "admin.ui.editor.guide.place": "5. ¿Bajo qué título va?",
    "admin.ui.editor.guide.new_section": "Una sección nueva propia",
    "admin.ui.editor.guide.create": "Añadir fragmento",
    "admin.ui.editor.guide.cancel": "Cancelar",
    "admin.ui.editor.guide.waiting": "Has empezado un fragmento nuevo, pero aún no está añadido.",
    "admin.ui.editor.guide.no_topic": "Paso 2: falta el tema.",
    "admin.ui.editor.guide.no_ask": "Paso 3: falta la instrucción a la IA.",
    "admin.ui.editor.guide.no_caption": "Paso 4: un campo no tiene rótulo.",
    "admin.ui.editor.guide.same_caption": "Paso 4: dos campos tienen el mismo rótulo.",
    "admin.ui.editor.guide.no_terms": "Paso 4: una lista de valores nueva aún no tiene términos.",
    "admin.ui.editor.template.choice": "Plantilla",
    "admin.ui.editor.template.whole": "Usar toda la estructura",
    "admin.ui.editor.template.snippet": "Usar el fragmento «{{name}}»",
    "admin.ui.editor.template.ask": "¿Usar la estructura «{{name}}»?",
    "admin.ui.editor.template.replaces": (
        "Esto sustituye todas las secciones, los campos de cabecera y las listas de valores. La"
        " lista de partes y sus listas de valores se conservan. Las palabras clave de la plantilla"
        " se añaden a las tuyas. Tu texto en «Qué contradicciones se muestran» se conserva; solo si"
        " está vacío se pone el de la plantilla."
    ),
    "admin.ui.editor.template.dossiers": (
        "Si ya hay expedientes terminados, después de guardar la IA escribe en cada uno todos los "
        "fragmentos nuevos y todos los que tienen un campo nuevo. Si hay campos de cabecera "
        "nuevos, vuelve a escribir también la cabecera. Eso puede consumir mucha cuota."
    ),
    "admin.ui.editor.template.columns": (
        "Estas columnas de las listas pierden su campo de cabecera: {{names}}"
    ),
    "admin.ui.editor.template.unsaved": (
        "Con esto aún no se guarda nada. Después puedes deshacer el paso."
    ),
}
