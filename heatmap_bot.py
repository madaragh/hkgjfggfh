"""
🗺️ LIQUIDATION HEATMAP BOT
Telegram бот для продажи доступа к картам ликвидаций

Команды пользователей:
    /start - Приветствие
    /map <SYMBOL> - Получить карту (например: /map ETHUSDT)
    /subscribe - Информация о подписке
    /status - Статус подписки

Админ команды:
    /adduser <user_id> <days> - Добавить пользователя
    /removeuser <user_id> - Удалить пользователя  
    /users - Список пользователей
    /broadcast <message> - Рассылка всем

Автор: Trading Bot V25
"""

import asyncio
import logging
import json
import os
from datetime import datetime, timedelta
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application, 
    CommandHandler, 
    CallbackQueryHandler,
    ContextTypes,
    MessageHandler,
    filters
)

# === КОНФИГУРАЦИЯ ===
TELEGRAM_TOKEN = '7889426918:AAFMgINMbqUUQURq9Gm8B3SonFwikBve4jc'
ADMIN_CHAT_ID = 5962765968  # Твой ID

# Файл для хранения подписчиков
SUBSCRIBERS_FILE = 'heatmap_subscribers.json'

# Цены подписки (для информации)
SUBSCRIPTION_PRICES = {
    '7_days': {'price': 10, 'days': 7, 'label': '7 дней'},
    '30_days': {'price': 30, 'days': 30, 'label': '30 дней'},
    '90_days': {'price': 70, 'days': 90, 'label': '90 дней'},
    'lifetime': {'price': 150, 'days': 36500, 'label': 'Навсегда'},
}

# Настройка логирования
logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)
logger = logging.getLogger(__name__)

# === БАЗА ДАННЫХ ПОДПИСЧИКОВ ===

def load_subscribers() -> dict:
    """Загрузить список подписчиков"""
    if os.path.exists(SUBSCRIBERS_FILE):
        try:
            with open(SUBSCRIBERS_FILE, 'r') as f:
                return json.load(f)
        except:
            return {}
    return {}

def save_subscribers(subscribers: dict):
    """Сохранить список подписчиков"""
    with open(SUBSCRIBERS_FILE, 'w') as f:
        json.dump(subscribers, f, indent=2, default=str)

def is_subscribed(user_id: int) -> bool:
    """Проверить, есть ли у пользователя активная подписка"""
    subscribers = load_subscribers()
    user_str = str(user_id)
    
    if user_str not in subscribers:
        return False
    
    expiry = subscribers[user_str].get('expiry')
    if expiry:
        expiry_date = datetime.fromisoformat(expiry)
        return datetime.now() < expiry_date
    
    return False

def get_subscription_info(user_id: int) -> dict:
    """Получить информацию о подписке"""
    subscribers = load_subscribers()
    return subscribers.get(str(user_id), {})

def add_subscriber(user_id: int, days: int, username: str = None):
    """Добавить подписчика"""
    subscribers = load_subscribers()
    user_str = str(user_id)
    
    # Если уже есть подписка - продлеваем
    current_expiry = datetime.now()
    if user_str in subscribers:
        old_expiry = subscribers[user_str].get('expiry')
        if old_expiry:
            old_date = datetime.fromisoformat(old_expiry)
            if old_date > current_expiry:
                current_expiry = old_date
    
    new_expiry = current_expiry + timedelta(days=days)
    
    subscribers[user_str] = {
        'user_id': user_id,
        'username': username,
        'expiry': new_expiry.isoformat(),
        'added': datetime.now().isoformat(),
        'days_added': days
    }
    
    save_subscribers(subscribers)
    return new_expiry

def remove_subscriber(user_id: int) -> bool:
    """Удалить подписчика"""
    subscribers = load_subscribers()
    user_str = str(user_id)
    
    if user_str in subscribers:
        del subscribers[user_str]
        save_subscribers(subscribers)
        return True
    return False

# === ГЕНЕРАЦИЯ КАРТ ===

async def generate_heatmap(symbol: str):
    """Генерация карты ликвидаций"""
    try:
        # Импортируем наш генератор карт
        from telegram_heatmap_chart import get_ultimate_heatmap_for_telegram
        
        # Нормализуем символ
        symbol = symbol.upper().strip()
        if not symbol.endswith('USDT'):
            symbol = symbol + 'USDT'
        
        # Генерируем карту
        image_buffer = await get_ultimate_heatmap_for_telegram(symbol)
        
        if image_buffer:
            return image_buffer, None
        else:
            return None, "Не удалось сгенерировать карту. Проверьте символ."
            
    except ImportError:
        # Если основной модуль недоступен, используем упрощённую версию
        return await generate_simple_heatmap(symbol)
    except Exception as e:
        logger.error(f"Error generating heatmap: {e}")
        return None, f"Ошибка: {str(e)}"

async def generate_simple_heatmap(symbol: str):
    """Упрощённая генерация карты (fallback)"""
    import aiohttp
    import matplotlib.pyplot as plt
    import matplotlib.patches as patches
    from io import BytesIO
    import numpy as np
    
    symbol = symbol.upper().strip()
    if not symbol.endswith('USDT'):
        symbol = symbol + 'USDT'
    
    try:
        # Получаем данные с Binance
        async with aiohttp.ClientSession() as session:
            # Цена
            async with session.get(f'https://api.binance.com/api/v3/ticker/price?symbol={symbol}') as resp:
                if resp.status != 200:
                    return None, f"Символ {symbol} не найден"
                price_data = await resp.json()
                current_price = float(price_data['price'])
            
            # Стакан
            async with session.get(f'https://api.binance.com/api/v3/depth?symbol={symbol}&limit=500') as resp:
                ob_data = await resp.json()
        
        # Создаём карту
        fig, ax = plt.subplots(figsize=(12, 8), facecolor='#0d1117')
        ax.set_facecolor('#0d1117')
        
        # Анализируем стакан
        bids = [[float(p), float(q)] for p, q in ob_data.get('bids', [])[:100]]
        asks = [[float(p), float(q)] for p, q in ob_data.get('asks', [])[:100]]
        
        if not bids or not asks:
            return None, "Нет данных стакана"
        
        # Диапазон цен
        price_range = current_price * 0.05  # ±5%
        min_price = current_price - price_range
        max_price = current_price + price_range
        
        # Рисуем уровни ликвидаций (расчётные)
        leverages = [125, 100, 50, 25, 10, 5, 3]
        colors_long = plt.cm.Reds(np.linspace(0.3, 0.9, len(leverages)))
        colors_short = plt.cm.Greens(np.linspace(0.3, 0.9, len(leverages)))
        
        for i, lev in enumerate(leverages):
            # Лонг ликвидации (ниже цены)
            liq_long = current_price * (1 - 1/lev)
            if liq_long > min_price:
                ax.axhline(y=liq_long, color=colors_long[i], linestyle='--', 
                          linewidth=0.8, alpha=0.7)
                ax.text(0.02, liq_long, f'x{lev} LONG LIQ', transform=ax.get_yaxis_transform(),
                       color=colors_long[i], fontsize=8, va='center')
            
            # Шорт ликвидации (выше цены)
            liq_short = current_price * (1 + 1/lev)
            if liq_short < max_price:
                ax.axhline(y=liq_short, color=colors_short[i], linestyle='--',
                          linewidth=0.8, alpha=0.7)
                ax.text(0.98, liq_short, f'x{lev} SHORT LIQ', transform=ax.get_yaxis_transform(),
                       color=colors_short[i], fontsize=8, va='center', ha='right')
        
        # Текущая цена
        ax.axhline(y=current_price, color='white', linewidth=2, label=f'Price: ${current_price:,.2f}')
        ax.text(0.5, current_price, f'  ${current_price:,.2f}', transform=ax.get_yaxis_transform(),
               color='white', fontsize=12, fontweight='bold', va='center')
        
        # Объёмы из стакана
        max_vol = max([b[1] for b in bids] + [a[1] for a in asks])
        
        for price, vol in bids[:50]:
            if min_price < price < max_price:
                width = (vol / max_vol) * 0.4
                rect = patches.Rectangle((0.5 - width/2, price - current_price*0.001), 
                                         width, current_price*0.002,
                                         facecolor='green', alpha=0.5)
                ax.add_patch(rect)
        
        for price, vol in asks[:50]:
            if min_price < price < max_price:
                width = (vol / max_vol) * 0.4
                rect = patches.Rectangle((0.5 - width/2, price - current_price*0.001),
                                         width, current_price*0.002,
                                         facecolor='red', alpha=0.5)
                ax.add_patch(rect)
        
        # Настройки графика
        ax.set_ylim(min_price, max_price)
        ax.set_xlim(0, 1)
        ax.set_ylabel('Price ($)', color='white', fontsize=12)
        ax.tick_params(colors='white')
        ax.set_xticks([])
        
        # Заголовок
        ax.set_title(f'🗺️ {symbol} Liquidation Heatmap\n'
                    f'Price: ${current_price:,.2f}',
                    color='white', fontsize=14, fontweight='bold')
        
        # Водяной знак
        fig.text(0.99, 0.01, '@YourBot', ha='right', va='bottom',
                fontsize=10, color='gray', alpha=0.5)
        
        plt.tight_layout()
        
        # Сохраняем в буфер
        buf = BytesIO()
        plt.savefig(buf, format='png', dpi=150, facecolor='#0d1117',
                   bbox_inches='tight', pad_inches=0.1)
        buf.seek(0)
        plt.close(fig)
        
        return buf, None
        
    except Exception as e:
        logger.error(f"Simple heatmap error: {e}")
        return None, f"Ошибка генерации: {str(e)}"

# === КОМАНДЫ БОТА ===

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Команда /start"""
    user = update.effective_user
    is_sub = is_subscribed(user.id)
    
    welcome_text = f"""
🗺️ **LIQUIDATION HEATMAP BOT**

Привет, {user.first_name}! 👋

Я показываю карты ликвидаций для любой криптовалюты.
Видь, где скрыты стоп-лоссы и куда пойдёт цена!

📊 **Что я умею:**
• Карты ликвидаций в реальном времени
• Поддержка 200+ криптовалют
• Уровни ликвидаций по плечам (x3-x125)
• Анализ давления покупателей/продавцов

{'✅ **У тебя есть подписка!**' if is_sub else '❌ **У тебя нет подписки**'}

📝 **Команды:**
/map <SYMBOL> - Получить карту
/subscribe - Информация о подписке
/status - Статус подписки

⏳ **Загружаю пример карты...**
"""
    
    keyboard = [
        [InlineKeyboardButton("🗺️ Карта BTC", callback_data="map_BTCUSDT"),
         InlineKeyboardButton("🗺️ Карта ETH", callback_data="map_ETHUSDT")],
        [InlineKeyboardButton("💳 Купить подписку", callback_data="subscribe")]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    await update.message.reply_text(
        welcome_text, 
        parse_mode='Markdown',
        reply_markup=reply_markup
    )
    
    # === АВТОМАТИЧЕСКИЙ ПРИМЕР КАРТЫ ===
    await asyncio.sleep(2)  # Ждём 2 секунды
    
    # Показываем "печатает..."
    await update.message.chat.send_action('upload_photo')
    
    # Генерируем карту XRP как пример
    try:
        image_buffer, error = await generate_heatmap("XRPUSDT")
        
        if image_buffer and not error:
            await update.message.reply_photo(
                photo=image_buffer,
                caption="👆 **ПРИМЕР: XRP Liquidation Heatmap**\n\n"
                       "🔴 Красные линии — уровни ликвидаций LONG\n"
                       "🟢 Зелёные линии — уровни ликвидаций SHORT\n\n"
                       "💡 Цена стремится к зонам с большой ликвидностью!\n\n"
                       f"{'✅ У тебя есть доступ! Используй /map <SYMBOL>' if is_sub else '🔒 Купи подписку чтобы получать карты для любых монет!'}",
                parse_mode='Markdown'
            )
        else:
            logger.warning(f"Failed to generate example map: {error}")
    except Exception as e:
        logger.error(f"Error sending example map: {e}")

async def map_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Команда /map <SYMBOL>"""
    user = update.effective_user
    
    # Проверка подписки
    if not is_subscribed(user.id) and user.id != ADMIN_CHAT_ID:
        await update.message.reply_text(
            "❌ **У вас нет активной подписки**\n\n"
            "Используйте /subscribe для получения информации о подписке.",
            parse_mode='Markdown'
        )
        return
    
    # Проверка аргументов
    if not context.args:
        await update.message.reply_text(
            "⚠️ **Укажите символ!**\n\n"
            "Примеры:\n"
            "`/map BTC`\n"
            "`/map ETHUSDT`\n"
            "`/map SOL`",
            parse_mode='Markdown'
        )
        return
    
    symbol = context.args[0].upper()
    
    # Отправляем "печатает..."
    await update.message.chat.send_action('upload_photo')
    
    # Генерируем карту
    status_msg = await update.message.reply_text(f"⏳ Генерирую карту для {symbol}...")
    
    image_buffer, error = await generate_heatmap(symbol)
    
    if error:
        await status_msg.edit_text(f"❌ {error}")
        return
    
    if image_buffer:
        await status_msg.delete()
        await update.message.reply_photo(
            photo=image_buffer,
            caption=f"🗺️ **{symbol} Liquidation Heatmap**\n"
                   f"⏰ {datetime.now().strftime('%Y-%m-%d %H:%M:%S UTC')}\n\n"
                   f"🔴 Красные линии - ликвидации LONG\n"
                   f"🟢 Зелёные линии - ликвидации SHORT",
            parse_mode='Markdown'
        )
        
        # Логируем использование
        logger.info(f"User {user.id} (@{user.username}) requested map for {symbol}")
    else:
        await status_msg.edit_text("❌ Не удалось сгенерировать карту")

async def subscribe_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Команда /subscribe"""
    text = """
💳 **ПОДПИСКА НА HEATMAP BOT**

📊 **Что вы получаете:**
• Неограниченные карты ликвидаций
• 200+ криптовалют
• Уровни x3 - x125
• Обновления в реальном времени

💰 **Цены:**
• 7 дней — **$10**
• 30 дней — **$30**
• 90 дней — **$70**
• Навсегда — **$150**

💎 **Способы оплаты:**
• USDT (TRC20/ERC20)
• BTC
• Карта

👇 **Нажмите кнопку ниже для покупки:**
"""
    
    keyboard = [
        [InlineKeyboardButton("💳 7 дней - $10", callback_data="buy_7")],
        [InlineKeyboardButton("💳 30 дней - $30", callback_data="buy_30")],
        [InlineKeyboardButton("💳 90 дней - $70", callback_data="buy_90")],
        [InlineKeyboardButton("💎 Навсегда - $150", callback_data="buy_lifetime")],
        [InlineKeyboardButton("🔙 Назад", callback_data="back_to_start")]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    if update.message:
        await update.message.reply_text(text, parse_mode='Markdown', reply_markup=reply_markup)
    elif update.callback_query:
        await update.callback_query.message.reply_text(text, parse_mode='Markdown', reply_markup=reply_markup)

async def status_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Команда /status"""
    user = update.effective_user
    info = get_subscription_info(user.id)
    
    if not info:
        text = "❌ **У вас нет подписки**\n\nИспользуйте /subscribe для покупки."
    else:
        expiry = datetime.fromisoformat(info['expiry'])
        days_left = (expiry - datetime.now()).days
        
        if days_left > 0:
            text = f"""
✅ **Подписка активна!**

👤 User ID: `{user.id}`
📅 Истекает: {expiry.strftime('%Y-%m-%d %H:%M')}
⏳ Осталось: **{days_left} дней**
"""
        else:
            text = f"""
❌ **Подписка истекла**

📅 Истекла: {expiry.strftime('%Y-%m-%d %H:%M')}

Используйте /subscribe для продления.
"""
    
    await update.message.reply_text(text, parse_mode='Markdown')

# === АДМИН КОМАНДЫ ===

async def adduser_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Админ: /adduser <user_id> <days>"""
    if update.effective_user.id != ADMIN_CHAT_ID:
        return
    
    if len(context.args) < 2:
        await update.message.reply_text(
            "⚠️ Использование: `/adduser <user_id> <days>`\n"
            "Пример: `/adduser 123456789 30`",
            parse_mode='Markdown'
        )
        return
    
    try:
        user_id = int(context.args[0])
        days = int(context.args[1])
    except ValueError:
        await update.message.reply_text("❌ Неверный формат. user_id и days должны быть числами.")
        return
    
    expiry = add_subscriber(user_id, days)
    
    await update.message.reply_text(
        f"✅ **Пользователь добавлен!**\n\n"
        f"👤 User ID: `{user_id}`\n"
        f"📅 Дней: {days}\n"
        f"⏰ Истекает: {expiry.strftime('%Y-%m-%d %H:%M')}",
        parse_mode='Markdown'
    )
    
    # Уведомляем пользователя
    try:
        await context.bot.send_message(
            chat_id=user_id,
            text=f"🎉 **Подписка активирована!**\n\n"
                f"📅 Срок: {days} дней\n"
                f"⏰ До: {expiry.strftime('%Y-%m-%d %H:%M')}\n\n"
                f"Используйте /map <SYMBOL> для получения карт!",
            parse_mode='Markdown'
        )
    except:
        pass

async def removeuser_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Админ: /removeuser <user_id>"""
    if update.effective_user.id != ADMIN_CHAT_ID:
        return
    
    if not context.args:
        await update.message.reply_text("⚠️ Использование: `/removeuser <user_id>`", parse_mode='Markdown')
        return
    
    try:
        user_id = int(context.args[0])
    except ValueError:
        await update.message.reply_text("❌ Неверный user_id")
        return
    
    if remove_subscriber(user_id):
        await update.message.reply_text(f"✅ Пользователь `{user_id}` удалён", parse_mode='Markdown')
    else:
        await update.message.reply_text(f"❌ Пользователь `{user_id}` не найден", parse_mode='Markdown')

async def users_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Админ: /users"""
    if update.effective_user.id != ADMIN_CHAT_ID:
        return
    
    subscribers = load_subscribers()
    
    if not subscribers:
        await update.message.reply_text("📭 Нет подписчиков")
        return
    
    text = "👥 **ПОДПИСЧИКИ:**\n\n"
    
    active = 0
    expired = 0
    
    for user_id, info in subscribers.items():
        expiry = datetime.fromisoformat(info['expiry'])
        days_left = (expiry - datetime.now()).days
        username = info.get('username', 'N/A')
        
        if days_left > 0:
            status = f"✅ {days_left}д"
            active += 1
        else:
            status = "❌ Истёк"
            expired += 1
        
        text += f"`{user_id}` | @{username} | {status}\n"
    
    text += f"\n📊 Активных: {active} | Истекших: {expired}"
    
    await update.message.reply_text(text, parse_mode='Markdown')

async def broadcast_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Админ: /broadcast <message>"""
    if update.effective_user.id != ADMIN_CHAT_ID:
        return
    
    if not context.args:
        await update.message.reply_text("⚠️ Использование: `/broadcast <сообщение>`", parse_mode='Markdown')
        return
    
    message = ' '.join(context.args)
    subscribers = load_subscribers()
    
    sent = 0
    failed = 0
    
    for user_id in subscribers.keys():
        try:
            await context.bot.send_message(
                chat_id=int(user_id),
                text=f"📢 **ОБЪЯВЛЕНИЕ:**\n\n{message}",
                parse_mode='Markdown'
            )
            sent += 1
            await asyncio.sleep(0.1)  # Avoid rate limit
        except:
            failed += 1
    
    await update.message.reply_text(f"✅ Отправлено: {sent}\n❌ Не доставлено: {failed}")

async def reply_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Админ: /reply <user_id> <message> - Ответить пользователю анонимно"""
    if update.effective_user.id != ADMIN_CHAT_ID:
        return
    
    if len(context.args) < 2:
        await update.message.reply_text(
            "⚠️ Использование: `/reply <user_id> <сообщение>`\n"
            "Пример: `/reply 123456789 Привет! Вот реквизиты...`",
            parse_mode='Markdown'
        )
        return
    
    try:
        user_id = int(context.args[0])
        message = ' '.join(context.args[1:])
    except ValueError:
        await update.message.reply_text("❌ Неверный user_id")
        return
    
    try:
        await context.bot.send_message(
            chat_id=user_id,
            text=f"💬 **Ответ от поддержки:**\n\n{message}",
            parse_mode='Markdown'
        )
        await update.message.reply_text(f"✅ Сообщение отправлено пользователю `{user_id}`", parse_mode='Markdown')
    except Exception as e:
        await update.message.reply_text(f"❌ Ошибка отправки: {e}")

# Хранилище ожидающих сообщений от пользователей
pending_messages = {}

async def handle_user_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Пересылка сообщений от пользователей админу"""
    user = update.effective_user
    
    # Админу не пересылаем его же сообщения
    if user.id == ADMIN_CHAT_ID:
        return
    
    # Проверяем, ждём ли мы сообщение от этого пользователя
    if user.id in pending_messages:
        order_type = pending_messages.pop(user.id)
        
        # Пересылаем заявку админу
        admin_text = f"""
📨 **НОВАЯ ЗАЯВКА НА ПОДПИСКУ!**

👤 **От:** {user.first_name} {user.last_name or ''}
🆔 **User ID:** `{user.id}`
📱 **Username:** @{user.username or 'нет'}

📦 **Тариф:** {order_type}

💬 **Сообщение от клиента:**
{update.message.text}

━━━━━━━━━━━━━━━━━━━━━━
**Для ответа используй:**
`/reply {user.id} Ваше сообщение`

**Для активации:**
`/adduser {user.id} ДНЕЙ`
"""
        
        try:
            await context.bot.send_message(
                chat_id=ADMIN_CHAT_ID,
                text=admin_text,
                parse_mode='Markdown'
            )
        except Exception as e:
            logger.error(f"Failed to forward to admin: {e}")
        
        # Отвечаем пользователю
        await update.message.reply_text(
            "✅ **Заявка отправлена!**\n\n"
            "Администратор свяжется с вами в ближайшее время.\n"
            "Ожидайте сообщения в этом чате.",
            parse_mode='Markdown'
        )
        return
    
    # Обычное сообщение - тоже пересылаем админу
    admin_text = f"""
💬 **СООБЩЕНИЕ ОТ ПОЛЬЗОВАТЕЛЯ**

👤 **От:** {user.first_name} {user.last_name or ''}
🆔 **User ID:** `{user.id}`
📱 **Username:** @{user.username or 'нет'}

💬 **Текст:**
{update.message.text}

━━━━━━━━━━━━━━━━━━━━━━
**Для ответа:**
`/reply {user.id} Ваше сообщение`
"""
    
    try:
        await context.bot.send_message(
            chat_id=ADMIN_CHAT_ID,
            text=admin_text,
            parse_mode='Markdown'
        )
        await update.message.reply_text(
            "📨 Ваше сообщение отправлено поддержке.\nОжидайте ответа.",
            parse_mode='Markdown'
        )
    except Exception as e:
        logger.error(f"Failed to forward message: {e}")

# === CALLBACK HANDLERS ===

async def button_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработка нажатий кнопок"""
    query = update.callback_query
    await query.answer()
    
    user = query.from_user
    data = query.data
    
    if data.startswith("map_"):
        symbol = data.replace("map_", "")
        
        # Проверка подписки
        if not is_subscribed(user.id) and user.id != ADMIN_CHAT_ID:
            await query.message.reply_text(
                "❌ **У вас нет активной подписки**\n\n"
                "Используйте /subscribe для получения информации.",
                parse_mode='Markdown'
            )
            return
        
        await query.message.chat.send_action('upload_photo')
        
        image_buffer, error = await generate_heatmap(symbol)
        
        if error:
            await query.message.reply_text(f"❌ {error}")
            return
        
        if image_buffer:
            await query.message.reply_photo(
                photo=image_buffer,
                caption=f"🗺️ **{symbol} Liquidation Heatmap**\n"
                       f"⏰ {datetime.now().strftime('%Y-%m-%d %H:%M:%S UTC')}",
                parse_mode='Markdown'
            )
    
    elif data == "subscribe":
        await subscribe_command(update, context)
    
    elif data == "back_to_start":
        await start(update, context)
    
    # === ОБРАБОТКА ПОКУПКИ ===
    elif data.startswith("buy_"):
        plan = data.replace("buy_", "")
        
        plan_names = {
            "7": "7 дней — $10",
            "30": "30 дней — $30", 
            "90": "90 дней — $70",
            "lifetime": "Навсегда — $150"
        }
        
        plan_name = plan_names.get(plan, plan)
        
        # Сохраняем что пользователь хочет купить
        pending_messages[user.id] = plan_name
        
        await query.message.reply_text(
            f"🛒 **Вы выбрали:** {plan_name}\n\n"
            f"📝 Напишите любое сообщение (например, способ оплаты который вам удобен).\n\n"
            f"Ваша заявка будет отправлена администратору, и он свяжется с вами в этом чате.",
            parse_mode='Markdown'
        )
        
        # Уведомляем админа о новом клиенте
        try:
            await context.bot.send_message(
                chat_id=ADMIN_CHAT_ID,
                text=f"🔔 **Новый клиент интересуется подпиской!**\n\n"
                     f"👤 {user.first_name} (@{user.username or 'нет'})\n"
                     f"🆔 `{user.id}`\n"
                     f"📦 Тариф: {plan_name}\n\n"
                     f"Ожидаем сообщение от клиента...",
                parse_mode='Markdown'
            )
        except:
            pass

# === MAIN ===

def main():
    """Запуск бота"""
    print("🗺️ Starting Heatmap Bot...")
    
    # Создаём приложение
    application = Application.builder().token(TELEGRAM_TOKEN).build()
    
    # Регистрируем команды
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("map", map_command))
    application.add_handler(CommandHandler("subscribe", subscribe_command))
    application.add_handler(CommandHandler("status", status_command))
    
    # Админ команды
    application.add_handler(CommandHandler("adduser", adduser_command))
    application.add_handler(CommandHandler("removeuser", removeuser_command))
    application.add_handler(CommandHandler("users", users_command))
    application.add_handler(CommandHandler("broadcast", broadcast_command))
    application.add_handler(CommandHandler("reply", reply_command))  # Ответ пользователям
    
    # Callback handler (кнопки)
    application.add_handler(CallbackQueryHandler(button_callback))
    
    # Message handler (пересылка сообщений админу)
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_user_message))
    
    print("✅ Bot is running!")
    print(f"📱 Admin ID: {ADMIN_CHAT_ID}")
    print("")
    print("📝 Команды пользователей:")
    print("   /start, /map, /subscribe, /status")
    print("")
    print("👑 Админ команды:")
    print("   /adduser <id> <days> - Добавить подписчика")
    print("   /removeuser <id> - Удалить")
    print("   /users - Список подписчиков")
    print("   /reply <id> <msg> - Ответить пользователю")
    print("   /broadcast <msg> - Рассылка всем")
    
    # Запускаем
    application.run_polling(allowed_updates=Update.ALL_TYPES)

if __name__ == '__main__':
    main()

