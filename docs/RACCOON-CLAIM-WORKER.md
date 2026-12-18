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

工作器默认只点击官方“领取积分”按钮，由页面自身执行 prepare、验证码与提交。`BrowserSession.slider` 为显式开关（默认 `False`）：打开后，若官方弹窗出现，会按页面实际轨道宽度拖动官方滑块一次，不调用任何打码服务、不合成 `captcha_param`；`mock-first` 测试仍按默认关闭路径验证“验证码暂停、不提交领取”。

## 真实领取（本机，2026-12-18 启用）

| 文件 | 作用 |
| --- | --- |
| `wb_raccoon_claim_live.py` | 单账号实跑：按设备画像（`chrome-desktop` / `iphone-safari` / `android-webview`）逐个走一遍，每个画像独立 profile 目录；注入 `xhx_token` / `raccoon_token` 复用官方网页登录态，不保存手机号密码 |
| `wb_raccoon_claim_agent.py` | 每日代理：探测 `claimable` → 领取 → 回读，写入 `var/raccoon-claim/last-run.json` |

实测结论（2026-12-18）：

- **必须有可见窗口**：同一账号在 headless 下拖完滑块仍返回 `1000201 captcha_invalid`，headed 下同样参数一次通过。网关主进程（systemd）没有 `DISPLAY`，因此领取不在网关进程内跑，而是放在桌面会话的用户服务里。
- **同一指纹会疲劳**：`chrome-desktop` 连续成功一次后，后续账号同一画像被判 `captcha_invalid`；换 `iphone-safari` / `android-webview` 可继续尝试。
- 领取成功以页面 `daily-claim` 返回 `code 0 / status claimed` 且回读 `setting_info` 为 `claimed` 为准；结果同时写回 `state.json`（经 `checkin` 探测）。
- 通过率不是 100%，失败后当天不再连续重试，避免风控定死。

自动执行（网关调度器内，2026-12-18 起）：

网关巡检命中签到时段（当前设置 `9, 21` 点）时，`_run_raccoon_checkin` 先探测；`claimable` 且设置里「每天自动领取每日积分（浏览器）」为开（配置键 `daily_claim_browser`，默认开）时，就在同一次巡检里调用 `wb_raccoon_claim_agent.claim_uid`，成功后用 `checkin_account` 回读。网关进程没有 `DISPLAY`，`claim_uid` 会临时补 `DISPLAY=:0` 与 `XDG_RUNTIME_DIR=/run/user/<uid>`；已在最小环境（无 `XAUTHORITY`、无 DBus）下验证可启动 headed 浏览器。官方滑块由 `daily_claim_slider`（默认关闭）单独控制：关闭时遇到验证弹窗立即转人工，开启后才会按轨道宽度拖动一次官方滑块；两者都只在自有账号上使用。

```bash
journalctl -u wb-gateway -f | grep -E '小浣熊|领取'   # 看探测/领取日志
```

用户级 `raccoon-daily-claim.timer` 已停用（保留 service 供手动跑），避免与网关重复领取。

手动单账号：

```bash
cd /home/baimo/services/wb-gateway-next/app
env -u LD_LIBRARY_PATH "$BOX_AGENT_PYTHON" -u backend/wb_raccoon_claim_live.py <uid> \
  --accounts-dir /home/baimo/services/wb-switch-20261215/accounts \
  --headed --executable "$WB_RACCOON_BROWSER" \
  --profiles chrome-desktop,iphone-safari \
  --output /tmp/claim.json
```

约束：只用于本人自有账号；浏览器可执行文件用 `WB_RACCOON_BROWSER` 覆盖；`--headless` 仅用于排查，不作为生产路径。

## 后续接入边界（仍有效）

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
