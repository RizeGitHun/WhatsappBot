import logging
import sqlite3
import json
import os
from datetime import datetime, timedelta
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, InputFile
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, MessageHandler, filters, ContextTypes

# Настройка логирования
logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)

# Загрузка конфигурации
with open('config.json', 'r', encoding='utf-8') as f:
    config = json.load(f)

class PhoneBot:
    def __init__(self):
        self.token = config['bot_token']
        self.admin_id = config['admin_id']
        self.db_path = 'phone_bot.db'
        self.init_db()
    
    def init_db(self):
        """Инициализация базы данных"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY,
                user_id INTEGER UNIQUE,
                username TEXT,
                full_name TEXT,
                is_admin BOOLEAN DEFAULT FALSE,
                balance REAL DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS phone_numbers (
                id INTEGER PRIMARY KEY,
                user_id INTEGER,
                phone_number TEXT,
                status TEXT DEFAULT 'pending',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                start_time TIMESTAMP,
                end_time TIMESTAMP,
                duration_minutes REAL,
                earnings REAL DEFAULT 0,
                FOREIGN KEY (user_id) REFERENCES users (id)
            )
        ''')
        
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS stats (
                id INTEGER PRIMARY KEY,
                date TEXT,
                total_numbers INTEGER DEFAULT 0,
                successful_numbers INTEGER DEFAULT 0,
                total_earnings REAL DEFAULT 0
            )
        ''')
        
        # Добавляем админа если его нет
        cursor.execute('INSERT OR IGNORE INTO users (user_id, is_admin) VALUES (?, ?)', 
                      (self.admin_id, True))
        
        conn.commit()
        conn.close()
    
    def get_user(self, user_id):
        """Получить пользователя из БД"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute('SELECT * FROM users WHERE user_id = ?', (user_id,))
        user = cursor.fetchone()
        conn.close()
        return user
    
    def create_user(self, user_id, username, full_name):
        """Создать нового пользователя"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute('INSERT OR IGNORE INTO users (user_id, username, full_name) VALUES (?, ?, ?)',
                      (user_id, username, full_name))
        conn.commit()
        conn.close()
    
    def save_phone_number(self, user_id, phone_number):
        """Сохранить номер телефона"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute('INSERT INTO phone_numbers (user_id, phone_number) VALUES (?, ?)',
                      (user_id, phone_number))
        conn.commit()
        conn.close()
    
    def get_pending_numbers(self):
        """Получить ожидающие номера"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute('''
            SELECT pn.id, pn.phone_number, u.username, u.full_name 
            FROM phone_numbers pn 
            JOIN users u ON pn.user_id = u.user_id 
            WHERE pn.status = 'pending'
        ''')
        numbers = cursor.fetchall()
        conn.close()
        return numbers
    
    def update_number_status(self, number_id, status, start_time=None, end_time=None, earnings=0):
        """Обновить статус номера"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        
        if status == 'active':
            cursor.execute('UPDATE phone_numbers SET status = ?, start_time = ? WHERE id = ?',
                          (status, start_time, number_id))
        elif status == 'rejected':
            duration = 0
            if start_time and end_time:
                duration = (end_time - start_time).total_seconds() / 60
            
            cursor.execute('''UPDATE phone_numbers SET status = ?, end_time = ?, 
                            duration_minutes = ?, earnings = ? WHERE id = ?''',
                          (status, end_time, duration, earnings, number_id))
            
            # Обновляем баланс пользователя
            if earnings > 0:
                cursor.execute('''UPDATE users SET balance = balance + ? 
                                WHERE user_id = (SELECT user_id FROM phone_numbers WHERE id = ?)''',
                              (earnings, number_id))
        
        conn.commit()
        conn.close()

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик команды /start"""
    user = update.effective_user
    bot = context.bot_data['bot']
    
    # Создаем пользователя если его нет
    if not bot.get_user(user.id):
        bot.create_user(user.id, user.username, user.full_name)
    
    keyboard = [
        [InlineKeyboardButton("Сдать номер", callback_data="submit_number")],
        [InlineKeyboardButton("Профиль", callback_data="profile")],
        [InlineKeyboardButton("Тех поддержка", callback_data="support")]
    ]
    
    # Добавляем кнопку для админа
    if user.id == bot.admin_id:
        keyboard.append([InlineKeyboardButton("Вбив", callback_data="admin_panel")])
    
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    await update.message.reply_text(
        config['texts']['welcome'],
        reply_markup=reply_markup
    )

async def button_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик нажатий на кнопки"""
    query = update.callback_query
    await query.answer()
    
    bot = context.bot_data['bot']
    user_id = query.from_user.id
    
    if query.data == "submit_number":
        await query.edit_message_text("Отправьте номер телефона в формате +7XXXXXXXXXX")
        context.user_data['waiting_for_phone'] = True
        
    elif query.data == "profile":
        # Получаем статистику пользователя за сегодня
        conn = sqlite3.connect(bot.db_path)
        cursor = conn.cursor()
        today = datetime.now().strftime('%Y-%m-%d')
        
        cursor.execute('''SELECT COUNT(*), COALESCE(SUM(earnings), 0) 
                        FROM phone_numbers 
                        WHERE user_id = ? AND DATE(created_at) = ?''',
                      (user_id, today))
        result = cursor.fetchone()
        conn.close()
        
        today_count = result[0] if result else 0
        earnings = result[1] if result else 0
        
        profile_text = config['texts']['profile'].format(
            today_count=today_count,
            earnings=earnings
        )
        
        await query.edit_message_text(profile_text)
        
    elif query.data == "support":
        await query.edit_message_text(config['texts']['support'])
        
    elif query.data == "admin_panel":
        if user_id == bot.admin_id:
            keyboard = [
                [InlineKeyboardButton("Номера", callback_data="admin_numbers")],
                [InlineKeyboardButton("Статистика", callback_data="admin_stats")],
                [InlineKeyboardButton("Настройки", callback_data="admin_settings")]
            ]
            reply_markup = InlineKeyboardMarkup(keyboard)
            await query.edit_message_text("Панель администратора:", reply_markup=reply_markup)
    
    elif query.data == "admin_numbers":
        await show_pending_numbers(query, context)
        
    elif query.data == "admin_stats":
        await show_admin_stats(query, context)

async def show_pending_numbers(query, context):
    """Показать ожидающие номера"""
    bot = context.bot_data['bot']
    numbers = bot.get_pending_numbers()
    
    if not numbers:
        await query.edit_message_text("Нет ожидающих номеров")
        return
    
    text = "Ожидающие номера:\n\n"
    for num_id, phone, username, full_name in numbers:
        text += f"ID: {num_id}\nНомер: {phone}\nОт: {full_name} (@{username})\n\n"
    
    keyboard = [[InlineKeyboardButton("Обновить", callback_data="admin_numbers")]]
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    await query.edit_message_text(text, reply_markup=reply_markup)

async def show_admin_stats(query, context):
    """Показать статистику админу"""
    bot = context.bot_data['bot']
    conn = sqlite3.connect(bot.db_path)
    cursor = conn.cursor()
    
    today = datetime.now().strftime('%Y-%m-%d')
    
    # Статистика за сегодня
    cursor.execute('''SELECT COUNT(*), COUNT(CASE WHEN status = 'rejected' AND duration_minutes >= ? THEN 1 END),
                     COALESCE(SUM(earnings), 0) FROM phone_numbers WHERE DATE(created_at) = ?''',
                  (config['min_duration_for_stats'], today))
    stats = cursor.fetchone()
    
    text = f"Статистика за {today}:\n"
    text += f"Всего номеров: {stats[0]}\n"
    text += f"Принято номеров: {stats[1]}\n"
    text += f"Общий заработок: {stats[2]} руб.\n"
    
    conn.close()
    
    keyboard = [[InlineKeyboardButton("Назад", callback_data="admin_panel")]]
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    await query.edit_message_text(text, reply_markup=reply_markup)

async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик текстовых сообщений"""
    bot = context.bot_data['bot']
    user_id = update.effective_user.id
    message_text = update.message.text
    
    # Если пользователь ожидает ввода номера
    if context.user_data.get('waiting_for_phone'):
        if message_text.startswith('+7') and len(message_text) == 12:
            # Сохраняем номер
            bot.save_phone_number(user_id, message_text)
            await update.message.reply_text(config['texts']['number_submitted'])
            context.user_data['waiting_for_phone'] = False
            
            # Уведомляем админа о новом номере
            await context.bot.send_message(
                bot.admin_id,
                f"Новый номер: {message_text}\nОт: @{update.effective_user.username}"
            )
        else:
            await update.message.reply_text("Неверный формат номера. Используйте +7XXXXXXXXXX")
    
    # Если админ отправляет "+" или фото
    elif user_id == bot.admin_id:
        if message_text == '+':
            await handle_admin_approval(update, context)

async def handle_admin_approval(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработка подтверждения номера админом"""
    bot = context.bot_data['bot']
    numbers = bot.get_pending_numbers()
    
    if not numbers:
        await update.message.reply_text("Нет ожидающих номеров")
        return
    
    # Берем первый номер в очереди
    number_id, phone, username, full_name = numbers[0]
    
    # Обновляем статус
    start_time = datetime.now()
    bot.update_number_status(number_id, 'approved', start_time)
    
    # Отправляем пользователю фото и текст
    try:
        with open(config['photos']['approved'], 'rb') as photo:
            await context.bot.send_photo(
                chat_id=bot.get_user_by_number(number_id),  # Нужно добавить этот метод
                photo=photo,
                caption=config['texts']['in_work'].format(
                    start_time=start_time.strftime('%H:%M:%S')
                )
            )
    except FileNotFoundError:
        await update.message.reply_text("Фото для подтверждения не найдено!")
    
    # Показываем админу кнопки
    keyboard = [
        [InlineKeyboardButton("Встал", callback_data=f"active_{number_id}")],
        [InlineKeyboardButton("Слет", callback_data=f"reject_{number_id}")]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    await update.message.reply_text(
        f"Номер {phone} обработан. Выберите действие:",
        reply_markup=reply_markup
    )

async def admin_action_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик действий админа (встал/слет)"""
    query = update.callback_query
    await query.answer()
    
    bot = context.bot_data['bot']
    data = query.data
    action, number_id = data.split('_')
    number_id = int(number_id)
    
    current_time = datetime.now()
    
    if action == "active":
        # Обновляем время начала
        bot.update_number_status(number_id, 'active', current_time)
        await query.edit_message_text("Статус: В работе")
        
    elif action == "reject":
        # Получаем информацию о номере
        conn = sqlite3.connect(bot.db_path)
        cursor = conn.cursor()
        cursor.execute('SELECT start_time, user_id FROM phone_numbers WHERE id = ?', (number_id,))
        result = cursor.fetchone()
        conn.close()
        
        if result:
            start_time = datetime.fromisoformat(result[0]) if result[0] else current_time
            user_id = result[1]
            
            duration = (current_time - start_time).total_seconds() / 60
            earnings = duration * config['price_per_minute']
            
            # Обновляем статус
            bot.update_number_status(number_id, 'rejected', start_time, current_time, earnings)
            
            # Отправляем уведомление пользователю
            duration_text = f"{duration:.1f}"
            failed_text = config['texts']['failed'].format(
                start_time=start_time.strftime('%H:%M:%S'),
                end_time=current_time.strftime('%H:%M:%S'),
                duration=duration_text
            )
            
            try:
                with open(config['photos']['failed'], 'rb') as photo:
                    await context.bot.send_photo(
                        chat_id=user_id,
                        photo=photo,
                        caption=failed_text
                    )
            except FileNotFoundError:
                await context.bot.send_message(user_id, failed_text)
            
            # Сообщаем о заработке если есть
            if earnings > 0:
                earnings_text = config['texts']['earnings_calculated'].format(earnings=earnings)
                await context.bot.send_message(user_id, earnings_text)
            
            await query.edit_message_text(f"Номер завершен. Отстоял: {duration_text} мин.")
            
            # Показываем следующую заявку
            await show_pending_numbers(query, context)

def main():
    """Основная функция"""
    bot = PhoneBot()
    
    application = Application.builder().token(bot.token).build()
    application.bot_data['bot'] = bot
    
    # Добавляем обработчики
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CallbackQueryHandler(button_handler, pattern="^(submit_number|profile|support|admin_panel|admin_numbers|admin_stats|admin_settings)$"))
    application.add_handler(CallbackQueryHandler(admin_action_handler, pattern="^(active|reject)_"))
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))
    
    # Запускаем бота
    application.run_polling()

if __name__ == '__main__':
    main()