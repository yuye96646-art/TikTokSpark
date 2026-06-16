import os

# ── 路径配置 ──
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")       # 多用户数据根目录
LOG_FILE = os.path.join(BASE_DIR, "douyin.log")
TEMPLATES_DIR = os.path.join(BASE_DIR, "templates")
STATIC_DIR = os.path.join(BASE_DIR, "static")

# 废弃：不再使用顶级 auth.json / friends.json，改为 data/{username}/ 下存储
AUTH_FILE = os.path.join(BASE_DIR, "auth.json")          # 兼容旧版
FRIENDS_FILE = os.path.join(BASE_DIR, "friends.json")    # 兼容旧版
QRCODE_FILE = os.path.join(BASE_DIR, "static", "qrcode.png")


def get_user_dir(username: str) -> str:
    """获取用户数据目录"""
    d = os.path.join(DATA_DIR, username)
    os.makedirs(d, exist_ok=True)
    return d


def get_user_auth_file(username: str) -> str:
    return os.path.join(get_user_dir(username), "auth.json")


def get_user_friends_file(username: str) -> str:
    return os.path.join(get_user_dir(username), "friends.json")


# ── 定时发送（全局默认，用户可在页面上改） ──
GLOBAL_SEND_TIME = os.getenv("DOUYIN_SEND_TIME", "09:00")

# ── HTTP Basic Auth 用户列表 ──
USERS_FILE = os.path.join(DATA_DIR, "users.json")

def _load_users_from_file():
    if os.path.exists(USERS_FILE):
        try:
            with open(USERS_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {}

def _save_users_to_file(users: dict):
    os.makedirs(DATA_DIR, exist_ok=True)
    with open(USERS_FILE, "w", encoding="utf-8") as f:
        json.dump(users, f, ensure_ascii=False, indent=2)

def reload_users():
    """从文件或环境变量加载用户列表"""
    global VALID_USERS
    users = _load_users_from_file()
    if users:
        VALID_USERS = users
    else:
        # 降级：从环境变量加载，并自动写入文件
        env_str = os.getenv("DOUYIN_USERS", "admin=请修改此密码,user2=123456,user3=123456,user4=123456")
        VALID_USERS = {}
        for pair in env_str.split(","):
            p = pair.strip()
            if "=" in p:
                u, pw = p.split("=", 1)
                VALID_USERS[u.strip()] = pw.strip()
        if not VALID_USERS:
            VALID_USERS = {"admin": "请修改此密码"}
        _save_users_to_file(VALID_USERS)

# 需要 json 模块
import json

VALID_USERS = {}
reload_users()

# ── 浏览器配置 ──
HEADLESS = os.getenv("DOUYIN_HEADLESS", "true").lower() != "false"
VIEWPORT_WIDTH = 390
VIEWPORT_HEIGHT = 844
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/130.0.0.0 Safari/537.36"
)

# ── 通知设置 ──
# SMTP 邮件通知
SMTP_ENABLED = os.getenv("SMTP_ENABLED", "false").lower() == "true"
SMTP_HOST = os.getenv("SMTP_HOST", "smtp.qq.com")
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_USER = os.getenv("SMTP_USER", "")
SMTP_PASS = os.getenv("SMTP_PASS", "")
SMTP_TO = os.getenv("SMTP_TO", "")         # 接收通知的邮箱

# Server酱 / Webhook 通知
WEBHOOK_ENABLED = os.getenv("WEBHOOK_ENABLED", "false").lower() == "true"
WEBHOOK_URL = os.getenv("WEBHOOK_URL", "")  # Server酱 sendkey 或 webhook URL

NOTIFY_ON_SEND_FAIL = True   # 发送失败时通知
NOTIFY_ON_LOGIN_EXPIRE = True  # 登录失效时通知
