# Copyright 2026 OpenSynergy Indonesia
# Copyright 2026 PT. Simetri Sinergi Indonesia
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

from odoo import _, api, fields, models
from odoo.exceptions import UserError


class SchoolAdmissionPaymentTerm(models.Model):
    # Extension of the admission payment term: refuses deleting a
    # term that a fee waiver or one of its Schedule lines refers to,
    # summarizes the fee waiver of the term and feeds it into the
    # deduction hooks of the payment term.
    _name = "school_admission_payment_term"
    _inherit = [
        "school_admission_payment_term",
    ]

    fee_waiver_schedule_ids = fields.One2many(
        string="Fee Waiver Schedules",
        comodel_name="school_fee_waiver_schedule",
        inverse_name="admission_payment_term_id",
        readonly=True,
        help="Fee waiver schedule lines that target this payment term.",
    )
    fee_waiver_amount_reduction = fields.Monetary(
        string="Fee Waiver Reduction",
        currency_field="currency_id",
        compute="_compute_fee_waiver_amount",
        store=True,
        compute_sudo=True,
        groups="ssi_school_fee_waiver.school_fee_waiver_viewer_group",
        help="Effective fee waiver of this payment term: Fee Waiver "
        "Deducted plus Fee Waiver Deduction Pending. Zero for a "
        "cancelled or voided payment term.",
    )
    fee_waiver_amount = fields.Monetary(
        string="Fee Waiver Planned",
        currency_field="currency_id",
        compute="_compute_fee_waiver_amount",
        store=True,
        compute_sudo=True,
        groups="ssi_school_fee_waiver.school_fee_waiver_viewer_group",
        help="Total fee waiver given to this payment term: the sum of "
        "Amount Planned of Scheduled and Realized schedule lines whose "
        "waiver is Running or Finished. Zero for a cancelled or voided "
        "payment term.",
    )
    fee_waiver_amount_deducted = fields.Monetary(
        string="Fee Waiver Deducted",
        currency_field="currency_id",
        compute="_compute_fee_waiver_amount",
        store=True,
        compute_sudo=True,
        groups="ssi_school_fee_waiver.school_fee_waiver_viewer_group",
        help="Fee waiver already deducted: the sum of Amount Realized "
        "of Realized schedule lines. Zero for a cancelled or voided "
        "payment term.",
    )
    fee_waiver_amount_deducted_planned = fields.Monetary(
        string="Fee Waiver Deducted (Planned)",
        currency_field="currency_id",
        compute="_compute_fee_waiver_amount",
        store=True,
        compute_sudo=True,
        groups="ssi_school_fee_waiver.school_fee_waiver_viewer_group",
        help="Planned amount of the fee waiver already deducted: the "
        "sum of Amount Planned of Realized schedule lines. It can "
        "exceed the actual deducted amount on a partial deduction. "
        "Zero for a cancelled or voided payment term.",
    )
    fee_waiver_amount_undeducted = fields.Monetary(
        string="Fee Waiver Deduction Pending",
        currency_field="currency_id",
        compute="_compute_fee_waiver_amount",
        store=True,
        compute_sudo=True,
        groups="ssi_school_fee_waiver.school_fee_waiver_viewer_group",
        help="Fee waiver still waiting for deduction: the sum of "
        "Amount Planned of Scheduled schedule lines whose waiver is "
        "Running or Finished. Zero for a cancelled or voided payment "
        "term.",
    )

    @api.depends(
        "state",
        "fee_waiver_schedule_ids.state",
        "fee_waiver_schedule_ids.amount_planned",
        "fee_waiver_schedule_ids.amount_realized",
        "fee_waiver_schedule_ids.waiver_id.state",
    )
    def _compute_fee_waiver_amount(self):
        """Summarize the fee waiver schedules of each payment term.

        Only schedule lines whose waiver is ``open`` or ``done``
        count. Draft, Skipped and Cancelled schedule lines are
        ignored; the unrealized remainder of a partial deduction is
        not counted as pending deduction, since a Realized line can
        not be deducted again. A ``cancelled`` or ``voided`` payment
        term gets zero in every field. The reduction is the deducted
        amount plus the pending amount.

        :return: nothing; assigns the five ``fee_waiver_amount*``
            fields
        """
        for record in self:
            total = 0.0
            deducted = 0.0
            deducted_planned = 0.0
            undeducted = 0.0
            schedules = record.fee_waiver_schedule_ids
            if record.state in ("cancelled", "voided"):
                schedules = schedules.browse()
            for schedule in schedules:
                if schedule.waiver_id.state not in ("open", "done"):
                    continue
                if schedule.state == "scheduled":
                    total += schedule.amount_planned
                    undeducted += schedule.amount_planned
                elif schedule.state == "realized":
                    total += schedule.amount_planned
                    deducted += schedule.amount_realized
                    deducted_planned += schedule.amount_planned
            record.fee_waiver_amount_reduction = deducted + undeducted
            record.fee_waiver_amount = total
            record.fee_waiver_amount_deducted = deducted
            record.fee_waiver_amount_deducted_planned = deducted_planned
            record.fee_waiver_amount_undeducted = undeducted

    def _get_amount_deduction(self):
        """Add the fee waiver to the effective deduction of the term.

        :return: Deduction of the base modules plus
            ``fee_waiver_amount_reduction``.
        :rtype: float
        """
        self.ensure_one()
        result = super()._get_amount_deduction()
        return result + self.fee_waiver_amount_reduction

    def _get_amount_deducted(self):
        """Add the deducted fee waiver to the deducted amount.

        :return: Deducted amount of the base modules plus
            ``fee_waiver_amount_deducted``.
        :rtype: float
        """
        self.ensure_one()
        result = super()._get_amount_deducted()
        return result + self.fee_waiver_amount_deducted

    @api.depends(
        "fee_waiver_amount_reduction",
        "fee_waiver_amount_deducted",
    )
    def _compute_amount_deduction(self):
        """Recompute the term deduction when the fee waiver changes.

        :return: None
        """
        super()._compute_amount_deduction()

    def _check_fee_waiver_reference(self):
        """Reject deleting a payment term referred to by a fee waiver.

        Looks for a fee waiver whose ``admission_payment_term_id`` is
        one of these terms, or a Schedule line pinned to one of them.
        The state of the waiver does not matter: the database foreign
        keys are ``restrict`` regardless of state.

        :raises UserError: naming the first referring waiver and the
            payment term it refers to.
        :return: None
        """
        if not self.ids:
            return
        waiver_model = self.env["school_fee_waiver"].sudo()
        schedule_model = self.env["school_fee_waiver_schedule"].sudo()
        waiver = waiver_model.search(
            [("admission_payment_term_id", "in", self.ids)],
            limit=1,
        )
        term = waiver.admission_payment_term_id
        if not waiver:
            schedule = schedule_model.search(
                [("admission_payment_term_id", "in", self.ids)],
                limit=1,
            )
            waiver = schedule.waiver_id
            term = schedule.admission_payment_term_id
        if waiver:
            error_message = """
Document Type: %s
Context: Delete admission payment term
Database ID: %s
Problem: Payment term '%s' is referenced by fee waiver '%s'
Solution: Cancel the fee waiver before deleting its payment terms
""" % (
                self._description,
                term.id,
                term.display_name,
                waiver.display_name,
            )
            raise UserError(_(error_message))

    def unlink(self):
        """Refuse deleting payment terms referred to by a fee waiver.

        Guarding ``unlink`` (rather than the Compute Payment button)
        covers Compute Payment, the Copy Payment Term wizard, and
        manual deletion of a row in a single place.

        :raises UserError: when a fee waiver refers to a deleted term.
        :return: ``True``
        """
        self._check_fee_waiver_reference()
        return super().unlink()
