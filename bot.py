import logging
from telegram import Update, Bot, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, MessageHandler, filters, CallbackQueryHandler
from telegram.constants import ParseMode
import json
import os
import sqlite3
from datetime import datetime, timedelta

# تفعيل تسجيل الأخطاء (Logging) للمساعدة في التصحيح
logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s', level=logging.INFO
)
logger = logging.getLogger(__name__)

# ====== إعدادات البوت ======
# توكن البوت الخاص بك (يمكن الحصول عليه من BotFather)
BOT_TOKEN = "8271802885:AAFRYJCDTv5M5bYpD6Sf5ueIlPJSQ6andZU"
# معرف المستخدم (ID) لمالك البوت (سيتم إضافته برمجياً للتحقق)
OWNER_ID = 2042576484 # مثال: 123456789

# ====== إعداد قاعدة البيانات ======
DB_NAME = 'bot_data.db'

def init_db():
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    # جدول لتخزين معلومات القنوات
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

# ====== دوال مساعدة لقاعدة البيانات ======
def add_channel_to_db(channel_id, channel_title, owner_id):
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    try:
        cursor.execute("INSERT INTO channels (channel_id, channel_title, owner_id, added_at) VALUES (?, ?, ?, ?)",
                       (str(channel_id), channel_title, owner_id, datetime.now().isoformat()))
        conn.commit()
        return True
    except sqlite3.IntegrityError:
        logger.warning(f"Channel {channel_id} already exists in DB.")
        return False # القناة موجودة بالفعل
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
    cursor.execute("DELETE FROM channels WHERE channel_id = ? AND owner_id = ?", (channel_id, owner_id))
    conn.commit()
    return cursor.rowcount > 0

def get_channel_owner(channel_id):
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute("SELECT owner_id FROM channels WHERE channel_id = ?", (channel_id,))
    result = cursor.fetchone()
    conn.close()
    return result[0] if result else None

# ====== التحقق من المالك ======
def is_owner(user_id):
    return user_id == OWNER_ID

# ====== أوامر البوت ======
async def start(update: Update, context):
    user = update.effective_user
    await update.message.reply_html(
        f"مرحباً {user.mention_html()}!\n"
        "أنا بوت لمراقبة تفاعلات قناتك. أضفني كمسؤول في قناتك ثم أضف قناتك إليّ باستخدام أمر /add_channel."
    )
    if is_owner(user.id):
        await update.message.reply_text(
            "أنت مالك البوت. يمكنك استخدام لوحة التحكم عن طريق /panel."
        )

async def add_channel(update: Update, context):
    if not is_owner(update.effective_user.id):
        await update.message.reply_text("عذراً، هذه الوظيفة متاحة لمالك البوت فقط.")
        return

    await update.message.reply_text(
        "الرجاء إرسال معرف قناتك (Chat ID) أو رابطها العام.\n"
        "مثال: `-1001234567890` أو `https://t.me/your_channel_link`"
    )
    # تعيين حالة للمستخدم لانتظار إدخال القناة
    context.user_data['awaiting_channel_input'] = True

async def handle_channel_input(update: Update, context):
    if not is_owner(update.effective_user.id) or not context.user_data.get('awaiting_channel_input'):
        return

    channel_input = update.message.text.strip()
    channel_id = None

    if channel_input.startswith('-100') and channel_input[1:].isdigit():
        channel_id = channel_input
    elif channel_input.startswith('https://t.me/'):
        # محاولة استخلاص اسم المستخدم للقناة من الرابط
        channel_username = channel_input.split('/')[-1]
        try:
            # استخدام get_chat للحصول على معلومات القناة ومعرفها
            chat = await context.bot.get_chat(f"@{channel_username}")
            channel_id = str(chat.id)
            channel_title = chat.title
        except Exception as e:
            await update.message.reply_text(f"لم أتمكن من العثور على القناة باستخدام هذا الرابط. يرجى التأكد من صحة الرابط وأن البوت مشرف فيها. الخطأ: {e}")
            context.user_data['awaiting_channel_input'] = False
            return
    else:
        await update.message.reply_text(
            "تنسيق معرف القناة أو الرابط غير صحيح. يرجى المحاولة مرة أخرى.\n"
            "مثال: `-1001234567890` أو `https://t.me/your_channel_link`"
        )
        return

    # إذا تم الحصول على channel_id، حاول الحصول على عنوان القناة
    if channel_id:
        try:
            chat = await context.bot.get_chat(channel_id)
            channel_title = chat.title
            # تحقق مما إذا كان البوت مشرفًا في القناة
            bot_member = await chat.get_member(context.bot.id)
            if not bot_member.can_post_messages: # يمكن تعديل الصلاحية المطلوبة
                await update.message.reply_text(
                    f"الرجاء التأكد من أنني مشرف في قناة '{channel_title}' ولدّي صلاحيات كافية (على الأقل قراءة الرسائل)."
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
                "الرجاء التأكد من صحة المعرف وأن البوت مشرف في القناة. "
                f"الخطأ: {e}"
            )
        finally:
            context.user_data['awaiting_channel_input'] = False

# ====== لوحة التحكم للمالك ======
async def panel(update: Update, context):
    if not is_owner(update.effective_user.id):
        await update.message.reply_text("عذراً، هذه الوظيفة متاحة لمالك البوت فقط.")
        return

    keyboard = [
        [InlineKeyboardButton("إضافة قناة جديدة", callback_data="add_channel_panel")],
        [InlineKeyboardButton("قنواتي المُضافة", callback_data="my_channels_panel")],
        # [InlineKeyboardButton("إحصائيات", callback_data="stats_panel")], # ميزة مستقبلية
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)

    await update.message.reply_text("أهلاً بك في لوحة التحكم الخاصة بالمالك:", reply_markup=reply_markup)

async def panel_callback_handler(update: Update, context):
    query = update.callback_query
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
    elif query.data.startswith("remove_channel_"):
        channel_to_remove_id = query.data.split('_', 2)[-1]
        channel_info = await context.bot.get_chat(channel_to_remove_id)
        channel_title = channel_info.title
        if remove_channel_from_db(channel_to_remove_id, query.from_user.id):
            await query.edit_message_text(f"تمت إزالة القناة '{channel_title}' بنجاح.")
        else:
            await query.edit_message_text(f"لم أتمكن من إزالة القناة '{channel_title}'. قد لا تكون موجودة أو لا تملك الصلاحية.")
        # بعد الإزالة، قم بتحديث قائمة القنوات
        await panel_callback_handler(update, context) # استدعاء مجدد لعرض القائمة المحدثة
    elif query.data == "back_to_panel":
        await panel(query, context) # العودة للوحة التحكم الرئيسية


# ====== معالج التفاعلات (Reactions) ======
async def handle_channel_post(update: Update, context):
    # نتأكد أن الرسالة هي رسالة قناة (channel post) ولها تفاعلات (reactions)
    if update.channel_post and update.channel_post.reactions:
        chat_id = update.channel_post.chat.id
        # تحقق مما إذا كانت القناة مسجلة لدينا
        owner_id = get_channel_owner(chat_id)
        if not owner_id:
            return # هذه القناة ليست مسجلة لدينا

        # التفاعلات قد تكون قائمة من ReactionCount
        # Telegram API Reference: https://core.telegram.org/bots/api#reactioncount
        
        # NOTE: The current `telegram` library (python-telegram-bot) might not directly expose
        #       the `voter_count` or `chosen_reaction` in the `update.channel_post.reactions`
        #       object for *individual reactions*. It mostly shows aggregated counts.
        #       To get *who* reacted, we need to monitor `MessageReactionUpdated` updates.
        #       The initial request was about *who* reacted, not just the count.

        # So, for "who reacted", we need `MessageReactionUpdated` handler.
        # The `update.channel_post.reactions` refers to the *aggregate* reactions for a post.
        # For the bot's purpose (who reacted), we will mainly use `MessageReactionUpdated`.
        pass # سنترك هذا المعالج هنا احتياطياً ولكن التركيز سيكون على `handle_message_reaction_updated`

async def handle_message_reaction_updated(update: Update, context):
    if update.message_reaction:
        reaction_update = update.message_reaction
        chat_id = reaction_update.chat.id
        message_id = reaction_update.message_id
        user_id = reaction_update.user.id if reaction_update.user else None # المتفاعل

        # إذا كانت القناة هي قناة، وليس محادثة خاصة
        if chat_id < 0: # Chat IDs for channels/groups are negative
            owner_id = get_channel_owner(chat_id)
            if not owner_id:
                return # هذه القناة ليست مسجلة لدينا

            user_info = reaction_update.user # يمكن أن يكون User أو None
            # إذا كان التفاعل من قناة مجهولة (Anonymous), لن يكون هناك user_id
            if user_info is None:
                # حاليا، Telegram لا يوفر تفاصيل عن المستخدمين المجهولين الذين يتفاعلون.
                # يمكننا الإشارة إلى أن المتفاعل مجهول.
                user_details = "مستخدم مجهول (Anonymous User)"
                username_text = ""
            else:
                first_name = user_info.first_name
                last_name = user_info.last_name if user_info.last_name else ""
                full_name = f"{first_name} {last_name}".strip()
                username = user_info.username
                username_text = f"@{username}" if username else "لا يوجد اسم مستخدم"
                user_details = f"{full_name} (ID: {user_id})"

            # الحصول على التفاعلات الجديدة التي أضافها المستخدم (قد تكون فارغة إذا قام بإزالة تفاعل)
            new_reactions = reaction_update.new_reactions
            # الحصول على التفاعلات القديمة التي كانت موجودة (قد تكون فارغة إذا كان هذا أول تفاعل)
            old_reactions = reaction_update.old_reactions

            # لتحديد التفاعل "المُضاف" (إذا كان المستخدم قد أضاف تفاعلاً جديداً)
            added_reactions = [r for r in new_reactions if r not in old_reactions]
            # لتحديد التفاعل "المُزال" (إذا كان المستخدم قد أزال تفاعلاً)
            removed_reactions = [r for r in old_reactions if r not in new_reactions]

            # سنركز على التفاعلات المُضافة، لأن هذا هو طلبك الأساسي
            if added_reactions:
                for reaction in added_reactions:
                    emoji_type = ""
                    if reaction.type == 'emoji':
                        emoji_type = f"إيموجي عادي: {reaction.emoji}"
                    elif reaction.type == 'custom_emoji':
                        # هنا يمكن أن تكون النجوم أو الملصقات الخاصة
                        # `custom_emoji_id` هو معرف الملصق الخاص
                        # إذا كان معرف نجمة، فستكون نجمة
                        emoji_type = f"ملصق خاص/نجمة: (ID: {reaction.custom_emoji_id})"
                        # يمكننا محاولة الحصول على الملصق نفسه إذا أردنا عرضه
                        # sticker_set = await context.bot.get_custom_emoji_stickers([reaction.custom_emoji_id])
                        # if sticker_set:
                        #     emoji_type += f" {sticker_set[0].emoji}" # لو أردنا عرض الإيموجي المقابل للملصق
                        # TODO: يمكن تحسين الكشف عن "النجوم" هنا بناءً على ID معين أو نمط معين
                        #       ولكن Telegram لا يوفر API مباشر للتمييز بين الملصق والنجمة بهذا الشكل
                        #       غالباً النجمة لها custom_emoji_id محدد أو يتم التعامل معها كملصق خاص
                        #       يمكننا افتراض أن أي custom_emoji_id غير معروف هو نجمة إذا لم يتم تحديدها بوضوح كملصق
                    
                    message = (
                        f"👋 **تفاعل جديد في قناتك!**\n\n"
                        f"**القناة:** {reaction_update.chat.title} (`{chat_id}`)\n"
                        f"**الرسالة:** [الرابط](https://t.me/c/{str(chat_id)[4:]}/{message_id})\n" # رابط الرسالة
                        f"**المتفاعل:** {user_details}\n"
                        f"**@{username_text}**\n"
                        f"**نوع التفاعل:** {emoji_type}\n"
                        f"**الوقت:** {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"
                    )
                    
                    # إرسال الرسالة إلى مالك القناة
                    await context.bot.send_message(
                        chat_id=owner_id,
                        text=message,
                        parse_mode=ParseMode.MARKDOWN,
                        disable_web_page_preview=True # لمنع معاينة الرابط إذا كان موجوداً
                    )
            elif removed_reactions:
                # يمكننا أيضاً إرسال إشعار عند إزالة تفاعل، ولكن الطلب الأساسي هو للإضافات
                for reaction in removed_reactions:
                    emoji_type = ""
                    if reaction.type == 'emoji':
                        emoji_type = f"إيموجي عادي: {reaction.emoji}"
                    elif reaction.type == 'custom_emoji':
                        emoji_type = f"ملصق خاص/نجمة: (ID: {reaction.custom_emoji_id})"
                    
                    message = (
                        f"❌ **تمت إزالة تفاعل في قناتك!**\n\n"
                        f"**القناة:** {reaction_update.chat.title} (`{chat_id}`)\n"
                        f"**الرسالة:** [الرابط](https://t.me/c/{str(chat_id)[4:]}/{message_id})\n" # رابط الرسالة
                        f"**المتفاعل:** {user_details}\n"
                        f"**@{username_text}**\n"
                        f"**نوع التفاعل:** {emoji_type}\n"
                        f"**الوقت:** {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"
                    )
                    # يمكن إرسال هذا الإشعار أيضاً إذا أردت متابعة الإزالة
                    # await context.bot.send_message(
                    #     chat_id=owner_id,
                    #     text=message,
                    #     parse_mode=ParseMode.MARKDOWN,
                    #     disable_web_page_preview=True
                    # )

# ====== وظيفة بدء البوت الرئيسية ======
def main():
    init_db() # تهيئة قاعدة البيانات عند بدء البوت

    # إنشاء Application builder
    application = Application.builder().token(BOT_TOKEN).build()

    # إضافة المعالجات (Handlers)
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("add_channel", add_channel))
    application.add_handler(CommandHandler("panel", panel))

    # معالج للرسائل النصية التي يتم إرسالها بعد أمر add_channel
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_channel_input))
    
    # معالج لاستقبال تحديثات التفاعل مع الرسائل (Reactions)
    application.add_handler(MessageHandler(filters.REACTION, handle_message_reaction_updated))
    # هذا المعالج يستخدم لتحديثات رسائل القنوات، لكن التفاعلات الفردية تظهر في REACTION
    # application.add_handler(MessageHandler(filters.ChatType.CHANNEL & filters.UpdateType.CHANNEL_POST, handle_channel_post))

    # معالج للاستجابة لأزرار Inline Keyboard
    application.add_handler(CallbackQueryHandler(panel_callback_handler))

    # بدء تشغيل البوت
    logger.info("Bot started polling...")
    application.run_polling(allowed_updates=Update.ALL_TYPES) # استلام جميع أنواع التحديثات

if __name__ == '__main__':
    main()