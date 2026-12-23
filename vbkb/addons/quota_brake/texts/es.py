"""Textos en español del paquete `quota_brake`: solo `TEXTS`, sin código."""

TEXTS: dict[str, str] = {
    # Nombres de los límites, días de la semana, hora en otro día
    "quota_brake.limit": "Límite {name}",
    "quota_brake.weekday.0": "lun",
    "quota_brake.weekday.1": "mar",
    "quota_brake.weekday.2": "mié",
    "quota_brake.weekday.3": "jue",
    "quota_brake.weekday.4": "vie",
    "quota_brake.weekday.5": "sáb",
    "quota_brake.weekday.6": "dom",
    "quota_brake.time_other_day": "{weekday} {moment:%H:%M}",
    # Motivos de la autorización (`brake.decide`)
    "quota_brake.rejects": "{title}: el proveedor rechaza",
    "quota_brake.full": "{title} lleno: {state} usado, límite {limit}",
    "quota_brake.outside_window": (
        "el fondo existente solo se procesa de {start}:00 a {end}:00 y en días de descanso"
    ),
    "quota_brake.outside_window_own": (
        "el fondo existente solo se procesa de {start}:00 a {end}:00 y en los días libres del "
        "fondo existente"
    ),
    "quota_brake.silent": "la última sesión de IA no comunicó ningún nivel de la cuota",
    "quota_brake.unknown_running": (
        "aún no se conoce el estado de los límites, sesiones de IA en curso: {running}"
    ),
    "quota_brake.week_limit": "{title}: {state} usado, límite del fondo existente {limit}",
    "quota_brake.share_5h": "{title}: {state} usado, parte del fondo existente {limit}",
    "quota_brake.share_day": (
        "fondo existente hoy: {used} de la semana consumido, parte diaria {limit}"
    ),
    # Indicación (`brake.display`)
    "quota_brake.display.title": "Freno de cuota",
    "quota_brake.display.limits": "Límites:",
    "quota_brake.display.no_limits": "Límites: aún sin medición",
    "quota_brake.display.without_measure": "- {title}: aún sin medición",
    "quota_brake.display.used": "{title}: {percent} usado",
    "quota_brake.display.reset": "Reinicio {time}",
    "quota_brake.display.rejects": "El proveedor rechaza: ninguna sesión de IA hasta {time}",
    "quota_brake.display.expired": "- {title}: restablecido desde {time}",
    "quota_brake.display.thresholds": (
        "Límites del fondo existente: {share_5h} de la ventana de 5 horas, {share_day} de la "
        "semana por día, semana hasta {week_limit}"
    ),
    "quota_brake.display.day_share": (
        "Fondo existente hoy: {used} de {limit} de la semana consumido"
    ),
    "quota_brake.display.legacy_runs": "El fondo existente se está procesando",
    "quota_brake.display.legacy_stops": "El fondo existente está en pausa: {reason}",
    "quota_brake.display.legacy_stops_until": (
        "El fondo existente está en pausa hasta {time}: {reason}"
    ),
    # Mensaje de comprobación (`check`)
    "quota_brake.check.silent": (
        "La última sesión de IA no comunicó ningún nivel de la cuota — sin él el freno no puede "
        "frenar, por eso el fondo existente está en pausa. Las preguntas del personal y los casos "
        "activos siguen. En cuanto una sesión vuelva a comunicar un nivel, el fondo existente "
        "continúa por sí solo; si ya no queda nada más pendiente, solicita un expediente para que "
        "haya una sesión."
    ),
    # Ajustes
    "config.quota_brake.legacy_share_5h": (
        "Nivel máximo de la ventana de 5 horas, en porcentaje, hasta el cual el fondo existente "
        "arranca en su horario (times.legacy_window_*, sin horario propio times.quiet_window_*); "
        "no frena las preguntas del personal ni los casos activos."
    ),
    "config.quota_brake.legacy_share_day": (
        "Parte de la ventana semanal, en porcentaje, que el fondo existente puede consumir cada 24"
        " horas desde el inicio de su horario; no frena las preguntas del personal ni los casos "
        "activos."
    ),
    "config.quota_brake.legacy_week_limit": (
        "Nivel de la ventana semanal, en porcentaje, a partir del cual el fondo existente se "
        "detiene por completo; no frena las preguntas del personal ni los casos activos."
    ),
    # Comando `vbkb ai-quota` (`command`)
    "quota_brake.cli.ai_quota.help": (
        "ajustar los tres números del freno y la franja horaria del trabajo pesado"
    ),
    "quota_brake.cli.ai_quota.show": "solo mostrar el aviso y los valores válidos",
    "quota_brake.cli.ai_quota.config": (
        "usar la configuración de este lugar en vez de la de la carpeta de configuración junto al "
        "programa"
    ),
    "quota_brake.command.ask_share_5h": (
        "Parte del fondo existente en la ventana de 5 horas, en porcentaje"
    ),
    "quota_brake.command.ask_share_day": (
        "Parte diaria del fondo existente en la semana, en porcentaje"
    ),
    "quota_brake.command.ask_week_limit": "Límite semanal para el fondo existente, en porcentaje",
    "quota_brake.command.numbers": (
        "Tres números frenan el fondo existente: su parte de la ventana de 5 horas, su parte "
        "diaria de la semana y el límite semanal a partir del cual se detiene. No frenan las "
        "preguntas del personal ni los casos activos."
    ),
    "quota_brake.command.heavy_work": "¿Cuándo debe ejecutarse el trabajo pesado?",
    "quota_brake.command.ask_start": "Inicio, hora en punto (0–23)",
    "quota_brake.command.ask_end": "Fin, hora en punto (0–23)",
    "quota_brake.command.invalid": "Introduce un número de {smallest} a {largest}.",
    "quota_brake.command.valid": "Valores válidos:",
    "quota_brake.command.window": "El trabajo pesado se ejecuta de {start}:00 a {end}:00",
    "quota_brake.command.legacy_window": (
        "El fondo existente se procesa de {start}:00 a {end}:00 y en sus días libres"
    ),
    "quota_brake.command.written": "Guardado: {values}",
    "quota_brake.command.unchanged": "No se ha cambiado nada.",
    "quota_brake.command.later": (
        'Para cambiarlo más tarde: {example} --reason "…" — se aplica a partir de la próxima ronda.'
    ),
    "quota_brake.command.nothing_written": "No se ha escrito nada: {reason}",
    "quota_brake.command.not_chosen": (
        "esta configuración no usa el freno o no se puede cargar — primero vbkb check"
    ),
}
