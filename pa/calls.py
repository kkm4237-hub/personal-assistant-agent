"""Find new call recordings in the (Google Drive-synced) folder and transcribe them locally with Whisper."""
from __future__ import annotations

import json
import os
import re
import time
from datetime import datetime
from pathlib import Path

from .config import DATA, TRANSCRIPTS, env

CALLS_STATE = DATA / "calls_state.json"  # kept apart from state.json so the mail run and call run never overwrite each other
LOCK = DATA / "calls.lock"
LOCK_STALE_SECONDS = 3600

AUDIO_EXT = {".m4a", ".mp3", ".wav", ".amr", ".3gp", ".ogg", ".aac", ".opus", ".mp4"}
SETTLE_SECONDS = 120  # a file this fresh may still be uploading; pick it up next run

# Samsung call recording names: "통화 녹음 홍길동_241120_143015.m4a", "Call recording John_241120_143015.m4a"
NAME_RE = re.compile(r"^(?:통화\s*녹음|Call recording)\s*(?P<who>.*?)_(?P<d>\d{6})_(?P<t>\d{6})")


def parse_name(stem: str) -> tuple[str, str]:
    """(contact, ISO time) from a Samsung file name, or ("", "") if the name has another format."""
    m = NAME_RE.match(stem)
    if not m:
        return "", ""
    when = datetime.strptime(m["d"] + m["t"], "%y%m%d%H%M%S").isoformat(timespec="minutes")
    return m["who"].strip(), when


def find_new(rec_dir: Path, state: dict) -> list[tuple[Path, str, str]]:
    """[(path, key, signature)] of recordings not yet transcribed.
    On the very first run, recordings older than CALLS_FIRST_DAYS are marked done without transcribing."""
    done: dict = state.setdefault("files", {})
    first = not state.get("initialized")
    cutoff = time.time() - float(env("CALLS_FIRST_DAYS", "3")) * 86400
    out = []
    for p in sorted(rec_dir.rglob("*")):
        if not p.is_file() or p.suffix.lower() not in AUDIO_EXT:
            continue
        st = p.stat()
        key = p.relative_to(rec_dir).as_posix()
        sig = f"{st.st_size}:{int(st.st_mtime)}"
        if done.get(key) == sig:
            continue
        if first and st.st_mtime < cutoff:
            done[key] = sig
            continue
        if time.time() - st.st_mtime < SETTLE_SECONDS:
            continue
        out.append((p, key, sig))
    state["initialized"] = True
    return out


_model = None


def _load_model():
    global _model
    if _model is None:
        from faster_whisper import WhisperModel  # heavy import, only when there is audio to transcribe
        _model = WhisperModel(env("WHISPER_MODEL", "small"), device="cpu", compute_type="int8")
    return _model


def transcribe(path: Path) -> tuple[str, float, str]:
    """(timestamped text, duration in seconds, detected language)."""
    lang = env("WHISPER_LANGUAGE") or None  # empty = auto-detect
    segments, info = _load_model().transcribe(str(path), language=lang, vad_filter=True, beam_size=5)
    lines = []
    for s in segments:
        m, sec = divmod(int(s.start), 60)
        lines.append(f"[{m:02d}:{sec:02d}] {s.text.strip()}")
    return "\n".join(lines), info.duration, info.language


def _load() -> dict:
    if CALLS_STATE.exists():
        return json.loads(CALLS_STATE.read_text(encoding="utf-8"))
    return {}


def _save(state: dict) -> None:
    DATA.mkdir(exist_ok=True)
    tmp = CALLS_STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(CALLS_STATE)


class Busy(RuntimeError):
    """Another run is still transcribing."""


def _lock():
    DATA.mkdir(exist_ok=True)
    try:
        fd = os.open(LOCK, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        if time.time() - LOCK.stat().st_mtime < LOCK_STALE_SECONDS:
            raise Busy("another run is transcribing")
        LOCK.unlink(missing_ok=True)  # left behind by a run that died
        fd = os.open(LOCK, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    os.write(fd, str(os.getpid()).encode())
    os.close(fd)


def process(rec_dir: str | None = None) -> list[dict]:
    """Transcribe new recordings; return every transcript whose to-dos have not been extracted yet."""
    rec_dir = rec_dir or env("RECORDINGS_DIR")
    if not rec_dir:
        return []
    root = Path(rec_dir)
    if not root.exists():
        raise FileNotFoundError(f"recordings folder not found: {root} (is Google Drive for desktop running?)")
    _lock()
    try:
        state = _load()
        state.setdefault("pending", [])
        TRANSCRIPTS.mkdir(parents=True, exist_ok=True)
        for path, key, sig in find_new(root, state):
            who, when = parse_name(path.stem)
            when = when or datetime.fromtimestamp(path.stat().st_mtime).isoformat(timespec="minutes")
            text, duration, lang = transcribe(path)
            safe_stem = re.sub(r"[^\w-]+", "_", path.stem)[:60]
            stamp = when[:16].replace(":", "").replace("-", "")
            out = TRANSCRIPTS / f"{stamp}_{safe_stem}.txt"
            header = (f"# Call recording\nfile: {key}\ncontact: {who or 'unknown'}\ntime: {when}\n"
                      f"length: {int(duration // 60)}m {int(duration % 60)}s\nlanguage: {lang}\n\n")
            out.write_text(header + text + "\n", encoding="utf-8")
            state["files"][key] = sig
            if text.strip():  # silent recording: nothing to extract
                state["pending"].append({"recording": key, "transcript": str(out), "contact": who,
                                         "time": when, "minutes": round(duration / 60, 1)})
            _save(state)  # save after each file so a crash never re-transcribes finished ones
        _save(state)
        return state["pending"]
    finally:
        LOCK.unlink(missing_ok=True)


def done(transcripts: list[str]) -> int:
    """Remove transcripts whose to-dos were pushed. Returns how many are still pending."""
    state = _load()
    names = {Path(t).name for t in transcripts}
    state["pending"] = [p for p in state.get("pending", []) if Path(p["transcript"]).name not in names]
    _save(state)
    return len(state["pending"])
