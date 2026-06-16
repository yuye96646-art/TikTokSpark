"""
消息发送模块 — 抖音创作者中心私信页面。
一个浏览器会话完成所有好友的消息发送，避免反复启动浏览器触发风控。
"""
import asyncio
import logging
import random
import re
from datetime import datetime
from browser import create_browser
import config

logger = logging.getLogger("douyin")

# ── 创作者中心私信页面 ──
CHAT_URL = "https://creator.douyin.com/creator-micro/data/following/chat"

# ── 选择器 ──
CONTACT_ITEM = ".item-pDpQ3g"
CONTACT_NAME = ".item-header-name-eukBdz"
CONTACT_LIST = ".list-zrsZ82"

# ── 停止信号 ──
_stop_flag = False


def set_stop_flag():
    global _stop_flag
    _stop_flag = True


def clear_stop_flag():
    global _stop_flag
    _stop_flag = False


def is_stopped() -> bool:
    return _stop_flag


# ═══════════════════════════════════════════════
# 页面交互辅助函数
# ═══════════════════════════════════════════════

def _extract_id_from_url(url: str) -> str:
    """从抖音用户主页 URL 中提取抖音号"""
    # https://www.douyin.com/user/MS4wLjAB...?...
    if "/user/" in url:
        part = url.split("/user/")[-1]
        return part.split("?")[0].split("/")[0]
    # https://www.douyin.com/user/12345678901
    if "sec_uid=" in url:
        return url.split("sec_uid=")[-1].split("&")[0]
    return ""


async def _search_and_click_contact(page, search_term: str):
    """通过搜索框查找联系人并点击"""
    search_el = None
    # 用 query_selector_all 一次性检查，不用 wait_for_selector 逐个等超时
    for sel in [
        'input[placeholder*="搜索"]',
        'input[class*="search"]',
        'input.semi-input',
        'input[type="text"]',
    ]:
        try:
            el = await page.query_selector(sel)
            if el:
                search_el = el
                break
        except Exception:
            continue

    if not search_el:
        # 页面可能还在加载，等一会再扫一次
        await asyncio.sleep(1)
        for sel in ['input[placeholder*="搜索"]', 'input[type="text"]']:
            try:
                el = await page.query_selector(sel)
                if el:
                    search_el = el
                    break
            except Exception:
                continue

    if not search_el:
        return await _scan_contact_list(page, search_term)

    await search_el.click()
    await asyncio.sleep(random.randint(300, 600) / 1000)
    await search_el.fill("")
    await page.keyboard.type(search_term, delay=random.randint(80, 200))
    await asyncio.sleep(random.randint(1500, 2500) / 1000)

    # 尝试点击第一个搜索结果
    try:
        first_result = await page.wait_for_selector(CONTACT_ITEM, timeout=5000)
        if first_result:
            name_el = await first_result.query_selector(CONTACT_NAME)
            name_text = await name_el.text_content() if name_el else "未知"
            logger.info(f"搜索结果: {name_text}，点击进入")
            await first_result.click()
            return True
    except Exception:
        pass

    # 无结果，回退
    logger.info("搜索无结果，回退到联系人列表查找")
    try:
        await search_el.fill("")
        await asyncio.sleep(1)
    except Exception:
        pass
    return await _scan_contact_list(page, search_term)


async def _scan_contact_list(page, search_term: str):
    """遍历联系人列表匹配（按昵称或抖音号模糊匹配）"""
    # 多种联系人条目选择器，兼容不同版本的 DOM
    contact_item_selectors = [
        CONTACT_ITEM,
        ".item-pDpQ3g",
        '[class*="contact"] [class*="item"]',
        '[class*="list"] > div',
        '[class*="list"] > [class*="item"]',
        '[class*="chat-list"] > div',
        '.semi-list-item',
    ]
    contact_name_selectors = [
        CONTACT_NAME,
        ".item-header-name-eukBdz",
        '[class*="name"]',
        '[class*="nickname"]',
        '[class*="title"]',
        'span',
    ]

    # 等待任意匹配的联系人出现
    contacts = []
    for sel in contact_item_selectors:
        try:
            await page.wait_for_selector(sel, timeout=3000)
            contacts = await page.query_selector_all(sel)
            if contacts:
                logger.info(f"联系人列表选择器匹配: {sel}, 找到 {len(contacts)} 个")
                break
        except Exception:
            continue

    if not contacts:
        return False

    for item in contacts:
        try:
            # 尝试多种名称选择器
            name_text = ""
            for name_sel in contact_name_selectors:
                try:
                    name_el = await item.query_selector(name_sel)
                    if name_el:
                        t = (await name_el.text_content() or "").strip()
                        if t and len(t) < 50:  # 过滤太长的文本
                            name_text = t
                            break
                except Exception:
                    continue

            if name_text and (search_term in name_text or name_text in search_term):
                logger.info(f"在列表中匹配到: {name_text}")
                await item.click()
                return True
        except Exception:
            continue

    # 列出所有联系人
    all_names = []
    for item in contacts:
        try:
            for name_sel in contact_name_selectors:
                try:
                    name_el = await item.query_selector(name_sel)
                    if name_el:
                        t = (await name_el.text_content() or "").strip()
                        if t and len(t) < 50:
                            all_names.append(t)
                            break
                except Exception:
                    continue
        except Exception:
            pass
    logger.info(f"当前联系人列表: {all_names}")
    return False


async def _find_and_send(page, friend_id: str, nickname: str, message: str) -> tuple:
    """在当前页面中查找好友并发送消息"""
    # 搜索好友 — 昵称优先（联系人列表显示的是昵称）
    search_term = nickname or friend_id
    found = await _search_and_click_contact(page, search_term)
    if not found and nickname:
        logger.info(f"用昵称 '{nickname}' 没找到，尝试用抖音号 '{friend_id}'")
        found = await _search_and_click_contact(page, friend_id)
    if not found:
        return False, f"在联系人中找不到 '{nickname or friend_id}'"

    await asyncio.sleep(random.randint(1500, 2500) / 1000)

    # 找输入框
    input_selectors = [
        "textarea",
        '[contenteditable="true"]',
        ".semi-input-textarea",
        '[class*="input"] textarea',
        '[class*="chat"] textarea',
        '[class*="editor"]',
    ]
    input_el = None
    for sel in input_selectors:
        try:
            el = await page.wait_for_selector(sel, timeout=3000)
            if el and await el.is_visible():
                input_el = el
                break
        except Exception:
            continue

    if not input_el:
        return False, "找不到消息输入框"

    # 点击输入框并填入消息
    await input_el.click()
    await asyncio.sleep(random.randint(300, 600) / 1000)
    await input_el.fill(message)
    # 触发 input 事件（有些页面需要这个才能识别输入内容）
    await input_el.evaluate("el => el.dispatchEvent(new Event('input', { bubbles: true }))")
    await asyncio.sleep(random.randint(500, 1000) / 1000)

    # 优先用 Enter 键发送（比点按钮更可靠）
    await page.keyboard.press("Enter")
    await asyncio.sleep(random.randint(1000, 2000) / 1000)

    # 检查输入框是否清空——清空了说明发送成功
    try:
        remaining = await input_el.input_value()
        if remaining.strip():
            # 输入框还有内容，Enter 没生效，尝试点按钮
            logger.info("Enter 未触发发送，尝试点击发送按钮...")
            send_selectors = [
                "button.semi-button-primary",
                "button.semi-button",
                'button:has-text("发送")',
                '[class*="send"] button',
                'button[class*="primary"]',
            ]
            for sel in send_selectors:
                try:
                    el = await page.wait_for_selector(sel, timeout=3000)
                    if el and await el.is_visible():
                        await el.click()
                        await asyncio.sleep(random.randint(1000, 1500) / 1000)
                        break
                except Exception:
                    continue
    except Exception:
        pass

    # 最终验证：输入框是否已清空
    try:
        remaining = await input_el.input_value()
        if remaining.strip():
            return False, f"发送失败：输入框仍有内容 '{remaining[:20]}...'"
    except Exception:
        pass

    logger.info(f"消息已发送: {nickname or friend_id} ← {message[:30]}...")
    return True, None


# ═══════════════════════════════════════════════
# 主发送逻辑
# ═══════════════════════════════════════════════

async def send_daily_messages(username: str, friends: list) -> list:
    """给所有好友发送消息，复用同一个浏览器会话"""
    from models import SendRecord, add_send_record, set_last_error

    results = []
    pw = None
    browser = None
    context = None
    page = None

    # 筛选有效好友
    valid_friends = []
    for f in friends:
        if f.message_type != "fixed":
            logger.warning(f"[{username}] 跳过 {f.nickname}: 消息类型不支持")
            continue
        if not f.messages:
            logger.warning(f"[{username}] 跳过 {f.nickname}: 未配置消息内容")
            continue
        valid_friends.append(f)

    if not valid_friends:
        logger.info(f"[{username}] 没有可发送的好友")
        return results

    try:
        # 创建浏览器 — 只创建一次，所有好友复用
        pw, browser, context, page = await create_browser(
            headless=config.HEADLESS, username=username
        )

        # 导航到私信页
        logger.info(f"[{username}] 打开创作者中心私信页...")
        await page.goto(CHAT_URL, wait_until="domcontentloaded", timeout=30000)
        await asyncio.sleep(random.randint(3000, 5000) / 1000)

        for i, friend in enumerate(valid_friends):
            if _stop_flag:
                logger.info("收到停止信号，终止发送")
                record = SendRecord(
                    friend_id="系统",
                    nickname="已停止",
                    success=False,
                    error=f"用户手动停止（已完成 {len(results)}/{len(valid_friends)}）",
                    time=datetime.now().strftime("%H:%M:%S"),
                )
                results.append(record)
                add_send_record(username, record)
                break

            message = random.choice(friend.messages)
            now_str = datetime.now().strftime("%H:%M:%S")

            logger.info(
                f"[{username}] 发送给 {friend.nickname or friend.id} — "
                f"第 {i+1}/{len(valid_friends)} 个"
            )
            success, error = await _find_and_send(
                page, friend.id, friend.nickname, message
            )

            record = SendRecord(
                friend_id=friend.id,
                nickname=friend.nickname,
                success=success,
                error=error,
                time=now_str,
            )
            results.append(record)
            add_send_record(username, record)

            if not success:
                set_last_error(username, f"{friend.nickname or friend.id}: {error}")
                logger.warning(
                    f"[{username}] 发送给 {friend.nickname} 失败: {error}，继续下一个"
                )

            # 好友间隔：刷新私信页保证联系人列表干净
            if i < len(valid_friends) - 1 and not _stop_flag:
                await asyncio.sleep(2)
                await page.goto(CHAT_URL, wait_until="domcontentloaded", timeout=30000)
                await asyncio.sleep(random.randint(2000, 3000) / 1000)

    except Exception as e:
        logger.error(f"[{username}] 发送流程异常: {e}")
        set_last_error(username, f"发送异常: {str(e)[:100]}")

    finally:
        # 统一清理浏览器资源
        try:
            if page:
                await page.close()
        except Exception:
            pass
        try:
            if context:
                await context.close()
        except Exception:
            pass
        try:
            if browser:
                await browser.close()
        except Exception:
            pass
        try:
            if pw:
                await pw.stop()
        except Exception:
            pass

    return results


async def verify_friend(username: str, nickname: str, expected_id: str) -> dict:
    """验证好友：在创作者中心私信页搜索昵称，点进聊天获取真实抖音号"""
    pw = None
    browser = None
    context = None
    page = None

    try:
        pw, browser, context, page = await create_browser(
            headless=config.HEADLESS, username=username
        )

        # 进入私信页
        await page.goto(CHAT_URL, wait_until="domcontentloaded", timeout=30000)
        await asyncio.sleep(random.randint(3000, 5000) / 1000)

        # 搜索昵称
        found = await _search_and_click_contact(page, nickname)
        if not found:
            return {"ok": False, "error": f"在联系人中找不到 '{nickname}'，请确认昵称是否正确"}

        await asyncio.sleep(2)
        real_id = None

        logger.info(f"[{username}] 悬停'查看Ta的主页'获取抖音号...")

        profile_selectors = [
            'text=查看Ta的主页',
            'text=查看主页',
            '*:has-text("查看Ta的主页")',
        ]

        for sel in profile_selectors:
            try:
                el = await page.query_selector(sel)
                if not el:
                    continue
                for attempt in range(3):
                    await el.hover()
                    await asyncio.sleep(2)

                    # 用 JS 获取所有 tooltip/popover 元素的文本
                    js_result = await page.evaluate("""() => {
                        const selectors = [
                            '[class*="tooltip"]', '[class*="popover"]', '[class*="popup"]',
                            '[class*="overlay"]', '[class*="dropdown"]', '[class*="popper"]',
                            '[class*="float"]', '[class*="portal"]', '[class*="tip"]',
                            '[role="tooltip"]', '[data-popover]',
                        ];
                        const found = [];
                        for (const sel of selectors) {
                            for (const el of document.querySelectorAll(sel)) {
                                const t = el.textContent.trim();
                                if (t && t.length > 3) found.push(t.substring(0, 200));
                            }
                        }
                        return found;
                    }""")

                    for text in js_result:
                        logger.info(f"[{username}] tooltip 文字: {text}")
                        # 提取"抖音号：xxx"后面的内容
                        m = re.search(r'抖音号[：:]\s*(\S+)', text)
                        if m:
                            real_id = m.group(1).strip().rstrip('，。,.、；;：:')
                            logger.info(f"[{username}] 提取到抖音号: {real_id}")
                            break
                        # 纯数字长 ID（如 31276261296）
                        m = re.search(r'(?<!\d)(\d{8,20})(?!\d)', text)
                        if m:
                            real_id = m.group(1)
                            logger.info(f"[{username}] 提取到纯数字 ID: {real_id}")
                            break

                    if real_id:
                        break

                    # 如果 JS 没找到，读完整 body 文本
                    body_text = await page.inner_text("body")
                    m = re.search(r'抖音号[：:]\s*(\S+)', body_text)
                    if m:
                        real_id = m.group(1).strip().rstrip('，。,.、；;：:')
                        logger.info(f"[{username}] body 提取到抖音号: {real_id}")
                        break

                if real_id:
                    break
            except Exception:
                continue

        if not real_id:
            return {"ok": False, "error": f"找到 '{nickname}' 但无法获取其抖音号，请手动确认"}

        # 比对
        if real_id == expected_id:
            return {"ok": True, "real_id": real_id, "message": f"验证通过：昵称 '{nickname}' 匹配抖音号 {real_id}"}
        else:
            return {
                "ok": False,
                "real_id": real_id,
                "error": f"抖音号不匹配！你填的是 {expected_id}，但 '{nickname}' 的真实抖音号是 {real_id}",
            }

    except Exception as e:
        logger.error(f"验证好友异常: {e}")
        return {"ok": False, "error": f"验证失败: {str(e)[:100]}"}

    finally:
        try:
            if page:
                await page.close()
        except Exception:
            pass
        try:
            if context:
                await context.close()
        except Exception:
            pass
        try:
            if browser:
                await browser.close()
        except Exception:
            pass
        try:
            if pw:
                await pw.stop()
        except Exception:
            pass


async def get_my_douyin_name(username: str) -> str:
    """爬取当前登录的抖音账号昵称"""
    pw = browser = context = page = None
    try:
        pw, browser, context, page = await create_browser(
            headless=config.HEADLESS, username=username
        )
        await page.goto("https://creator.douyin.com/", wait_until="domcontentloaded", timeout=30000)
        await asyncio.sleep(4)
        logger.info(f"[{username}] 爬取昵称 - URL: {page.url}, title: {await page.title()}")

        name_selectors = [
            '[class*="userName"]', '[class*="user-name"]', '[class*="username"]',
            '[class*="nickname"]', '[class*="nickName"]', '[class*="displayName"]',
            '[class*="avatar"] + * [class*="name"]', '[class*="sidebar"] [class*="name"]',
        ]
        for sel in name_selectors:
            try:
                el = await page.query_selector(sel)
                if el:
                    text = (await el.text_content() or "").strip()
                    if text and 1 < len(text) < 30:
                        logger.info(f"[{username}] 找到昵称: {text} (选择器: {sel})")
                        return text
            except Exception:
                continue

        # 兜底: 打页面文本
        try:
            body = await page.inner_text("body")
            logger.info(f"[{username}] 页面前200字: {body[:200]}")
        except Exception:
            pass
        return ""
    except Exception as e:
        logger.warning(f"[{username}] 获取抖音名称失败: {e}")
        return ""
    finally:
        for obj, is_pw in [(page, False), (context, False), (browser, False), (pw, True)]:
            if obj:
                try:
                    await (obj.stop() if is_pw else obj.close())
                except Exception:
                    pass
