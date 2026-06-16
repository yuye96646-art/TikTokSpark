"""本地扫码登录 — 弹出浏览器窗口让用户手动登录，自动检测保存。"""
import asyncio
import logging
import time
from dataclasses import dataclass, field
from typing import Optional

import config
from models import set_login_expired, save_douyin_name

logger = logging.getLogger("douyin")

LOGIN_TIMEOUT = 300

STEALTH_JS = """
Object.defineProperty(navigator, 'webdriver', { get: () => false });
window.chrome = { runtime: {} };
const oq = window.navigator.permissions.query;
window.navigator.permissions.query = (p) => (
    p.name === 'notifications' ? Promise.resolve({ state: Notification.permission }) : oq(p)
);
Object.defineProperty(navigator, 'plugins', { get: () => [1, 2, 3, 4, 5] });
Object.defineProperty(navigator, 'languages', { get: () => ['zh-CN', 'zh'] });
"""


@dataclass
class LoginSession:
    username: str
    pw: Optional[object] = None
    browser: Optional[object] = None
    context: Optional[object] = None
    page: Optional[object] = None
    status: str = "waiting"
    created_at: float = field(default_factory=time.time)
    last_poll: float = field(default_factory=time.time)
    error_message: str = ""


_sessions: dict[str, LoginSession] = {}


async def _create_browser():
    from playwright.async_api import async_playwright

    pw = await async_playwright().start()
    browser = await pw.chromium.launch(
        headless=False,
        args=[
            "--disable-blink-features=AutomationControlled",
            "--disable-dev-shm-usage", "--no-sandbox",
            "--disable-gpu", "--disable-infobars", "--start-maximized",
        ],
    )
    context = await browser.new_context(
        user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36",
        viewport={"width": 1280, "height": 900},
        locale="zh-CN",
    )
    page = await context.new_page()
    await page.add_init_script(STEALTH_JS)
    return pw, browser, context, page


async def _check_logged_in(context) -> bool:
    try:
        cookies = await context.cookies()
        for c in cookies:
            if c.get("name") in ("sessionid", "sid", "uid", "passport_sso_user_id", "sso_uid"):
                return True
    except Exception:
        pass
    return False


async def start_qr_login(username: str):
    if username in _sessions:
        await _cleanup_session(username)

    session = LoginSession(username=username)
    _sessions[username] = session

    try:
        pw, browser, context, page = await _create_browser()
        session.pw = pw
        session.browser = browser
        session.context = context
        session.page = page

        await page.goto("https://creator.douyin.com/", wait_until="domcontentloaded", timeout=30000)
        await asyncio.sleep(3)
        logger.info(f"[{username}] 浏览器窗口已打开，请在窗口中完成登录")
        session.status = "waiting"
        session.created_at = time.time()

    except Exception as e:
        session.status = "error"
        session.error_message = str(e)
        await _cleanup_session(username)
        raise


async def check_qr_status(username: str) -> dict:
    session = _sessions.get(username)
    if not session:
        return {"status": "error", "message": "会话不存在"}

    if time.time() - session.created_at > LOGIN_TIMEOUT:
        await _cleanup_session(username)
        return {"status": "timeout", "message": "登录超时"}

    try:
        context = session.context
        if not context:
            return {"status": "error", "message": "浏览器已关闭"}

        if await _check_logged_in(context):
            auth_path = config.get_user_auth_file(username)
            await context.storage_state(path=auth_path)
            set_login_expired(username, False)
            # 尝试获取抖音昵称
            try:
                p = session.page
                if p:
                    await p.goto("https://creator.douyin.com/", wait_until="domcontentloaded", timeout=15000)
                    await asyncio.sleep(2)
                    for s in ['[class*="userName"]', '[class*="nickname"]']:
                        el = await p.query_selector(s)
                        if el:
                            n = (await el.text_content() or "").strip()
                            if n and len(n) < 30:
                                save_douyin_name(username, n)
                                break
            except Exception:
                pass
            session.status = "success"
            await _cleanup_session(username)
            return {"status": "success", "message": "登录成功"}

        return {"status": "waiting"}

    except Exception as e:
        await _cleanup_session(username)
        return {"status": "error", "message": str(e)[:100]}


async def cancel_qr_login(username: str):
    await _cleanup_session(username)


async def _cleanup_session(username: str):
    session = _sessions.pop(username, None)
    if not session:
        return
    for attr in ("page", "context", "browser", "pw"):
        obj = getattr(session, attr, None)
        if obj:
            try:
                await (obj.stop() if attr == "pw" else obj.close())
            except Exception:
                pass


async def cleanup_all_sessions():
    for u in list(_sessions.keys()):
        await _cleanup_session(u)


async def gc_qr_sessions():
    now = time.time()
    for u, s in list(_sessions.items()):
        if now - s.created_at > LOGIN_TIMEOUT:
            await _cleanup_session(u)
