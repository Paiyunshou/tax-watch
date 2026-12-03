#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""日报前先把抓取端（GitHub Actions）当场跑一遍，保证数据是当天的。

背景：Actions 的 schedule 触发器经常晚 3-8 小时（GitHub 官方就是这样），
Heremes 容器 08:30 合成日报时，Actions 可能还停在昨天下午那次运行上，
表现就是「推送的政策滞后一天」。这里在合成日报前 workflow_dispatch 一次，
等它跑完再拉 outbox，数据必然是刚刚抓的。

用法：
    python3 trigger_fetch.py            # 触发并等待（最多等 MAX_WAIT 秒）
    python3 trigger_fetch.py --no-wait  # 只触发不等
退出码始终 0（拉取失败不影响后面的日报，顶多沿用旧 outbox）。
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from datetime import datetime, timezone

import requests

API = "https://api.github.com"
WORKFLOW = "tax-watch.yml"
REPO = os.environ.get("GITHUB_REPO", "Paiyunshou/tax-watch").strip()
MAX_WAIT = int(os.environ.get("TRIGGER_MAX_WAIT", "360"))


def headers() -> dict:
    h = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if token:
        h["Authorization"] = f"Bearer {token}"
    return h


def log(msg: str) -> None:
    print(f"[trigger]{datetime.now().strftime('%H:%M:%S')} {msg}", flush=True)


def latest_run(branch: str = "main") -> dict | None:
    r = requests.get(f"{API}/repos/{REPO}/actions/workflows/{WORKFLOW}/runs",
                     headers=headers(), params={"per_page": 5, "branch": branch}, timeout=20)
    r.raise_for_status()
    runs = r.json().get("workflow_runs") or []
    return runs[0] if runs else None


def dispatch() -> None:
    r = requests.post(f"{API}/repos/{REPO}/actions/workflows/{WORKFLOW}/dispatches",
                      headers=headers(), json={"ref": "main"}, timeout=20)
    if r.status_code not in (201, 204):
        raise RuntimeError(f"dispatch HTTP {r.status_code}: {r.text[:200]}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-wait", action="store_true")
    args = ap.parse_args()

    try:
        before = latest_run()
        before_id = (before or {}).get("id")
        dispatch()
        log(f"已触发 {REPO} 抓取")
    except Exception as exc:  # noqa: BLE001
        log(f"触发失败（继续用现有 outbox）：{exc}")
        return 0

    if args.no_wait:
        return 0

    deadline = time.time() + MAX_WAIT
    while time.time() < deadline:
        time.sleep(20)
        try:
            run = latest_run()
        except Exception as exc:  # noqa: BLE001
            log(f"查状态失败：{exc}")
            continue
        if not run or run.get("id") == before_id:
            continue
        if run.get("status") == "completed":
            log(f"抓取完成 run#{run.get('run_number')} {run.get('conclusion')}")
            return 0
        log(f"抓取中 run#{run.get('run_number')} {run.get('status')}")
    log("等待超时，直接用当前 outbox")
    return 0


if __name__ == "__main__":
    sys.exit(main())
