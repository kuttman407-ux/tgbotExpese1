import re
from decimal import Decimal
from aiogram import Router, F
from aiogram.filters import CommandStart, StateFilter
from aiogram.types import Message, CallbackQuery
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import default_state
from config import load_config
from states import AddExpenseSG
from keyboards import (
    get_main_keyboard,
    get_categories_keyboard
)
from database import (
    add_expense,
    get_today_expenses,
    get_month_expenses,
    delete_last_expense
)

router = Router()
router.message.filter(F.chat.type == "private")
router.callback_query.filter(F.message.chat.type == "private")
config = load_config()

MENU_BUTTONS = [
    "➕ Добавить расход",
    "📊 Траты за сегодня",
    "📅 Траты за месяц",
    "❌ Отменить последний"
]

def parse_amounts_from_text(text: str):
    """Суммы в тыйынах; допустимы только сомы и KGS."""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    valid_amounts, skipped_count = [], 0
    pattern = r"^(-?[0-9]+(?:[.,][0-9]{1,2})?)\s*(?:сом|kgs)?$"
    for line in lines:
        match = re.fullmatch(pattern, line, re.IGNORECASE)
        if not match:
            skipped_count += 1
            continue
        value = Decimal(match.group(1).replace(',', '.'))
        if Decimal('0.01') <= value <= Decimal('1000000000'):
            valid_amounts.append(int(value * 100))
        else:
            skipped_count += 1
    return valid_amounts, skipped_count


def format_amount(amount: int) -> str:
    return f"{amount // 100}.{amount % 100:02d}"


@router.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext):
    await state.clear()
    await message.answer(
        f"Привет, {message.from_user.first_name}! 👋\n\n"
        "Я бот для удобного учёта твоих личных расходов.\n"
        "Воспользуйся кнопками меню ниже или просто отправь сумму расхода в чат.",
        reply_markup=get_main_keyboard()
    )

@router.message(F.text == "➕ Добавить расход")
async def start_add_expense(message: Message, state: FSMContext):
    await state.clear()
    await state.set_state(AddExpenseSG.waiting_for_amount)
    await message.answer(
        "Введите сумму расхода (можно несколько сумм с новой строки):",
        reply_markup=get_main_keyboard()
    )

@router.message(F.text == "📊 Траты за сегодня")
async def show_today_expenses(message: Message, state: FSMContext):
    await state.clear()
    total, categories = await get_today_expenses(config.db_name, message.from_user.id)
    if not total or total == 0:
        await message.answer("За сегодняшний день расходов пока нет! 🎉", reply_markup=get_main_keyboard())
        return
    text = f"📊 *Ваши расходы за сегодня:* {format_amount(total)}\n\nРазбивка по категориям:\n"
    for cat, sum_amt in categories:
        text += f"• {cat}: {format_amount(sum_amt)}\n"
    await message.answer(text, parse_mode="Markdown", reply_markup=get_main_keyboard())

@router.message(F.text == "📅 Траты за месяц")
async def show_month_expenses(message: Message, state: FSMContext):
    await state.clear()
    total, categories = await get_month_expenses(config.db_name, message.from_user.id)
    if not total or total == 0:
        await message.answer("За этот месяц расходов пока нет! 🎉", reply_markup=get_main_keyboard())
        return
    text = f"📅 *Ваши расходы за текущий месяц:* {format_amount(total)}\n\nРазбивка по категориям:\n"
    for cat, sum_amt in categories:
        text += f"• {cat}: {format_amount(sum_amt)}\n"
    await message.answer(text, parse_mode="Markdown", reply_markup=get_main_keyboard())

# --- Прямое удаление последнего расхода по кнопке меню ---
@router.message(F.text == "❌ Отменить последний")
async def cancel_last_expense(message: Message, state: FSMContext):
    await state.clear()
    success = await delete_last_expense(config.db_name, message.from_user.id)
    if success:
        await message.answer("🗑 Последний внесенный расход успешно удалён!", reply_markup=get_main_keyboard())
    else:
        await message.answer("У вас нет сохранённых расходов для удаления.", reply_markup=get_main_keyboard())

# --- Защита от отправки стикеров / фото / голосовых вместо текста ---
@router.message(AddExpenseSG.waiting_for_amount, ~F.text)
async def invalid_content_type(message: Message):
    await message.answer(
        "⚠️ *Некорректный тип данных!*\n"
        "Пожалуйста, отправьте сумму расхода текстом (числом), а не медиафайлом.",
        parse_mode="Markdown"
    )

# --- Обработка ввода суммы в FSM ---
@router.message(AddExpenseSG.waiting_for_amount)
async def process_amount(message: Message, state: FSMContext):
    if message.text in MENU_BUTTONS or message.text.startswith("/"):
        if message.text == "📊 Траты за сегодня":
            return await show_today_expenses(message, state)
        elif message.text == "📅 Траты за месяц":
            return await show_month_expenses(message, state)
        elif message.text == "❌ Отменить последний":
            return await cancel_last_expense(message, state)
        elif message.text == "➕ Добавить расход":
            return await start_add_expense(message, state)

    valid_amounts, skipped_count = parse_amounts_from_text(message.text)
    if not valid_amounts:
        await message.answer(
            "⚠️ *Ошибка ввода!*\n"
            "Введите число от 0.01 до 1 000 000 000 сом (не более 2 знаков после запятой; например: `150` или `17 сом`).\n"
            "Если указываете несколько значений, вводите их с новой строки.",
            parse_mode="Markdown"
        )
        return

    warning_text = f"\n\n⚠️ *Пропущено нераспознанных или неверных строк:* {skipped_count}" if skipped_count > 0 else ""
    
    if len(valid_amounts) == 1:
        await state.update_data(amount=valid_amounts[0], queue=[], saved=[])
        await state.set_state(AddExpenseSG.waiting_for_category)
        msg = await message.answer(
            f"💰 Сумма: *{format_amount(valid_amounts[0])}*\nВыберите категорию расхода:{warning_text}",
            reply_markup=get_categories_keyboard(),
            parse_mode="Markdown"
        )
        await state.update_data(active_msg_id=msg.message_id)
    else:
        first_amount = valid_amounts[0]
        remaining = valid_amounts[1:]
        await state.set_state(AddExpenseSG.waiting_for_category)
        await state.update_data(amount=first_amount, queue=remaining, saved=[])
        msg = await message.answer(
            f"📝 Найдено трат: *{len(valid_amounts)}*\n\n"
            f"💰 Трата 1 из {len(valid_amounts)}: *{format_amount(first_amount)}*\nВыберите категорию:{warning_text}",
            reply_markup=get_categories_keyboard(),
            parse_mode="Markdown"
        )
        await state.update_data(active_msg_id=msg.message_id)

# --- Прямой / Экспресс-ввод ---
@router.message(StateFilter(default_state), F.text)
async def direct_or_multiline_amount(message: Message, state: FSMContext):
    if message.text.startswith("/") or message.text in MENU_BUTTONS:
        return
    valid_amounts, skipped_count = parse_amounts_from_text(message.text)
    if not valid_amounts:
        await message.answer(
            "Не удалось распознать сумму.\n"
            "Отправьте положительное число (например: `250` или `17 сом`) или выберите действие в меню ниже 👇",
            reply_markup=get_main_keyboard(),
            parse_mode="Markdown"
        )
        return
    warning_text = f"\n\n⚠️ *Пропущено нераспознанных или неверных строк:* {skipped_count}" if skipped_count > 0 else ""
    
    if len(valid_amounts) == 1:
        await state.set_state(AddExpenseSG.waiting_for_category)
        await state.update_data(amount=valid_amounts[0], queue=[], saved=[])
        msg = await message.answer(
            f"💰 Сумма: *{format_amount(valid_amounts[0])}*\nВыберите категорию:{warning_text}",
            reply_markup=get_categories_keyboard(),
            parse_mode="Markdown"
        )
        await state.update_data(active_msg_id=msg.message_id)
    else:
        first_amount = valid_amounts[0]
        remaining = valid_amounts[1:]
        await state.set_state(AddExpenseSG.waiting_for_category)
        await state.update_data(amount=first_amount, queue=remaining, saved=[])
        msg = await message.answer(
            f"📝 Найдено трат: *{len(valid_amounts)}*\n\n"
            f"💰 Трата 1 из {len(valid_amounts)}: *{format_amount(first_amount)}*\nВыберите категорию:{warning_text}",
            reply_markup=get_categories_keyboard(),
            parse_mode="Markdown"
        )
        await state.update_data(active_msg_id=msg.message_id)

# --- Обработка выбора Inline-категории ---
@router.callback_query(AddExpenseSG.waiting_for_category, F.data.startswith("category:"))
async def process_category(callback: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    active_msg_id = data.get("active_msg_id")
    
    # Проверка защиты от нажатий из устаревших/чужих сообщений
    if not active_msg_id or callback.message.message_id != active_msg_id:
        await callback.answer("⚠️ Это устаревшая кнопка.", show_alert=True)
        return

    category = callback.data.split(":", 1)[1]
    amount = data.get("amount")
    queue = data.get("queue", [])
    
    # Проверка на случай перезапуска бота (если FSM сбросилась)
    if amount is None:
        await state.clear()
        await callback.message.edit_text("⚠️ Ошибка контекста сессии. Ввод отменён.")
        await callback.answer()
        return

    # Сначала проверяем результат записи; при ошибке можно повторить ввод.
    if not await add_expense(config.db_name, callback.from_user.id, amount, category):
        await callback.answer("Не удалось сохранить расход. Повторите выбор.", show_alert=True)
        return
    saved = data.get("saved", []) + [amount]
    await state.update_data(active_msg_id=None, saved=saved)
    await callback.message.edit_reply_markup(reply_markup=None)
    
    if queue:
        next_amount = queue.pop(0)
        await state.update_data(amount=next_amount, queue=queue)
        msg = await callback.message.answer(
            f"✅ Записано: *{format_amount(amount)}* ({category})\n\n"
            f"💰 Следующая трата: *{format_amount(next_amount)}*\nВыберите категорию:",
            reply_markup=get_categories_keyboard(),
            parse_mode="Markdown"
        )
        await state.update_data(active_msg_id=msg.message_id)
    else:
        await state.clear()
        await callback.message.answer(
            f"✅ *Расход успешно записан!*\n\n"
            f"💵 Сумма: {format_amount(amount)}\n"
            f"🏷 Категория: {category}\n"
            f"Всего сохранено в пакете: {len(saved)}; "
            f"сумма: {format_amount(sum(saved))} сом.",
            parse_mode="Markdown"
        )
    await callback.answer()

@router.callback_query(AddExpenseSG.waiting_for_category, F.data == "cancel_action")
async def cancel_inline_action(callback: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    if callback.message.message_id != data.get("active_msg_id"):
        await callback.answer("Это устаревшая кнопка.", show_alert=True)
        return
    saved = data.get("saved", [])
    pending = [data["amount"]] + data.get("queue", [])
    await state.clear()
    saved_text = ", ".join(map(format_amount, saved)) or "нет"
    pending_text = ", ".join(map(format_amount, pending))
    await callback.message.edit_text(
        f"❌ Ввод расхода отменён.\nСохранены (сом): {saved_text}.\n"
        f"Не сохранены (сом): {pending_text}."
    )
    await callback.answer()


@router.callback_query(F.data.startswith("category:") | (F.data == "cancel_action"))
async def stale_callback(callback: CallbackQuery):
    await callback.answer("Ввод уже завершён или отменён.", show_alert=True)
