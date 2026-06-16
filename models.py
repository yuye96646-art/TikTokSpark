import json
import logging
import os
import smtplib
from email.mime.text import MIMEText
from datetime import date, datetime
from typing import Optional
from pydantic import BaseModel, Field
import config

logger = logging.getLogger("douyin")


class FriendModel(BaseModel):
    id: str
    nickname: str = ""
    message_type: str = "fixed"
    messages: list[str] = Field(default_factory=list)
    send_time: str = ""


class SendRecord(BaseModel):
    friend_id: str
    nickname: str
    success: bool
    error: Optional[str] = None
    time: str = ""


# ── 内存中的今日发送记录（按用户隔离） ──
_today_logs: dict[str, list[SendRecord]] = {}
_today_dates: dict[str, str] = {}
_last_errors: dict[str, Optional[str]] = {}
_login_expired: dict[str, bool] = {}


def set_login_expired(username: str, expired: bool):
    _login_expired[username] = expired


def is_login_expired(username: str) -> bool:
    return _login_expired.get(username, False)


def _get_send_log_path(username: str) -> str:
    return os.path.join(config.get_user_dir(username), "send_log.json")


def _load_send_log(username: str) -> list[dict]:
    path = _get_send_log_path(username)
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    return []


def _save_send_log(username: str, records: list):
    path = _get_send_log_path(username)
    # 只保留最近 200 条
    if len(records) > 200:
        records = records[-200:]
    with open(path, "w", encoding="utf-8") as f:
        json.dump(records, f, ensure_ascii=False, indent=2)


def add_send_record(username: str, record: SendRecord):
    """追加发送记录到文件"""
    logs = _load_send_log(username)
    logs.append({
        "friend_id": record.friend_id,
        "nickname": record.nickname,
        "success": record.success,
        "error": record.error,
        "time": record.time,
        "date": date.today().isoformat(),
    })
    _save_send_log(username, logs)


def get_today_records(username: str) -> list[SendRecord]:
    """获取今日发送记录"""
    today = date.today().isoformat()
    logs = _load_send_log(username)
    today_logs = [r for r in logs if r.get("date") == today]
    return [SendRecord(**{k: v for k, v in r.items() if k != "date"}) for r in today_logs]


def set_last_error(username: str, error: Optional[str]):
    _last_errors[username] = error


def get_last_error(username: str) -> Optional[str]:
    return _last_errors.get(username)


# ── 好友文件读写（按用户隔离） ──
def load_friends(username: str) -> list[FriendModel]:
    path = config.get_user_friends_file(username)
    if not os.path.exists(path):
        return []
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    return [FriendModel(**item) for item in data]


def save_friends(username: str, friends: list[FriendModel]):
    path = config.get_user_friends_file(username)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(
            [friend.model_dump() for friend in friends],
            f,
            ensure_ascii=False,
            indent=2,
        )


# ── 抖音账号名称 ──
def save_douyin_name(username: str, name: str):
    path = os.path.join(config.get_user_dir(username), "douyin_name.txt")
    with open(path, "w", encoding="utf-8") as f:
        f.write(name)


def get_douyin_name(username: str) -> str:
    path = os.path.join(config.get_user_dir(username), "douyin_name.txt")
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            return f.read().strip()
    return ""


# ── 登录凭证（按用户隔离） ──
def auth_exists(username: str) -> bool:
    return os.path.exists(config.get_user_auth_file(username))


def clear_auth(username: str):
    path = config.get_user_auth_file(username)
    if os.path.exists(path):
        os.remove(path)


def clear_all_user_data(username: str):
    """退出登录时清除用户所有数据（auth + friends + settings + notify_log）"""
    import shutil
    user_dir = config.get_user_dir(username)
    if os.path.exists(user_dir):
        shutil.rmtree(user_dir)
        logger.info(f"[{username}] 已清除全部用户数据: {user_dir}")


def get_auth_file(username: str) -> str:
    return config.get_user_auth_file(username)


# ── 通知发送 ──
def send_notification(subject: str, body: str):
    """发送通知（SMTP + Webhook 双通道）"""
    success = False

    # SMTP 邮件
    if config.SMTP_ENABLED and config.SMTP_USER and config.SMTP_TO:
        try:
            msg = MIMEText(body, "plain", "utf-8")
            msg["Subject"] = subject
            msg["From"] = config.SMTP_USER
            msg["To"] = config.SMTP_TO
            with smtplib.SMTP(config.SMTP_HOST, config.SMTP_PORT, timeout=10) as s:
                s.starttls()
                s.login(config.SMTP_USER, config.SMTP_PASS)
                s.sendmail(config.SMTP_USER, [config.SMTP_TO], msg.as_string())
            logger.info(f"邮件通知已发送: {subject}")
            success = True
        except Exception as e:
            logger.error(f"邮件发送失败: {e}")

    # Webhook / Server酱
    if config.WEBHOOK_ENABLED and config.WEBHOOK_URL:
        try:
            import urllib.request
            text = f"{subject}\n\n{body}"
            data = urllib.parse.urlencode({"title": subject, "desp": body}).encode()
            urllib.request.urlopen(config.WEBHOOK_URL, data=data, timeout=10)
            logger.info(f"Webhook 通知已发送: {subject}")
            success = True
        except Exception as e:
            logger.error(f"Webhook 发送失败: {e}")

    return success


# ── 用户管理（data/users.json） ──
def get_all_users() -> dict:
    return dict(config.VALID_USERS)


def add_user(username: str, password: str):
    config.VALID_USERS[username] = password
    config._save_users_to_file(config.VALID_USERS)


def delete_user(username: str):
    if username == "123":
        return  # 不允许删除管理员
    config.VALID_USERS.pop(username, None)
    config._save_users_to_file(config.VALID_USERS)


def change_password(username: str, new_password: str):
    if username in config.VALID_USERS:
        config.VALID_USERS[username] = new_password
        config._save_users_to_file(config.VALID_USERS)


# ── 每用户通知设置（data/{username}/settings.json） ──
def load_user_settings(username: str) -> dict:
    path = os.path.join(config.get_user_dir(username), "settings.json")
    settings = {}
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            settings = json.load(f)
    settings["douyin_name"] = get_douyin_name(username)
    return settings


def save_user_settings(username: str, settings: dict):
    if "douyin_name" in settings:
        save_douyin_name(username, settings["douyin_name"])
        settings = {k: v for k, v in settings.items() if k != "douyin_name"}
    path = os.path.join(config.get_user_dir(username), "settings.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(settings, f, ensure_ascii=False, indent=2)


def send_notification_for_user(username: str, subject: str, body: str):
    """给用户发邮件通知（使用网页上填的 QQ邮箱 SMTP 设置）"""
    settings = load_user_settings(username)
    logger.info(f"[{username}] 通知检查: enabled={settings.get('notify_enabled')}, email={bool(settings.get('notify_email'))}, smtp_user={bool(settings.get('smtp_user'))}, smtp_pass={'***' if settings.get('smtp_pass') else '无'}")

    if not settings.get("notify_enabled", False):
        logger.warning(f"[{username}] 通知未启用，跳过")
        return False

    email = settings.get("notify_email", "")
    smtp_user = settings.get("smtp_user", "")
    smtp_pass = settings.get("smtp_pass", "")

    if not (email and smtp_user and smtp_pass):
        logger.warning(f"[{username}] 通知设置不完整：收件={bool(email)} 发件={bool(smtp_user)} 授权码={bool(smtp_pass)}")
        return False

    try:
        msg = MIMEText(body, "plain", "utf-8")
        msg["Subject"] = f"[火花续期] {subject}"
        msg["From"] = smtp_user
        msg["To"] = email
        host = settings.get("smtp_host", "smtp.qq.com")
        port = int(settings.get("smtp_port", 587))
        with smtplib.SMTP(host, port, timeout=10) as s:
            s.starttls()
            s.login(smtp_user, smtp_pass)
            refused = s.sendmail(smtp_user, [email], msg.as_string())
        if refused:
            logger.warning(f"[{username}] 邮件部分收件人被拒收: {refused}")
        logger.info(f"[{username}] 邮件通知已发送到 {email}")
        add_notify_log(username, subject, True, f"已发送到 {email}")
        return True
    except Exception as e:
        logger.error(f"[{username}] 邮件发送失败: {e}")
        add_notify_log(username, subject, False, str(e)[:100])
        return False


# ── 通知日志（data/{username}/notify_log.json，最多 50 条） ──
def add_notify_log(username: str, subject: str, success: bool, detail: str = ""):
    path = os.path.join(config.get_user_dir(username), "notify_log.json")
    logs = []
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            logs = json.load(f)
    logs.insert(0, {
        "time": datetime.now().strftime("%m-%d %H:%M:%S"),
        "subject": subject,
        "success": success,
        "detail": detail,
    })
    if len(logs) > 50:
        logs = logs[:50]
    with open(path, "w", encoding="utf-8") as f:
        json.dump(logs, f, ensure_ascii=False, indent=2)


def get_notify_logs(username: str) -> list:
    path = os.path.join(config.get_user_dir(username), "notify_log.json")
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    return []


# ── 日志配置（按大小滚动，最多 4×10MB） ──
def setup_logging():
    from logging.handlers import RotatingFileHandler
    logger_obj = logging.getLogger("douyin")
    logger_obj.setLevel(logging.DEBUG)

    formatter = logging.Formatter(
        "%(asctime)s - %(levelname)s - %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    fh = RotatingFileHandler(config.LOG_FILE, maxBytes=10*1024*1024, backupCount=3, encoding="utf-8")
    fh.setLevel(logging.DEBUG)
    fh.setFormatter(formatter)
    logger_obj.addHandler(fh)

    ch = logging.StreamHandler()
    ch.setLevel(logging.DEBUG)
    ch.setFormatter(formatter)
    logger_obj.addHandler(ch)

    return logger_obj
