from aiogram.types import ReplyKeyboardMarkup, KeyboardButton, InlineKeyboardMarkup, InlineKeyboardButton


def get_main_keyboard() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [
                KeyboardButton(text="➕ Добавить расход"),
                KeyboardButton(text="❌ Отменить последний")
            ],
            [
                KeyboardButton(text="📊 Траты за сегодня"),
                KeyboardButton(text="📅 Траты за месяц")
            ]
        ],
        resize_keyboard=True,
        persistent=True
    )


def get_categories_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="🍔 Еда", callback_data="category:🍔 Еда"),
                InlineKeyboardButton(text="🚌 Транспорт", callback_data="category:🚌 Транспорт")
            ],
            [
                InlineKeyboardButton(text="🏠 Жилье", callback_data="category:🏠 Жилье"),
                InlineKeyboardButton(text="🎉 Развлечения", callback_data="category:🎉 Развлечения")
            ],
            [
                InlineKeyboardButton(text="📦 Другое", callback_data="category:📦 Другое")
            ],
            [
                InlineKeyboardButton(text="❌ Отменить ввод", callback_data="cancel_action")
            ]
        ]
    )
