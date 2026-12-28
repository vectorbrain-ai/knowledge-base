"""Britisch-englische Anzeigetexte des Pakets `mobile_upload`: nur `TEXTS`, kein Code."""

TEXTS: dict[str, str] = {
    # Antworten an den Absender
    "mobile_upload.store": "Filed: {path}",
    "mobile_upload.not_store": "Not filed: {name} — {reason}",
    "mobile_upload.locked": "This sender is blocked from filing; nothing filed.",
    # Gründe, warum eine Datei nicht abgelegt wird
    "mobile_upload.reason.macro": "Office document with macros, never accepted",
    "mobile_upload.reason.executable": "executable file, never accepted",
    "mobile_upload.reason.extension": 'file type "{extension}" is not allowed',
    "mobile_upload.reason.none_extension": "file has no extension, file type unknown",
    "mobile_upload.reason.none_office": "not a readable Office document",
    "mobile_upload.reason.too_large": "larger than {limit} MB",
    "mobile_upload.reason.upper_limit": "limit of {limit} files per day reached",
    "mobile_upload.reason.none_target": "the AI did not name a target",
    "mobile_upload.reason.too_long": "the AI found no target within {seconds} s",
    "mobile_upload.reason.target": 'target "{target}" is not valid: {reason}',
    "mobile_upload.reason.folder_missing": (
        'folder "{rel_path}" does not exist on any drive of the data server (searched in: '
        "{locations}); folders are never created"
    ),
    "mobile_upload.reason.several_folders": (
        'folder "{rel_path}" exists more than once ({places}); please send the file again and name '
        "the place in the message"
    ),
    "mobile_upload.reason.present": (
        "a file with this name already exists at the target ({path}); files are never overwritten"
    ),
    "mobile_upload.reason.forbidden": "target not allowed ({reason})",
    "mobile_upload.reason.write_permission": "no write permission on the data server ({reason})",
    "mobile_upload.none_volume": "(no drive set up)",
    # Befehle: Kurztext in der Befehlsliste
    "mobile_upload.cli.storage_take_back.help": (
        "Block an identifier for mobile upload and quarantine its uploads since a point in time "
        "(unchanged ones taken out, edited ones only listed)."
    ),
    # Commands: messages in the terminal
    "mobile_upload.cli.identifier_empty": "No identifier given; nothing blocked.",
    "mobile_upload.cli.not_readable": "Config not readable: {reason}",
    "mobile_upload.cli.not_enabled": "Mobile upload is not switched on ({setting}).",
    "mobile_upload.cli.not_written": "Block not written, nothing taken back: {reason}",
    "mobile_upload.cli.locked_new": "Identifier {identifier} blocked from filing ({setting}).",
    "mobile_upload.cli.already_locked": "Identifier {identifier} is already blocked ({setting}).",
    "mobile_upload.cli.remove": "QUARANTINE {path} → {new}",
    "mobile_upload.cli.change": (
        "CHANGED {path}: edited since filing, stays where it is — please check by hand"
    ),
    "mobile_upload.cli.missing": "MISSING {path}: no longer on the data server",
    "mobile_upload.cli.summary": (
        "Take-back for {identifier} since {since}: {out} to quarantine ({folder}), "
        "{change} changed, {missing} missing."
    ),
    # Explanations of the settings (config reference, `vbkb config-reference`)
    "config.mobile_upload.file_type": (
        "File types that may be stored from the road, as extensions without a dot. Known program "
        "types and Office files with macros are refused even if they are listed here; ZIP files "
        "are not unpacked, programs inside them go unnoticed."
    ),
    "config.mobile_upload.max_mb": "Largest file in MB that is stored from the road.",
    "config.mobile_upload.per_day": (
        "A person may store at most this many files per calendar day, counted separately for "
        "mail and Telegram; 0 = none."
    ),
    "config.mobile_upload.blocked_folders": (
        "On = files from the road may also go into folders that are blocked or excluded from "
        "reading in. Off = the file is not stored there, and the sender is told that the folder "
        "does not exist; only the log names the real reason."
    ),
    "config.mobile_upload.locked": (
        "Mail addresses and Telegram identifiers from which nothing is stored any more. Taking "
        "back what a person stored also locks that person, who then appears here too."
    ),
    # Page of the admin interface
    "admin.page.mobile_upload.title": "Upload from the road",
    "admin.page.mobile_upload.intro": (
        "Employees can send photos and documents by mail or Telegram and have them put into a "
        "case. Here you limit what is accepted."
    ),
    "admin.section.mobile_upload.limits.title": "Limits",
    "admin.section.mobile_upload.limits.text": (
        "Limits what gets onto the data server: size, number and type of the files, and "
        "storing in blocked folders. It is not a virus check."
    ),
    "admin.section.mobile_upload.locked.title": "Locked people",
    "admin.section.mobile_upload.locked.text": (
        "For example after a lost phone: nothing more is stored from these people. An entry made "
        "by hand does not take back what is already stored. Whether they may still ask questions "
        "is decided by the list under Mail and Telegram."
    ),
    "admin.label.mobile_upload.max_mb": "Largest file",
    "admin.unit.mobile_upload.max_mb": "MB",
    "admin.label.mobile_upload.per_day": "Files per person and day",
    "admin.unit.mobile_upload.per_day": "files",
    "admin.label.mobile_upload.file_type": "Allowed file types",
    "admin.label.mobile_upload.blocked_folders": "Store in blocked folders",
    "admin.label.mobile_upload.locked": "Locked identifiers",
}
