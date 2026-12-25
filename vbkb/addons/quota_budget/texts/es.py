"""Textos en español del paquete `quota_budget`: solo `TEXTS`, sin código."""

TEXTS: dict[str, str] = {
    # Importes, días de la semana, hora en otro día
    "quota_budget.usd": "{amount:.2f} $",
    "quota_budget.no_limit": "sin límite",
    "quota_budget.weekday.0": "lun",
    "quota_budget.weekday.1": "mar",
    "quota_budget.weekday.2": "mié",
    "quota_budget.weekday.3": "jue",
    "quota_budget.weekday.4": "vie",
    "quota_budget.weekday.5": "sáb",
    "quota_budget.weekday.6": "dom",
    "quota_budget.time_other_day": "{weekday} {moment:%H:%M}",
    # Motivos de la autorización (`budget.decide`)
    "quota_budget.zero": (
        "el presupuesto diario o mensual está en 0, por eso no empieza ninguna sesión de IA"
    ),
    "quota_budget.month_full": "presupuesto mensual agotado: {spent} de {budget}",
    "quota_budget.day_full": "presupuesto diario agotado: {spent} de {budget}",
    "quota_budget.silent": "la última sesión de IA no comunicó ningún coste",
    "quota_budget.outside_window": (
        "los casos archivados solo se procesan de {start}:00 a {end}:00 y en días de reposo"
    ),
    "quota_budget.outside_window_own": (
        "los casos archivados solo se procesan de {start}:00 a {end}:00 y en los días libres de "
        "los casos archivados"
    ),
    "quota_budget.legacy_day": (
        "los casos archivados se detienen al {share} del presupuesto diario: gastados hoy {spent} "
        "de {budget}"
    ),
    "quota_budget.legacy_month": (
        "los casos archivados se detienen al {share} del presupuesto mensual: gastados este mes "
        "{spent} de {budget}"
    ),
    # Indicación (`budget.display`)
    "quota_budget.display.title": "Presupuesto de IA",
    "quota_budget.display.today": "Hoy: {spent} de {budget}",
    "quota_budget.display.today_unlimited": "Hoy: {spent}, sin límite",
    "quota_budget.display.month": "Este mes: {spent} de {budget}",
    "quota_budget.display.month_unlimited": "Este mes: {spent}, sin límite",
    "quota_budget.display.legacy_runs": "Los casos archivados se están procesando",
    "quota_budget.display.legacy_waits": "Los casos archivados esperan: {reason}",
    "quota_budget.display.legacy_waits_until": (
        "Los casos archivados esperan hasta {time}: {reason}"
    ),
    # Mensaje de comprobación (`check`)
    "quota_budget.check.silent": (
        "La última sesión de IA no comunicó ningún coste — sin él el presupuesto no puede frenar, "
        "por eso los casos archivados están en pausa. Las preguntas del personal y los casos "
        "activos siguen. Si tu modelo no cuesta nada, pon el límite diario y el mensual en -1. Si "
        "no, los casos archivados continúan por sí solos en cuanto una sesión vuelva a comunicar "
        "un coste; si solo quedan casos archivados, solicita un expediente para que haya una "
        "sesión."
    ),
    # Ajustes
    "config.quota_budget.day_usd": (
        "Las sesiones de IA pueden costar este número de dólares estadounidenses por día; después "
        "no empieza ninguna hasta el día siguiente; -1 = sin límite, 0 = no gastar nada, la IA "
        "está parada. El día empieza con el horario de los casos archivados o, sin horario propio, "
        "con la ventana de reposo."
    ),
    "config.quota_budget.month_usd": (
        "Las sesiones de IA pueden costar este número de dólares estadounidenses por mes natural; "
        "después no empieza ninguna hasta el primer día del mes siguiente; -1 = sin límite, 0 = no "
        "gastar nada, la IA está parada."
    ),
    "config.quota_budget.legacy_share_day": (
        "Cuando se ha usado este porcentaje del presupuesto diario, no empieza ninguna sesión para "
        "casos archivados hasta el día siguiente; 0 = ninguna sesión para casos archivados. Cuenta "
        "el coste de todas las sesiones de IA; si el presupuesto diario no tiene límite, esto no "
        "tiene efecto."
    ),
    "config.quota_budget.legacy_month_limit": (
        "Cuando se ha usado este porcentaje del presupuesto mensual, no empieza ninguna sesión "
        "para casos archivados hasta el mes siguiente; 0 = ninguna sesión para casos archivados. "
        "Cuenta el coste de todas las sesiones de IA; si el presupuesto mensual no tiene límite, "
        "esto no tiene efecto."
    ),
    # Comando `vbkb ai-quota` (`command`)
    "quota_budget.cli.ai_quota.help": (
        "ajustar el presupuesto de IA diario y mensual y la ventana horaria del trabajo pesado"
    ),
    "quota_budget.cli.ai_quota.show": "solo mostrar la advertencia y los valores válidos",
    "quota_budget.cli.ai_quota.config": (
        "usar la configuración de esta ubicación en lugar de la de la carpeta de configuración "
        "junto al programa"
    ),
    "quota_budget.command.ask_day": (
        "Presupuesto diario en dólares estadounidenses (-1 = sin límite, 0 = no gastar nada)"
    ),
    "quota_budget.command.ask_month": (
        "Presupuesto mensual en dólares estadounidenses (-1 = sin límite, 0 = no gastar nada)"
    ),
    "quota_budget.command.heavy_work": "¿Cuándo debe ejecutarse el trabajo pesado?",
    "quota_budget.command.ask_start": "Inicio, hora en punto (0–23)",
    "quota_budget.command.ask_end": "Fin, hora en punto (0–23)",
    "quota_budget.command.invalid": "Introduce un número de {smallest} a {largest}.",
    "quota_budget.command.invalid_at_least": (
        "Introduce un número de {smallest} o más (0 = no gastar nada), o -1 = sin límite."
    ),
    "quota_budget.command.valid": "Valores válidos:",
    "quota_budget.command.window": "El trabajo pesado se ejecuta de {start}:00 a {end}:00",
    "quota_budget.command.legacy_window": (
        "Los casos archivados se procesan de {start}:00 a {end}:00 y en sus días libres"
    ),
    "quota_budget.command.written": "Guardado: {values}",
    "quota_budget.command.unchanged": "No se ha cambiado nada.",
    "quota_budget.command.later": (
        'Para cambiarlo más tarde: vbkb set; {example} --reason "…" significa sin límite diario. '
        "Se aplica a partir de la próxima ronda."
    ),
    "quota_budget.command.nothing_written": "No se ha escrito nada: {reason}",
    "quota_budget.command.not_chosen": (
        "esta configuración no usa el presupuesto o no se puede cargar — primero vbkb check"
    ),
    # Page of the admin interface
    "admin.page.quota_budget.title": "Límite de costes",
    "admin.page.quota_budget.intro": "Presupuesto fijo en dólares estadounidenses.",
    "admin.section.quota_budget.budget.title": "Presupuesto",
    "admin.section.quota_budget.budget.text": (
        "Esto es lo que puede costar la IA. Cuando el presupuesto se agota, no empieza ninguna "
        "sesión hasta el día o el mes siguiente, tampoco para peticiones."
    ),
    "admin.label.quota_budget.day_usd": "Por día",
    "admin.unit.quota_budget.day_usd": "dólares estadounidenses",
    "admin.label.quota_budget.month_usd": "Por mes",
    "admin.unit.quota_budget.month_usd": "dólares estadounidenses",
    "admin.label.quota_budget.legacy_share_day": "Casos archivados hasta",
    "admin.unit.quota_budget.legacy_share_day": "% del presupuesto diario",
    "admin.label.quota_budget.legacy_month_limit": "Los casos archivados se detienen al",
    "admin.unit.quota_budget.legacy_month_limit": "% del presupuesto mensual",
}
