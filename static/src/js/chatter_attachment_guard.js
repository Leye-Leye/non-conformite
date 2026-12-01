/** @odoo-module **/

import { patch } from "@web/core/utils/patch";
import { Attachment } from "@mail/core/common/attachment_model";

const PROTECTED_QUALITY_MODELS = new Set(["quality.nc", "quality.action"]);

patch(Attachment.prototype, {
    get isDeletable() {
        const model = this.thread?.model || this.message?.thread?.model;
        if (model && PROTECTED_QUALITY_MODELS.has(model)) {
            return false;
        }
        return super.isDeletable;
    },
});
