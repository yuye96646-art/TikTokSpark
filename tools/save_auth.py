"""
本地扫码登录脚本
在你自己的 Windows/Mac 电脑上运行此脚本。
会打开一个可见的 PC 版浏览器窗口，你手动扫码完成登录后，
自动保存 auth.json 到项目目录。
"""
import os
import sys

# 自动安装依赖（如果需要）
try:
    from playwright.sync_api import sync_playwright
except ImportError:
    print("正在安装 Playwright...")
    os.system(f"{sys.executable} -m pip install playwright -q")
    os.system(f"{sys.executable} -m playwright install chromium --with-deps")
    from playwright.sync_api import sync_playwright

AUTH_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "auth.json")

print("=" * 55)
print("  抖音火花续期 - 本地扫码登录")
print("=" * 55)
print()
print("说明：将打开 PC 版抖音网页，右上角有「登录」按钮。")
print("你手动扫码登录成功后，回来按回车即可保存凭证。")
print()

with sync_playwright() as p:
    browser = p.chromium.launch(
        headless=False,
        args=[
            "--disable-blink-features=AutomationControlled",
            "--disable-dev-shm-usage",
            "--start-maximized",
        ],
    )
    # 用 PC 版浏览器打开，页面右上角有明显的"登录"入口
    context = browser.new_context(
        user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36",
        viewport={"width": 1440, "height": 900},
    )
    page = context.new_page()

    # 注入反检测
    page.add_init_script("""
        Object.defineProperty(navigator, 'webdriver', { get: () => false });
        window.chrome = { runtime: {} };
    """)

    # 先打开抖音创作者中心（这个是发送消息的目标页面）
    print("正在打开抖音创作者中心...")
    page.goto("https://creator.douyin.com/creator-micro/data/following/chat",
              wait_until="domcontentloaded", timeout=30000)

    print()
    print("✓ 浏览器已打开")
    print()
    print("  请按以下步骤操作：")
    print("  ┌──────────────────────────────────────────┐")
    print("  │ 1. 如果页面要求登录，点击登录并扫码       │")
    print("  │ 2. 用抖音 App 扫码完成登录                │")
    print("  │ 3. 确认能看到私信联系人列表               │")
    print("  │ 4. 回到本窗口按回车键                     │")
    print("  └──────────────────────────────────────────┘")
    print()
    input(">>> 登录完成并看到联系人列表后，按回车键保存凭证... ")

    # 保存登录状态
    context.storage_state(path=AUTH_FILE)
    print()
    print(f"✓ 登录凭证已保存: {AUTH_FILE}")
    print(f"  文件大小: {os.path.getsize(AUTH_FILE)} bytes")
    print()
    print("下一步 → 把 auth.json 上传到服务器：")
    print("  方式1: 打开网站 /login 页面上传")
    print("  方式2: scp auth.json 到服务器上")
    print()

    browser.close()
