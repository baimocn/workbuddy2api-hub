# -*- coding: utf-8 -*-
"""Optional Playwright adapter for wb_raccoon_claim_worker.

A BrowserSession is bound to a caller-supplied origin and isolated profile.
It never reads the gateway account directory. Importing this module does not
start a browser or install anything. Real-account wiring is intentionally not
included in the mock-first delivery.
"""
import json
import random
import time

from wb_raccoon_claim_worker import ClaimPageError, ClaimPreparationError


class BrowserSession:
    def __init__(self, page, context=None, browser=None, clock=time.time):
        self.page = page
        self.context = context
        self.browser = browser
        self.clock = clock
        self.slider = False          # opt-in: drag the official slider once
        self._claim_response = None
        self._prepare_response = None
        self._slider_dragged = False
        self._closed = False

    @classmethod
    def launch(cls, origin, profile_dir, headless=False, executable_path="",
               timeout_ms=45000, home_path="/work/home"):
        """Launch an isolated browser only when the caller explicitly requests it."""
        sync_playwright = __import__("playwright.sync_api",
                                     fromlist=["sync_playwright"]).sync_playwright
        origin = str(origin or "").rstrip("/")
        if not origin.startswith(("http://", "https://")):
            raise ValueError("browser origin must be HTTP(S)")
        pw = sync_playwright().start()
        try:
            browser = pw.chromium.launch(
                headless=bool(headless),
                **({"executable_path": executable_path} if executable_path else {}),
            )
            context = browser.new_context(
                locale="zh-CN", timezone_id="Asia/Shanghai",
                viewport={"width": 1280, "height": 900},
            )
            page = context.new_page()
            page.set_default_timeout(int(timeout_ms))
            session = cls(page, context=context, browser=browser)
            session._pw = pw
            session.goto(origin + str(home_path or "/work/home"))
            return session
        except Exception:
            pw.stop()
            raise

    def goto(self, url):
        self.page.goto(url, wait_until="domcontentloaded")
        if "/login" in str(self.page.url):
            raise ClaimPageError("网页登录态失效，请先完成官方登录",
                                 kind="auth_required")

    def prepare(self):
        # The page itself calls prepare so its session, origin and client state
        # stay together; the token is returned only inside this browser context.
        self._prepare_response = None
        result = self.page.evaluate("""async () => {
          const response = await fetch('/api/web/points/v2/daily-claim/prepare', {
            method: 'POST', credentials: 'include',
            headers: {'Accept': 'application/json', 'Content-Type': 'application/json'},
            body: '{}'
          });
          const payload = await response.json().catch(() => ({}));
          return {httpStatus: response.status, ...payload};
        }""")
        data = result.get("data") if isinstance(result.get("data"), dict) else {}
        return {"code": result.get("code"), "claim_token": data.get("claim_token"),
                "points": data.get("points"), "raw": result}

    def claim_on_official_page(self, claim_token, slider=None):
        """Click the official button; optionally drag the official slider once."""
        if not claim_token:
            raise ClaimPageError("缺少页面内领取令牌", kind="failed")
        drag = self.slider if slider is None else bool(slider)
        # A token captured by a previous attempt is not replayed after expiry.
        self._claim_response = None
        self.page.evaluate("token => { window.__wbDailyClaim = {token, response: null}; }",
                           claim_token)
        self.page.on("response", self._on_response)
        try:
            button = self.page.get_by_role("button", name="领取积分", exact=True).first
            button.wait_for(state="visible", timeout=15000)
            button.click()
            deadline = self.clock() + 90
            dragged = False
            while self.clock() < deadline:
                result = self._claim_response
                if isinstance(result, dict):
                    data = result.get("data") if isinstance(result.get("data"), dict) else {}
                    return {"code": result.get("code"), "status": data.get("status"),
                            "granted_points": data.get("granted_points"),
                            "available_points": data.get("available_points"),
                            "message": result.get("message") or "",
                            "slider_dragged": self._slider_dragged}
                captcha = self.page.locator(
                    "#aliyunCaptcha-window-popup, [data-raccoon-daily-claim-captcha]")
                if captcha.count() and captcha.first.is_visible():
                    if not drag:
                        return {"code": 1000201, "status": "action_required"}
                    if dragged:
                        return {"code": 1000201, "status": "action_required",
                                "message": "官方滑块未通过",
                                "slider_dragged": True}
                    dragged = True
                    self._slider_dragged = True
                    if not self._drag_slider():
                        return {"code": 1000201, "status": "action_required",
                                "message": "未找到官方滑块",
                                "slider_dragged": True}
                    deadline = self.clock() + 45
                    continue
                if "/login" in str(self.page.url):
                    raise ClaimPageError("网页登录态失效，请先完成官方登录",
                                         kind="auth_required")
                time.sleep(0.25)
            return {"code": 1000205, "status": "processing"}
        finally:
            try:
                self.page.remove_listener("response", self._on_response)
            except Exception:
                pass

    def _drag_slider(self):
        """Drag the official Aliyun slider once with a human-like trajectory.

        Only the page's own slider is moved; no captcha answer is synthesized.
        """
        page = self.page
        try:
            for _ in range(8):
                page.mouse.move(random.randint(320, 1180), random.randint(120, 620),
                                steps=random.randint(8, 16))
                time.sleep(random.uniform(0.04, 0.11))
            handle = page.locator("#aliyunCaptcha-sliding-slider").first
            handle.wait_for(state="visible", timeout=8000)
            box = handle.bounding_box()
            if not box:
                return False
            track = page.evaluate(
                "() => { const b = document.getElementById('aliyunCaptcha-sliding-body');"
                " return b ? b.getBoundingClientRect().width : 0 }")
            distance = float(track or 320) - float(box["width"])
            if distance <= 10:
                return False
            x0 = box["x"] + box["width"] / 2
            y0 = box["y"] + box["height"] / 2
            page.mouse.move(x0 - random.randint(18, 46), y0 + random.randint(-4, 4), steps=10)
            time.sleep(random.uniform(0.12, 0.24))
            page.mouse.move(x0, y0, steps=5)
            time.sleep(random.uniform(0.08, 0.15))
            page.mouse.down()
            time.sleep(random.uniform(0.05, 0.1))
            steps = 55
            for i in range(1, steps + 1):
                ratio = i / steps
                eased = ratio * ratio * (3 - 2 * ratio)
                drift = (1.0 if i % 2 else -0.6) * random.uniform(0.4, 1.0)
                page.mouse.move(x0 + distance * eased, y0 + drift, steps=1)
                time.sleep(random.uniform(0.012, 0.045) * (0.5 + 1.4 * ratio))
            time.sleep(random.uniform(0.05, 0.12))
            page.mouse.move(x0 + distance, y0, steps=2)
            time.sleep(random.uniform(0.04, 0.1))
            page.mouse.up()
            return True
        except Exception:
            return False

    def _on_response(self, response):
        try:
            url = str(response.url).split("?", 1)[0]
            if url.endswith("/api/web/points/v2/daily-claim/prepare"):
                body = response.body()
                self._prepare_response = json.loads(body.decode("utf-8")) if body else {}
                return
            if url.endswith("/api/web/points/v2/daily-claim"):
                body = response.body()
                payload = json.loads(body.decode("utf-8")) if body else {}
                self._claim_response = {"httpStatus": response.status, **payload}
        except Exception:
            # The polling path also reads the response captured by page JS.
            pass

    def close(self):
        # On action_required the caller may choose to keep this session alive
        # for a later join; run() closes only sessions it owns after completion.
        if self._closed:
            return
        self._closed = True
        errors = []
        for obj, method in ((self.context, "close"), (self.browser, "close"),
                            (getattr(self, "_pw", None), "stop")):
            if obj is None:
                continue
            try:
                getattr(obj, method)()
            except Exception as exc:
                errors.append(str(exc))
        if errors:
            raise ClaimPageError("浏览器关闭失败", kind="unavailable",
                                 retry=False)
