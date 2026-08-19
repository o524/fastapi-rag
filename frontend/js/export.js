/**
 * 多格式导出 — 前端 Blob 流下载
 *
 * 避坑指南：
 * 1. 必须用 response.blob() 而非 response.json()
 * 2. 不同格式对应不同的 MIME type
 * 3. 用 URL.createObjectURL + a.click 触发下载，避免 window.open 被拦截
 */
const EXPORT = (() => {

    const MIME_TYPES = {
        pdf: 'application/pdf',
        docx: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
        xlsx: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        json: 'application/json',
        markdown: 'text/markdown',
        txt: 'text/plain',
    };

    const EXTENSIONS = {
        pdf: 'pdf', docx: 'docx', xlsx: 'xlsx',
        json: 'json', markdown: 'md', txt: 'txt',
    };

    /**
     * 通用下载函数
     * @param {string} url - API 地址
     * @param {string} format - pdf / docx / xlsx / json / markdown / txt
     * @param {string} filename - 下载文件名（不含扩展名）
     * @param {object} body - POST 请求体（可选）
     */
    async function download(url, format, filename, body = null) {
        try {
            const opts = {
                method: body ? 'POST' : 'GET',
                headers: {},
            };
            if (body) {
                opts.headers['Content-Type'] = 'application/json';
                opts.body = JSON.stringify(body);
            }

            const resp = await AUTH.api(url, opts);
            const blob = await resp.blob();

            const ext = EXTENSIONS[format] || format;
            const mime = MIME_TYPES[format] || 'application/octet-stream';

            const blobUrl = URL.createObjectURL(new Blob([blob], { type: mime }));
            const a = document.createElement('a');
            a.href = blobUrl;
            a.download = `${filename}.${ext}`;
            document.body.appendChild(a);
            a.click();
            document.body.removeChild(a);
            URL.revokeObjectURL(blobUrl);

            return true;
        } catch (e) {
            console.error('导出失败:', e);
            throw e;
        }
    }

    /**
     * 导出对话记录
     */
    function exportConversation(sessionId, format) {
        return download(
            `/api/v1/user/export/conversation/${sessionId}?format=${format}`,
            format,
            `rag-conversation-${sessionId.substring(0, 8)}`
        );
    }

    /**
     * 导出知识库文档
     */
    function exportDocument(docId, format) {
        return download(
            `/api/v1/user/export/document/${docId}?format=${format}`,
            format,
            `rag-document-${docId.substring(0, 8)}`
        );
    }

    return { download, exportConversation, exportDocument };
})();