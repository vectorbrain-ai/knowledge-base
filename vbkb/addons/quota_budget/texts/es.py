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
    "quota_budget.month_full": "presupuesto mensual agotado: {spent} de {budget}",
    "quota_budget.day_full": "presupuesto diario agotado: {spent} de {budget}",
    "quota_budget.outside_window": (
        "la carga inicial y el fondo existente solo se ejecutan de {start}:00 a {end}:00 y en días "
        "de descanso"
    ),
    "quota_budget.legacy_day": (
        "la carga inicial y el fondo existente se detienen al {share} del presupuesto diario: "
        "hoy {spent} de {budget} gastado"
    ),
    "quota_budget.legacy_month": (
        "la carga inicial y el fondo existente se detienen al {share} del presupuesto mensual: "
        "este mes {spent} de {budget} gastado"
    ),
    # Indicación (`budget.display`)
    "quota_budget.display.title": "Presupuesto de IA",
    "quota_budget.display.today": "Hoy: {spent} de {budget}",
    "quota_budget.display.today_unlimited": "Hoy: {spent}, sin límite",
    "quota_budget.display.month": "Este mes: {spent} de {budget}",
    "quota_budget.display.month_unlimited": "Este mes: {spent}, sin límite",
    "quota_budget.display.legacy_runs": "La carga inicial y el fondo existente se ejecutan",
    "quota_budget.display.legacy_waits": (
        "La carga inicial y el fondo existente esperan: {reason}"
    ),
    "quota_budget.display.legacy_waits_until": (
        "La carga inicial y el fondo existente esperan hasta {time}: {reason}"
    ),
    # Ajustes
    "config.quota_budget.day_usd": (
        "Lo que pueden costar las sesiones de IA por día, en dólares estadounidenses; el día dura "
        "24 horas desde times.quiet_window_start. Cuando se agota, no empieza ninguna sesión de "
        "IA hasta el día siguiente. 0 = sin límite."
    ),
    "config.quota_budget.month_usd": (
        "Lo que pueden costar las sesiones de IA por mes natural, en dólares estadounidenses. "
        "Cuando se agota, no empieza ninguna sesión de IA hasta el día 1 del mes siguiente. "
        "0 = sin límite."
    ),
    "config.quota_budget.legacy_share_day": (
        "Parte del presupuesto diario, en porcentaje, hasta la que la carga inicial y el fondo "
        "existente empiezan en la ventana horaria times.quiet_window_*; las preguntas del "
        "personal y las actualizaciones se ejecutan hasta agotar el presupuesto."
    ),
    "config.quota_budget.legacy_month_limit": (
        "Parte del presupuesto mensual, en porcentaje, a partir de la cual la carga inicial y el "
        "fondo existente se detienen; las preguntas del personal y las actualizaciones se "
        "ejecutan hasta agotar el presupuesto."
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
        "Presupuesto diario en dólares estadounidenses (0 = sin límite)"
    ),
    "quota_budget.command.ask_month": (
        "Presupuesto mensual en dólares estadounidenses (0 = sin límite)"
    ),
    "quota_budget.command.heavy_work": "¿Cuándo debe ejecutarse el trabajo pesado?",
    "quota_budget.command.ask_start": "Inicio, hora en punto (0–23)",
    "quota_budget.command.ask_end": "Fin, hora en punto (0–23)",
    "quota_budget.command.invalid": "Introduce un número de {smallest} a {largest}.",
    "quota_budget.command.invalid_at_least": "Introduce un número de {smallest} o más.",
    "quota_budget.command.valid": "Valores válidos:",
    "quota_budget.command.window": "El trabajo pesado se ejecuta de {start}:00 a {end}:00",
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
