#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import asyncio
import json
import os
import re
from pathlib import Path
from typing import Optional, Tuple

from telethon import TelegramClient, events
from telethon.tl.types import DocumentAttributeFilename


DOWNLOAD_DIR = os.getenv("DOWNLOAD_DIR", "downloads")
BOT_TOKEN = os.getenv("BOT_TOKEN")
API_ID = int(os.getenv("API_ID", "0") or "0")
API_HASH = os.getenv("API_HASH", "")
MIN_SIZE_BYTES = int(os.getenv("MIN_SIZE_BYTES", "0"))
MAX_CONCURRENT_DOWNLOADS = int(os.getenv("MAX_CONCURRENT_DOWNLOADS", "1"))
RECONNECT_MIN_SECONDS = int(os.getenv("RECONNECT_MIN_SECONDS", "3"))
RECONNECT_MAX_SECONDS = int(os.getenv("RECONNECT_MAX_SECONDS", "60"))
STATE_FILE = "state.json"
SESSION_NAME = os.getenv("SESSION_NAME", "tg_bot_session")


def sanitize_filename(name: str) -> str:
    name = (name or "").strip()
    name = re.sub(r"[\\/:*?\"<>|]+", "_", name)
    return name[:180] if len(name) > 180 else name


def load_state(path: Path) -> dict:
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return {}
    return {}


def save_state(path: Path, state: dict) -> None:
    path.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")


def env_proxy() -> Optional[Tuple]:
    """SOCKS5 proxy from env for Telethon."""
    host = os.getenv("TG_PROXY_HOST")
    port = os.getenv("TG_PROXY_PORT")
    if not host or not port:
        return None

    port_i = int(port)
    user = os.getenv("TG_PROXY_USER") or None
    pwd = os.getenv("TG_PROXY_PASS") or None
    if user is not None and pwd is not None:
        return ("socks5", host, port_i, True, user, pwd)
    return ("socks5", host, port_i)


def guess_filename(msg) -> Optional[str]:
    doc = getattr(msg, "document", None)
    if doc:
        for attr in getattr(doc, "attributes", []) or []:
            if isinstance(attr, DocumentAttributeFilename):
                return sanitize_filename(attr.file_name)
    if getattr(msg, "video", None):
        return f"tg_video_{msg.id}.mp4"
    return None


def is_video(msg) -> bool:
    if getattr(msg, "video", None):
        return True
    doc = getattr(msg, "document", None)
    if doc:
        mime = getattr(doc, "mime_type", "") or ""
        return mime.startswith("video/")
    return False


def media_size(msg) -> int:
    doc = getattr(msg, "document", None)
    if doc and getattr(doc, "size", None):
        return int(doc.size)
    vid = getattr(msg, "video", None)
    if vid and getattr(vid, "size", None):
        return int(vid.size)
    return 0


async def async_main() -> None:
    if not BOT_TOKEN:
        raise SystemExit("请设置环境变量 BOT_TOKEN")
    if not API_ID or not API_HASH:
        raise SystemExit("请设置环境变量 API_ID / API_HASH（Telethon 需要，用于下载大文件）")

    dl_root = Path(DOWNLOAD_DIR)
    dl_root.mkdir(parents=True, exist_ok=True)

    proxy = env_proxy()
    if proxy:
        print(f"[INFO] Using SOCKS5 proxy: {proxy[1]}:{proxy[2]}")
    else:
        print("[WARN] No proxy configured. In China mainland this usually won't work.")

    state_path = Path(__file__).with_name(STATE_FILE)
    state = load_state(state_path)
    done = state.get("done", {})
    if not isinstance(done, dict):
        done = {}

    sem = asyncio.Semaphore(max(1, MAX_CONCURRENT_DOWNLOADS))

    async def handler(event):
        nonlocal done
        msg = event.message
        if not msg or not is_video(msg):
            return

        size = media_size(msg)
        if MIN_SIZE_BYTES and size and size < MIN_SIZE_BYTES:
            return

        chat_id = getattr(event, "chat_id", None)
        key = f"{chat_id}:{msg.id}"
        if done.get(key):
            return

        fname = guess_filename(msg) or f"tg_video_{msg.id}.mp4"
        fname = sanitize_filename(fname)
        chat_dir = dl_root / f"chat_{chat_id}"
        chat_dir.mkdir(parents=True, exist_ok=True)
        target = chat_dir / f"{msg.id}_{fname}"

        try:
            await event.respond(f"开始下载：{fname}")
        except Exception:
            pass

        try:
            async with sem:
                out = await msg.download_media(file=str(target))
        except Exception as e:
            try:
                await event.respond(f"下载失败：{e}")
            except Exception:
                pass
            return

        done[key] = True
        state["done"] = done
        save_state(state_path, state)

        size_mb = (size / 1024 / 1024) if size else 0
        try:
            if out:
                if size_mb:
                    await event.respond(f"下载完成：{fname}（{size_mb:.2f} MB）")
                else:
                    await event.respond(f"下载完成：{fname}")
            else:
                await event.respond("下载完成，但返回路径为空（请检查下载目录权限）")
        except Exception:
            pass

    # 连接经常会因为网络/代理问题被断开：这里显式做自动重连，避免“卡住不动”
    delay = max(1, RECONNECT_MIN_SECONDS)
    while True:
        client = TelegramClient(SESSION_NAME, API_ID, API_HASH, proxy=proxy)
        client.add_event_handler(handler, events.NewMessage(incoming=True))
        try:
            await client.start(bot_token=BOT_TOKEN)
            me = await client.get_me()
            print(f"[OK] Logged in as bot: @{me.username or me.first_name}")
            print("[INFO] Watching incoming messages... (Ctrl+C to stop)")
            delay = max(1, RECONNECT_MIN_SECONDS)  # 连接成功后重置退避
            await client.run_until_disconnected()
            print("[WARN] Disconnected. Will reconnect...")
        except asyncio.CancelledError:
            raise
        except Exception as e:
            print(f"[WARN] Connection error: {e} (retry in {delay}s)")
        finally:
            try:
                await client.disconnect()
            except Exception:
                pass

        await asyncio.sleep(delay)
        delay = min(max(1, delay * 2), max(1, RECONNECT_MAX_SECONDS))


def main() -> None:
    print("[INFO] Bot started. Watching incoming messages (MTProto)...")
    asyncio.run(async_main())


if __name__ == "__main__":
    main()
