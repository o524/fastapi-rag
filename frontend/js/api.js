/**
 * 统一 API 请求层
 *
 * 避坑指南：
 * 1. 所有 API 前缀统一为 /api/v1
 * 2. admin 接口自动加 /admin 前缀，user 接口加 /user 前缀
 * 3. 流式请求用 fetch + ReadableStream，不要用 EventSource
 */

const API_BASE = '/api/v1';

const API = {
    // ===== 用户端 =====
    user: {
        chat: {
            query: (question, sessionId, topK = 5) =>
                AUTH.api(`${API_BASE}/user/chat/query`, {
                    method: 'POST',
                    body: JSON.stringify({ question, session_id: sessionId, top_k: topK }),
                }),
            streamQuery: (question, sessionId, topK = 5) =>
                fetch(`${API_BASE}/user/chat/query/stream`, {
                    method: 'POST',
                    headers: {
                        'Content-Type': 'application/json',
                        'Authorization': `Bearer ${AUTH.getToken()}`,
                    },
                    body: JSON.stringify({ question, session_id: sessionId, top_k: topK }),
                }),
        },
        export: {
            conversation: (sessionId, format) =>
                EXPORT.exportConversation(sessionId, format),
        },
        settings: {
            get: () => AUTH.api(`${API_BASE}/user/settings`),
            update: (data) => AUTH.api(`${API_BASE}/user/settings`, {
                method: 'PUT',
                body: JSON.stringify(data),
            }),
        },
        models: {
            list: () => AUTH.api(`${API_BASE}/user/models/available`),
            setPreferred: (modelId) => AUTH.api(`${API_BASE}/user/settings`, {
                method: 'PUT',
                body: JSON.stringify({ preferred_model: modelId }),
            }),
        },
    },

    // ===== 管理端 =====
    admin: {
        users: {
            list: () => AUTH.api(`${API_BASE}/admin/users`),
            create: (data) => AUTH.api(`${API_BASE}/admin/users`, {
                method: 'POST', body: JSON.stringify(data),
            }),
            update: (id, data) => AUTH.api(`${API_BASE}/admin/users/${id}`, {
                method: 'PUT', body: JSON.stringify(data),
            }),
            delete: (id) => AUTH.api(`${API_BASE}/admin/users/${id}`, {
                method: 'DELETE',
            }),
        },
        models: {
            list: () => AUTH.api(`${API_BASE}/admin/models`),
            create: (data) => AUTH.api(`${API_BASE}/admin/models`, {
                method: 'POST', body: JSON.stringify(data),
            }),
            update: (id, data) => AUTH.api(`${API_BASE}/admin/models/${id}`, {
                method: 'PUT', body: JSON.stringify(data),
            }),
            delete: (id) => AUTH.api(`${API_BASE}/admin/models/${id}`, {
                method: 'DELETE',
            }),
            activate: (id) => AUTH.api(`${API_BASE}/admin/models/${id}/activate`, {
                method: 'PUT',
            }),
        },
        system: {
            status: () => AUTH.api(`${API_BASE}/admin/system/status`),
            config: (data) => AUTH.api(`${API_BASE}/admin/system/config`, {
                method: 'PUT', body: JSON.stringify(data),
            }),
            clearCache: () => AUTH.api(`${API_BASE}/admin/system/cache/clear`, {
                method: 'POST',
            }),
        },
    },

    // ===== 公共（无需鉴权） =====
    auth: {
        login: (username, password) =>
            fetch(`${API_BASE}/auth/login`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ username, password }),
            }),
    },
};