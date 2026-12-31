# Copyright 2026 OpenSynergy Indonesia
# Copyright 2026 PT. Simetri Sinergi Indonesia
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
#
# Migration: 14.0.1.4.0 -> 14.0.1.5.0
#
# Changes: the stored fee waiver amounts follow new rules. A
#          ``cancelled`` or ``voided`` payment term now carries zero,
#          and the admission amounts are the sum of the payment term
#          amounts. Odoo does not recompute an existing stored column
#          just because its compute or dependencies changed, so the
#          existing rows are recomputed here: payment terms first,
#          then admissions.

import logging

from openupgradelib import openupgrade

_logger = logging.getLogger(__name__)

_TERM_FIELDS = [
    "fee_waiver_amount_reduction",
    "fee_waiver_amount",
    "fee_waiver_amount_deducted",
    "fee_waiver_amount_deducted_planned",
    "fee_waiver_amount_undeducted",
]

_ADMISSION_FIELDS = [
    "amount_fee_waiver",
    "amount_fee_waiver_deducted",
    "amount_fee_waiver_undeducted",
]


def _recompute(records, field_names):
    """Recompute stored compute fields and write them to the database.

    The fields are marked with ``add_to_compute`` so the values are
    assigned in protected mode, without calling the ``write()`` of the
    model.

    :param records: the recordset to recompute
    :param field_names: names of the stored compute fields
    :return: None
    """
    for field_name in field_names:
        records.env.add_to_compute(records._fields[field_name], records)
    records.flush(field_names)


@openupgrade.migrate()
def migrate(env, version):
    """Recompute the stored fee waiver amounts of existing data.

    The admission amounts are marked as modified afterwards, so the
    stored fields that depend on them (the billing breakdown) follow.

    :param env: the migration environment
    :param version: the installed version before the upgrade (unused)
    :return: None
    """
    terms = env["school_admission_payment_term"].with_context(active_test=False)
    terms = terms.search([])
    _recompute(terms, _TERM_FIELDS)
    _logger.info("Recomputed fee waiver on %s payment term(s).", len(terms))

    admissions = env["school_admission"].with_context(active_test=False)
    admissions = admissions.search([])
    _recompute(admissions, _ADMISSION_FIELDS)
    admissions.modified(_ADMISSION_FIELDS)
    admissions.flush()
    _logger.info("Recomputed fee waiver on %s admission(s).", len(admissions))
