# TikTok Spark — 抖音火花续期工具

每天定时给抖音好友发送私信，维持"火花"标识，支持多用户、邮件通知。

## 快速开始

### 1. 安装

```bash
pip install -r requirements.txt
python -m playwright install chromium
python -m playwright install-deps chromium  # Linux 服务器需要
```

### 2. 启动

```bash
python -m uvicorn app:app --host 0.0.0.0 --port 8000
```

浏览器打开 `http://localhost:8000`

### 3. 登录

**方式一：上传 auth.json（推荐）**

在你电脑上运行：
```bash
python tools/save_auth.py
```
弹出浏览器 → 抖音 App 扫码 → 回车生成 `auth.json` → 在网页登录页上传。

**方式二：扫码登录（仅本地）**

登录页切到"扫码登录" → 弹出浏览器窗口 → 扫码完成。

### 4. 添加好友

好友页输入抖音号和昵称 → 点"验证添加"自动校验 → 添加成功。

### 5. 设置

- 每日发送时间：首页设置
- 邮件通知：设置页配置 SMTP，发送失败或登录过期时通知

## 默认账号

| 用户 | 密码 |
|------|------|
| 123 | 200306 |
| us | 123 |

登录后可访问 `/admin` 管理用户。

## Docker 部署

```bash
docker build -t tiktok-spark .
docker run -d -p 8000:8000 --restart always tiktok-spark
```

## 文件结构

```
├── app.py              # FastAPI 主程序
├── sender.py           # Playwright 消息发送
├── browser.py          # 浏览器创建与登录检测
├── models.py           # 数据模型与存储
├── config.py           # 配置
├── qrcode_login.py     # 扫码登录模块
├── templates/          # HTML 模板
├── static/             # 静态资源
├── tools/save_auth.py  # 本地生成 auth.json
└── data/               # 用户数据（运行时生成）
```

## 常见问题

**Q: 消息发送失败？**  
确认 auth.json 未过期，好友昵称与抖音联系人列表一致。查看 `douyin.log` 排查。

**Q: 登录凭证有效期多久？**  
一般几周。过期后首页会提示，重新上传即可。

**Q: 如何修改发送时间？**  
首页设置面板直接改，自动保存。

**Q: 邮件通知收不到？**  
检查设置页的 SMTP 配置是否正确，点"发送测试通知"验证。
