"""Switches and values of the AI steps from the config, built once per round of the AI process."""

from dataclasses import dataclass
from typing import Any

from vbkb.config import page_shape, settings
from vbkb.render import ai_jobs
from vbkb.rules import facts_list
from vbkb.tasks import document_ai, key_facts, parties_ai, task_list


@dataclass(frozen=True, kw_only=True)
class Features:
    """Switches and values of the steps for a round."""

    switch: task_list.Switch
    value_documents: document_ai.Values
    value_key_facts: key_facts.Values
    value_parties: parties_ai.Values


def features(round_: settings.Settings) -> Features:
    """The features of the AI work according to the config of the round.

    Keywords are always read, facts if the page has a section with source "facts" (only for that
    are they read), parties with their feature; the AI round runs if its process is started.

    The parties get template, word for the case and fields from the config. The rules of the
    facts list are built once and go to the task list and to the key facts, so that due date
    and fingerprint compute the same; they come from `features.facts.*`. From the same section
    the reading of the facts gets the allowed terms (the same four lists as the rules, so that job
    and facts list compute with the same terms), word for the case, reference, hints, keywords
    and the room for their places, the types for the follow-up reading of the total (also in the
    task list, which makes up for one that was cut off), the month names and the date forms; the
    key facts get word and hints."""

    def value(name: str) -> Any:
        return round_.value(f"features.facts.{name}")

    def items(name: str) -> tuple[str, ...]:
        return tuple(value(name))

    shape = page_shape.shape(round_)
    rules = _rules(round_)
    case, hints = value("case"), items("hints")
    total_from = items("total_from")
    value_documents = document_ai.Values(
        location=facts_list.LOCATION,
        lists=ai_jobs.Lists(
            appointment_types=rules.appointment_types,
            roles=rules.roles,
            document_type=rules.document_type,
            amount_type=rules.amount_type,
        ),
        case=case,
        reference=value("reference"),
        hints=hints,
        keywords=items("keywords"),
        total_from=total_from,
        months=items("months"),
        date_patterns=items("date_patterns"),
        range_words=items("range_words"),
        core_room=task_list.core_room(round_),
        passages_char=value("passages_char"),
    )
    return Features(
        switch=task_list.Switch(
            facts=bool(shape.snippet("facts")),
            parties=round_.enabled("parties"),
            rules=rules,
            facts_value=value_documents.facts_value(),
            words=value_documents.core_edition,
            total_from=total_from,
        ),
        value_documents=value_documents,
        value_key_facts=key_facts.Values(rules=rules, case=case, hints=hints),
        value_parties=parties_ai.Values(
            template=round_.value("features.parties.template"),
            fields=tuple(
                page_shape.read_field(raw) for raw in round_.value("features.parties.fields")
            ),
            case=round_.value("features.parties.case_genitive"),
        ),
    )


def _rules(round_: settings.Settings) -> facts_list.Rules:
    """The rules of the facts list from `features.facts.*`; empty term list = all allowed."""

    def items(name: str) -> tuple[str, ...]:
        return tuple(round_.value(f"features.facts.{name}"))

    return facts_list.Rules(
        single_role=items("single_role"),
        own_roles=items("own_roles"),
        legal_forms=items("legal_forms"),
        similar=round_.value("features.facts.similar"),
        without_fingerprint=items("without_fingerprint"),
        appointment_types=items("appointment_types") or None,
        roles=items("roles") or None,
        document_type=items("document_type") or None,
        amount_type=items("amount_type") or None,
    )
