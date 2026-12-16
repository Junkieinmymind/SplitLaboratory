"""Keep the HTTP service independent of Telegram transport availability."""

import asyncio
import logging

from aiogram.exceptions import (
    TelegramAPIError,
    TelegramNetworkError,
    TelegramRetryAfter,
    TelegramServerError,
)

logger = logging.getLogger(__name__)


async def run_bot(bot, dispatcher, subscriptions, *, sleep=asyncio.sleep):
    delay = 5
    while True:
        try:
            async with asyncio.timeout(15):
                webhook = await bot.get_webhook_info()
                if webhook.url:
                    logger.error("Polling disabled: existing webhook. API remains available.")
                    return
                await bot.get_me()
            logger.info("Telegram reachable, starting polling")
            notifications = asyncio.create_task(subscriptions.run(bot))
            try:
                await dispatcher.start_polling(
                    bot, handle_signals=False, close_bot_session=False
                )
            finally:
                notifications.cancel()
                await asyncio.gather(notifications, return_exceptions=True)
            logger.warning("Polling stopped. API remains available.")
            return
        except TelegramRetryAfter as exc:
            wait = max(delay, exc.retry_after)
        except (TelegramNetworkError, TelegramServerError, OSError, TimeoutError):
            wait = delay
        except TelegramAPIError as exc:
            logger.error("Polling disabled (%s). Check Telegram configuration.", type(exc).__name__)
            return
        except Exception as exc:
            logger.error("Telegram worker stopped (%s). API remains available.", type(exc).__name__)
            return
        logger.warning("Telegram unavailable. Retrying in %s seconds.", wait)
        await sleep(wait)
        delay = min(delay * 2, 60)
