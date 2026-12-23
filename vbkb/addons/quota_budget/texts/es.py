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
        "el fondo existente solo se procesa de {start}:00 a {end}:00 y en días de descanso"
    ),
    "quota_budget.outside_window_own": (
        "el fondo existente solo se procesa de {start}:00 a {end}:00 y en los días libres del "
        "fondo existente"
    ),
    "quota_budget.legacy_day": (
        "el fondo existente se detiene al {share} del presupuesto diario: hoy {spent} de {budget} "
        "gastado"
    ),
    "quota_budget.legacy_month": (
        "el fondo existente se detiene al {share} del presupuesto mensual: este mes {spent} de "
        "{budget} gastado"
    ),
    # Indicación (`budget.display`)
    "quota_budget.display.title": "Presupuesto de IA",
    "quota_budget.display.today": "Hoy: {spent} de {budget}",
    "quota_budget.display.today_unlimited": "Hoy: {spent}, sin límite",
    "quota_budget.display.month": "Este mes: {spent} de {budget}",
    "quota_budget.display.month_unlimited": "Este mes: {spent}, sin límite",
    "quota_budget.display.legacy_runs": "El fondo existente se está procesando",
    "quota_budget.display.legacy_waits": "El fondo existente espera: {reason}",
    "quota_budget.display.legacy_waits_until": "El fondo existente espera hasta {time}: {reason}",
    # Mensaje de comprobación (`check`)
    "quota_budget.check.silent": (
        "La última sesión de IA no comunicó ningún coste — sin él el presupuesto no puede frenar, "
        "por eso el fondo existente está en pausa. Las preguntas del personal y los casos activos "
        "siguen. Si tu modelo no cuesta nada, pon el límite diario y el mensual en -1. Si no, el "
        "fondo existente continúa por sí solo en cuanto una sesión vuelva a comunicar un coste; si "
        "solo queda fondo existente, solicita un expediente para que haya una sesión."
    ),
    # Ajustes
    "config.quota_budget.day_usd": (
        "Lo que pueden costar las sesiones de IA por día, en dólares estadounidenses; el día dura "
        "24 horas desde el inicio del horario del fondo existente (times.legacy_window_start, sin "
        "horario propio times.quiet_window_start). Cuando se agota, no empieza ninguna sesión de "
        "IA hasta el día siguiente. -1 = sin límite, 0 = no gastar nada, la IA se detiene por "
        "completo."
    ),
    "config.quota_budget.month_usd": (
        "Lo que pueden costar las sesiones de IA por mes natural, en dólares estadounidenses. "
        "Cuando se agota, no empieza ninguna sesión de IA hasta el día 1 del mes siguiente. -1 = "
        "sin límite, 0 = no gastar nada, la IA se detiene por completo."
    ),
    "config.quota_budget.legacy_share_day": (
        "Parte del presupuesto diario, en porcentaje, hasta la que el fondo existente arranca en "
        "su horario (times.legacy_window_*, sin horario propio times.quiet_window_*); las "
        "preguntas del personal y los casos activos siguen hasta agotar el presupuesto."
    ),
    "config.quota_budget.legacy_month_limit": (
        "Parte del presupuesto mensual, en porcentaje, a partir de la cual el fondo existente se "
        "detiene; las preguntas del personal y los casos activos siguen hasta agotar el "
        "presupuesto."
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
        "El fondo existente se procesa de {start}:00 a {end}:00 y en sus días libres"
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
}
