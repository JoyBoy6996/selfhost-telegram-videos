"""Save per-bot channel peers and verify access to a known media message."""

import argparse
import asyncio

from telethon import TelegramClient, events

from telegram_library.config import ConfigError, load_bot_settings
from telegram_library.pool import bot_sessions, start_verified_bot


async def channel_peer(client, channel_id: int, session_name: str):
    try:
        return await client.get_input_entity(channel_id)
    except ValueError:
        pass

    peer_ready = asyncio.get_running_loop().create_future()

    async def on_post(event):
        if event.chat_id == channel_id and not peer_ready.done():
            peer = await event.get_input_chat()
            if peer is not None and not peer_ready.done():
                peer_ready.set_result(peer)

    client.add_event_handler(on_post, events.NewMessage())
    try:
        print(f"{session_name}: publish a new post in the configured private channel.")
        return await asyncio.wait_for(peer_ready, timeout=120)
    finally:
        client.remove_event_handler(on_post)


async def main(message_id: int) -> None:
    settings = load_bot_settings()
    session_dir = settings.data_dir / "sessions"
    sessions = bot_sessions(settings, session_dir)
    session_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    for token, session in sessions:
        client = TelegramClient(
            str(session), settings.api_id, settings.api_hash,
            flood_sleep_threshold=0, request_retries=1,
        )
        try:
            await start_verified_bot(client, token)
            await channel_peer(client, settings.channel_id, session.name)
        finally:
            await client.disconnect()

        client = TelegramClient(str(session), settings.api_id, settings.api_hash,
                                receive_updates=False, flood_sleep_threshold=0, request_retries=1)
        try:
            await start_verified_bot(client, token)
            peer = await client.get_input_entity(settings.channel_id)
            message = await client.get_messages(peer, ids=message_id)
            if not message or not message.file:
                raise RuntimeError(f"{session.name}: media message {message_id} is unavailable.")
            print(f"{session.name}: verified media message {message_id}.")
        finally:
            await client.disconnect()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("message_id", type=int)
    args = parser.parse_args()
    if args.message_id <= 0:
        parser.error("message_id must be positive")
    try:
        asyncio.run(main(args.message_id))
    except (ConfigError, ValueError, RuntimeError, TimeoutError) as exc:
        parser.exit(1, f"Provisioning failed: {exc or type(exc).__name__}\n")
