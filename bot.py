import asyncio
import logging
import sqlite3
from asyncio import to_thread
from os import getenv

from aiogram import Bot, Dispatcher, F
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import Command, CommandObject
from aiogram.fsm.context import FSMContext
from aiogram.fsm.storage.memory import SimpleEventIsolation
from aiogram.types import CallbackQuery, ErrorEvent, Message

from keyboards.keyboards import LEVELS, button, categories_keyboards, start_keyboard, word_keyboard
from services.categories import NAMES
from services.create_game import active_game, cancel_game, claim_word, create_game, guess
from services.init_db import init_db

dp = Dispatcher(events_isolation=SimpleEventIsolation())
STALE = "Меню устарело или открыто другим игроком. Используйте /newgame."


@dp.message(Command("start", "newgame", "word", "cancel"))
async def commands(message: Message, command: CommandObject, state: FSMContext):
    if message.sender_chat or not message.from_user or message.from_user.is_bot:
        return await message.answer("Отправьте команду от своего имени.")
    chat = message.chat.id
    user = message.from_user.id
    if command.command == "word":
        if not command.args or not command.args.strip():
            return await message.answer("Напиши слово! Например, /word кот")
        return await message.answer(await to_thread(guess, chat, user, command.args))

    game = await to_thread(active_game, chat)
    if command.command == "cancel":
        if not game:
            return await message.answer("Нет активной игры.")
        admin = message.chat.type == "private"
        if game[1] != user and not admin:
            admins = await message.bot.get_chat_administrators(chat)
            admin = any(member.user.id == user for member in admins)
            if not admin:
                return await message.answer("Остановить игру может ведущий или администратор.")
        stopped = await to_thread(cancel_game, chat, game[0], user, admin)
        return await message.answer("Игра остановлена." if stopped else "Раунд уже сменился.")

    await state.clear()
    if game:
        return await message.answer("Уже есть активная игра. Ответы — /word слово",
                                    reply_markup=word_keyboard(game[0]))
    welcome = command.command == "start"
    menu = await message.answer(
        "Привет! Добро пожаловать в Крокодила!" if welcome else "Выберите сложность",
        reply_markup=button("Начать игру", "start_game") if welcome else start_keyboard(),
    )
    await state.set_data({"menu": menu.message_id, "step": "start" if welcome else "level"})


@dp.callback_query(F.data.regexp(r"^get_word:[1-9][0-9]{0,17}$"))
async def get_word(callback: CallbackQuery):
    if not isinstance(callback.message, Message):
        return await callback.answer(STALE)
    game_id = int(callback.data.split(":")[1])
    result = await to_thread(claim_word, callback.message.chat.id, game_id, callback.from_user.id)
    await callback.answer(result, show_alert=True)


@dp.callback_query()
async def configure(callback: CallbackQuery, state: FSMContext):
    message = callback.message
    data = await state.get_data()
    if not isinstance(message, Message) or data.get("menu") != message.message_id:
        return await callback.answer(STALE)

    action = callback.data or ""
    step = data.get("step")
    if step == "start" and action == "start_game":
        await message.edit_text("Выберите сложность", reply_markup=start_keyboard())
        await state.update_data(step="level")
    elif step == "level" and action in LEVELS:
        await message.edit_text(f"Сложность — {LEVELS[action]}. Выберите категории или оставьте все.",
                                reply_markup=categories_keyboards([]))
        await state.update_data(step="categories", difficulty=action, categories=[])
    elif step == "categories" and action in {f"category:{key}" for key in NAMES}:
        selected = set(data["categories"]) ^ {int(action.split(":")[1])}
        await message.edit_reply_markup(reply_markup=categories_keyboards(selected))
        await state.update_data(categories=sorted(selected))
    elif step == "categories" and action == "confirm":
        try:
            game_id = await to_thread(create_game, message.chat.id, data["categories"], data["difficulty"])
        except LookupError:
            return await callback.answer("Нет слов этой сложности. Выберите другую через /newgame.")
        await state.clear()
        if game_id is None:
            return await callback.answer("В чате уже есть игра. Используйте /newgame.")
        await message.edit_text("Я загадал слово! Кто покажет? Остальные угадывают через /word слово",
                                reply_markup=word_keyboard(game_id))
    else:
        return await callback.answer(STALE)
    await callback.answer()


@dp.error()
async def handle_error(event: ErrorEvent):
    error = event.exception
    if isinstance(error, TelegramAPIError):
        logging.warning("Ошибка Telegram (%s)", type(error).__name__)
    else:
        logging.exception("Ошибка обработки события")
    text = ("База временно недоступна. Повторите попытку." if isinstance(error, sqlite3.Error)
            else "Не удалось выполнить действие. Проверьте игру через /newgame.")
    try:
        if event.update.callback_query:
            await event.update.callback_query.answer(text, show_alert=True)
        elif event.update.message:
            await event.update.message.answer(text)
    except TelegramAPIError:
        logging.warning("Не удалось доставить уведомление об ошибке")
    return True


async def main():
    token = getenv("BOT_TOKEN", "").strip()
    if not token:
        raise SystemExit("Задайте переменную BOT_TOKEN")
    async with Bot(token=token) as bot:
        init_db()
        await dp.start_polling(bot, close_bot_session=False)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    asyncio.run(main())
