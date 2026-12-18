# 小浣熊本地领取工作器（mock-first）

## 当前范围

已交付一个可独立测试的本地领取工作器，**尚未接入真实账号、3008 调度器或管理面板**。它不会读取 `accounts/`，不会在导入模块时启动浏览器，也不会在后台自动运行。

- `backend/wb_raccoon_claim_worker.py`：领取状态机与单账号锁。
- `backend/wb_raccoon_claim_browser.py`：可选 Playwright 官方页面适配。
- `backend/wb_raccoon_claim_service.py`：仅注入依赖的进程内服务，无 HTTP 端点。
- `tests/_test_raccoon_claim_worker.py`：15 项状态机/隔离测试。
- `tests/_test_raccoon_claim_browser.py`：2 项本地 Chromium 假页面集成测试。

## 状态机

| 输入 | 行为 | 输出 |
|---|---|---|
| 已领取或当天 `daily_grant` 已确认 | 不启动领取 | `already_claimed` |
| `claimable`，官方页面无需人工验证 | 页面准备、点击领取、状态回读 | `claimed` |
| 出现官方人机验证 | 保留页面，交给用户，不自动拖动或伪造 | `action_required` |
| `1000204` | 已领取 | `already_claimed` |
| `1000205` 或结果未确认 | 只读核验，绝不重复提交 | `processing` / `unknown` |
| `1000203` / `1000207` | 重新准备一次，仍失败则停止 | `not_eligible` |
| 风控冷却 / 登录失效 | 不启动领取 | `cooldown` / `auth_required` |
| 同账号重复启动 | 拒绝并发 | `busy` |

工作器只点击官方“领取积分”按钮，由页面自身执行 prepare、验证码与提交。没有滑块拖动、打码、`webdriver` 隐藏、设备画像轮换或验证码参数转发。

## 后续真实接入边界

1. 不在 HTTP 中传 token、密码或验证码；
2. 登录态独立持久化，避免与 Go/Python 同时消费同一份 refresh token；
3. `action_required` 会话的保留、超时、取消与只读核验；
4. 工作器结果映射回现有 `state.json`，并保留现有账单主判定。

当前实现只读取账号目录里的 `access_token` 用于网页 Cookie 注入，不读取或写入手机号与密码。

## 运行测试

```bash
cd /home/baimo/services/wb-gateway-next/app
"$BOX_AGENT_PYTHON" tests/_test_raccoon_claim_worker.py
WB_TEST_BROWSER_EXECUTABLE=/path/to/chrome-headless-shell \
  "$BOX_AGENT_PYTHON" tests/_test_raccoon_claim_browser.py
```

浏览器测试只访问 `127.0.0.1` 上由测试启动的假页面，不读取真实账号，也不访问小浣熊上游。Python Playwright 未自带匹配浏览器时，用已存在的 Chromium 可执行文件显式指定，不需要下载浏览器。
