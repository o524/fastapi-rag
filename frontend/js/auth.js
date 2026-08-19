/**
 * 前端鉴权 + 路由守卫
 *
 * 避坑指南：
 * 1. token 存 localStorage，每次请求通过 Authorization header 发送
 * 2. 前端角色判断仅用于 UI 展示，真正的权限控制在后端
 * 3. 登录过期时自动跳转登录页
 */

const AUTH = (() => {
    const TOKEN_KEY = 'rag-auth-token';
    const USER_KEY = 'rag-auth-user';

    function getToken() {
        return localStorage.getItem(TOKEN_KEY);
    }

    function getUser() {
        try {
            return JSON.parse(localStorage.getItem(USER_KEY) || 'null');
        } catch { return null; }
    }

    function setAuth(token, user) {
        localStorage.setItem(TOKEN_KEY, token);
        localStorage.setItem(USER_KEY, JSON.stringify(user));
    }

    function clearAuth() {
        localStorage.removeItem(TOKEN_KEY);
        localStorage.removeItem(USER_KEY);
    }

    function isLoggedIn() {
        return !!getToken();
    }

    function hasRole(...roles) {
        const user = getUser();
        return user && roles.includes(user.role);
    }

    /**
     * 路由守卫：根据角色显示/隐藏 UI 元素
     * 用法：给元素添加 data-role="admin,user" 属性
     */
    function applyRoleGuard() {
        const user = getUser();
        document.querySelectorAll('[data-role]').forEach(el => {
            const allowed = el.dataset.role.split(',');
            if (!user || !allowed.includes(user.role)) {
                el.style.display = 'none';
            }
        });
    }

    /**
     * 带鉴权的 fetch 封装
     */
    async function api(url, opts = {}) {
        const headers = { ...opts.headers };
        const token = getToken();
        if (token) {
            headers['Authorization'] = `Bearer ${token}`;
        }
        // 不要手动设置 Content-Type for FormData
        if (!(opts.body instanceof FormData)) {
            headers['Content-Type'] = headers['Content-Type'] || 'application/json';
        }
        const resp = await fetch(url, { ...opts, headers });
        if (resp.status === 401) {
            clearAuth();
            if (!window.location.pathname.includes('login')) {
                window.location.href = '/ui';
            }
        }
        if (!resp.ok) {
            const err = await resp.json().catch(() => ({ detail: resp.statusText }));
            throw new Error(err.detail || `HTTP ${resp.status}`);
        }
        return resp;
    }

    return {
        getToken, getUser, setAuth, clearAuth,
        isLoggedIn, hasRole, applyRoleGuard, api,
    };
})();