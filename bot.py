import logging
import json
import os
import sqlite3
from datetime import datetime, timedelta

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.constants import ParseMode
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    CallbackQueryHandler,
    ContextTypes,
    MessageReactionHandler,
)

# تفعيل التسجيل (Logging)
logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)
logger = logging.getLogger(__name__)

# ===== إعدادات البوت =====
BOT_TOKEN = "8271802885:AAFRYJCDTv5M5bYpD6Sf5ueIlPJSQ6andZU"  # غيّره لتوكنك
OWNER_ID = 2042576484  # غيّره لمالك البوت

# ===== قاعدة البيانات =====
DB_NAME = 'bot_data.db'

def init_db():
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS channels (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            channel_id TEXT UNIQUE NOT NULL,
            channel_title TEXT,
            owner_id INTEGER NOT NULL,
            added_at TEXT
        )
    ''')
    conn.commit()
    conn.close()
    logger.info("Database initialized.")

def add_channel_to_db(channel_id, channel_title, owner_id):
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    try:
        cursor.execute(
            "INSERT INTO channels (channel_id, channel_title, owner_id, added_at) VALUES (?, ?, ?, ?)",
            (str(channel_id), channel_title, owner_id, datetime.now().isoformat())
        )
        conn.commit()
        return True
    except sqlite3.IntegrityError:
        logger.warning(f"Channel {channel_id} already exists in DB.")
        return False
    finally:
        conn.close()

def get_owner_channels(owner_id):
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute("SELECT channel_id, channel_title FROM channels WHERE owner_id = ?", (owner_id,))
    channels = cursor.fetchall()
    conn.close()
    return channels

def remove_channel_from_db(channel_id, owner_id):
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute(
        "DELETE FROM channels WHERE channel_id = ? AND owner_id = ?",
        (channel_id, owner_id)
    )
    conn.commit()
    rowcount = cursor.rowcount
    conn.close()
    return rowcount > 0

def get_channel_owner(channel_id):
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute("SELECT owner_id FROM channels WHERE channel_id = ?", (channel_id,))
    result = cursor.fetchone()
    conn.close()
    return result[0] if result else None

def is_owner(user_id: int) -> bool:
    return user_id == OWNER_ID

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    await update.message.reply_html(
        f"مرحباً {user.mention_html()}!\n"
        "أنا بوت لمراقبة تفاعلات قناتك. أضفني كمسؤول في قناتك ثم أضف قناتك إليّ باستخدام أمر /add_channel."
    )
    if is_owner(user.id):
        await update.message.reply_text(
            "أنت مالك البوت. يمكنك استخدام لوحة التحكم عن طريق /panel."
        )

async def add_channel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_owner(update.effective_user.id):
        await update.message.reply_text("عذراً، هذه الوظيفة متاحة لمالك البوت فقط.")
        return
    await update.message.reply_text(
        "الرجاء إرسال معرف قناتك (Chat ID) أو رابطها العام.\n"
        "مثال: `-1001234567890` أو `https://t.me/your_channel_link`"
    )
    context.user_data['awaiting_channel_input'] = True

async def handle_channel_input(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_owner(update.effective_user.id) or not context.user_data.get('awaiting_channel_input'):
        return

    channel_input = update.message.text.strip()
    channel_id = None
    channel_title = None

    if channel_input.startswith('-100') and channel_input[1:].isdigit():
        channel_id = channel_input
    elif channel_input.startswith('https://t.me/'):
        channel_username = channel_input.split('/')[-1]
        try:
            chat = await context.bot.get_chat(f"@{channel_username}")
            channel_id = str(chat.id)
            channel_title = chat.title
        except Exception as e:
            await update.message.reply_text(
                f"لم أتمكن من العثور على القناة باستخدام هذا الرابط. يرجى التأكد من صحة الرابط وأن البوت مشرف فيها. الخطأ: {e}"
            )
            context.user_data['awaiting_channel_input'] = False
            return
    else:
        await update.message.reply_text(
            "تنسيق معرف القناة أو الرابط غير صحيح. يرجى المحاولة مرة أخرى.\n"
            "مثال: `-1001234567890` أو `https://t.me/your_channel_link`"
        )
        return

    if channel_id:
        try:
            chat = await context.bot.get_chat(channel_id)
            channel_title = channel_title if channel_title else chat.title
            bot_member = await chat.get_member(context.bot.id)
            if not bot_member.can_post_messages:
                await update.message.reply_text(
                    f"الرجاء التأكد من أنني مشرف في قناة '{channel_title}' ولدي صلاحيات كافية."
                )
                context.user_data['awaiting_channel_input'] = False
                return

            if add_channel_to_db(channel_id, channel_title, update.effective_user.id):
                await update.message.reply_text(f"تمت إضافة القناة '{channel_title}' بنجاح! سأبدأ بمراقبة التفاعلات فيها.")
            else:
                await update.message.reply_text(f"القناة '{channel_title}' موجودة بالفعل في قائمة المراقبة.")
        except Exception as e:
            await update.message.reply_text(
                f"حدث خطأ عند محاولة إضافة القناة أو الحصول على معلوماتها. "
                f"الخطأ: {e}"
            )
        finally:
            context.user_data['awaiting_channel_input'] = False

async def panel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_owner(update.effective_user.id):
        await update.message.reply_text("عذراً، هذه الوظيفة متاحة لمالك البوت فقط.")
        return

    keyboard = [
        [InlineKeyboardButton("إضافة قناة جديدة", callback_data="add_channel_panel")],
        [InlineKeyboardButton("قنواتي المُضافة", callback_data="my_channels_panel")],
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    await update.message.reply_text("أهلاً بك في لوحة التحكم الخاصة بالمالك:", reply_markup=reply_markup)

async def panel_callback_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if query:
        await query.answer()

    if query.data == "add_channel_panel":
        await query.edit_message_text(
            "الرجاء إرسال معرف قناتك (Chat ID) أو رابطها العام لإضافتها.\n"
            "مثال: `-1001234567890` أو `https://t.me/your_channel_link`"
        )
        context.user_data['awaiting_channel_input'] = True

    elif query.data == "my_channels_panel":
        channels = get_owner_channels(query.from_user.id)
        if not channels:
            await query.edit_message_text("لم تقم بإضافة أي قنوات بعد.")
            return

        message_text = "قنواتك المُضافة:\n\n"
        keyboard = []
        for channel_id, channel_title in channels:
            message_text += f"- {channel_title} (`{channel_id}`)\n"
            keyboard.append([InlineKeyboardButton(f"إزالة {channel_title}", callback_data=f"remove_channel_{channel_id}")])

        keyboard.append([InlineKeyboardButton("العودة للوحة التحكم", callback_data="back_to_panel")])
        reply_markup = InlineKeyboardMarkup(keyboard)
        await query.edit_message_text(message_text, reply_markup=reply_markup)

    elif query.data and query.data.startswith("remove_channel_"):
        channel_to_remove_id = query.data.split('_', 2)[-1]
        try:
            channel_info = await context.bot.get_chat(channel_to_remove_id)
            channel_title = channel_info.title
        except Exception:
            channel_title = channel_to_remove_id

        if remove_channel_from_db(channel_to_remove_id, update.effective_user.id if update.callback_query else OWNER_ID):
            await query.edit_message_text(f"تمت إزالة القناة '{channel_title}' بنجاح.")
        else:
            await query.edit_message_text(f"لم أتمكن من إزالة القناة '{channel_title}'. قد لا تكون موجودة أو لا تملك الصلاحية.")

        await panel_callback_handler(update, context)

    elif query.data == "back_to_panel":
        await panel(update, context)

async def handle_message_reaction_updated(update: Update, context: ContextTypes.DEFAULT_TYPE):
    reaction_update = update.message_reaction
    if not reaction_update:
        return

    chat_id = reaction_update.chat.id
    message_id = reaction_update.message_id
    user_info = reaction_update.user
    user_id = user_info.id if user_info else None

    if chat_id < 0:  # قناة أو مجموعة
        owner_id = get_channel_owner(chat_id)
        if not owner_id:
            return

        if user_info is None:
            username_text = "لا يوجد اسم مستخدم"
            user_details = "مستخدم مجهول (Anonymous User)"
        else:
            username = user_info.username
            full_name = f"{user_info.first_name} {(user_info.last_name or '')}".strip()
            username_text = f"@{username}" if username else "لا يوجد اسم مستخدم"
            user_details = f"{full_name} (ID: {user_id})"

        new_reactions = reaction_update.new_reactions or []
        old_reactions = reaction_update.old_reactions or []
        added_reactions = [r for r in new_reactions if r not in old_reactions]
        removed_reactions = [r for r in old_reactions if r not in new_reactions]

        if added_reactions:
            for reaction in added_reactions:
                emoji_type = ""
                if hasattr(reaction, 'type') and reaction.type == 'emoji':
                    emoji_type = f"إيموجي عادي: {reaction.emoji}"
                elif hasattr(reaction, 'custom_emoji_id'):
                    emoji_type = f"ملصق خاص/نجمة: (ID: {reaction.custom_emoji_id})"

                message = (
                    f"👋 **تفاعل جديد في قناتك!**\n\n"
                    f"**القناة:** {reaction_update.chat.title} (`{chat_id}`)\n"
                    f"**الرسالة:** رابط الرسالة\n"  # تقدر تحط رابط مناسب لو تحب
                    f"**المتفاعل:** {user_details}\n"
                    f"**{username_text}**\n"
                    f"**نوع التفاعل:** {emoji_type}\n"
                    f"**الوقت:** {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"
                )

                await context.bot.send_message(
                    chat_id=owner_id,
                    text=message,
                    parse_mode=ParseMode.MARKDOWN
                )

async def main():
    init_db()

    application = Application.builder().token(BOT_TOKEN).build()

    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("add_channel", add_channel))
    application.add_handler(CommandHandler("panel", panel))
    application.add_handler(MessageHandler(~(update := None), handle_channel_input))  # ضع فلتر مناسب لنصوص الأوامر
    application.add_handler(CallbackQueryHandler(panel_callback_handler))
    application.add_handler(MessageReactionHandler(handle_message_reaction_updated))

    # تحديد جميع أنواع التحديثات لو لازم
    application.run_polling(allowed_updates=["message", "message_reaction", "callback_query"])

if __name__ == '__main__':
    main()
