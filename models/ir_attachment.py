# -*- coding: utf-8 -*-
from odoo import _, models
from odoo.exceptions import AccessError


class IrAttachment(models.Model):
    _inherit = 'ir.attachment'

    _QUALITY_PROTECTED_MODELS = frozenset({'quality.nc', 'quality.action'})

    def _check_quality_attachment_immutability(self, action_label):
        if self.env.su or self.env.context.get('_quality_allow_attachment_unlink'):
            return
        protected_atts = self.filtered(
            lambda att: att.res_model in self._QUALITY_PROTECTED_MODELS and att.res_id
        )
        if protected_atts:
            raise AccessError(_(
                "Traçabilité inaltérable : vous ne pouvez pas %s le document « %s » rattaché à un dossier Qualité."
            ) % (action_label, protected_atts[0].name or protected_atts[0].display_name))
        if self.ids:
            msg_protected = self.env['mail.message'].sudo().search([
                ('attachment_ids', 'in', self.ids),
                ('model', 'in', list(self._QUALITY_PROTECTED_MODELS)),
            ], limit=1)
            if msg_protected:
                raise AccessError(_(
                    "Traçabilité inaltérable : vous ne pouvez pas %s une pièce jointe d'un fil de discussion Qualité."
                ) % action_label)

    def write(self, vals):
        if ('res_model' in vals or 'res_id' in vals) and not self.env.su:
            for att in self:
                if att.res_model in self._QUALITY_PROTECTED_MODELS and att.res_id:
                    new_model = vals.get('res_model', att.res_model)
                    new_res_id = vals.get('res_id', att.res_id)
                    if new_model != att.res_model or new_res_id != att.res_id:
                        att._check_quality_attachment_immutability(_("détacher"))
        return super().write(vals)

    def unlink(self):
        self._check_quality_attachment_immutability(_("supprimer"))
        return super().unlink()
