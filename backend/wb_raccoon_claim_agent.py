# -*- coding: utf-8 -*-
"""Daily-claim agent for Raccoon accounts (own accounts only).

Runs inside the desktop user session so a headed Chromium is available: the
official page only releases the claim after the Aliyun slider passes, and the
headless run was rejected with `captcha_invalid`.

Flow per account:
    probe (GET setting_info) -> claimable -> official page claim -> re-probe

Usage:
    python wb_raccoon_claim_agent.py [--uids 1,2] [--headless] [--dry-run]
"""
import argparse
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import wb_raccoon as R  # noqa: E402
from wb_raccoon_claim_live import PROFILES, run  # noqa: E402

DEFAULT_ACCOUNTS = os.environ.get(
    "WB_ACCOUNTS_DIR", "/home/baimo/services/wb-switch-20261215/accounts")
DEFAULT_PROFILE_ROOT = os.path.expanduser("~/.local/share/wb-raccoon-claim")
DEFAULT_EXECUTABLE = os.environ.get(
    "WB_RACCOON_BROWSER",
    "/home/baimo/.config/office-raccoon/agent/browsers/chromium-1226/"
    "chrome-linux64/chrome")
# The gateway panel runs on the system interpreter, which has no Playwright;
# this one does. Used to re-enter claim_uid() in a subprocess when needed.
DEFAULT_PYTHON = os.environ.get(
    "WB_RACCOON_CLAIM_PYTHON",
    "/home/baimo/.config/office-raccoon/agent/box-agent-runtime/runtime/python/bin/python3")


def _playwright_available():
    try:
        __import__("playwright.sync_api")
        return True
    except Exception:
        return False


def _claim_via_subprocess(directory, uid, headless, slider):
    """Run this script with the Playwright-capable interpreter and read its report."""
    import subprocess
    import tempfile
    if not os.path.exists(DEFAULT_PYTHON):
        return {"ok": False, "stage": "error",
                "error": "当前解释器缺少 playwright，且找不到备用解释器"}
    handle, path = tempfile.mkstemp(prefix="wb-claim-", suffix=".json")
    os.close(handle)
    args = [DEFAULT_PYTHON, "-u", os.path.join(HERE, "wb_raccoon_claim_agent.py"),
            "--accounts-dir", directory, "--uids", str(uid), "--output", path]
    if headless:
        args.append("--headless")
    if slider:
        args.append("--slider")
    try:
        subprocess.run(args, timeout=1200, capture_output=True, text=True)
        with open(path, encoding="utf8") as fh:
            report = json.load(fh)
        entries = report.get("accounts") or []
        entry = next((e for e in entries
                      if str(e.get("uid")) == str(uid)[:8]), entries[0] if entries else {})
        stage = entry.get("stage") or "error"
        ok = stage == "claimed" or stage.startswith("skip") or stage == "already_claimed"
        return {"ok": bool(ok), "stage": stage, "claim": entry.get("claim"),
                "after": {"status": entry.get("after")}, "credits": entry.get("credits")}
    except Exception as exc:                      # noqa: BLE001 - surfaced to caller
        return {"ok": False, "stage": "error", "error": str(exc)[:300]}
    finally:
        try:
            os.unlink(path)
        except OSError:
            pass


def _display_env():
    """The gateway service has no DISPLAY; a headed browser still needs one."""
    env = {}
    if not os.environ.get("DISPLAY"):
        env["DISPLAY"] = ":0"
    if not os.environ.get("XDG_RUNTIME_DIR"):
        env["XDG_RUNTIME_DIR"] = "/run/user/%d" % os.getuid()
    return env


def claim_uid(cfg, uid, headless=False, profiles=None, accounts_dir="",
              slider=False):
    """Claim one account's daily points; called from the gateway scheduler."""
    directory = accounts_dir or cfg.get("accounts_dir") or DEFAULT_ACCOUNTS
    if not _playwright_available():
        return _claim_via_subprocess(directory, uid, headless, slider)
    previous = {}
    for key, value in _display_env().items():
        previous[key] = os.environ.get(key)
        os.environ[key] = value
    try:
        return run(uid, directory, DEFAULT_PROFILE_ROOT, DEFAULT_EXECUTABLE,
                   headless=headless, wait_human=False, output="",
                   profiles=profiles, slider=slider)
    finally:
        for key, value in previous.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def _log(msg):
    sys.stdout.write("[%s] %s\n" % (time.strftime("%H:%M:%S"), msg))
    sys.stdout.flush()


def _targets(pool, uids):
    wanted = {u.strip() for u in (uids or "").split(",") if u.strip()} or None
    for acct in list(pool.accounts):
        if wanted is not None and acct.uid not in wanted:
            continue
        if acct.disabled or not getattr(acct, "tasks_enabled", True):
            continue
        yield acct


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--accounts-dir", default=DEFAULT_ACCOUNTS)
    parser.add_argument("--profile", default=DEFAULT_PROFILE_ROOT)
    parser.add_argument("--executable", default=DEFAULT_EXECUTABLE)
    parser.add_argument("--uids", default="")
    parser.add_argument("--profiles", default="chrome-desktop,iphone-safari")
    parser.add_argument("--headless", action="store_true")
    parser.add_argument("--slider", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--output", default="")
    args = parser.parse_args(argv)

    shapes = [p for p in PROFILES
              if p["name"] in [n.strip() for n in args.profiles.split(",")]]
    cfg = R.load_config(args.accounts_dir)
    pool = R.pool_for(args.accounts_dir, trigger_auto=False)
    report = {"started_at": R._beijing_iso(), "headless": bool(args.headless),
              "accounts": []}
    now = time.time()
    for acct in _targets(pool, args.uids):
        entry = {"uid": acct.uid[:8], "stage": "start"}
        if acct.cool_until and acct.cool_until > now:
            entry["stage"] = "cooldown"
            report["accounts"].append(entry)
            _log("%s 冷却中，跳过" % acct.uid[:8])
            continue
        try:
            probe = R.checkin(cfg, acct.uid)
        except Exception as exc:
            entry.update(stage="probe_error", error=str(exc)[:300])
            report["accounts"].append(entry)
            _log("%s 探测失败: %s" % (acct.uid[:8], exc))
            continue
        entry["probe"] = {"status": probe.get("status"),
                          "credits": probe.get("credits")}
        if probe.get("status") != "claimable":
            entry["stage"] = "skip_%s" % (probe.get("status") or "unknown")
            report["accounts"].append(entry)
            _log("%s 无需领取（%s）" % (acct.uid[:8], probe.get("status")))
            continue
        if args.dry_run:
            entry["stage"] = "claimable_dry_run"
            report["accounts"].append(entry)
            _log("%s 待领取（dry-run，不启动浏览器）" % acct.uid[:8])
            continue
        result = run(acct.uid, args.accounts_dir, args.profile,
                     args.executable, headless=bool(args.headless),
                     wait_human=False, output="", profiles=shapes,
                     slider=bool(args.slider))
        entry.update(stage=result.get("stage"), ok=bool(result.get("ok")),
                     claim=result.get("claim"),
                     after=(result.get("after") or {}).get("status"))
        if result.get("ok"):
            try:
                again = R.checkin(cfg, acct.uid)
                entry["credits"] = again.get("credits")
            except Exception:
                pass
        report["accounts"].append(entry)
        _log("%s -> %s" % (acct.uid[:8], result.get("stage")))
    report["finished_at"] = R._beijing_iso()
    if args.output:
        os.makedirs(os.path.dirname(args.output), exist_ok=True)
        with open(args.output, "w", encoding="utf8") as fh:
            json.dump(report, fh, ensure_ascii=False, indent=2)
    print(json.dumps(report, ensure_ascii=False))
    claimed = sum(1 for a in report["accounts"] if a.get("stage") == "claimed")
    return 0 if claimed or all(a.get("stage", "").startswith("skip") or
                               a.get("stage") in ("cooldown", "claimable_dry_run")
                               for a in report["accounts"]) else 1


if __name__ == "__main__":
    sys.exit(main())
