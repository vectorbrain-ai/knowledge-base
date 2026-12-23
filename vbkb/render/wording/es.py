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
    "fault.connector": "El conector de la IA notifica un fallo",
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
    "alert.reminder": "El fallo persiste.",
    "alert.text.precheck": (
        "Desde {time} el equipo de escaneo no puede acceder a {affected}:\n{reason}\n\nMientras "
        "tanto no ingiere nada y reintenta cada pocos minutos; en cuanto todo vuelva a estar "
        "accesible, continúa por sí mismo. Revisa la unidad, la red o el servidor."
    ),
    "alert.text.logout": (
        "La IA del equipo de escaneo tiene la sesión cerrada desde {time} ({reason}). Hasta que se "
        "vuelva a iniciar sesión, no se crean páginas de caso ni palabras clave; la importación y "
        "el escaneo profundo siguen funcionando. El administrador puede iniciar sesión de nuevo en "
        "el equipo de escaneo."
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
        "sí sola; las peticiones del personal, la importación y el escaneo profundo siguen "
        "funcionando. Haz que alguien revise el equipo de escaneo."
    ),
    "alert.text.connector": "Desde {time} el conector de la IA notifica un fallo:\n{reason}",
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
    "start_check.ledger_unreadable": "libro de registro ilegible",
    # --- Overall check (`vbkb check`): missing secret, foreign check failed ---------------------
    "secret.missing": (
        "Falta el secreto {name} en el archivo de secretos {file} ({for_what}) — añade allí la "
        "línea `{name}=…`."
    ),
    "secret.missing_without_file": (
        "Falta el secreto {name} ({for_what}): no hay ningún archivo de secretos indicado en la "
        "configuración ({setting})."
    ),
    "secret.for_what_alert": "envío de alertas de fallo",
    "check.connector_not_possible": "Conector de IA {name}: comprobación no posible ({reason})",
    "check.addon_not_possible": "Complemento {name}: comprobación no posible ({reason})",
    "check.required_missing": "Falta un valor obligatorio: {name}",
    "check.path_incomplete": (
        "{name} no es una ruta completa: «{text}» — indícala con unidad o raíz"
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
    "reader.attachment_without_name": "Adjunto",
    "series.remark.without_text": "muestra sin texto",
    "series.remark.partial": "muestra solo parcialmente con texto",
    "series.remark.outlier": "probablemente mal ubicado",
    "quote_search.ref": "procede de {predecessor} — notas allí",
    "quote_search.hint": "según la búsqueda de ofertas, de uno de: {entries}",
    "quote_search.back_ref": "encargado como {successor}",
    # --- Notice board: deep scan --------------------------------------------------------------
    "deep_scan.title_requested": "Escaneo profundo {number} solicitado · en espera",
    "deep_scan.title_running": "Escaneo profundo {number} en curso · desde {time}",
    "deep_scan.title_finished": "Escaneo profundo {number} terminado",
    "deep_scan.title_not_possible": "Escaneo profundo {number} no posible",
    "deep_scan.text_requested": "El equipo de escaneo importará todo en los próximos minutos.",
    "deep_scan.text_running": "Esto tarda unos minutos.",
    "deep_scan.finished_count": "{count} documentos importados.",
    "deep_scan.finished_already_complete": "El caso ya estaba completamente importado.",
    "deep_scan.disabled": (
        "El escaneo profundo está desactivado en el equipo de escaneo. Consulta al administrador "
        "in situ."
    ),
    # --- Deep scan sheet (analysis in the dossier) --------------------------------------------
    "deep_scan.title": "Escaneo profundo – {name} ({dossier})",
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
    "deep_scan.once_more_hint": "Dile a tu IA «vuelve a intentarlo para el proyecto {number}».",
    # --- Archives: warnings in the table of contents ------------------------------------------
    "archives.encrypted": "{count} archivo(s) cifrado(s), no leído(s)",
    "archives.links": "{count} enlace(s) en el archivo comprimido, no leído(s)",
    "archives.not_readable": "Archivo comprimido ilegible ({reason})",
    # --- Notice board: shared by deep scan and dossier ----------------------------------------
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
        "Expediente {number} · en espera, IA del equipo de escaneo sin sesión (fallo)"
    ),
    "dossier.title_ai_disabled": "Expediente {number} · en espera, IA desactivada (fallo)",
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
    "dossier.disabled": (
        "La preparación de expedientes está desactivada en el equipo de escaneo. Consulta al "
        "administrador in situ."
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
    # --- Page "General": full text state per free folder --------------------------------------
    "full_text.finished": "hecho",
    "full_text.pending": "pendiente ({count})",
    "full_text.disabled": "desactivado",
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
    "web.activity.deep_scan_requested": "Escaneo profundo solicitado",
    "web.activity.deep_scan_executed": "Escaneo profundo hecho",
    "web.activity.figure_new": "casos nuevos",
    "web.activity.figure_supplement": "casos actualizados",
    "web.activity.figure_deep_scan": "escaneos profundos",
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
    "web.start_page.faults": "Fallos",
    "web.start_page.cases": "{count} casos · con búsqueda",
    "web.start_page.a_case": "1 caso · con búsqueda",
    "web.start_page.was_read": "{was_read} de {overall} carpetas leídas",
    "web.start_page.locked_a": "1 carpeta bloqueada",
    "web.start_page.locked_more": "{count} carpetas bloqueadas",
    "web.list.num": "N.º",
    "web.list.name": "Nombre",
    "web.list.documents": "N.º docs.",
    "web.list.incorporated": "Importado hasta",
    "web.list.search": "Buscar {fields} …",
    "web.list.search_and": " o ",
    "web.activity.nothing": "No hubo trabajo en este periodo.",
    "web.general.title": "General",
    "web.general.name": "Nombre",
    "web.general.documents": "Documentos",
    "web.general.full_text": "Texto completo",
    "web.general.state": "Situación a",
    "web.general.not_readable": "Ilegibles ({count})",
    "web.general.once_more": "Dile a tu IA «vuelve a intentarlo para el proyecto {name}»",
    "web.dossier.reiter_parties": "Partes",
    "web.dossier.incorporated_until": "importado hasta {date}",
    "web.dossier.still_not": "Documentos desde {date} aún no importados",
    "web.dossier.without_keywords": "aún sin palabras clave",
    "web.dossier.none_directory": (
        "Este caso aún no tiene índice de palabras clave. Lo crea el escaneo profundo — solícitalo "
        "al abrir el caso en tu IA."
    ),
    "web.dossier.nachzuegler_a": (
        "1 documento aún no está en el índice de palabras clave. Solicita un nuevo escaneo "
        "profundo al abrir el caso en tu IA."
    ),
    "web.dossier.nachzuegler_more": (
        "{count} documentos aún no están en el índice de palabras clave. Solicita un nuevo "
        "escaneo profundo al abrir el caso en tu IA."
    ),
    "web.index_ref": "[[INDEX|Resumen del proyecto (INDEX)]]",
    # --- Project page `_Project.md`: status, placeholders, boxes ------------------------------
    "case_page.status": "Estado",
    "case_page.skeleton": "Aún sin preparar — el equipo de escaneo rellena este expediente.",
    "case_page.still_not_captured": "aún sin registrar",
    "case_page.excluded": "Caso excluido ({date})",
    "case_page.excluded_text": (
        "La carpeta ya no se lee. Esta página, las partes y las notas se conservan."
    ),
    "case_page.box.missing": "Falta",
    "case_page.box.missing_entry": "falta: {entry}",
    "case_page.box.uncertain": "Incierto",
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
    "heartbeat.quote_search": "Búsqueda de citas",
    "heartbeat.folder_directory": "Directorio de carpetas",
    # --- Reconcile: end (output on the scan computer) -----------------------------------------
    "reconcile.notice.failed": "Conciliación fallida: {reason}",
    "reconcile.notice.finished": (
        "Conciliación hecha: {hits} coincidencias, {new} nuevas — {location}"
    ),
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
    "ai_report.fault": "Fallo {trigger}: {text}",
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
    "ai_report.legacy": "Fondo existente: {filled} cargados, {open} abiertos; {forecast}",
    "ai_report.abandoned": "Expedientes abandonados:",
    "ai_report.abandoned_none": "Expedientes abandonados: ninguno",
    "ai_report.forecast.nothing_open": "nada abierto",
    "ai_report.forecast.paused": "en pausa (ai.legacy_prepare está desactivado)",
    "ai_report.forecast.unknown": (
        "terminado en aprox.: no se puede estimar (sin carga inicial en {days} días)"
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
    "ai.category.legacy": "Fondo existente",
    "ai.step.initial_fill": "Carga inicial",
    "ai.step.update": "Actualización",
    "ai.step.refill": "Recarga",
    "ai.step.key_facts": "Datos clave",
    "ai.step.documents": "Palabras clave y datos",
    "ai.step.parties": "Partes",
    "ai.step.calibration": "Calibración",
    "ai.forecast_nothing": "nada abierto",
    "ai.forecast_unknown": (
        "terminado en aprox.: no se puede estimar (sin carga inicial en {days} días)"
    ),
    "ai.forecast_day": "terminado en aprox. 1 día",
    "ai.forecast_days": "terminado en aprox. {days} días",
    # --- AI: page "AI quota" (core part) and its card on the start page -----------------------
    "web.ai.title": "Cuota de IA",
    "web.ai.manifest": "Nivel, trabajo actual, lo que espera, fondo existente",
    "web.ai.subline": "Lo que usa la IA del equipo de escaneo y lo que viene después",
    "web.ai.condition_ok": "El proceso de IA está en marcha.",
    "web.ai.condition_running_not": "El proceso de IA no está en marcha — no se prepara nada.",
    "web.ai.without_connector": "IA desactivada: no hay conector de IA configurado (ai.connector).",
    "web.ai.running": "En curso ahora",
    "web.ai.running_none": "Ahora mismo no hay ninguna sesión de IA en curso.",
    "web.ai.session": "{dossier} · {category} · {type}",
    "web.ai.since": "desde {time}",
    "web.ai.naechstes": "Siguiente",
    "web.ai.requests": "Peticiones",
    "web.ai.open": "{count} abiertas",
    "web.ai.size": "{kb} KB",
    "web.ai.wait": "en espera: {reason}",
    "web.ai.wait_until": "en espera hasta {time}: {reason}",
    "web.ai.maintenance": "Mantenimiento",
    "web.ai.parties": "{count} partes pendientes de actualizar",
    "web.ai.initial_fill_wait": "Fondo existente en espera: {reason}",
    "web.ai.initial_fill_wait_until": "Fondo existente en espera hasta {time}: {reason}",
    "web.ai.legacy": "Fondo existente",
    "web.ai.legacy_rests": (
        "Los casos en reposo que nunca se han preparado siguen en reposo; no se preparan por sí "
        "solos (ai.legacy_prepare está desactivado)."
    ),
    "web.ai.legacy_state": "{filled} cargados, {open} abiertos; {forecast}",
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
        "datos de ese documento o nota. Solicita una vez un nuevo escaneo profundo. Si después "
        "vuelve a aparecer esta línea, informa al administrador."
    ),
    "side_sheets.errors.many": (
        "Sin evaluar: {count} documentos o notas. La evaluación de este caso falló dos veces "
        "({at:%Y-%m-%d}, {reason}) y por eso está en pausa. Faltan las palabras clave y los "
        "datos de esos documentos o notas. Solicita una vez un nuevo escaneo profundo. Si después "
        "vuelve a aparecer esta línea, informa al administrador."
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
    "parties.contradictions": "Contradicciones",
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
        "Una persona del personal indica si la carpeta fue eliminada o movida. Entonces la IA del "
        "equipo de escaneo vincula in situ el expediente a la nueva carpeta o, previa consulta, lo "
        "da de baja."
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
        "Una persona del personal renombra la carpeta en el servidor para que empiece por el "
        "número del caso; entonces se recoge en la próxima importación. Si se pide, la IA indica "
        "la grafía correcta."
    ),
    "reconcile.fix.number_multiple": (
        "Una persona del personal comprueba si las carpetas pertenecen realmente al mismo caso y "
        "las fusiona o da a una el número correcto. Si se pide, la IA muestra qué hay en las "
        "carpetas."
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
        "La IA del equipo de escaneo comprueba in situ si la carpeta está bloqueada o retirada y, "
        "previa consulta, saca el contenido de la memoria. Si la carpeta se bloqueó por error, se "
        "levanta el bloqueo en su lugar."
    ),
    # --- Nightly reconcile: report ------------------------------------------------------------
    "reconcile.report.title": "Conciliación {date}",
    "reconcile.report.begin": "Inicio: {time}",
    "reconcile.report.end": "Fin: {time}",
    "reconcile.report.duration_server": "Duración carpetas del servidor: {seconds} s",
    "reconcile.report.duration_dossiers": "Duración expedientes: {seconds} s",
    "reconcile.report.folder": "Carpetas: {count}",
    "reconcile.report.dossiers": "Expedientes: {count}",
    "reconcile.report.dossier_selection": "Expedientes: {count} de {all} (selección)",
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
    "web.night_run.dossier_selection": "Expedientes: {count} de {all} (selección)",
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
    "cli.check.help": (
        "Comprobar configuración, complementos, conector de IA, programas y ubicaciones; no cambia "
        "nada."
    ),
    "cli.set.help": (
        'Fijar un valor de la configuración: <clave> <valor> --reason "…"; después comprobar.'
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
    "cli.severity.fault": "Fallo",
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
        "los campos de las listas de objetos y después cada módulo adicional. Generado por "
        "`vbkb config-reference` a partir del programa; no lo edites a mano. En la configuración "
        "de una empresa solo va lo que difiere del valor por defecto. Pon un valor con "
        '`vbkb set <key> <value> --reason "…"` y muéstralo con `vbkb value <key>`. Lo mismo en '
        "JSON: `vbkb/config/config_reference.json` (Linux: `config_reference_linux.json`) y "
        "`config_reference.json` en la carpeta de cada módulo adicional."
    ),
    "config_reference.overview.core": "Núcleo",
    "config_reference.overview.parts": "Campos de las listas de objetos",
    "config_reference.overview.addon": "Módulo adicional `{name}`",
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
        "cada ejecución en cuanto cambia la personalización. Nombra los módulos adicionales "
        "activados y cada ajuste que difiere de su valor por defecto; todos los demás están en "
        "su valor por defecto (ver Configuración). Algunos valores, por ejemplo las carpetas "
        "excluidas y los datos de remitente y de acceso, están solo en el equipo de escaneo y "
        "aquí aparecen únicamente como definidos, sin su valor."
    ),
    "config_reference.customization.addons": "Módulos adicionales activados",
    "config_reference.customization.no_addons": "Ninguno.",
    "config_reference.customization.settings": "Distinto del valor por defecto",
    "config_reference.customization.no_settings": (
        "Ninguno: todos los ajustes están en su valor por defecto."
    ),
    "config_reference.customization.value": "Valor",
    "config_reference.customization.not_shown": "definido, valor no mostrado",
    # --- Settings: explanations (config reference) --------------------------------------------
    "config.language": (
        "Idioma de todo lo que se muestra (páginas, correos, comandos); un idioma por instalación."
    ),
    "config.company.name": (
        "Nombre de tu propia empresa en páginas y tareas de IA, para que la IA no confunda tu "
        "propio membrete con el del cliente."
    ),
    "config.company.page_title": (
        "Título de la página de inicio en la carpeta web. Vacío = el texto del idioma configurado."
    ),
    "config.company.tag": (
        "Va en primer lugar entre las etiquetas de todos los archivos generados; también es el "
        "prefijo de los nombres de las skills de la empresa."
    ),
    "config.machine.memory": (
        "Raíz de la memoria de la empresa (expedientes, páginas web, buzón); obligatorio."
    ),
    "config.machine.volumes": (
        "Para cada tipo de caso, la ruta de su origen en este equipo; solo el tipo de las carpetas "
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
        "Programa para abrir archivos comprimidos (libarchive: `tar.exe` en Windows, `bsdtar` en "
        "Linux)."
    ),
    "config.machine.worker": "Lectores en paralelo al importar; 0 = todos los núcleos.",
    "config.machine.worker_depth": (
        "Lectores en paralelo en el escaneo profundo; 0 = igual que al importar."
    ),
    "config.storage.sources": (
        "Un origen por tipo de caso con su regla de nombres; sin origen no se registra nada."
    ),
    "config.storage.blocklist": (
        "Carpetas que nunca se importan; solo una persona puede añadir entradas."
    ),
    "config.times.quiet_window_start": (
        "Hora (0–23) a partir de la cual se trabaja por la noche. En el modo de ahorro de energía "
        "(los siete días son días de descanso), sin horario propio para el fondo existente estas "
        "horas determinan también las activaciones nocturnas. Después de cambiarla, vuelve a "
        "ejecutar la instalación; si no, el equipo se despierta según el plan anterior."
    ),
    "config.times.quiet_window_end": (
        "Hora (0–23) hasta la cual se trabaja por la noche; igual que el inicio = sin ventana "
        "nocturna, solo días de descanso y festivos. En el modo de ahorro de energía (los siete "
        "días son días de descanso), sin horario propio para el fondo existente estas horas "
        "determinan también las activaciones nocturnas. Después de cambiarla, vuelve a ejecutar "
        "la instalación; si no, el equipo se despierta según el plan anterior."
    ),
    "config.times.rest_days": (
        "Días de la semana que son ventana de reposo todo el día (0 = lunes … 6 = domingo); los "
        "siete = modo de ahorro de energía. Después de cambiarlo, vuelve a ejecutar la "
        "instalación; si no, el equipo no se despierta o se despierta según el plan anterior."
    ),
    "config.times.holiday": (
        "Días (AAAA-MM-DD) que son ventana de reposo todo el día, como los días de descanso."
    ),
    "config.times.legacy_window_start": (
        "Hora (0–23) a partir de la cual la IA prepara el fondo existente; igual que el fin = sin "
        "horario propio, se aplica la ventana de reposo con sus días de descanso. En el modo de "
        "ahorro de energía (los siete días son días de descanso), las horas de un horario propio "
        "determinan también las activaciones nocturnas. Después de cambiarla, vuelve a ejecutar "
        "la instalación; si no, el equipo se despierta según el plan anterior."
    ),
    "config.times.legacy_window_end": (
        "Hora (0–23) hasta la cual la IA prepara el fondo existente; igual que el inicio = sin "
        "horario propio, se aplica la ventana de reposo con sus días de descanso. En el modo de "
        "ahorro de energía (los siete días son días de descanso), las horas de un horario propio "
        "determinan también las activaciones nocturnas. Después de cambiarla, vuelve a ejecutar "
        "la instalación; si no, el equipo se despierta según el plan anterior."
    ),
    "config.times.legacy_rest_days": (
        "Días libres (0 = lunes … 6 = domingo). Si el fondo existente tiene horario propio "
        "(`times.legacy_window_start` distinto de `times.legacy_window_end`), la IA lo prepara "
        "todo el día en estos días y en los festivos; los siete = las 24 horas. En el modo de "
        "ahorro de energía, también sin horario propio, el equipo se despierta estos días de la "
        "semana, no los festivos, con el intervalo `times.wake_free_day_every_h`; en ese modo, "
        "después de cambiarlos, vuelve a ejecutar la instalación; si no, el equipo se despierta "
        "según el plan anterior."
    ),
    "config.times.tick_s": (
        "Segundos entre dos rondas del servicio, también en el modo de ahorro de energía; también "
        "el ciclo de la señal de vida (válida durante 3 ciclos, alarma de caída tras 6 ciclos). "
        "Los daemons de los complementos arrancan a su propio intervalo `times.daemon_s`."
    ),
    "config.times.daemon_stuck_min": (
        "Minutos máximos que un daemon de complemento puede funcionar de una vez; si mantiene su "
        "bloqueo más tiempo, está atascado y el equipo de escaneo avisa de un fallo."
    ),
    "config.times.daemon_s": (
        "Segundos entre dos arranques de los daemons de los complementos (por ejemplo, la "
        "recogida de preguntas); se aplica siempre, independientemente del intervalo entre rondas "
        "(`times.tick_s`)."
    ),
    "config.times.wake_every_h": (
        "En los días laborables, despierta el equipo cada tantas horas dentro de la ventana de "
        "activación; 0 = no despertarlo nunca entonces. Son laborables todos los días salvo los "
        "libres (`times.legacy_rest_days`). Solo se aplica en el modo de ahorro de energía (los "
        "siete días son días de descanso). Después de cambiarlo, vuelve a ejecutar la instalación; "
        "si no, el equipo se despierta según el plan anterior."
    ),
    "config.times.wake_free_day_every_h": (
        "En los días libres (`times.legacy_rest_days`), despierta el equipo cada tantas horas "
        "dentro de la ventana de activación; 0 = no despertarlo nunca entonces. Los festivos no "
        "cuentan como días libres para despertarlo. Solo se aplica en el modo de ahorro de energía "
        "(los siete días son días de descanso). Después de cambiarlo, vuelve a ejecutar la "
        "instalación; si no, el equipo se despierta según el plan anterior."
    ),
    "config.times.wake_night_every_h": (
        "Por la noche, despierta el equipo cada tantas horas, todos los días; 0 = no despertarlo "
        "nunca por la noche. La noche es el horario propio del fondo existente "
        "(`times.legacy_window_start` a `times.legacy_window_end`) y, sin horario propio, la "
        "ventana de reposo; se cuenta desde el inicio. Solo se aplica en el modo de ahorro de "
        "energía (los siete días son días de descanso). Después de cambiarlo, o de cambiar esas "
        "horas, vuelve a ejecutar la instalación; si no, el equipo se despierta según el plan "
        "anterior."
    ),
    "config.times.wake_window_start": (
        "Hora de la primera activación en la ventana de activación, en días laborables y libres. "
        "Solo se aplica en el modo de ahorro de energía (los siete días son días de descanso). "
        "Después de cambiarla, vuelve a ejecutar la instalación; si no, el equipo se despierta "
        "según el plan anterior."
    ),
    "config.times.wake_window_end": (
        "Hora antes de la cual se produce la última activación en la ventana de activación; igual "
        "que el inicio = las 24 horas. Si la ventana de activación pasa de medianoche, las horas "
        "posteriores cuentan para el día del inicio. Solo se aplica en el modo de ahorro de "
        "energía (los siete días son días de descanso). Después de cambiarla, vuelve a ejecutar "
        "la instalación; si no, el equipo se despierta según el plan anterior."
    ),
    "config.times.afterglow_min": (
        "Minutos que el equipo sigue despierto después de que termine un intento de un "
        "complemento, por ejemplo para preguntas de seguimiento. Solo se aplica en el modo de "
        "ahorro de energía (los siete días son días de descanso); en Linux, también en "
        "funcionamiento continuo."
    ),
    "config.times.active_days": (
        "Los casos con algún cambio dentro de estos días cuentan como activos."
    ),
    "config.times.overview_days": (
        "Período del registro de actividad en la página de inicio, en días."
    ),
    "config.times.incident_days": (
        "Durante estos días, las incidencias resueltas siguen en verde en la página de inicio."
    ),
    "config.reconcile.report_keep": (
        "Se conservan tantos de los informes de conciliación más recientes; los más antiguos se "
        "borran."
    ),
    "config.reconcile.old_starting_at_days": (
        "Los hallazgos de conciliación con tantos días de antigüedad se muestran plegados en la "
        "página de inicio."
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
        "Nombre del conector de IA entre los complementos; vacío = IA desactivada."
    ),
    "config.ai.quota": (
        "Nombre de la calculadora de cuota entre los complementos, que decide cuándo puede "
        "arrancar la IA; por defecto budget = un límite en dólares por día y mes."
    ),
    "config.ai.legacy_prepare": (
        "Preparar por sí solo los casos en reposo que nunca se han preparado."
    ),
    "config.ai.deadline_s": "Límite de tiempo por sesión de IA, en segundos.",
    "config.ai.core_document_max_kb": (
        "Tamaño de los extractos de documentos clave por sesión, en KB."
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
        "Minutos tras los cuales se vuelve a preguntar cuando un rechazo no indica plazo."
    ),
    "config.ai.calibration.example.always_ingest": (
        "Palabras de ejemplo para `read.always_ingest` en la tarea de calibración; vacío = las "
        "tres primeras."
    ),
    "config.ai.calibration.example.series_folder": (
        "Palabras de ejemplo para `read.series_folder` en la tarea de calibración; vacío = las "
        "tres primeras."
    ),
    "config.ai.calibration.example.never_series_file_word": (
        "Palabras de ejemplo para `read.never_series_file_word` en la tarea de calibración; vacío "
        "= las tres primeras."
    ),
    "config.ai.calibration.example.series_file_word": (
        "Palabras de ejemplo para `read.series_file_word` en la tarea de calibración; vacío = las "
        "tres primeras."
    ),
    "config.ai.calibration.example.core_documents": (
        "Palabras de ejemplo para `read.core_documents` en la tarea de calibración; vacío = las "
        "tres primeras."
    ),
    "config.ai.calibration.example.protocol_folder": (
        "Palabras de ejemplo para `read.protocol_folder` en la tarea de calibración; vacío = las "
        "tres primeras."
    ),
    "config.ai.calibration.example.image_folder": (
        "Palabras de ejemplo para `read.image_folder` en la tarea de calibración; vacío = las tres "
        "primeras."
    ),
    "config.ai.calibration.example.own_tasks_extensions": (
        "Palabras de ejemplo para `read.own_tasks_extensions` en la tarea de calibración; vacío = "
        "las tres primeras."
    ),
    "config.ai.calibration.example.mail_extensions": (
        "Palabras de ejemplo para `read.mail_extensions` en la tarea de calibración; vacío = las "
        "tres primeras."
    ),
    "config.ai.calibration.example.ignore_file_names": (
        "Palabras de ejemplo para `read.ignore_file_names` en la tarea de calibración; vacío = las "
        "tres primeras."
    ),
    "config.read.always_ingest": "Carpetas cuyos documentos nunca se agrupan en series.",
    "config.read.series_folder": "Partes de palabra de los nombres de carpetas con datos masivos.",
    "config.read.never_series_file_word": (
        "Palabras en un nombre de archivo que impiden que el archivo forme parte de una serie."
    ),
    "config.read.series_file_word": "Palabras en un nombre de archivo que indican una serie.",
    "config.read.core_documents": (
        "Términos de los documentos clave por orden de rango; con ellos se construye el expediente."
    ),
    "config.read.protocol_folder": (
        "Partes de palabra de los nombres de las carpetas de protocolos (para el archivo auxiliar)."
    ),
    "config.read.image_folder": (
        "Nombres completos de las carpetas de imágenes (para el archivo auxiliar)."
    ),
    "config.read.own_tasks_extensions": (
        "Extensiones de tus propios productos; estos archivos no se leen para las partes."
    ),
    "config.read.mail_extensions": (
        "Extensiones de correos: nunca una serie, extracto con líneas de cabecera."
    ),
    "config.read.ignore_file_names": (
        "Nombres de archivo que nunca se registran (mayúsculas y minúsculas dan igual)."
    ),
    "config.read.own_tasks_folder": (
        "Nombre de carpeta de tus propios productos; nada de lo que haya allí se lee para las "
        "partes."
    ),
    "config.read.own_tasks_files": (
        "Nombres de archivo de tus propios productos; no se leen para las partes."
    ),
    "config.read.phases": (
        "Abreviaturas y partes de palabra que marcan una fase en el inventario de archivos."
    ),
    "config.read.threshold_series": (
        "A partir de tantos archivos similares en una carpeta, forman una serie."
    ),
    "config.read.threshold_series_folder": (
        "En una carpeta de series, hay serie a partir de tantos archivos."
    ),
    "config.read.series_sample": "Miembros por muestra de una serie.",
    "config.read.series_similar": (
        "Similitud mínima de la muestra para «misma forma»; 0 = no rechazar nunca."
    ),
    "config.read.series_outlier_share": (
        "Por encima de esta proporción de archivos de serie, los archivos sueltos de la carpeta "
        "son atípicos."
    ),
    "config.read.ocr_language": "Idioma(s) del reconocimiento de texto, como deu o deu+pol.",
    "config.read.ocr_pages": "Se reconocen tantas páginas de un escaneo.",
    "config.read.ocr_max_edge_inch": (
        "Los escaneos con un borde más largo (en pulgadas) son planos, sin OCR."
    ),
    "config.read.scan_threshold_char": (
        "Menos caracteres reales por página significa escaneo, y entonces se aplica OCR."
    ),
    "config.read.text_truncate": "Caracteres por documento al importar.",
    "config.read.depth_truncate": "Caracteres por documento en el texto completo.",
    "config.read.xlsx_max_lines": (
        "Filas con contenido por libro; por encima solo se anota que son datos masivos."
    ),
    "config.read.plain_text_max_bytes": "Archivo de texto plano más grande que se lee, en bytes.",
    "config.read.deadline_text_s": (
        "Límite de tiempo por extracción de PDF o reconocimiento de texto, en segundos."
    ),
    "config.read.deadline_soffice_s": (
        "Límite de tiempo por conversión de archivos Word antiguos, en segundos."
    ),
    "config.read.index_group_starting_at": (
        "A partir de tantos archivos similares, agruparlos en el índice de documentos."
    ),
    "config.read.index_group_names": (
        "Nombrar tantos archivos por grupo en el índice de documentos."
    ),
    "config.dossier.page": (
        "Secciones de la página del caso por orden; la lista sustituye por completo a la "
        "predeterminada. Por defecto: del archivo de idioma."
    ),
    "config.dossier.header_fields": (
        "Campos de la cabecera de cada expediente, rellenados por la IA (texto, valor, fecha)."
    ),
    "config.dossier.value_lists": (
        "Listas con nombre de términos permitidos para campos de los tipos value y values. Por "
        "defecto: del archivo de idioma."
    ),
    "config.dossier.required_facts": (
        "Por tipo de caso, términos que deben aparecer en los datos clave."
    ),
    "config.dossier.misc": "Nombre del campo que se añade a cada fragmento; vacío = ninguno.",
    "config.dossier.misc_caption": "Título del campo misc. Por defecto: del archivo de idioma.",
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
    "config.features.archives.enabled": (
        "Mirar dentro de archivos ZIP, RAR, 7z y TAR y de los adjuntos de correo."
    ),
    "config.features.archives.depth": (
        "Hasta qué profundidad se abren archivos comprimidos anidados."
    ),
    "config.features.archives.deadline_s": "Límite de tiempo por archivo comprimido, en segundos.",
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
    "config.features.deep_scan.enabled": "Texto completo de un caso, a petición.",
    "config.features.deep_scan.extensions": (
        "Tipos de archivo (extensiones; mayúsculas y punto dan igual) que se leen a fondo."
    ),
    "config.features.full_text.enabled": (
        "Texto completo por adelantado de noche: primero todos los casos, también los inactivos, "
        "luego las carpetas sin caso (requiere el escaneo profundo; para carpetas sin caso, un "
        "origen con `only_text`)."
    ),
    "config.features.full_text.budget_min": (
        "Minutos por ronda nocturna para el texto completo; 0 = solo a petición."
    ),
    "config.features.full_text.precedence": "Carpetas sin caso que se leen primero.",
    "config.features.folder_directory.enabled": (
        "Escribir de noche un directorio de todas las carpetas como alternativa para buscar."
    ),
    "config.features.folder_directory.depth": (
        "Profundidad hasta la que se listan en el directorio las carpetas no reconocidas."
    ),
    "config.features.parties.enabled": (
        "Por caso, recopilar para el expediente las menciones de posibles partes."
    ),
    "config.features.parties.context_char": (
        "Caracteres antes y después de una mención que se toman también."
    ),
    "config.features.parties.postal_code_pattern": (
        "Expresión del código postal como ancla de una mención; vacío = solo direcciones postales. "
        "Por defecto: del archivo de idioma."
    ),
    "config.features.parties.template": (
        "Plantilla de la lista de partes para la IA: ruta con `{{tag}}`, relativa a la carpeta de "
        "trabajo, por encima de ella o en el perfil de usuario; vacío = ninguna (las partes "
        "fallan)."
    ),
    "config.features.parties.case_genitive": (
        "Palabra para el caso en la tarea de IA, tal como se lee tras «del» (por defecto `case`)."
    ),
    "config.features.parties.fields": (
        "Campos por parte en la lista; el rol es el primer campo del tipo values."
        " Por defecto: del archivo de idioma."
    ),
    "config.features.facts.appointment_types": "Tipos de cita permitidos; vacío = todos.",
    "config.features.facts.roles": "Roles permitidos; vacío = todos.",
    "config.features.facts.document_type": "Tipos de documento permitidos; vacío = todos.",
    "config.features.facts.amount_type": "Tipos de importe permitidos; vacío = todos.",
    "config.features.facts.single_role": "Roles que solo puede tener una empresa.",
    "config.features.facts.own_roles": (
        "Roles que designan a tu propia empresa. Por defecto: del archivo de idioma."
    ),
    "config.features.facts.legal_forms": (
        "Palabras que no cuentan al comparar nombres de empresa. Por defecto: del archivo de "
        "idioma."
    ),
    "config.features.facts.similar": (
        "A partir de este valor, dos nombres de empresa cuentan como la misma empresa."
    ),
    "config.features.facts.without_fingerprint": (
        "Tipos cuyos datos no cambian la huella de la lista de datos. Por defecto: del archivo de "
        "idioma."
    ),
    "config.features.facts.case": (
        "Palabra para el caso en la tarea de IA, tal como se lee tras «del» (por defecto `case of "
        "a company`)."
    ),
    "config.features.facts.reference": (
        "Lo que la IA indica para cada hecho en el campo `reference`; vacío = sin referencia."
    ),
    "config.features.facts.hints": (
        "Indicaciones adicionales para la IA al leer los datos de los documentos y los datos clave."
    ),
    "config.features.facts.hint_dossier": (
        "Indicaciones adicionales para la IA en la tarea del expediente."
    ),
    "config.features.facts.keywords": (
        "Palabras alrededor de las cuales se toman extractos para la IA. Por defecto: del archivo "
        "de idioma."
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
    "config.features.quote_search.enabled": (
        "Para un caso del tipo `to`, buscar el antecesor del tipo `from` y enlazarlo."
    ),
    "config.features.quote_search.from": "Tipo de caso del antecesor.",
    "config.features.quote_search.to": "Tipo de caso del sucesor.",
    "config.features.quote_search.coverage": (
        "Cobertura mínima (0–1) de archivos compartidos para un antecesor."
    ),
    "config.features.quote_search.min_rarely": (
        "Número mínimo de archivos compartidos poco comunes."
    ),
    "config.features.quote_search.rarely_limit": (
        "Los archivos presentes en tantos casos o más son archivos comunes; 0 = todos."
    ),
    "config.features.notices.enabled": (
        "Respuesta a las peticiones en la ventana de avisos de los puestos de trabajo."
    ),
    "config.features.notices.folder": "Carpeta de la ventana de avisos; vacío = dentro del buzón.",
    "config.features.notices.sender": (
        "Nombre del remitente de las entradas. Vacío = el texto del idioma configurado."
    ),
    "config.features.notices.retain_days": (
        "Durante tantos días los resultados permanecen en la ventana de avisos."
    ),
    "config.features.alert.enabled": (
        "Enviar por correo a los destinatarios los fallos del equipo de escaneo."
    ),
    "config.features.alert.recipient": "Direcciones de correo de los destinatarios.",
    "config.features.alert.logout": "Avisar de inmediato de «IA desconectada».",
    "config.features.alert.halted_starting_at_h": (
        "Avisar de «IA detenida» solo cuando la IA lleve tantas horas seguidas inactiva; 0 = nunca."
    ),
    "config.features.alert.ai_from": (
        "Avisar de inmediato de «IA desactivada» (tres expedientes fallidos seguidos)."
    ),
    "config.features.alert.quota": "Avisar de inmediato de «calculadora de cuota averiada».",
    "config.features.alert.precheck_starting_at_min": (
        "Avisar de una comprobación de inicio fallida solo cuando lleve tantos minutos seguidos "
        "(un reinicio del almacén de archivos no avisa)."
    ),
    "config.features.alert.retry_h": (
        "Recordatorio cada tantas horas mientras dure el fallo; 0 = solo una vez."
    ),
    "config.features.alert.all_clear": "Correo «resuelto: …» cuando termina un fallo comunicado.",
    "config.features.alert.smtp.host": (
        "Servidor de correo para el envío; obligatorio si está activo."
    ),
    "config.features.alert.smtp.port": "Puerto del servidor de correo.",
    "config.features.alert.smtp.encryption": (
        "Cifrado: ssl (cifrado desde el principio, normalmente puerto 465) o starttls (primero se "
        "conecta y luego se cifra, normalmente puerto 587)."
    ),
    "config.features.alert.smtp.user": (
        "Nombre de usuario en el servidor de correo; obligatorio si está activo. La contraseña "
        "solo está en el archivo de secretos (STOERMELDUNG_SMTP_PASS)."
    ),
    "config.features.alert.smtp.sender": (
        "Dirección del remitente de los correos; vacío = el nombre de usuario."
    ),
    "config.features.alert.smtp.deadline_s": "Límite de tiempo por envío, en segundos.",
    "config.features.addons": (
        "Nombres de los complementos activados sobre el núcleo; vacío = ninguno."
    ),
    "config.features.addon_paths": (
        "Otras carpetas absolutas donde se buscan complementos; vacío = solo los incluidos."
    ),
    "config.supplement.read.always_ingest": (
        "Términos añadidos, se agregan a `read.always_ingest` (los duplicados cuentan una vez)."
    ),
    "config.supplement.read.series_folder": (
        "Términos añadidos, se agregan a `read.series_folder` (los duplicados cuentan una vez)."
    ),
    "config.supplement.read.never_series_file_word": (
        "Términos añadidos, se agregan a `read.never_series_file_word` (los duplicados cuentan una "
        "vez)."
    ),
    "config.supplement.read.series_file_word": (
        "Términos añadidos, se agregan a `read.series_file_word` (los duplicados cuentan una vez)."
    ),
    "config.supplement.read.core_documents": (
        "Términos añadidos, se agregan a `read.core_documents` (los duplicados cuentan una vez)."
    ),
    "config.supplement.read.protocol_folder": (
        "Términos añadidos, se agregan a `read.protocol_folder` (los duplicados cuentan una vez)."
    ),
    "config.supplement.read.image_folder": (
        "Términos añadidos, se agregan a `read.image_folder` (los duplicados cuentan una vez)."
    ),
    "config.supplement.read.own_tasks_extensions": (
        "Términos añadidos, se agregan a `read.own_tasks_extensions` (los duplicados cuentan una "
        "vez)."
    ),
    "config.supplement.read.mail_extensions": (
        "Términos añadidos, se agregan a `read.mail_extensions` (los duplicados cuentan una vez)."
    ),
    "config.supplement.read.ignore_file_names": (
        "Términos añadidos, se agregan a `read.ignore_file_names` (los duplicados cuentan una vez)."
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
        "Carpetas sin número: omit (solo las comunica la conciliación), as_case (caso con el "
        "nombre completo) o general (a las carpetas sin caso)."
    ),
    "config.part.source.only_text": (
        "Cada carpeta de primer nivel es una unidad sin expediente, registrada solo como texto; "
        "como máximo un origen así."
    ),
    "config.part.source.exclude": (
        "Carpetas que nunca se leen: rutas desde la raíz, `*` para exactamente un nombre de "
        "carpeta, `**` para cualquier número de niveles (`**/Personal`: toda carpeta llamada "
        "Personal, a cualquier profundidad)."
    ),
    "config.part.source.collection_folder": (
        "Reglas para carpetas cuyas subcarpetas son los casos (como archivos anuales)."
    ),
    "config.part.collection_folder.pattern": (
        "Patrón de nombre de la carpeta colectiva; grupo `year` para `starting_at_year`."
    ),
    "config.part.collection_folder.depth": (
        "Los casos están tantos niveles por debajo de la carpeta colectiva."
    ),
    "config.part.collection_folder.only_known": (
        "Por sí sola, lee solo casos ya conocidos (fecha límite frente a casos antiguos)."
    ),
    "config.part.collection_folder.starting_at_year": (
        "No leer por sí solas las carpetas colectivas más antiguas; 0 = todos los años."
    ),
    "config.part.lock.type": "Tipo de caso de la unidad en la que está la carpeta bloqueada.",
    "config.part.lock.rel_path": "Ruta de la carpeta bloqueada desde la raíz de la unidad.",
    "config.part.lock.identifier": (
        "Identificador de carpeta del sistema de archivos; así el bloqueo se mantiene aunque se "
        "renombre."
    ),
    "config.part.phase.abbreviation": "Abreviatura de la fase en el inventario de archivos.",
    "config.part.phase.words": "Partes de palabra en la ruta que marcan esta fase.",
    "config.part.section.title": "Título de la sección en la página del caso.",
    "config.part.section.source": "Origen: ai, facts, script o fixed.",
    "config.part.section.snippet": (
        "Fragmentos para ai y facts, un archivo de las partes por fragmento. Un fragmento "
        "nuevo se recarga en los expedientes terminados."
    ),
    "config.part.section.script": "Bloque de programa para script: inventory, further o edit.",
    "config.part.section.text": "Texto fijo para el origen fixed.",
    "config.part.section.links": (
        "Los enlaces del expediente van debajo de esta sección (exactamente una)."
    ),
    "config.part.snippet.part": (
        "Nombre de archivo del fragmento sin extensión; letras, dígitos, _ y -."
    ),
    "config.part.snippet.instruction": (
        "Una o dos frases para la IA sobre qué corresponde a este fragmento."
    ),
    "config.part.snippet.update": (
        "Reescribir en las actualizaciones; desactivado = solo en la primera redacción."
    ),
    "config.part.snippet.fields": (
        "Campos del fragmento. Pon un dato nuevo para expedientes terminados en un "
        "fragmento nuevo: solo se recarga un fragmento que falta."
    ),
    "config.part.field.name": "Nombre del campo.",
    "config.part.field.type": "text, texts, date, period, value, values, case o entries.",
    "config.part.field.value_list": "Nombre de la lista de valores para los tipos value y values.",
    "config.part.field.instruction": "Instrucción para la IA sobre este campo.",
    "config.part.field.caption": "Título del campo en la página; vacío = ninguno.",
    "config.part.field.header": "El campo aparece también en la cabecera del expediente.",
    "config.part.field.subfields": "Campos por entrada para el tipo entries.",
    "config.part.value_list.name": "Nombre de la lista de valores a la que se refieren los campos.",
    "config.part.value_list.values": (
        "Términos permitidos; cualquier otro hace fallar la sesión de IA."
    ),
    "config.part.required_facts.type": "Tipo de caso para el que se exigen estos datos.",
    "config.part.required_facts.facts": "Términos que deben aparecer en los datos clave.",
    "config.part.list_column.field": "Campo de cabecera del expediente que muestra la columna.",
    "config.part.list_column.title": "Título de la columna en la lista web.",
    "config.part.list_column.filter": "Columna con filtro de casilla; como máximo una.",
}
