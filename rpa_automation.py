"""
================================================================================
TechBrain-AI-Middleware RPA 自动化脚本 (零侵入外挂)
================================================================================

技术选型: Playwright (微软官方，异步性能好，自动等待机制强)
设计原则: 零侵入（不修改任何前后端源代码），通过模拟浏览器 DOM 操作完成业务闭环。

模块:
  A - 自动化引擎与登录态管理
  B - 角色管理（增删改）
  C - 文档上传与解析状态轮询
  D - 系统参数与模型配置

环境准备:
  pip install playwright
  playwright install chromium

用法:
  python rpa_automation.py                        # 读取 rpa_config.json 执行所有任务
  python rpa_automation.py --config my_config.json
  python rpa_automation.py --task roles           # 只执行角色管理
  python rpa_automation.py --task documents       # 只执行文档上传
  python rpa_automation.py --task models          # 只执行模型配置
  python rpa_automation.py --task settings        # 只执行系统设置
  python rpa_automation.py --headless             # 无头模式（生产环境）
================================================================================
"""

import json
import sys
import time
import logging
from pathlib import Path
from typing import Any

# ============================================================================
# 日志配置
# ============================================================================
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("RPA")


# ============================================================================
# 模块 A: 自动化引擎与登录态管理
# ============================================================================

class RPABrowser:
    """
    Playwright 浏览器管理器

    核心功能:
    1. 启动浏览器（支持 headless/headful 模式）
    2. 登录态持久化（Storage State 保存/恢复）
    3. 自动登录（Token 注入 + 页面验证）
    4. 显式等待（智能等待元素可见、可交互）

    工程级避坑指南:
    ┌──────────────────────────────────────────────────────────────┐
    │ Vue/React 双向绑定失效:                                       │
    │ 直接 element.fill('值') 或 element.evaluate('el.value="值"') │
    │ 不会触发 Vue/React 的数据绑定更新。                             │
    │ 解决方案: 使用 element.press_sequentially('值') 逐字符输入，  │
    │ 会触发 input 事件，框架能捕获到数据变化。                       │
    ├──────────────────────────────────────────────────────────────┤
    │ 隐藏文件上传控件:                                              │
    │ <input type="file"> 被 CSS display:none 隐藏，自定义按钮      │
    │ 替换了原生控件。Playwright 的 page.set_input_files() 可以     │
    │ 直接操作隐藏的 input[type=file]，无需点击 UI 按钮。            │
    ├──────────────────────────────────────────────────────────────┤
    │ 动态 DOM 等待:                                                │
    │ 现代 SPA 框架异步渲染，DOM 元素可能延迟出现。                   │
    │ 使用 page.wait_for_selector() 的 state 参数:                  │
    │   'attached' - DOM 已挂载                                     │
    │   'visible'  - 元素可见且非零尺寸                              │
    │   'hidden'   - 等待元素消失                                    │
    │ 推荐使用 state='visible' 确保元素可交互。                      │
    └──────────────────────────────────────────────────────────────┘
    """

    def __init__(
        self,
        base_url: str,
        username: str,
        password: str,
        headless: bool = False,
        storage_state_file: str = ".rpa_auth_state.json",
    ):
        self.base_url = base_url.rstrip("/")
        self.username = username
        self.password = password
        self.headless = headless
        self.storage_state_file = Path(storage_state_file)
        self.browser = None
        self.context = None
        self.page = None

    def start(self):
        """启动浏览器并恢复/建立登录态"""
        from playwright.sync_api import sync_playwright

        logger.info("正在启动浏览器 (headless=%s)...", self.headless)
        self._playwright = sync_playwright().start()

        # 如果之前保存过登录态，直接复用，避免频繁登录触发风控
        storage_state = None
        if self.storage_state_file.exists():
            try:
                storage_state = str(self.storage_state_file)
                logger.info("检测到已保存的登录态，将复用")
            except Exception:
                pass

        self.browser = self._playwright.chromium.launch(
            headless=self.headless,
            args=["--disable-blink-features=AutomationControlled"],
        )

        self.context = self.browser.new_context(
            storage_state=storage_state,
            viewport={"width": 1440, "height": 900},
            locale="zh-CN",
        )

        self.page = self.context.new_page()

        # 验证登录态是否有效
        if not self._verify_login():
            logger.info("登录态无效，执行自动登录...")
            self._login()
            self._save_storage_state()

        logger.info("浏览器就绪，已登录状态")

    def _verify_login(self) -> bool:
        """验证当前登录态是否有效"""
        try:
            self.page.goto(f"{self.base_url}/admin", wait_until="domcontentloaded", timeout=15000)
            self.page.wait_for_timeout(2000)

            # 检查是否被重定向到登录页
            if "/ui" in self.page.url:
                return False

            # 检查 localStorage 中是否有 token
            token = self.page.evaluate("() => localStorage.getItem('rag-token')")
            if not token:
                return False

            # 尝试访问 API 验证 token 有效性
            response = self.page.evaluate("""
                async () => {
                    const token = localStorage.getItem('rag-token');
                    const r = await fetch('/admin/stats', {
                        headers: { 'Authorization': 'Bearer ' + token }
                    });
                    return r.status;
                }
            """)
            return response == 200
        except Exception as e:
            logger.warning("登录态验证异常: %s", e)
            return False

    def _login(self):
        """
        自动登录流程:
        1. 访问登录页面
        2. Token 注入方式（优先）: 直接调用 /auth/login API 获取 token，写入 localStorage
        3. 模拟输入方式（备用）: 如果 API 不可用，在登录表单中填写用户名密码
        """
        # 方式一: Token 注入（推荐，不触发前端风控）
        try:
            logger.info("尝试 Token 注入方式登录...")
            self.page.goto(f"{self.base_url}/ui", wait_until="domcontentloaded", timeout=15000)

            token = self.page.evaluate(f"""
                async () => {{
                    const r = await fetch('/auth/login', {{
                        method: 'POST',
                        headers: {{ 'Content-Type': 'application/json' }},
                        body: JSON.stringify({{
                            username: '{self.username}',
                            password: '{self.password}'
                        }})
                    }});
                    if (!r.ok) return null;
                    const data = await r.json();
                    return data.access_token;
                }}
            """)

            if token:
                self.page.evaluate(f"() => localStorage.setItem('rag-token', '{token}')")
                logger.info("Token 注入成功")
                # 验证 token 生效
                self.page.goto(f"{self.base_url}/admin", wait_until="domcontentloaded", timeout=15000)
                self.page.wait_for_timeout(2000)
                if "/ui" not in self.page.url:
                    logger.info("登录验证通过")
                    return
        except Exception as e:
            logger.warning("Token 注入失败: %s，尝试模拟输入...", e)

        # 方式二: 模拟输入（备用方案）
        logger.info("使用模拟输入方式登录...")
        self.page.goto(f"{self.base_url}/ui", wait_until="domcontentloaded", timeout=15000)
        self.page.wait_for_timeout(2000)

        # 等待登录表单加载
        username_input = self.page.locator('input[placeholder*="用户名"], input[id*="username"], input[type="text"]').first
        username_input.wait_for(state="visible", timeout=10000)

        # ★ 重要: 使用 press_sequentially 而非 fill，确保触发 Vue/React 双向绑定
        username_input.click()
        username_input.press_sequentially(self.username)
        self.page.wait_for_timeout(300)

        password_input = self.page.locator('input[type="password"]').first
        password_input.click()
        password_input.press_sequentially(self.password)
        self.page.wait_for_timeout(300)

        # 点击登录按钮
        login_btn = self.page.locator('button:has-text("登录"), button:has-text("登 录")').first
        login_btn.click()

        # 等待登录完成
        self.page.wait_for_url(f"**/admin**", timeout=15000)
        self.page.wait_for_timeout(2000)
        logger.info("模拟输入登录成功")

    def _save_storage_state(self):
        """保存浏览器登录态到文件，下次启动直接复用"""
        try:
            self.context.storage_state(path=str(self.storage_state_file))
            logger.info("登录态已保存到 %s", self.storage_state_file)
        except Exception as e:
            logger.warning("登录态保存失败: %s", e)

    def navigate_admin(self):
        """导航到管理后台"""
        self.page.goto(f"{self.base_url}/admin", wait_until="domcontentloaded", timeout=15000)
        self.page.wait_for_timeout(2000)

    def switch_panel(self, panel_name: str):
        """
        切换管理后台面板

        参数:
          panel_name: dashboard | users | roles | documents | projects |
                      models | settings | search | sessions | badcases | integrity
        """
        logger.info("切换到面板: %s", panel_name)
        # 使用 data-panel 属性定位导航项
        nav_item = self.page.locator(f'.nav-item[data-panel="{panel_name}"]')
        nav_item.wait_for(state="visible", timeout=5000)
        nav_item.click()
        self.page.wait_for_timeout(1000)

        # 确认面板已显示
        panel = self.page.locator(f'#panel-{panel_name}')
        panel.wait_for(state="visible", timeout=5000)

    def wait_for_selector(self, selector: str, state: str = "visible", timeout: int = 10000):
        """
        显式等待元素出现

        参数:
          selector: CSS 选择器
          state: 'attached' | 'visible' | 'hidden' | 'detached'
                 - 'visible': 元素存在且可见（推荐）
                 - 'attached': 元素挂载到 DOM 即可
                 - 'hidden': 等待元素消失
          timeout: 超时毫秒数
        """
        logger.debug("等待元素: %s (state=%s)", selector, state)
        self.page.wait_for_selector(selector, state=state, timeout=timeout)

    def close(self):
        """关闭浏览器"""
        if self.browser:
            self.browser.close()
        if hasattr(self, '_playwright') and self._playwright:
            self._playwright.stop()
        logger.info("浏览器已关闭")


# ============================================================================
# 模块 B: 角色管理
# ============================================================================

class RoleManager:
    """
    通过模拟 UI 操作完成角色的增删改

    操作流程:
    1. 点击"角色编辑"面板
    2. 点击"新增角色"按钮 → 填写表单 → 保存
    3. 点击角色的"编辑"按钮 → 展开表单 → 修改 → 保存
    4. 点击"删除"按钮 → 确认弹窗 → 完成
    """

    def __init__(self, browser: RPABrowser):
        self.browser = browser
        self.page = browser.page

    def create_role(self, role_data: dict):
        """
        创建新角色

        ★ 难点攻克: prompt() 弹窗的处理
        Playwright 默认会忽略 dialog 事件，需要注册 dialog handler。
        系统使用 prompt() 收集角色 key 和名称，需要自动填充。
        """
        logger.info("创建角色: %s", role_data.get("name"))

        # 切换到角色编辑面板
        self.browser.switch_panel("roles")
        self.page.wait_for_timeout(1000)

        # 注册 dialog handler，自动填充 prompt() 弹窗
        dialog_values = iter([
            role_data["role_key"],  # 第一个 prompt: 角色 Key
            role_data["name"],       # 第二个 prompt: 角色名称
        ])

        def handle_dialog(dialog):
            try:
                value = next(dialog_values)
                dialog.accept(value)
            except StopIteration:
                dialog.dismiss()

        self.page.on("dialog", handle_dialog)

        # 点击"新增角色"按钮
        add_btn = self.page.locator('button:has-text("新增角色")')
        add_btn.click()

        self.page.wait_for_timeout(2000)  # 等待 API 调用完成
        self.page.remove_listener("dialog", handle_dialog)

        # 新角色创建后会刷新列表，展开编辑面板
        try:
            self._expand_role_edit(role_data["role_key"])
            self._fill_role_form(role_data)
            self._click_save_role(role_data["role_key"])
        except Exception:
            logger.warning("角色创建后自动编辑失败，将尝试单独更新")

    def update_role(self, role_data: dict):
        """更新已有角色"""
        role_key = role_data["role_key"]
        logger.info("更新角色: %s", role_key)

        self.browser.switch_panel("roles")
        self.page.wait_for_timeout(1000)

        self._expand_role_edit(role_key)
        self._fill_role_form(role_data)
        self._click_save_role(role_key)

    def delete_role(self, role_key: str, migrate_to: str = "user"):
        """删除角色"""
        logger.info("删除角色: %s", role_key)

        self.browser.switch_panel("roles")
        self.page.wait_for_timeout(1000)

        # 点击删除按钮
        delete_btn = self.page.locator(f'button:has-text("删除")').first
        # 更精确的定位: 在角色卡片内找删除按钮
        role_card = self.page.locator(f'#roleEditList .card')
        # 遍历找到匹配的删除按钮
        delete_btn = self.page.locator(f'button:has-text("删除")').first

        # 处理确认弹窗
        self.page.once("dialog", lambda d: d.accept())
        delete_btn.click()
        self.page.wait_for_timeout(2000)

        logger.info("角色 %s 已删除", role_key)

    def _expand_role_edit(self, role_key: str):
        """展开指定角色的编辑面板"""
        edit_panel = self.page.locator(f'#roleEdit-{role_key}')
        edit_btn = self.page.locator(f'button:has-text("编辑")').first

        # 等待角色卡片加载
        self.page.wait_for_timeout(1000)

        # 如果编辑面板已展开则跳过
        if edit_panel.is_visible():
            return

        edit_btn.click()
        edit_panel.wait_for(state="visible", timeout=5000)

    def _fill_role_form(self, role_data: dict):
        """
        填充角色编辑表单

        ★ 难点攻克: Vue/React 双向绑定
        使用 press_sequentially() 逐字符输入，触发框架的 input 事件，
        确保数据绑定生效。不要使用 fill() 或 evaluate() 直接修改 value。
        """
        role_key = role_data["role_key"]
        prefix = f"role"  # 元素 ID 前缀格式: roleName-{key}, roleDesc-{key} 等

        fields = {
            f"{prefix}Name-{role_key}": role_data.get("name", ""),
            f"{prefix}Desc-{role_key}": role_data.get("description", ""),
            f"{prefix}Style-{role_key}": role_data.get("programming_style", ""),
            f"{prefix}Focus-{role_key}": role_data.get("focus_areas", ""),
            f"{prefix}Consider-{role_key}": role_data.get("considerations", ""),
            f"{prefix}Prompt-{role_key}": role_data.get("prompt_suffix", ""),
            f"{prefix}Filter-{role_key}": json.dumps(
                role_data.get("metadata_filter", {}), ensure_ascii=False
            ),
        }

        for field_id, value in fields.items():
            if not value:
                continue
            try:
                element = self.page.locator(f"#{field_id}")
                element.wait_for(state="visible", timeout=3000)

                # ★ 核心: 使用 press_sequentially 触发双向绑定
                # 先清空（三击全选 + 删除）
                element.click()
                element.click(click_count=3)
                self.page.wait_for_timeout(100)
                element.press("Backspace")
                self.page.wait_for_timeout(100)

                # 逐字符输入
                element.press_sequentially(value, delay=10)
                self.page.wait_for_timeout(200)

                logger.debug("  已填充: %s", field_id)
            except Exception as e:
                logger.warning("  填充 %s 失败: %s", field_id, e)

        # 设置启用/禁用状态
        try:
            is_active = role_data.get("is_active", True)
            active_select = self.page.locator(f"#roleActive-{role_key}")
            active_select.select_option("1" if is_active else "0")
        except Exception as e:
            logger.warning("  设置启用状态失败: %s", e)

    def _click_save_role(self, role_key: str):
        """点击保存按钮并等待完成"""
        save_btn = self.page.locator(f'button:has-text("保存")').first
        save_btn.click()

        # 等待 toast 提示出现
        try:
            self.page.wait_for_selector(
                '.toast.success', state="visible", timeout=8000
            )
            logger.info("角色 %s 保存成功", role_key)
        except Exception:
            logger.warning("未检测到保存成功提示，可能已保存")


# ============================================================================
# 模块 C: 文档上传与解析状态轮询
# ============================================================================

class DocumentUploader:
    """
    通过模拟 UI 操作完成文档上传并轮询解析状态

    ★ 难点攻克（核心）: 隐藏文件上传控件
    系统的 <input type="file" id="fileInput"> 被 CSS display:none 隐藏。
    Playwright 的 page.set_input_files() 可以直接操作隐藏的 input，
    无需点击 UI 按钮。上传后通过轮询 DOM 变化判断解析状态。

    操作流程:
    1. 切换到"文档管理"面板
    2. 通过 set_input_files() 直接设置文件到隐藏的 input[type=file]
    3. 监听上传状态变化
    4. 轮询文档列表直到解析完成
    """

    def __init__(self, browser: RPABrowser):
        self.browser = browser
        self.page = browser.page

    def upload_and_wait(
        self,
        file_path: str,
        project_id: str = "",
        poll_interval: int = 3,
        max_wait: int = 300,
    ) -> bool:
        """
        上传文档并等待解析完成

        参数:
          file_path: PDF 文件绝对路径
          project_id: 归属项目 ID（空字符串表示公共知识库）
          poll_interval: 轮询间隔（秒）
          max_wait: 最大等待时间（秒）

        返回:
          True 表示解析成功，False 表示超时或失败
        """
        file_path = Path(file_path)
        if not file_path.exists():
            raise FileNotFoundError(f"文件不存在: {file_path}")

        logger.info("上传文档: %s", file_path.name)

        # 切换到文档管理面板
        self.browser.switch_panel("documents")
        self.page.wait_for_timeout(1000)

        # 选择项目（如果有）
        if project_id:
            try:
                project_select = self.page.locator("#uploadProject")
                project_select.select_option(project_id)
                self.page.wait_for_timeout(300)
            except Exception as e:
                logger.warning("选择项目失败: %s", e)

        # ★ 核心: 直接操作隐藏的 file input
        # 不需要点击 UI 按钮，Playwright 支持直接设置隐藏 input 的文件
        file_input = self.page.locator("#fileInput")
        file_input.set_input_files(str(file_path))
        logger.info("  文件已注入到 input[type=file]")

        # 等待上传状态出现
        self.page.wait_for_timeout(1000)

        # 检查上传状态
        try:
            upload_status = self.page.locator("#uploadStatus")
            upload_status.wait_for(state="visible", timeout=5000)
            status_text = upload_status.inner_text()
            logger.info("  上传状态: %s", status_text)
        except Exception:
            logger.warning("  未检测到上传状态变化")

        # 等待上传完成
        self.page.wait_for_timeout(3000)

        # 开始轮询解析状态
        logger.info("  开始轮询解析状态（最多等待 %d 秒）...", max_wait)
        deadline = time.time() + max_wait

        while time.time() < deadline:
            self.page.reload()
            self.page.wait_for_timeout(2000)

            # 重新切换到文档管理面板
            self.browser.switch_panel("documents")
            self.page.wait_for_timeout(1000)

            # 检查文档列表中的状态
            try:
                doc_cards = self.page.locator("#docGrid .card").all()
                for card in doc_cards:
                    text = card.inner_text()
                    if file_path.stem in text or file_path.name in text:
                        if "success" in text.lower() or "成功" in text:
                            logger.info("  ✅ 文档解析成功: %s", file_path.name)
                            return True
                        if "failed" in text.lower() or "失败" in text:
                            logger.error("  ❌ 文档解析失败: %s", file_path.name)
                            return False
                        logger.info("  解析中... (已等待 %d 秒)", int(time.time() - deadline + max_wait))
                        break
            except Exception as e:
                logger.warning("  轮询检查异常: %s", e)

            time.sleep(poll_interval)

        logger.error("  ⏰ 解析等待超时: %s", file_path.name)
        return False


# ============================================================================
# 模块 D: 系统参数与模型配置
# ============================================================================

class ConfigManager:
    """
    通过模拟 UI 操作完成系统设置和模型配置

    操作流程:
    1. 系统设置: 切换到"系统设置"面板 → 填写表单 → 保存
    2. 模型配置: 切换到"模型接入"面板 → 点击"添加模型" → 填写 → 保存
    """

    def __init__(self, browser: RPABrowser):
        self.browser = browser
        self.page = browser.page

    def update_system_settings(self, settings: dict):
        """
        更新系统设置

        ★ 难点攻克: Vue/React 双向绑定
        设置表单使用 input 元素，必须用 press_sequentially() 逐字符输入。
        """
        logger.info("更新系统设置...")

        self.browser.switch_panel("settings")
        self.page.wait_for_timeout(1000)

        # 系统设置字段映射
        field_map = {
            "openai_api_key": "apiKey",
            "openai_base_url": "baseUrl",
            "openai_model": "chatModel",
            "embedding_model": "embedModel",
            "temperature": "temperature",
            "chunk_size": "chunkSize",
            "chunk_overlap": "chunkOverlap",
            "top_k": "topK",
            "max_context_tokens": "maxContextTokens",
            "rerank_threshold": "rerankThreshold",
            "similarity_threshold": "similarityThreshold",
        }

        for key, element_id in field_map.items():
            value = settings.get(key)
            if value is None or value == "":
                continue

            try:
                element = self.page.locator(f"#{element_id}")
                element.wait_for(state="visible", timeout=3000)

                # ★ 逐字符输入触发双向绑定
                element.click()
                element.click(click_count=3)  # 全选
                self.page.wait_for_timeout(100)
                element.press("Backspace")
                self.page.wait_for_timeout(100)

                element.press_sequentially(str(value), delay=10)
                self.page.wait_for_timeout(200)

                logger.debug("  已设置: %s = %s", key, value)
            except Exception as e:
                logger.warning("  设置 %s 失败: %s", key, e)

        # 点击保存按钮
        save_btn = self.page.locator('button:has-text("保存配置")')
        save_btn.click()

        try:
            self.page.wait_for_selector('.toast.success', state="visible", timeout=8000)
            logger.info("系统设置保存成功")
        except Exception:
            logger.warning("未检测到保存成功提示")

    def update_model_config(self, config: dict):
        """
        更新模型配置

        通过 API 调用实现（因为模型管理面板使用 prompt() 弹窗，不易自动化）。
        这里展示两种方式: API 调用（推荐）和 UI 模拟（备用）。
        """
        logger.info("更新模型配置: %s", config.get("name"))

        # 方式一: API 调用（推荐，稳定可靠）
        token = self.page.evaluate("() => localStorage.getItem('rag-token')")

        try:
            # 先获取现有模型列表
            response = self.page.evaluate(f"""
                async () => {{
                    const r = await fetch('/api/models', {{
                        headers: {{ 'Authorization': 'Bearer ' + '{token}' }}
                    }});
                    return await r.json();
                }}
            """)

            # 查找是否已有同名模型
            model_id = config.get("model_id", "")
            existing = None
            if isinstance(response, list):
                for m in response:
                    if m.get("id") == model_id or m.get("name") == config.get("name"):
                        existing = m
                        break

            if existing:
                # 更新现有模型
                method = "PUT"
                url = f"/api/models/{existing['id']}"
                logger.info("  更新现有模型: %s", existing["name"])
            else:
                # 创建新模型
                method = "POST"
                url = "/api/models"
                logger.info("  创建新模型")

            body = {
                "name": config.get("name", ""),
                "base_url": config.get("base_url", ""),
                "model": config.get("model", ""),
                "embedding_model": config.get("embedding_model", ""),
                "provider": config.get("provider", "custom"),
            }
            if config.get("api_key"):
                body["api_key"] = config["api_key"]

            result = self.page.evaluate(f"""
                async () => {{
                    const r = await fetch('{url}', {{
                        method: '{method}',
                        headers: {{
                            'Authorization': 'Bearer ' + '{token}',
                            'Content-Type': 'application/json'
                        }},
                        body: JSON.stringify({json.dumps(body)})
                    }});
                    return {{ status: r.status, ok: r.ok }};
                }}
            """)

            if result.get("ok"):
                logger.info("  模型配置保存成功")

                # 如果设为激活，调用激活接口
                if config.get("is_active"):
                    model_id = existing["id"] if existing else model_id
                    if model_id:
                        self.page.evaluate(f"""
                            async () => {{
                                await fetch('/api/models/activate', {{
                                    method: 'PUT',
                                    headers: {{
                                        'Authorization': 'Bearer ' + '{token}',
                                        'Content-Type': 'application/json'
                                    }},
                                    body: JSON.stringify({{ id: '{model_id}' }})
                                }});
                            }}
                        """)
                        logger.info("  模型已激活: %s", model_id)

            else:
                logger.error("  模型配置保存失败: HTTP %s", result.get("status"))

        except Exception as e:
            logger.error("  模型配置异常: %s", e)

            # 方式二: UI 模拟（备用方案）
            self._update_model_config_via_ui(config)

    def _update_model_config_via_ui(self, config: dict):
        """
        通过 UI 模拟添加模型配置（备用方案）

        ★ 难点: 系统使用 prompt() 弹窗收集表单数据，
        需要按顺序注册 dialog handler 填充每个字段。
        """
        logger.info("  尝试 UI 模拟方式...")

        self.browser.switch_panel("models")
        self.page.wait_for_timeout(1000)

        # prompt 弹窗顺序: 配置名称 → 厂商标识 → Base URL → 对话模型 → API Key → Embedding模型
        dialog_values = iter([
            config.get("name", "新模型"),
            config.get("provider", "custom"),
            config.get("base_url", ""),
            config.get("model", ""),
            config.get("api_key", ""),
            config.get("embedding_model", ""),
        ])

        def handle_dialog(dialog):
            try:
                value = next(dialog_values)
                dialog.accept(value)
            except StopIteration:
                dialog.dismiss()

        self.page.on("dialog", handle_dialog)

        add_btn = self.page.locator('button:has-text("添加模型")')
        add_btn.click()

        self.page.wait_for_timeout(3000)
        self.page.remove_listener("dialog", handle_dialog)

        logger.info("  UI 模拟完成")


# ============================================================================
# 主程序入口
# ============================================================================

def load_config(config_path: str = "rpa_config.json") -> dict:
    """加载 JSON 配置文件"""
    config_file = Path(config_path)
    if not config_file.exists():
        logger.error("配置文件不存在: %s", config_file)
        sys.exit(1)

    with open(config_file, "r", encoding="utf-8") as f:
        return json.load(f)


def run_tasks(config: dict, task_filter: str | None = None):
    """执行自动化任务"""
    browser = None

    try:
        # 初始化浏览器
        browser = RPABrowser(
            base_url=config["base_url"],
            username=config["admin_credentials"]["username"],
            password=config["admin_credentials"]["password"],
            headless=config.get("headless", False),
            storage_state_file=config.get("storage_state_file", ".rpa_auth_state.json"),
        )
        browser.start()

        tasks = config.get("tasks", {})

        # ── 模块 B: 角色管理 ──
        if not task_filter or task_filter == "roles":
            if "roles" in tasks and tasks["roles"]:
                logger.info("=" * 60)
                logger.info("开始执行: 角色管理")
                logger.info("=" * 60)
                role_mgr = RoleManager(browser)

                for role_task in tasks["roles"]:
                    action = role_task.get("action", "create")
                    if action == "create":
                        role_mgr.create_role(role_task)
                    elif action == "update":
                        role_mgr.update_role(role_task)
                    elif action == "delete":
                        role_mgr.delete_role(
                            role_task["role_key"],
                            role_task.get("migrate_to", "user"),
                        )

        # ── 模块 C: 文档上传 ──
        if not task_filter or task_filter == "documents":
            if "documents" in tasks and tasks["documents"]:
                logger.info("=" * 60)
                logger.info("开始执行: 文档上传")
                logger.info("=" * 60)
                uploader = DocumentUploader(browser)

                for doc_task in tasks["documents"]:
                    if doc_task.get("action") == "upload":
                        uploader.upload_and_wait(
                            file_path=doc_task["file_path"],
                            project_id=doc_task.get("project_id", ""),
                            poll_interval=doc_task.get("poll_interval_seconds", 3),
                            max_wait=doc_task.get("max_wait_seconds", 300),
                        )

        # ── 模块 D: 模型配置 ──
        if not task_filter or task_filter == "models":
            if "model_config" in tasks and tasks["model_config"]:
                logger.info("=" * 60)
                logger.info("开始执行: 模型配置")
                logger.info("=" * 60)
                cfg_mgr = ConfigManager(browser)
                cfg_mgr.update_model_config(tasks["model_config"])

        # ── 模块 D: 系统设置 ──
        if not task_filter or task_filter == "settings":
            if "system_settings" in tasks and tasks["system_settings"]:
                logger.info("=" * 60)
                logger.info("开始执行: 系统设置")
                logger.info("=" * 60)
                cfg_mgr = ConfigManager(browser)
                cfg_mgr.update_system_settings(tasks["system_settings"])

        logger.info("=" * 60)
        logger.info("所有任务执行完成")
        logger.info("=" * 60)

    except Exception as e:
        logger.exception("任务执行失败: %s", e)
        sys.exit(1)
    finally:
        if browser:
            browser.close()


def main():
    import argparse

    parser = argparse.ArgumentParser(
        description="TechBrain RPA 自动化脚本",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例:
  python rpa_automation.py                              # 执行所有任务
  python rpa_automation.py --task roles                 # 只执行角色管理
  python rpa_automation.py --task documents             # 只执行文档上传
  python rpa_automation.py --task models                # 只执行模型配置
  python rpa_automation.py --task settings              # 只执行系统设置
  python rpa_automation.py --headless                   # 无头模式
  python rpa_automation.py --config my_config.json      # 指定配置文件
        """,
    )
    parser.add_argument(
        "--config", default="rpa_config.json", help="配置文件路径"
    )
    parser.add_argument(
        "--task",
        choices=["roles", "documents", "models", "settings"],
        help="只执行指定类型的任务",
    )
    parser.add_argument(
        "--headless", action="store_true", help="无头模式（不显示浏览器窗口）"
    )

    args = parser.parse_args()

    config = load_config(args.config)

    if args.headless:
        config["headless"] = True

    run_tasks(config, task_filter=args.task)


if __name__ == "__main__":
    main()