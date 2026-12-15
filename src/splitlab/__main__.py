"""Local SplitLab launcher. Import the app only after loading the environment."""

import argparse
import asyncio
import os
import secrets
from contextlib import asynccontextmanager

import uvicorn
from dotenv import load_dotenv


def configure(telegram=False):
    load_dotenv(".env", override=False, interpolate=False)
    env = os.getenv("SPLITLAB_ENV", "development").strip().lower()
    secret = os.getenv("AUTH_JWT_SECRET", "").strip()
    if not secret and env == "development" and not telegram:
        os.environ["AUTH_JWT_SECRET"] = secrets.token_urlsafe(48)
        print("Local session key generated. Sign in again after restart.", flush=True)
    elif len(secret) < 32:
        raise SystemExit("Set AUTH_JWT_SECRET to at least 32 characters in .env")


def main():
    parser = argparse.ArgumentParser(description="Run SplitLab on 127.0.0.1")
    parser.add_argument("--telegram", action="store_true", help="Also run the Telegram Mini App bot")
    parser.add_argument("--container", action="store_true", help="Bind container port; publish to loopback only")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535")
    configure(args.telegram)
    try:
        from splitlab.api import app
    except (ValueError, RuntimeError) as exc:
        raise SystemExit(f"Invalid startup configuration: {exc}") from None

    if args.telegram:
        from splitlab.telegram_bot import create_bot

        from splitlab.telegram_delivery import Subscriptions

        subscriptions = Subscriptions()
        bot, dispatcher = create_bot(require_webapp=True, subscriptions=subscriptions)
        web_lifespan = app.router.lifespan_context

        @asynccontextmanager
        async def lifespan(application):
            async with bot.session, web_lifespan(application) as state:
                from aiogram.exceptions import TelegramAPIError

                try:
                    info = await bot.get_webhook_info()
                    if info.url:
                        raise SystemExit("Telegram webhook already configured. Use a separate polling bot.")
                    await bot.get_me()
                except TelegramAPIError:
                    raise RuntimeError("Telegram unavailable. Check the bot token and network.") from None
                async with asyncio.TaskGroup() as group:
                    notifications = group.create_task(subscriptions.run(bot))
                    polling = group.create_task(dispatcher.start_polling(
                        bot, handle_signals=False, close_bot_session=False
                    ))
                    try:
                        yield state
                    finally:
                        notifications.cancel()
                        polling.cancel()

        app.router.lifespan_context = lifespan

    uvicorn.run(app, host="0.0.0.0" if args.container else "127.0.0.1", port=args.port)


if __name__ == "__main__":
    main()
