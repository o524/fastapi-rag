import asyncio
import json
import logging
import sys
import time
import threading
from pathlib import Path

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())

logger = logging.getLogger(__name__)
USER_DATA_DIR = Path(__file__).parent.parent.parent / ".deepseek_browser_data"
USER_DATA_DIR.mkdir(exist_ok=True)
_browser_ctx = None
_page = None
_lock = threading.Lock()
_ready = False
_config = {}

def _get_config():
    global _config
    if not _config:
        f = Path(__file__).parent.parent.parent / "model_configs.json"
        if f.exists():
            for item in json.loads(f.read_text(encoding="utf-8")):
                if item.get("provider") == "deepseek_web":
                    _config = item
                    break
    return _config

def _ensure_page():
    global _browser_ctx, _page, _ready
    if _ready and _page:
        return _page
    with _lock:
        if _ready and _page:
            return _page
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            raise RuntimeError("pip install playwright && playwright install chromium")
        cfg = _get_config()
        u = cfg.get("extra", {}).get("username", "")
        p = cfg.get("extra", {}).get("password", "")
        logger.info("启动浏览器连接 DeepSeek...")
        pw = sync_playwright().start()
        _browser_ctx = pw.chromium.launch_persistent_context(
            user_data_dir=str(USER_DATA_DIR),
            headless=False,
            args=["--disable-blink-features=AutomationControlled"],
            viewport={"width": 1440, "height": 900},
        )
        _page = _browser_ctx.new_page()
        _page.goto("https://chat.deepseek.com/", wait_until="domcontentloaded", timeout=30000)
        time.sleep(3)
        need_login = False
        try:
            _page.locator('text=登录').first.is_visible(timeout=3000)
            need_login = True
        except Exception:
            pass
        try:
            _page.locator('textarea').first.is_visible(timeout=3000)
            need_login = False
        except Exception:
            pass
        if need_login and u and p:
            logger.info("自动登录...")
            try:
                _page.locator('text=登录').first.click()
                time.sleep(2)
                try:
                    _page.locator('text=密码登录').first.click(timeout=3000)
                    time.sleep(1)
                except Exception:
                    pass
                _page.locator('input[type="text"]').first.fill(u)
                _page.locator('input[type="password"]').first.fill(p)
                _page.locator('button:has-text("登录")').first.click(timeout=3000)
                time.sleep(5)
                logger.info("登录完成")
            except Exception as e:
                logger.warning(f"自动登录失败: {e}")
        elif need_login:
            logger.info("请在浏览器中登录 DeepSeek，完成后按 Enter...")
            input()
        try:
            _page.wait_for_selector('textarea', timeout=30000)
            logger.info("DeepSeek 聊天界面就绪")
        except Exception:
            logger.warning("未检测到输入框")
        _ready = True
        return _page

def _build_prompt(messages):
    for m in reversed(messages):
        if m.get("role") == "user":
            return _format_for_web(m.get("content", ""))
    return ""

def _format_for_web(content: str) -> str:
    import re
    ctx_match = re.search(r'企业知识库参考资料[：:]\s*\n---\n(.*?)\n---', content, re.DOTALL)
    q_match = re.search(r'用户问题[：:]\s*(.+)', content, re.DOTALL)
    question = q_match.group(1).strip() if q_match else content.strip()
    question = re.split(r'\n\n(?:请判断|若属于)', question)[0].strip()
    if ctx_match and ctx_match.group(1).strip():
        return f"参考资料：\n{ctx_match.group(1).strip()}\n\n问题：{question}"
    return question

def _send_message(text):
    page = _ensure_page()
    try:
        ta = page.locator('textarea').first
        ta.wait_for(state="visible", timeout=5000)
        ta.click()
        ta.fill("")
        time.sleep(0.3)
        ta.type(text, delay=15)
        time.sleep(0.5)
        try:
            page.locator('button:has-text("发送")').first.click(timeout=2000)
        except Exception:
            page.keyboard.press("Enter")
        return True
    except Exception as e:
        logger.error(f"发送失败: {e}")
    return False

def _get_latest_response():
    page = _ensure_page()
    waited = 0
    prev = ""
    stable = 0
    while waited < 300:
        time.sleep(3)
        waited += 3
        try:
            is_generating = False
            try:
                is_generating = page.locator('button:has-text("停止"), [class*="stop"], [class*="ds-generating"]').first.is_visible(timeout=500)
            except Exception:
                pass
            if waited < 10 or is_generating:
                continue
            latest = page.evaluate("""
                () => {
                    const ta = document.querySelector('textarea');
                    if (!ta) return '';
                    let cur = ta;
                    for (let i = 0; i < 12; i++) {
                        cur = cur.parentElement;
                        if (!cur) break;
                        const kids = Array.from(cur.children);
                        for (const kid of kids) {
                            const t = (kid.textContent || '').trim();
                            if (t.length > 100 && t.length < 50000 && !/\\u5f00\\u542f\\u65b0\\u5bf9\\u8bdd/.test(t)) {
                                return JSON.stringify({
                                    path: i,
                                    tag: kid.tagName,
                                    cls: (kid.className||'').toString().slice(0, 60),
                                    len: t.length,
                                    text: t
                                });
                            }
                        }
                    }
                    return '';
                }
            """)
            data = json.loads(latest)
            if isinstance(data, dict):
                logger.info(f"找到: tag={data.get('tag')} cls={data.get('cls')} len={data.get('len')}")
                latest = data.get('text', '')
            if not latest or len(latest) < 10:
                continue
            if latest == prev:
                stable += 1
                if stable >= 3:
                    logger.info(f"回复稳定，长度: {len(latest)}")
                    return latest
            else:
                prev = latest
                stable = 0
        except Exception as e:
            logger.warning(f"获取回复出错: {e}")
    return prev or "回复超时"

class DeepSeekWebChat:
    class chat:
        class completions:
            @staticmethod
            def create(
                model="deepseek-chat",
                messages=None,
                temperature=0.7,
                max_tokens=2000,
                stream=False,
                stream_options=None,
                timeout=120,
                **kwargs,
            ):
                if stream:
                    return _stream_generator(messages)
                return _sync_completion(messages, model)

def _sync_completion(messages, model):
    prompt = _build_prompt(messages)
    logger.info(f"发送: {prompt[:100]}...")
    if not _send_message(prompt):
        raise RuntimeError("发送失败")
    content = _get_latest_response()

    class _U:
        prompt_tokens = 0
        completion_tokens = 0
        total_tokens = 0

    class _M:
        def __init__(self, c):
            self.content = c

    class _C:
        def __init__(self, c):
            self.message = _M(c)

    class _R:
        def __init__(self, c, m):
            self.choices = [_C(c)]
            self.usage = _U()
            self.model = m

    return _R(content, model)

def _stream_generator(messages):
    prompt = _build_prompt(messages)
    logger.info(f"流式发送: {prompt[:100]}...")
    if not _send_message(prompt):
        yield _mk_chunk("发送失败", None)
        return
    content = _get_latest_response()
    for i in range(0, len(content), 8):
        yield _mk_chunk(content[i:i + 8], None)
        time.sleep(0.03)
    yield _mk_chunk("", _fake_usage())

class _D:
    def __init__(self, c):
        self.content = c

class _Ch:
    def __init__(self, c):
        self.delta = _D(c)

class _Ck:
    def __init__(self, c, u):
        self.choices = [_Ch(c)] if c is not None else []
        self.usage = u

def _mk_chunk(c, u):
    return _Ck(c, u)

class _FU:
    prompt_tokens = 0
    completion_tokens = 0
    total_tokens = 0

def _fake_usage():
    return _FU()

def get_client():
    _ensure_page()
    return DeepSeekWebChat()