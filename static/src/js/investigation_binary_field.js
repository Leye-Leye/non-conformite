/** @odoo-module **/

import { onWillDestroy, onWillUpdateProps, useState } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { useFileViewer } from "@web/core/file_viewer/file_viewer_hook";
import { registry } from "@web/core/registry";
import { isBinarySize } from "@web/core/utils/binary";
import { url } from "@web/core/utils/urls";
import { BinaryField, binaryField } from "@web/views/fields/binary/binary_field";

const IMAGE_EXTENSIONS = new Set(["png", "jpg", "jpeg", "gif", "webp", "bmp", "svg"]);
const TEXT_EXTENSIONS = new Set(["txt", "csv", "log", "json", "xml"]);

export class InvestigationBinaryField extends BinaryField {
    static template = "neurotech_quality.InvestigationBinaryField";

    setup() {
        super.setup();
        this.fileViewer = useFileViewer();
        this.state = useState({
            objectUrl: "",
        });
        onWillUpdateProps((nextProps) => {
            if (!nextProps.record.dirty && this.state.objectUrl) {
                URL.revokeObjectURL(this.state.objectUrl);
                this.state.objectUrl = "";
            }
        });
        onWillDestroy(() => {
            if (this.state.objectUrl) {
                URL.revokeObjectURL(this.state.objectUrl);
                this.state.objectUrl = "";
            }
        });
    }

    get hasFile() {
        return Boolean(this.props.record.data[this.props.name]);
    }

    get displayFileName() {
        const rawName = this.props.fileNameField ? this.props.record.data[this.props.fileNameField] : "";
        if (rawName && typeof rawName === "string") {
            return rawName;
        }
        if (this.fileName && !isBinarySize(this.fileName)) {
            return this.fileName;
        }
        return this.hasFile ? _t("Document joint") : "";
    }

    get fileExtension() {
        const name = this.displayFileName || "";
        const dotIdx = name.lastIndexOf(".");
        return dotIdx >= 0 ? name.slice(dotIdx + 1).toLowerCase() : "";
    }

    get fileIconClass() {
        const ext = this.fileExtension;
        if (ext === "pdf") {
            return "fa-file-pdf-o text-danger";
        }
        if (IMAGE_EXTENSIONS.has(ext)) {
            return "fa-file-image-o text-primary";
        }
        if (["doc", "docx", "odt"].includes(ext)) {
            return "fa-file-word-o text-primary";
        }
        if (["xls", "xlsx", "ods", "csv"].includes(ext)) {
            return "fa-file-excel-o text-success";
        }
        if (["ppt", "pptx", "odp"].includes(ext)) {
            return "fa-file-powerpoint-o text-warning";
        }
        if (["zip", "rar", "7z", "tar", "gz"].includes(ext)) {
            return "fa-file-archive-o text-warning";
        }
        if (TEXT_EXTENSIONS.has(ext)) {
            return "fa-file-text-o text-muted";
        }
        return "fa-file-o text-muted";
    }

    update(fileInfo) {
        if (this.state.objectUrl) {
            URL.revokeObjectURL(this.state.objectUrl);
            this.state.objectUrl = "";
        }
        if (fileInfo && fileInfo.objectUrl) {
            this.state.objectUrl = fileInfo.objectUrl;
        }
        return super.update(fileInfo || {});
    }

    getDownloadData() {
        const data = super.getDownloadData();
        data.filename_field = this.props.fileNameField || "";
        data.filename = this.displayFileName || "";
        return data;
    }

    onFileConsult() {
        if (!this.hasFile) {
            return;
        }
        const ext = this.fileExtension;
        const isPdf = ext === "pdf";
        const isImage = IMAGE_EXTENSIONS.has(ext);
        const isText = TEXT_EXTENSIONS.has(ext);
        const canFetchSaved = Boolean(this.props.record.resId && !this.props.record.dirty);

        if ((isPdf || isImage || isText) && canFetchSaved) {
            const baseParams = {
                model: this.props.record.resModel,
                id: this.props.record.resId,
                field: this.props.name,
            };
            if (this.props.fileNameField) {
                baseParams.filename_field = this.props.fileNameField;
            }
            const contentUrl = url("/web/content", baseParams);
            const downloadUrl = url("/web/content", { ...baseParams, download: true });
            const defaultSource = isPdf
                ? `/web/static/lib/pdfjs/web/viewer.html?file=${encodeURIComponent(contentUrl)}`
                : contentUrl;
            this.fileViewer.open({
                displayName: this.displayFileName,
                downloadUrl,
                defaultSource,
                isPdf,
                isImage,
                isText,
                isVideo: false,
                isUrlYoutube: false,
                isViewable: true,
                mimetype: isPdf ? "application/pdf" : undefined,
            });
            return;
        }
        if (isPdf && this.state.objectUrl) {
            this.fileViewer.open({
                displayName: this.displayFileName,
                downloadUrl: this.state.objectUrl,
                defaultSource: `/web/static/lib/pdfjs/web/viewer.html?file=${encodeURIComponent(this.state.objectUrl)}`,
                isPdf: true,
                isImage: false,
                isText: false,
                isVideo: false,
                isUrlYoutube: false,
                isViewable: true,
                mimetype: "application/pdf",
            });
            return;
        }
        this.onFileDownload();
    }
}

export const ntBinaryConsultField = {
    ...binaryField,
    component: InvestigationBinaryField,
};

registry.category("fields").add("nt_binary_consult", ntBinaryConsultField);
registry.category("fields").add("list.nt_binary_consult", ntBinaryConsultField);
