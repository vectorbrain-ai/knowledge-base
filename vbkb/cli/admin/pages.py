"""The core pages of the admin interface: which setting stands where, pure data.

Type, limits and default of a setting come from the registry (`config.registry`), names and
introductions from the core catalog; the text keys are described in `config.admin_shape`, which
also checks that every setting stands on exactly one page. A new setting of the core needs its
place here and its texts in every language.

An add-on brings its own pages, or sections for one of these (`domain.AdminPage.into`): those of
an AI connector or a quota calculator stand directly behind the section with the selection, not at
the end of the page. Here only the settings of the core are named. The orders leave gaps for the
pages of add-ons in the same group.
"""

from vbkb import domain

# The word lists under `read`: the rows of their table.
WORD_LISTS = (
    "always_ingest",
    "series_folder",
    "never_series_file_word",
    "series_file_word",
    "core_documents",
    "protocol_folder",
    "image_folder",
    "own_tasks_extensions",
    "mail_extensions",
    "ignore_file_names",
)


def _field(
    key: str, *, advanced: bool = False, read_only: bool = False, long: bool = False
) -> domain.AdminField:
    return domain.AdminField(key=key, advanced=advanced, read_only=read_only, long=long)


def _word_fields() -> tuple[domain.AdminField, ...]:
    """Per word list the words of the company, the learned ones and, only in the advanced view,
    the examples for the AI."""
    return tuple(
        field
        for name in WORD_LISTS
        for field in (
            _field(f"read.{name}"),
            _field(f"supplement.read.{name}"),
            _field(f"ai.calibration.example.{name}", advanced=True),
        )
    )


PAGES: tuple[domain.AdminPage, ...] = (
    domain.AdminPage(
        name="times",
        group="operation",
        order=10,
        sections=(
            domain.AdminSection(
                name="mode",
                widget="mode",
            ),
            domain.AdminSection(
                name="week",
                widget="week_plan",
            ),
            domain.AdminSection(
                name="quiet_window",
                fields=(
                    _field("times.quiet_window_start"),
                    _field("times.quiet_window_end"),
                    _field("times.rest_days"),
                    _field("times.holiday"),
                ),
            ),
            domain.AdminSection(
                name="archive_hours",
                fields=(
                    _field("times.legacy_window_start"),
                    _field("times.legacy_window_end"),
                    _field("times.legacy_rest_days"),
                ),
            ),
            domain.AdminSection(
                name="tick",
                fields=(
                    _field("times.tick_s", advanced=True),
                    _field("times.daemon_s", advanced=True),
                    _field("times.daemon_stuck_min", advanced=True),
                ),
                advanced=True,
            ),
        ),
    ),
    domain.AdminPage(
        name="waking",
        group="operation",
        order=20,
        sections=(
            domain.AdminSection(
                name="plan",
                widget="waking",
            ),
            domain.AdminSection(
                name="day",
                fields=(
                    _field("times.wake_window_start"),
                    _field("times.wake_window_end"),
                    _field("times.wake_every_h"),
                    _field("times.wake_free_day_every_h"),
                ),
            ),
            domain.AdminSection(
                name="night",
                fields=(_field("times.wake_night_every_h"),),
            ),
            domain.AdminSection(
                name="sleep",
                fields=(_field("times.afterglow_min"),),
            ),
        ),
    ),
    domain.AdminPage(
        name="ai",
        group="operation",
        order=30,
        sections=(
            domain.AdminSection(
                name="connector",
                fields=(_field("ai.connector"),),
                widget="connector",
            ),
            domain.AdminSection(
                name="sessions",
                fields=(
                    _field("ai.legacy_prepare"),
                    _field("ai.legacy_prepare_from"),
                    _field("ai.deadline_s"),
                    _field("ai.core_document_max_kb", advanced=True),
                    _field("ai.new_check_min", advanced=True),
                    _field("ai.skill_initial_fill", advanced=True),
                    _field("ai.skill_refresh", advanced=True),
                ),
            ),
        ),
    ),
    domain.AdminPage(
        name="quota",
        group="operation",
        order=40,
        sections=(
            domain.AdminSection(
                name="calculator",
                fields=(_field("ai.quota"),),
                widget="quota",
            ),
        ),
    ),
    domain.AdminPage(
        name="faults",
        group="operation",
        order=50,
        sections=(
            domain.AdminSection(
                name="mail",
                fields=(
                    _field("features.alert.enabled"),
                    _field("features.alert.recipient"),
                ),
            ),
            domain.AdminSection(
                name="reported",
                fields=(
                    _field("features.alert.ai_from"),
                    _field("features.alert.quota"),
                    _field("features.alert.all_clear"),
                    _field("features.alert.halted_starting_at_h"),
                    _field("features.alert.precheck_starting_at_min"),
                    _field("features.alert.retry_h"),
                ),
                condition=("features.alert.enabled", True),
            ),
            domain.AdminSection(
                name="mail_server",
                fields=(
                    _field("features.alert.smtp.host"),
                    _field("features.alert.smtp.port"),
                    _field("features.alert.smtp.encryption"),
                    _field("features.alert.smtp.user"),
                    _field("features.alert.smtp.sender"),
                    _field("features.alert.smtp.deadline_s", advanced=True),
                ),
                condition=("features.alert.enabled", True),
                secrets=("STOERMELDUNG_SMTP_PASS",),
            ),
            domain.AdminSection(
                name="encryption",
                fields=(
                    _field("suspicion.last"),
                    _field("suspicion.share_percent"),
                ),
            ),
        ),
    ),
    domain.AdminPage(
        name="sources",
        group="reading",
        order=10,
        sections=(
            domain.AdminSection(
                name="case_types",
                fields=(_field("storage.sources"),),
            ),
            domain.AdminSection(
                name="volumes",
                fields=(_field("machine.volumes"),),
            ),
            domain.AdminSection(
                name="blocklist",
                fields=(_field("storage.blocklist"),),
            ),
            domain.AdminSection(
                name="structure",
                fields=(
                    _field("structure.office_words"),
                    _field("structure.template_words"),
                    _field("structure.check_enabled"),
                    _field("structure.check_every_days"),
                ),
            ),
        ),
    ),
    domain.AdminPage(
        name="reading",
        group="reading",
        order=20,
        sections=(
            domain.AdminSection(
                name="ocr",
                fields=(
                    _field("read.ocr_language"),
                    _field("read.ocr_pages"),
                    _field("read.deadline_page_s"),
                    _field("read.ocr_max_edge_inch", advanced=True),
                    _field("read.scan_threshold_char", advanced=True),
                ),
            ),
            domain.AdminSection(
                name="word_lists",
                fields=_word_fields(),
                rows=WORD_LISTS,
                columns=("read", "supplement", "example"),
            ),
            domain.AdminSection(
                name="own_products",
                fields=(
                    _field("read.own_tasks_folder"),
                    _field("read.own_tasks_files"),
                    _field("read.phases"),
                ),
            ),
            domain.AdminSection(
                name="series",
                fields=(
                    _field("read.series_enabled"),
                    _field("read.threshold_series"),
                    _field("read.threshold_series_folder"),
                    _field("read.series_sample", advanced=True),
                    _field("read.series_similar", advanced=True),
                    _field("read.series_outlier_share", advanced=True),
                ),
            ),
            domain.AdminSection(
                name="limits",
                fields=(
                    _field("read.text_max_char", advanced=True),
                    _field("read.xlsx_max_lines", advanced=True),
                    _field("read.plain_text_max_bytes", advanced=True),
                    _field("read.deadline_text_s", advanced=True),
                    _field("read.deadline_soffice_s", advanced=True),
                    _field("read.index_group_starting_at", advanced=True),
                    _field("read.index_group_names", advanced=True),
                ),
                advanced=True,
            ),
        ),
    ),
    domain.AdminPage(
        name="packed_files",
        group="reading",
        order=30,
        sections=(
            domain.AdminSection(
                name="packed_files",
                fields=(
                    _field("features.archives.enabled"),
                    _field("features.archives.depth", advanced=True),
                    _field("features.archives.deadline_s", advanced=True),
                ),
            ),
            domain.AdminSection(
                name="folder_directory",
                fields=(
                    _field("features.folder_directory.enabled"),
                    _field("features.folder_directory.depth", advanced=True),
                ),
            ),
            domain.AdminSection(
                name="sidecar",
                fields=(
                    _field("features.sidecar.enabled"),
                    _field("features.sidecar.file_name", advanced=True),
                    _field("features.sidecar.title", advanced=True),
                    _field("features.sidecar.name_logs", advanced=True),
                    _field("features.sidecar.name_images", advanced=True),
                    _field("features.sidecar.group_folder", advanced=True),
                    _field("features.sidecar.identifier_pattern", advanced=True),
                    _field("features.sidecar.name_identifier", advanced=True),
                ),
            ),
        ),
    ),
    # One view: the tree of the editor shows the settings of all sections, in this order.
    domain.AdminPage(
        name="dossier",
        group="dossiers",
        order=10,
        sections=(
            domain.AdminSection(
                name="header",
                fields=(
                    _field("dossier.header_fields"),
                    _field("dossier.required_facts"),
                    _field("dossier.list_columns"),
                    _field("dossier.tags"),
                ),
            ),
            domain.AdminSection(
                name="page",
                fields=(_field("dossier.page"),),
                widget="dossier_editor",
            ),
            domain.AdminSection(
                name="misc",
                fields=(
                    _field("dossier.misc_caption"),
                    _field("dossier.misc", advanced=True),
                ),
            ),
            domain.AdminSection(
                name="parties",
                fields=(
                    _field("features.parties.enabled"),
                    _field("features.parties.fields"),
                    _field("features.parties.template", advanced=True),
                    _field("features.parties.context_char", advanced=True),
                    _field("features.parties.case_genitive", advanced=True),
                ),
            ),
            domain.AdminSection(
                name="terms",
                fields=(
                    _field("features.facts.appointment_types"),
                    _field("features.facts.document_type"),
                    _field("features.facts.amount_type"),
                    _field("features.facts.roles"),
                    _field("features.facts.single_role"),
                    _field("features.facts.own_roles"),
                ),
            ),
            domain.AdminSection(
                name="hints",
                fields=(
                    _field("features.facts.keywords"),
                    _field("dossier.findings_filter", long=True),
                    _field("features.facts.hints"),
                    _field("features.facts.hint_dossier"),
                    _field("features.facts.reference", advanced=True),
                    _field("features.facts.core_passages_char", advanced=True),
                    _field("features.facts.core_passage_before_char", advanced=True),
                    _field("features.facts.core_passage_after_char", advanced=True),
                    _field("features.facts.passages_char", advanced=True),
                ),
            ),
            domain.AdminSection(
                name="recognition",
                fields=(
                    _field("features.facts.total_from", advanced=True),
                    _field("features.facts.legal_forms", advanced=True),
                    _field("features.facts.similar", advanced=True),
                    _field("features.facts.without_fingerprint", advanced=True),
                    _field("features.facts.case", advanced=True),
                ),
                advanced=True,
            ),
            domain.AdminSection(
                name="patterns",
                fields=(
                    _field("features.facts.date_patterns", advanced=True),
                    _field("features.facts.months", advanced=True),
                    _field("features.facts.range_words", advanced=True),
                    _field("features.parties.postal_code_pattern", advanced=True),
                ),
                advanced=True,
            ),
            domain.AdminSection(
                name="lists",
                fields=(_field("dossier.value_lists"),),
            ),
            domain.AdminSection(
                name="predecessor",
                fields=(
                    _field("features.quote_search.enabled"),
                    _field("features.quote_search.from"),
                    _field("features.quote_search.to"),
                    _field("features.quote_search.coverage", advanced=True),
                    _field("features.quote_search.min_rarely", advanced=True),
                    _field("features.quote_search.rarely_limit", advanced=True),
                ),
            ),
            domain.AdminSection(
                name="start_page",
                fields=(
                    _field("times.active_days"),
                    _field("times.overview_days"),
                    _field("times.incident_days"),
                ),
            ),
            domain.AdminSection(
                name="technical",
                fields=(
                    _field("dossier.web_folder", advanced=True),
                    _field("dossier.field_type", advanced=True),
                    _field("dossier.refill", advanced=True),
                ),
                advanced=True,
            ),
        ),
    ),
    domain.AdminPage(
        name="notices",
        group="support",
        order=20,
        sections=(
            domain.AdminSection(
                name="window",
                fields=(
                    _field("features.notices.enabled"),
                    _field("features.notices.sender"),
                    _field("features.notices.retain_days"),
                    _field("features.notices.folder", advanced=True),
                ),
            ),
        ),
    ),
    domain.AdminPage(
        name="company",
        group="system",
        order=10,
        sections=(
            domain.AdminSection(
                name="company",
                fields=(
                    _field("company.name"),
                    _field("company.page_title"),
                    _field("company.tag"),
                    _field("language"),
                ),
            ),
        ),
    ),
    domain.AdminPage(
        name="machine",
        group="system",
        order=20,
        sections=(
            domain.AdminSection(
                name="locations",
                fields=(
                    _field("machine.memory", read_only=True),
                    _field("machine.work_dir", read_only=True),
                    _field("machine.log_folder", read_only=True),
                ),
            ),
            domain.AdminSection(
                name="more_locations",
                fields=(
                    _field("machine.exchange"),
                    _field("machine.secrets_file"),
                    _field("machine.log_archive"),
                    _field("machine.log_max_mb", advanced=True),
                ),
            ),
            domain.AdminSection(
                name="performance",
                fields=(_field("machine.worker"),),
            ),
            domain.AdminSection(
                name="programs",
                fields=(
                    _field("machine.tesseract", advanced=True),
                    _field("machine.tessdata", advanced=True),
                    _field("machine.pdftotext", advanced=True),
                    _field("machine.soffice", advanced=True),
                    _field("machine.tar", advanced=True),
                ),
                advanced=True,
            ),
            domain.AdminSection(
                name="reconcile",
                fields=(
                    _field("reconcile.report_keep"),
                    _field("reconcile.old_starting_at_days"),
                ),
            ),
            domain.AdminSection(
                name="permissions",
                fields=(
                    _field("permissions.check_enabled"),
                    _field("permissions.check_every_days"),
                ),
            ),
            domain.AdminSection(
                name="admin",
                fields=(_field("machine.admin_idle_min", advanced=True),),
                advanced=True,
            ),
        ),
    ),
    domain.AdminPage(
        name="modules",
        group="system",
        order=30,
        sections=(
            domain.AdminSection(
                name="modules",
                fields=(_field("features.addons"),),
                widget="modules",
            ),
            domain.AdminSection(
                name="folders",
                fields=(_field("features.addon_paths", advanced=True),),
                advanced=True,
            ),
        ),
    ),
    domain.AdminPage(
        name="backups",
        group="system",
        order=40,
        sections=(
            domain.AdminSection(
                name="backups",
                widget="backups",
            ),
        ),
    ),
)
