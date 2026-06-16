import asyncio
import logging
import os
from datetime import datetime
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Depends, HTTPException, status, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from apscheduler.schedulers.asyncio import AsyncIOScheduler

import config
from models import (
    FriendModel,
    SendRecord,
    load_friends,
    save_friends,
    add_send_record,
    get_today_records,
    set_last_error,
    get_last_error,
    setup_logging,
    auth_exists,
    clear_auth,
    clear_all_user_data,
    get_auth_file,
    send_notification,
    get_all_users,
    add_user,
    delete_user,
    change_password,
    load_user_settings,
    save_user_settings,
    get_notify_logs,
    send_notification_for_user,
    set_login_expired,
    is_login_expired,
    get_douyin_name,
    save_douyin_name,
)
from browser import check_login_status
from sender import send_daily_messages, set_stop_flag, clear_stop_flag, verify_friend, get_my_douyin_name
from qrcode_login import start_qr_login, check_qr_status, cancel_qr_login, cleanup_all_sessions, gc_qr_sessions

# ── 日志 ──
logger = setup_logging()

# ── 默认用户（无需登录） ──
DEFAULT_USER = "default"


def get_username() -> str:
    return DEFAULT_USER


# ── 调度器 ──
scheduler = AsyncIOScheduler()


async def scheduled_send():
    """定时发送"""
    username = DEFAULT_USER
    logger.info("=== 开始执行每日定时发送 ===")
    clear_stop_flag()
    if not auth_exists(username):
        logger.info(f"[{username}] 未登录，跳过")
        return
    logged_in = await check_login_status(username)
    if not logged_in:
        msg = f"[{username}] 登录态已过期，请重新上传 auth.json"
        logger.warning(msg)
        set_last_error(username, msg)
        set_login_expired(username, True)
        if config.NOTIFY_ON_LOGIN_EXPIRE:
            ok = await asyncio.to_thread(send_notification_for_user, username,
                "登录凭证已过期",
                f"你的抖音登录凭证已失效，请重新运行 save_auth.py 扫码登录，然后上传 auth.json。"
            )
            if not ok:
                logger.warning(f"[{username}] 登录过期通知邮件发送失败")
        return
    friends = load_friends(username)
    if not friends:
        return
    logger.info(f"[{username}] 正在发送 {len(friends)} 个好友...")
    results = await send_daily_messages(username, friends)
    fail_count = sum(1 for r in results if not r.success)
    if fail_count > 0:
        ok = await asyncio.to_thread(send_notification_for_user, username,
            f"发送异常：{fail_count}/{len(friends)} 失败",
            "\n".join(f"[{'OK' if r.success else 'FAIL'}] {r.nickname or r.friend_id}: {r.error or ''}" for r in results)
        )
        if not ok:
            logger.warning(f"[{username}] 发送失败通知邮件未能发出")
    logger.info("=== 每日定时发送完成 ===")


@asynccontextmanager
async def lifespan(app: FastAPI):
    hour, minute = map(int, config.GLOBAL_SEND_TIME.split(":"))
    scheduler.add_job(scheduled_send, "cron", hour=hour, minute=minute, id="daily_send")
    scheduler.add_job(gc_qr_sessions, "interval", seconds=30, id="gc_qr_sessions")
    scheduler.start()
    logger.info(f"定时任务已启动 — 每日 {config.GLOBAL_SEND_TIME}")
    yield
    scheduler.shutdown(wait=False)
    await cleanup_all_sessions()


app = FastAPI(lifespan=lifespan, title="抖音火花续期工具")
app.mount("/static", StaticFiles(directory=config.STATIC_DIR), name="static")


def _read_html(filename: str) -> str:
    path = os.path.join(config.TEMPLATES_DIR, filename)
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


def _get_next_send_time() -> str:
    job = scheduler.get_job("daily_send")
    if job and job.next_run_time:
        return job.next_run_time.strftime("%Y-%m-%d %H:%M:%S")
    return f"今天 {config.GLOBAL_SEND_TIME}"


# ═══════════════════════════════════════════════
# 页面路由
# ═══════════════════════════════════════════════

@app.get("/", response_class=HTMLResponse)
async def page_index(request: Request, username=Depends(get_username)):
    return HTMLResponse(_read_html("index.html"))


@app.get("/scan", response_class=HTMLResponse)
async def page_scan(request: Request, username=Depends(get_username)):
    return HTMLResponse(_read_html("scan.html"))


@app.get("/login", response_class=HTMLResponse)
async def page_login(request: Request, username=Depends(get_username)):
    return HTMLResponse(_read_html("login.html"))


@app.get("/friends", response_class=HTMLResponse)
async def page_friends(request: Request, username=Depends(get_username)):
    return HTMLResponse(_read_html("friends.html"))


@app.get("/settings", response_class=HTMLResponse)
async def page_settings(request: Request, username=Depends(get_username)):
    return HTMLResponse(_read_html("settings.html"))


# ═══════════════════════════════════════════════
# API：状态
# ═══════════════════════════════════════════════

@app.get("/api/status")
async def api_status(username=Depends(get_username)):
    logged_in = auth_exists(username)
    if logged_in:
        logged_in = await check_login_status(username)
    return {
        "success": True,
        "data": {
            "username": username,
            "douyin_name": get_douyin_name(username),
            "logged_in": logged_in,
            "login_expired": is_login_expired(username),
            "today_sent": [r.model_dump() for r in get_today_records(username)],
            "next_send_time": _get_next_send_time(),
            "send_time": config.GLOBAL_SEND_TIME,
            "last_error": get_last_error(username),
        },
    }


@app.get("/api/check-login")
async def api_check_login(username=Depends(get_username)):
    return {"success": True, "data": {"logged_in": auth_exists(username)}}


@app.post("/api/upload-auth")
async def api_upload_auth(file: UploadFile, username=Depends(get_username)):
    if not file.filename or not file.filename.endswith(".json"):
        return {"success": False, "error": "请上传 .json 格式的 auth.json 文件"}
    try:
        content = await file.read()
        import json
        json.loads(content)
        path = get_auth_file(username)
        with open(path, "wb") as f:
            f.write(content)
        logger.info(f"[{username}] 已上传登录凭证 ({len(content)} bytes)")
        set_login_expired(username, False)
        return {"success": True, "data": {"message": "auth.json 上传成功，登录凭证已生效"}}
    except json.JSONDecodeError:
        return {"success": False, "error": "文件不是有效的 JSON"}
    except Exception as e:
        return {"success": False, "error": str(e)}


@app.post("/api/logout")
async def api_logout(username=Depends(get_username)):
    clear_all_user_data(username)
    set_login_expired(username, False)
    set_last_error(username, None)
    logger.info(f"[{username}] 已退出登录，所有数据已清除")
    return {"success": True, "data": {"message": "已退出登录，所有数据已清除"}}


@app.post("/api/settings")
async def api_save_settings(payload: dict, username=Depends(get_username)):
    new_time = payload.get("send_time", "").strip()
    if new_time and ":" in new_time:
        config.GLOBAL_SEND_TIME = new_time
        hour, minute = map(int, new_time.split(":"))
        job = scheduler.get_job("daily_send")
        if job:
            job.reschedule("cron", hour=hour, minute=minute)
        logger.info(f"[{username}] 已将发送时间更新为: {new_time}")
        return {"success": True, "data": {"send_time": new_time}}
    return {"success": False, "error": "时间格式无效"}


# ═══════════════════════════════════════════════
# API：扫码登录
# ═══════════════════════════════════════════════

@app.post("/api/qrcode/start")
async def api_qrcode_start(username=Depends(get_username)):
    try:
        await start_qr_login(username)
        return {"success": True, "data": {"status": "waiting"}}
    except Exception as e:
        logger.error(f"[{username}] 登录启动失败: {e}")
        return {"success": False, "error": str(e)}


@app.get("/api/qrcode/status")
async def api_qrcode_status(username=Depends(get_username)):
    result = await check_qr_status(username)
    return {"success": True, "data": result}


@app.post("/api/qrcode/cancel")
async def api_qrcode_cancel(username=Depends(get_username)):
    await cancel_qr_login(username)
    return {"success": True, "data": {"message": "已取消"}}


# ═══════════════════════════════════════════════
# API：好友 CRUD
# ═══════════════════════════════════════════════

@app.get("/api/friends")
async def api_list_friends(username=Depends(get_username)):
    return {"success": True, "data": [f.model_dump() for f in load_friends(username)]}


@app.post("/api/friends")
async def api_add_friend(payload: FriendModel, username=Depends(get_username)):
    friends = load_friends(username)
    friends.append(payload)
    save_friends(username, friends)
    logger.info(f"[{username}] 已添加好友: {payload.nickname or payload.id}")
    return {"success": True, "data": payload.model_dump()}


@app.put("/api/friends/{index}")
async def api_update_friend(index: int, payload: FriendModel, username=Depends(get_username)):
    friends = load_friends(username)
    if index < 0 or index >= len(friends):
        raise HTTPException(status_code=404, detail="好友序号超出范围")
    friends[index] = payload
    save_friends(username, friends)
    return {"success": True, "data": payload.model_dump()}


@app.delete("/api/friends/{index}")
async def api_delete_friend(index: int, username=Depends(get_username)):
    friends = load_friends(username)
    if index < 0 or index >= len(friends):
        raise HTTPException(status_code=404, detail="好友序号超出范围")
    removed = friends.pop(index)
    save_friends(username, friends)
    return {"success": True, "data": {"removed": removed.model_dump()}}


@app.post("/api/friends/verify")
async def api_verify_friend(payload: dict, username=Depends(get_username)):
    """验证好友：去创作者中心获取真实抖音号，比对用户填写的信息"""
    nickname = payload.get("nickname", "").strip()
    expected_id = payload.get("id", "").strip()
    if not nickname or not expected_id:
        return {"success": False, "error": "昵称和抖音号不能为空"}
    if not auth_exists(username):
        return {"success": False, "error": "尚未登录，请先扫码登录"}
    result = await verify_friend(username, nickname, expected_id)
    return {"success": result["ok"], "data": result}


# ═══════════════════════════════════════════════
# API：发送 & 停止
# ═══════════════════════════════════════════════

@app.post("/api/send-now")
async def api_send_now(username=Depends(get_username)):
    if not auth_exists(username):
        return {"success": False, "error": "尚未登录，请先上传 auth.json"}
    logged_in = await check_login_status(username)
    if not logged_in:
        set_login_expired(username, True)
        return {"success": False, "error": "登录态已过期，请重新上传 auth.json"}
    friends = load_friends(username)
    if not friends:
        return {"success": False, "error": "未配置好友"}
    clear_stop_flag()
    logger.info(f"[{username}] 手动发送")
    results = await send_daily_messages(username, friends)
    # 检查是否有失败，触发通知
    fail_count = sum(1 for r in results if not r.success)
    notification_sent = False
    if fail_count > 0 and config.NOTIFY_ON_SEND_FAIL:
        notification_sent = await asyncio.to_thread(send_notification_for_user, username,
            f"发送完成：{len(results) - fail_count}/{len(results)} 成功",
            "\n".join(f"{'✓' if r.success else '✗'} {r.nickname or r.friend_id}: {r.error or 'OK'}" for r in results)
        )
        if not notification_sent:
            logger.warning(f"[{username}] 发送失败通知邮件未能发出")
    return {"success": True, "notification_sent": notification_sent, "data": [r.model_dump() for r in results]}


@app.post("/api/stop-send")
async def api_stop_send(username=Depends(get_username)):
    set_stop_flag()
    return {"success": True, "data": {"message": "已发送停止信号"}}


# ═══════════════════════════════════════════════
# 用户管理（仅 admin）
# ═══════════════════════════════════════════════

@app.get("/admin", response_class=HTMLResponse)
async def page_admin(request: Request, username=Depends(get_username)):
    return HTMLResponse(_read_html("admin.html"))


# ═══════════════════════════════════════════════
# 每用户通知设置
# ═══════════════════════════════════════════════

@app.get("/api/user/settings")
async def api_get_settings(username=Depends(get_username)):
    settings = load_user_settings(username)
    return {"success": True, "data": settings}


@app.post("/api/user/settings")
async def api_save_user_settings(payload: dict, username=Depends(get_username)):
    save_user_settings(username, payload)
    logger.info(f"[{username}] 已更新通知设置")
    return {"success": True, "data": {"message": "设置已保存"}}


@app.get("/api/user/notify-logs")
async def api_notify_logs(username=Depends(get_username)):
    return {"success": True, "data": get_notify_logs(username)}


@app.post("/api/user/fetch-name")
async def api_fetch_douyin_name(username=Depends(get_username)):
    if not auth_exists(username):
        return {"success": False, "error": "尚未登录"}
    try:
        logger.info(f"[{username}] 开始爬取抖音昵称...")
        name = await get_my_douyin_name(username)
        if name:
            save_douyin_name(username, name)
            logger.info(f"[{username}] 昵称爬取成功: {name}")
            return {"success": True, "data": {"name": name}}
        logger.warning(f"[{username}] 昵称爬取失败：未匹配到")
        return {"success": False, "error": "未获取到抖音昵称"}
    except Exception as e:
        logger.error(f"[{username}] 昵称爬取异常: {e}")
        return {"success": False, "error": str(e)}


@app.post("/api/user/settings/test")
async def api_test_notification(username=Depends(get_username)):
    """发送测试通知"""
    ok = await asyncio.to_thread(send_notification_for_user, username,
        "测试通知",
        "这是一条来自抖音火花续期工具的测试消息。如果你收到这条消息，说明通知配置正确。"
    )
    if ok:
        return {"success": True, "data": {"message": "测试通知已发送，请检查邮箱"}}
    else:
        return {"success": False, "error": "发送失败。请确认：1) 已勾选「启用通知」2) 发件邮箱和授权码正确 3) 收件邮箱已填写"}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app:app", host="0.0.0.0", port=8000, reload=True)
