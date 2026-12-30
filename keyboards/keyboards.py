from aiogram.utils.keyboard import InlineKeyboardBuilder

from services.categories import NAMES

LEVELS = {"easy": "Лёгкая", "medium": "Средняя", "hard": "Сложная"}


def button(text, data):
    builder = InlineKeyboardBuilder()
    builder.button(text=text, callback_data=data)
    return builder.as_markup()


def start_keyboard():
    builder = InlineKeyboardBuilder()
    for key, name in LEVELS.items():
        builder.button(text=name, callback_data=key)
    return builder.adjust(1).as_markup()


def word_keyboard(game_id):
    return button("Получить слово", f"get_word:{game_id}")


def categories_keyboards(selected):
    builder = InlineKeyboardBuilder()
    for key, name in NAMES.items():
        builder.button(text=("✓ " if key in selected else "") + name,
                       callback_data=f"category:{key}")
    builder.button(text="Подтвердить", callback_data="confirm")
    return builder.adjust(2, 2, 2, 2, 2, 1).as_markup()
