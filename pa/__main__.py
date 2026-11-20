"""개인비서 명령줄.

  python -m pa setup-notion <노션 페이지 URL>   할일 데이터베이스 만들기 (한 번만)
  python -m pa check                           설정 확인
  python -m pa collect                         Canvas 동기화 + 메일 검색 기준 시각 → JSON
  python -m pa calls                           새 통화 녹음 전사 → 할일 안 뽑은 전사본 목록 JSON
  python -m pa calls-done <전사본...>           할일을 다 뽑은 전사본을 목록에서 빼기
  python -m pa push <tasks.json>               Claude가 뽑은 할일을 Notion에 넣기
  python -m pa mark-run                        이번 실행 시각 기록 (다음 메일 검색 기준)
"""
from __future__ import annotations

import json
import re
import shutil
import sys
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from . import calls, canvas
from .config import INBOX, TZ, env, load_state, save_state, set_env_value  # noqa: F401
from .notion import Notion, NotionError, canonical_source

DUE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}(T\d{2}:\d{2}(:\d{2})?([+-]\d{2}:\d{2}|Z)?)?$")


def out(obj) -> None:
    print(json.dumps(obj, ensure_ascii=False, indent=2))


def now() -> datetime:
    return datetime.now(ZoneInfo(TZ))


def cmd_setup_notion(args: list[str]) -> int:
    if not args:
        print("사용법: python -m pa setup-notion <노션 페이지 URL>")
        return 2
    n = Notion(db_id="")
    if env("NOTION_DB_ID"):
        print(f"이미 NOTION_DB_ID가 있음: {env('NOTION_DB_ID')} (새로 만들려면 .env에서 지우고 다시 실행)")
        return 1
    db = n.create_db(args[0])
    set_env_value("NOTION_DB_ID", db)
    print(f"할일 데이터베이스를 만들었고 .env에 적었음: {db}")
    return 0


def cmd_check(_: list[str]) -> int:
    status, ok = {}, True
    try:
        n = Notion()
        if not n.db_id:
            status["notion"] = "NOTION_DB_ID 없음 → python -m pa setup-notion <페이지 URL>"
            ok = False
        else:
            missing = n.check_db()
            status["notion"] = "OK" if not missing else f"속성 없음: {missing}"
            ok = ok and not missing
    except NotionError as e:
        status["notion"] = str(e)
        ok = False
    status["canvas"] = "OK" if env("CANVAS_ICS_URL") else "CANVAS_ICS_URL 없음 (Canvas 건너뜀)"
    rec = env("RECORDINGS_DIR")
    status["recordings"] = ("OK" if Path(rec).exists() else f"폴더 없음: {rec}") if rec else "RECORDINGS_DIR 없음 (통화 건너뜀)"
    status["last_run"] = load_state().get("last_run")
    status["ready"] = ok
    out(status)
    return 0 if ok else 1


def cmd_collect(_: list[str]) -> int:
    """메일 실행용: Canvas 동기화 + 메일 검색 기준 시각. 통화는 `calls`가 따로 맡는다."""
    state = load_state()
    result = {
        "now": now().isoformat(timespec="minutes"),
        "emails_since": state.get("last_run") or (now() - timedelta(days=1)).isoformat(timespec="minutes"),
    }
    try:
        result["canvas"] = canvas.sync(Notion()) if env("CANVAS_ICS_URL") else "건너뜀"
    except Exception as e:  # Canvas가 실패해도 메일은 진행
        result["canvas"] = f"오류: {e}"
    out(result)
    return 0


def cmd_calls(_: list[str]) -> int:
    """통화 실행용: 새 녹음 전사 → 할일을 아직 안 뽑은 전사본 목록."""
    try:
        pending = calls.process()
    except calls.Busy as e:
        out({"pending": [], "busy": str(e)})
        return 0
    except FileNotFoundError as e:
        out({"pending": [], "error": str(e)})
        return 1
    out({"pending": pending})
    return 0


def cmd_calls_done(args: list[str]) -> int:
    if not args:
        print("사용법: python -m pa calls-done <전사본 경로> [...]")
        return 2
    print(f"남은 전사본: {calls.done(args)}")
    return 0


def validate(task: dict) -> str | None:
    for f in ("title", "source", "source_id"):
        if not str(task.get(f, "")).strip():
            return f"{f} 없음"
    if canonical_source(task["source"]) is None:
        return f"unknown source {task['source']!r} (use call / gmail / outlook / canvas)"
    if task.get("due") and not DUE_RE.match(task["due"]):
        return f"마감 형식 오류: {task['due']}"
    return None


def cmd_push(args: list[str]) -> int:
    if not args:
        print("사용법: python -m pa push <tasks.json>")
        return 2
    path = Path(args[0])
    tasks = json.loads(path.read_text(encoding="utf-8-sig"))  # tolerate a BOM from PowerShell-written files
    if isinstance(tasks, dict):
        tasks = tasks.get("tasks", [])
    n = Notion()
    counts = {"created": 0, "skipped": 0, "invalid": []}
    for t in tasks:
        err = validate(t)
        if err:
            counts["invalid"].append({"task": t.get("title"), "error": err})
            continue
        counts[n.upsert(t)] += 1
    done = INBOX / "done"
    done.mkdir(parents=True, exist_ok=True)
    if path.resolve().parent == INBOX.resolve():
        shutil.move(str(path), done / path.name)
    out(counts)
    return 0 if not counts["invalid"] else 1


def cmd_mark_run(_: list[str]) -> int:
    state = load_state()
    state["last_run"] = now().isoformat(timespec="minutes")
    save_state(state)
    print(state["last_run"])
    return 0


COMMANDS = {
    "setup-notion": cmd_setup_notion,
    "check": cmd_check,
    "collect": cmd_collect,
    "calls": cmd_calls,
    "calls-done": cmd_calls_done,
    "push": cmd_push,
    "mark-run": cmd_mark_run,
}


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    if len(sys.argv) < 2 or sys.argv[1] not in COMMANDS:
        print(__doc__)
        return 2
    try:
        return COMMANDS[sys.argv[1]](sys.argv[2:])
    except NotionError as e:
        print(f"Notion 오류: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
