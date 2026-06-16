import asyncio
import logging
import os
from playwright.async_api import async_playwright
import config

logger = logging.getLogger("douyin")

# ── 极简反检测脚本 ──
STEALTH_JS = """
Object.defineProperty(navigator, 'webdriver', { get: () => false });
window.chrome = { runtime: {} };
const originalQuery = window.navigator.permissions.query;
window.navigator.permissions.query = (parameters) => (
    parameters.name === 'notifications' ?
    Promise.resolve({ state: Notification.permission }) :
    originalQuery(parameters)
);
Object.defineProperty(navigator, 'plugins', { get: () => [1, 2, 3, 4, 5] });
Object.defineProperty(navigator, 'languages', { get: () => ['zh-CN', 'zh'] });
"""


async def _inject_stealth(page):
    """注入反检测脚本"""
    await page.add_init_script(STEALTH_JS)


async def create_browser(headless=False, username=""):
    """创建浏览器实例，加载对应用户的 auth.json"""
    pw = await async_playwright().start()
    browser = await pw.chromium.launch(
        headless=headless,
        args=[
            "--disable-blink-features=AutomationControlled",
            "--disable-dev-shm-usage",
            "--no-sandbox",
            "--disable-gpu",
            "--disable-infobars",
            f"--window-size={config.VIEWPORT_WIDTH},{config.VIEWPORT_HEIGHT}",
        ],
    )
    context_options = {
        "user_agent": config.USER_AGENT,
        "viewport": {"width": config.VIEWPORT_WIDTH, "height": config.VIEWPORT_HEIGHT},
    }

    auth_path = config.get_user_auth_file(username)
    if os.path.exists(auth_path):
        context = await browser.new_context(storage_state=auth_path, **context_options)
        logger.info(f"[{username}] 已加载登录凭证")
    else:
        context = await browser.new_context(**context_options)
        logger.warning(f"[{username}] 未找到 auth.json，将以未登录状态运行")

    page = await context.new_page()
    await _inject_stealth(page)
    return pw, browser, context, page


async def check_login_status(username=""):
    """检测当前登录态是否有效"""
    if not config.get_user_auth_file(username) or not os.path.exists(config.get_user_auth_file(username)):
        return False
    pw, browser, context, page = await create_browser(headless=config.HEADLESS, username=username)
    try:
        await page.goto("https://www.douyin.com/", wait_until="domcontentloaded", timeout=30000)
        await asyncio.sleep(2)
        content = await page.content()
        logged_in = "/user/" in content or "个人中心" in content
        return logged_in
    except Exception as e:
        logger.warning(f"登录状态检测失败: {e}")
        return False
    finally:
        await page.close()
        await context.close()
        await browser.close()
        await pw.stop()
