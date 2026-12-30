import os
import re
from datetime import datetime
from functools import wraps

import psycopg2
from psycopg2 import Error
import telebot
from telebot import types

BOT_TOKEN = os.environ.get("BOT_TOKEN")
DB_URI = os.environ.get("DB_URI")
ADMIN_USERNAME = os.environ.get("ADMIN_USERNAME")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD")

bot = telebot.TeleBot(BOT_TOKEN)

# دیکشنری برای ذخیره وضعیت لاگین کاربران
user_sessions = {}

# الگوهای اعتبارسنجی مطابق با قیود CHECK در دیتابیس
AU_ID_PATTERN = re.compile(r'^[0-9]{3}-[0-9]{2}-[0-9]{4}$')
ZIP_PATTERN = re.compile(r'^[0-9]{5}$')
VALID_FIXED_PUB_IDS = {'1389', '0736', '0877', '1622', '1756'}
PUB_ID_PATTERN = re.compile(r'^99[0-9]{2}$')


def is_valid_pub_id(pub_id):
    return pub_id in VALID_FIXED_PUB_IDS or bool(PUB_ID_PATTERN.match(pub_id))


def check_login(chat_id):
    return user_sessions.get(chat_id, False)


def login_required(func):
    @wraps(func)
    def wrapper(message, *args, **kwargs):
        if not check_login(message.chat.id):
            bot.send_message(message.chat.id, "لطفاً ابتدا وارد سیستم شوید.")
            ask_for_username(message)
            return
        return func(message, *args, **kwargs)
    return wrapper


def get_db_connection():
    try:
        return psycopg2.connect(DB_URI)
    except Error as e:
        print(f"خطا در اتصال به پایگاه داده: {e}")
        return None


def create_tables():
    conn = get_db_connection()
    if conn is None:
        return
    try:
        cur = conn.cursor()

        # تعریف دامنه‌های سفارشی در صورت نبودن
        cur.execute("""
            DO $$
            BEGIN
                IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'id_type') THEN
                    CREATE DOMAIN id_type AS VARCHAR(11);
                END IF;
                IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'tid_type') THEN
                    CREATE DOMAIN tid_type AS VARCHAR(6);
                END IF;
            END $$;
        """)

        cur.execute("""
            CREATE TABLE IF NOT EXISTS authors (
                au_id      id_type
                    CONSTRAINT upkcl_auidind PRIMARY KEY
                    CHECK (au_id ~ '^[0-9]{3}-[0-9]{2}-[0-9]{4}$'),
                au_lname   VARCHAR(40) NOT NULL,
                au_fname   VARCHAR(20) NOT NULL,
                phone      CHAR(12)    NOT NULL DEFAULT 'UNKNOWN',
                address    VARCHAR(40) NULL,
                city       VARCHAR(20) NULL,
                state      CHAR(2)     NULL,
                zip        CHAR(5)     NULL
                    CHECK (zip ~ '^[0-9]{5}$'),
                contract   BOOLEAN     NOT NULL
            );
        """)

        cur.execute("""
            CREATE TABLE IF NOT EXISTS publishers (
                pub_id    CHAR(4) NOT NULL
                    CONSTRAINT upkcl_pubind PRIMARY KEY
                    CHECK (pub_id IN ('1389', '0736', '0877', '1622', '1756') OR pub_id ~ '^99[0-9]{2}$'),
                pub_name  VARCHAR(40) NULL,
                city      VARCHAR(20) NULL,
                state     CHAR(2)     NULL,
                country   VARCHAR(30) NULL DEFAULT 'USA'
            );
        """)

        cur.execute("""
            CREATE TABLE IF NOT EXISTS titles (
                title_id   tid_type
                    CONSTRAINT upkcl_titleidind PRIMARY KEY,
                title      VARCHAR(80)    NOT NULL,
                type       CHAR(12)       NOT NULL DEFAULT 'UNDECIDED',
                pub_id     CHAR(4)        NULL
                    REFERENCES publishers(pub_id),
                price      NUMERIC(10, 2) NULL,
                advance    NUMERIC(10, 2) NULL,
                royalty    INTEGER        NULL,
                ytd_sales  INTEGER        NULL,
                notes      VARCHAR(200)   NULL,
                pubdate    TIMESTAMP      NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
        """)

        cur.execute("""
            CREATE TABLE IF NOT EXISTS titleauthor (
                au_id      id_type  REFERENCES authors(au_id),
                title_id   tid_type REFERENCES titles(title_id),
                au_ord     SMALLINT NULL CHECK (au_ord >= 0),
                royaltyper INTEGER  NULL,
                CONSTRAINT upkcl_taind PRIMARY KEY (au_id, title_id)
            );
        """)

        conn.commit()
        print("جداول با موفقیت ایجاد یا بررسی شدند.")
        cur.close()
    except Error as e:
        conn.rollback()
        print(f"خطا در ایجاد جداول: {e}")
    finally:
        if conn:
            conn.close()


def send_long_message(chat_id, text, reply_markup=None):
    """جلوگیری از خطای محدودیت ۴۰۹۶ کاراکتر در تلگرام"""
    max_len = 4000
    for i in range(0, len(text), max_len):
        markup = reply_markup if i + max_len >= len(text) else None
        bot.send_message(chat_id, text[i:i + max_len], reply_markup=markup)


def parse_optional_text(text):
    val = (text or "").strip()
    if val in ("", "-", "رد", "ندارد"):
        return None
    return val


def login_menu():
    markup = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=1)
    markup.add(types.KeyboardButton('ورود به سیستم'))
    return markup


def main_menu():
    markup = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    buttons = [
        types.KeyboardButton('لیست نویسندگان'),
        types.KeyboardButton('ثبت نویسنده'),
        types.KeyboardButton('لیست ناشران'),
        types.KeyboardButton('ثبت ناشر'),
        types.KeyboardButton('لیست کتاب‌ها'),
        types.KeyboardButton('ثبت کتاب'),
        types.KeyboardButton('لیست روابط کتاب-نویسنده'),
        types.KeyboardButton('ثبت رابطه کتاب-نویسنده'),
        types.KeyboardButton('گزارش ترکیبی کتاب‌ها (JOIN)'),
        types.KeyboardButton('خروج از سیستم'),
    ]
    markup.add(*buttons)
    return markup


# -------------------- ورود و خروج --------------------

@bot.message_handler(commands=['start', 'login'])
def start_command(message):
    chat_id = message.chat.id
    if check_login(chat_id):
        send_welcome(message)
        return
    bot.send_message(
        chat_id,
        "به سیستم مدیریت انتشارات خوش آمدید!\nلطفاً برای ادامه وارد سیستم شوید:",
        reply_markup=login_menu()
    )


@bot.message_handler(func=lambda message: message.text == 'ورود به سیستم')
def ask_for_username(message):
    msg = bot.send_message(
        message.chat.id,
        "نام کاربری را وارد کنید:",
        reply_markup=types.ReplyKeyboardRemove()
    )
    bot.register_next_step_handler(msg, process_username)


def process_username(message):
    username = (message.text or "").strip()
    msg = bot.send_message(message.chat.id, "رمز عبور را وارد کنید:")
    bot.register_next_step_handler(msg, process_password, username)


def process_password(message, username):
    chat_id = message.chat.id
    password = (message.text or "").strip()

    if username == ADMIN_USERNAME and password == ADMIN_PASSWORD:
        user_sessions[chat_id] = True
        bot.send_message(chat_id, "ورود موفقیت‌آمیز بود!")
        send_welcome(message)
    else:
        bot.send_message(chat_id, "نام کاربری یا رمز عبور اشتباه است.")
        ask_for_username(message)


@bot.message_handler(func=lambda message: message.text == 'خروج از سیستم')
@login_required
def logout_command(message):
    chat_id = message.chat.id
    user_sessions.pop(chat_id, None)
    bot.send_message(chat_id, "با موفقیت از سیستم خارج شدید.", reply_markup=login_menu())


@bot.message_handler(commands=['menu', 'help'])
@login_required
def send_welcome(message):
    bot.send_message(
        message.chat.id,
        "سیستم مدیریت انتشارات\nلطفاً یکی از گزینه‌های زیر را انتخاب کنید:\n(در فیلدهای اختیاری می‌توانید - بفرستید)",
        reply_markup=main_menu()
    )


# -------------------- 1. جدول authors --------------------

@bot.message_handler(func=lambda message: message.text == 'لیست نویسندگان')
@login_required
def list_authors(message):
    conn = get_db_connection()
    if conn is None:
        bot.send_message(message.chat.id, "خطا در اتصال به پایگاه داده.")
        return

    try:
        cur = conn.cursor()
        cur.execute("""
            SELECT au_id, au_fname, au_lname, phone, city, state, zip, contract
            FROM authors
            ORDER BY au_lname, au_fname
        """)
        rows = cur.fetchall()
        cur.close()

        if not rows:
            bot.send_message(message.chat.id, "هیچ نویسنده‌ای ثبت نشده است.")
            return

        response = "لیست نویسندگان:\n\n"
        for r in rows:
            contract_txt = "بله" if r[7] else "خیر"
            response += (
                f"کد: {r[0]}\n"
                f"نام: {r[1]} {r[2]}\n"
                f"تلفن: {(r[3] or '').strip()}\n"
                f"شهر/ایالت/کدپستی: {r[4] or '-'} / {(r[5] or '-').strip()} / {(r[6] or '-').strip()}\n"
                f"قرارداد فعال: {contract_txt}\n"
                + "-" * 30 + "\n"
            )
        send_long_message(message.chat.id, response)
    except Error as e:
        bot.send_message(message.chat.id, f"خطا در دریافت نویسندگان: {e}")
    finally:
        if conn:
            conn.close()


@bot.message_handler(func=lambda message: message.text == 'ثبت نویسنده')
@login_required
def add_author_start(message):
    msg = bot.send_message(
        message.chat.id,
        "کد نویسنده (au_id) را با فرمت XXX-XX-XXXX وارد کنید (مثال: 123-45-6789):"
    )
    bot.register_next_step_handler(msg, process_au_id)


def process_au_id(message):
    au_id = (message.text or "").strip()
    if not AU_ID_PATTERN.match(au_id):
        bot.send_message(message.chat.id, "فرمت au_id نامعتبر است. باید شبیه 123-45-6789 باشد.", reply_markup=main_menu())
        return
    msg = bot.send_message(message.chat.id, "نام کوچک نویسنده (au_fname) را وارد کنید:")
    bot.register_next_step_handler(msg, process_au_fname, au_id)


def process_au_fname(message, au_id):
    au_fname = (message.text or "").strip()
    if not au_fname or len(au_fname) > 20:
        bot.send_message(message.chat.id, "نام نامعتبر است (حداکثر ۲۰ کاراکتر).", reply_markup=main_menu())
        return
    msg = bot.send_message(message.chat.id, "نام خانوادگی نویسنده (au_lname) را وارد کنید:")
    bot.register_next_step_handler(msg, process_au_lname, au_id, au_fname)


def process_au_lname(message, au_id, au_fname):
    au_lname = (message.text or "").strip()
    if not au_lname or len(au_lname) > 40:
        bot.send_message(message.chat.id, "نام خانوادگی نامعتبر است (حداکثر ۴۰ کاراکتر).", reply_markup=main_menu())
        return
    msg = bot.send_message(message.chat.id, "تلفن (حداکثر ۱۲ کاراکتر، برای پیش‌فرض UNKNOWN علامت - بفرستید):")
    bot.register_next_step_handler(msg, process_au_phone, au_id, au_fname, au_lname)


def process_au_phone(message, au_id, au_fname, au_lname):
    phone = parse_optional_text(message.text) or 'UNKNOWN'
    if len(phone) > 12:
        phone = phone[:12]
    msg = bot.send_message(message.chat.id, "آدرس (اختیاری، برای رد کردن - بفرستید):")
    bot.register_next_step_handler(msg, process_au_address, au_id, au_fname, au_lname, phone)


def process_au_address(message, au_id, au_fname, au_lname, phone):
    address = parse_optional_text(message.text)
    if address and len(address) > 40:
        address = address[:40]
    msg = bot.send_message(message.chat.id, "شهر (اختیاری، برای رد کردن - بفرستید):")
    bot.register_next_step_handler(msg, process_au_city, au_id, au_fname, au_lname, phone, address)


def process_au_city(message, au_id, au_fname, au_lname, phone, address):
    city = parse_optional_text(message.text)
    if city and len(city) > 20:
        city = city[:20]
    msg = bot.send_message(message.chat.id, "کد ایالت ۲ حرفی مثل CA (اختیاری، برای رد کردن - بفرستید):")
    bot.register_next_step_handler(msg, process_au_state, au_id, au_fname, au_lname, phone, address, city)


def process_au_state(message, au_id, au_fname, au_lname, phone, address, city):
    state = parse_optional_text(message.text)
    if state:
        state = state.upper()[:2]
    msg = bot.send_message(message.chat.id, "کد پستی ۵ رقمی مثل 94105 (اختیاری، برای رد کردن - بفرستید):")
    bot.register_next_step_handler(msg, process_au_zip, au_id, au_fname, au_lname, phone, address, city, state)


def process_au_zip(message, au_id, au_fname, au_lname, phone, address, city, state):
    zip_code = parse_optional_text(message.text)
    if zip_code and not ZIP_PATTERN.match(zip_code):
        bot.send_message(message.chat.id, "کد پستی باید دقیقاً ۵ رقم باشد.", reply_markup=main_menu())
        return
    msg = bot.send_message(message.chat.id, "آیا قرارداد دارد؟ (بله / خیر یا true / false):")
    bot.register_next_step_handler(msg, process_au_contract, au_id, au_fname, au_lname, phone, address, city, state, zip_code)


def process_au_contract(message, au_id, au_fname, au_lname, phone, address, city, state, zip_code):
    val = (message.text or "").strip().lower()
    if val in ('بله', 'true', '1', 'yes', 'y'):
        contract = True
    elif val in ('خیر', 'false', '0', 'no', 'n'):
        contract = False
    else:
        bot.send_message(message.chat.id, "لطفاً فقط «بله» یا «خیر» وارد کنید.", reply_markup=main_menu())
        return

    conn = get_db_connection()
    if conn is None:
        bot.send_message(message.chat.id, "خطا در اتصال به پایگاه داده.", reply_markup=main_menu())
        return

    try:
        cur = conn.cursor()
        cur.execute("""
            INSERT INTO authors (au_id, au_lname, au_fname, phone, address, city, state, zip, contract)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
        """, (au_id, au_lname, au_fname, phone, address, city, state, zip_code, contract))
        conn.commit()
        cur.close()
        bot.send_message(message.chat.id, f"نویسنده {au_fname} {au_lname} با کد {au_id} ثبت شد.", reply_markup=main_menu())
    except Error as e:
        conn.rollback()
        bot.send_message(message.chat.id, f"خطا در ثبت نویسنده: {e}", reply_markup=main_menu())
    finally:
        if conn:
            conn.close()


# -------------------- 2. جدول publishers --------------------

@bot.message_handler(func=lambda message: message.text == 'لیست ناشران')
@login_required
def list_publishers(message):
    conn = get_db_connection()
    if conn is None:
        bot.send_message(message.chat.id, "خطا در اتصال به پایگاه داده.")
        return

    try:
        cur = conn.cursor()
        cur.execute("""
            SELECT pub_id, pub_name, city, state, country
            FROM publishers
            ORDER BY pub_id
        """)
        rows = cur.fetchall()
        cur.close()

        if not rows:
            bot.send_message(message.chat.id, "هیچ ناشری ثبت نشده است.")
            return

        response = "لیست ناشران:\n\n"
        for r in rows:
            response += (
                f"کد ناشر: {r[0].strip()}\n"
                f"نام: {r[1] or '-'}\n"
                f"مکان: {r[2] or '-'}, {(r[3] or '-').strip()}, {r[4] or '-'}\n"
                + "-" * 30 + "\n"
            )
        send_long_message(message.chat.id, response)
    except Error as e:
        bot.send_message(message.chat.id, f"خطا در دریافت ناشران: {e}")
    finally:
        if conn:
            conn.close()


@bot.message_handler(func=lambda message: message.text == 'ثبت ناشر')
@login_required
def add_publisher_start(message):
    msg = bot.send_message(
        message.chat.id,
        "کد ناشر (pub_id) را وارد کنید:\nمجاز: یکی از (1389, 0736, 0877, 1622, 1756) یا عدد ۴ رقمی با شروع 99 (مثل 9901)"
    )
    bot.register_next_step_handler(msg, process_pub_id)


def process_pub_id(message):
    pub_id = (message.text or "").strip()
    if not is_valid_pub_id(pub_id):
        bot.send_message(message.chat.id, "کد ناشر طبق قید CHECK معتبر نیست.", reply_markup=main_menu())
        return
    msg = bot.send_message(message.chat.id, "نام ناشر (pub_name) را وارد کنید (اختیاری، یا -):")
    bot.register_next_step_handler(msg, process_pub_name, pub_id)


def process_pub_name(message, pub_id):
    pub_name = parse_optional_text(message.text)
    if pub_name and len(pub_name) > 40:
        pub_name = pub_name[:40]
    msg = bot.send_message(message.chat.id, "شهر (اختیاری، یا -):")
    bot.register_next_step_handler(msg, process_pub_city, pub_id, pub_name)


def process_pub_city(message, pub_id, pub_name):
    city = parse_optional_text(message.text)
    if city and len(city) > 20:
        city = city[:20]
    msg = bot.send_message(message.chat.id, "کد ایالت ۲ حرفی (اختیاری، یا -):")
    bot.register_next_step_handler(msg, process_pub_state, pub_id, pub_name, city)


def process_pub_state(message, pub_id, pub_name, city):
    state = parse_optional_text(message.text)
    if state:
        state = state.upper()[:2]
    msg = bot.send_message(message.chat.id, "کشور (برای پیش‌فرض USA علامت - بفرستید):")
    bot.register_next_step_handler(msg, process_pub_country, pub_id, pub_name, city, state)


def process_pub_country(message, pub_id, pub_name, city, state):
    country = parse_optional_text(message.text) or 'USA'
    if len(country) > 30:
        country = country[:30]

    conn = get_db_connection()
    if conn is None:
        bot.send_message(message.chat.id, "خطا در اتصال به پایگاه داده.", reply_markup=main_menu())
        return

    try:
        cur = conn.cursor()
        cur.execute("""
            INSERT INTO publishers (pub_id, pub_name, city, state, country)
            VALUES (%s, %s, %s, %s, %s)
        """, (pub_id, pub_name, city, state, country))
        conn.commit()
        cur.close()
        bot.send_message(message.chat.id, f"ناشر {pub_name or pub_id} با موفقیت ثبت شد.", reply_markup=main_menu())
    except Error as e:
        conn.rollback()
        bot.send_message(message.chat.id, f"خطا در ثبت ناشر: {e}", reply_markup=main_menu())
    finally:
        if conn:
            conn.close()


# -------------------- 3. جدول titles --------------------

@bot.message_handler(func=lambda message: message.text == 'لیست کتاب‌ها')
@login_required
def list_titles(message):
    conn = get_db_connection()
    if conn is None:
        bot.send_message(message.chat.id, "خطا در اتصال به پایگاه داده.")
        return

    try:
        cur = conn.cursor()
        cur.execute("""
            SELECT title_id, title, type, pub_id, price, ytd_sales, pubdate
            FROM titles
            ORDER BY title_id
        """)
        rows = cur.fetchall()
        cur.close()

        if not rows:
            bot.send_message(message.chat.id, "هیچ کتابی ثبت نشده است.")
            return

        response = "لیست کتاب‌ها (titles):\n\n"
        for r in rows:
            pubdate = r[6].strftime('%Y-%m-%d') if r[6] else '-'
            price = f"{r[4]}" if r[4] is not None else '-'
            sales = f"{r[5]}" if r[5] is not None else '-'
            response += (
                f"کد کتاب: {r[0]}\n"
                f"عنوان: {r[1]}\n"
                f"دسته‌بندی: {(r[2] or '').strip()}\n"
                f"کد ناشر: {(r[3] or '-').strip()}\n"
                f"قیمت: {price} | فروش سال: {sales}\n"
                f"تاریخ انتشار: {pubdate}\n"
                + "-" * 30 + "\n"
            )
        send_long_message(message.chat.id, response)
    except Error as e:
        bot.send_message(message.chat.id, f"خطا در دریافت کتاب‌ها: {e}")
    finally:
        if conn:
            conn.close()


@bot.message_handler(func=lambda message: message.text == 'ثبت کتاب')
@login_required
def add_title_start(message):
    msg = bot.send_message(message.chat.id, "کد کتاب (title_id، حداکثر ۶ کاراکتر مثل BU1032) را وارد کنید:")
    bot.register_next_step_handler(msg, process_title_id)


def process_title_id(message):
    title_id = (message.text or "").strip()
    if not title_id or len(title_id) > 6:
        bot.send_message(message.chat.id, "title_id باید بین ۱ تا ۶ کاراکتر باشد.", reply_markup=main_menu())
        return
    msg = bot.send_message(message.chat.id, "عنوان کتاب (title) را وارد کنید:")
    bot.register_next_step_handler(msg, process_title_name, title_id)


def process_title_name(message, title_id):
    title = (message.text or "").strip()
    if not title or len(title) > 80:
        bot.send_message(message.chat.id, "عنوان نامعتبر است (حداکثر ۸۰ کاراکتر).", reply_markup=main_menu())
        return
    msg = bot.send_message(message.chat.id, "دسته‌بندی (type، حداکثر ۱۲ کاراکتر؛ برای UNDECIDED علامت - بفرستید):")
    bot.register_next_step_handler(msg, process_title_type, title_id, title)


def process_title_type(message, title_id, title):
    t_type = parse_optional_text(message.text) or 'UNDECIDED'
    if len(t_type) > 12:
        t_type = t_type[:12]
    msg = bot.send_message(message.chat.id, "کد ناشر (pub_id) که قبلاً ثبت شده (اختیاری، یا -):")
    bot.register_next_step_handler(msg, process_title_pub_id, title_id, title, t_type)


def process_title_pub_id(message, title_id, title, t_type):
    pub_id = parse_optional_text(message.text)
    msg = bot.send_message(message.chat.id, "قیمت کتاب (مثلاً 19.99، اختیاری یا -):")
    bot.register_next_step_handler(msg, process_title_price, title_id, title, t_type, pub_id)


def process_title_price(message, title_id, title, t_type, pub_id):
    price_txt = parse_optional_text(message.text)
    price = None
    if price_txt is not None:
        try:
            price = float(price_txt)
        except ValueError:
            bot.send_message(message.chat.id, "قیمت باید عدد باشد.", reply_markup=main_menu())
            return
    msg = bot.send_message(message.chat.id, "مبلغ پیش‌پرداخت (advance، اختیاری یا -):")
    bot.register_next_step_handler(msg, process_title_advance, title_id, title, t_type, pub_id, price)


def process_title_advance(message, title_id, title, t_type, pub_id, price):
    adv_txt = parse_optional_text(message.text)
    advance = None
    if adv_txt is not None:
        try:
            advance = float(adv_txt)
        except ValueError:
            bot.send_message(message.chat.id, "مبلغ پیش‌پرداخت باید عدد باشد.", reply_markup=main_menu())
            return
    msg = bot.send_message(message.chat.id, "درصد حق‌التألیف (royalty عدد صحیح، اختیاری یا -):")
    bot.register_next_step_handler(msg, process_title_royalty, title_id, title, t_type, pub_id, price, advance)


def process_title_royalty(message, title_id, title, t_type, pub_id, price, advance):
    roy_txt = parse_optional_text(message.text)
    royalty = None
    if roy_txt is not None:
        try:
            royalty = int(roy_txt)
        except ValueError:
            bot.send_message(message.chat.id, "royalty باید عدد صحیح باشد.", reply_markup=main_menu())
            return
    msg = bot.send_message(message.chat.id, "تعداد فروش سال (ytd_sales عدد صحیح، اختیاری یا -):")
    bot.register_next_step_handler(msg, process_title_sales, title_id, title, t_type, pub_id, price, advance, royalty)


def process_title_sales(message, title_id, title, t_type, pub_id, price, advance, royalty):
    sales_txt = parse_optional_text(message.text)
    ytd_sales = None
    if sales_txt is not None:
        try:
            ytd_sales = int(sales_txt)
        except ValueError:
            bot.send_message(message.chat.id, "ytd_sales باید عدد صحیح باشد.", reply_markup=main_menu())
            return
    msg = bot.send_message(message.chat.id, "توضیحات (notes، اختیاری یا -):")
    bot.register_next_step_handler(msg, process_title_notes, title_id, title, t_type, pub_id, price, advance, royalty, ytd_sales)


def process_title_notes(message, title_id, title, t_type, pub_id, price, advance, royalty, ytd_sales):
    notes = parse_optional_text(message.text)
    if notes and len(notes) > 200:
        notes = notes[:200]

    conn = get_db_connection()
    if conn is None:
        bot.send_message(message.chat.id, "خطا در اتصال به پایگاه داده.", reply_markup=main_menu())
        return

    try:
        cur = conn.cursor()
        cur.execute("""
            INSERT INTO titles (title_id, title, type, pub_id, price, advance, royalty, ytd_sales, notes, pubdate)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        """, (title_id, title, t_type, pub_id, price, advance, royalty, ytd_sales, notes, datetime.now()))
        conn.commit()
        cur.close()
        bot.send_message(message.chat.id, f"کتاب «{title}» با کد {title_id} ثبت شد.", reply_markup=main_menu())
    except Error as e:
        conn.rollback()
        bot.send_message(message.chat.id, f"خطا در ثبت کتاب: {e}", reply_markup=main_menu())
    finally:
        if conn:
            conn.close()


# -------------------- 4. جدول titleauthor --------------------

@bot.message_handler(func=lambda message: message.text == 'لیست روابط کتاب-نویسنده')
@login_required
def list_titleauthor(message):
    conn = get_db_connection()
    if conn is None:
        bot.send_message(message.chat.id, "خطا در اتصال به پایگاه داده.")
        return

    try:
        cur = conn.cursor()
        cur.execute("""
            SELECT ta.au_id, a.au_fname, a.au_lname, ta.title_id, t.title, ta.au_ord, ta.royaltyper
            FROM titleauthor ta
            JOIN authors a ON ta.au_id = a.au_id
            JOIN titles t ON ta.title_id = t.title_id
            ORDER BY ta.title_id, ta.au_ord NULLS LAST
        """)
        rows = cur.fetchall()
        cur.close()

        if not rows:
            bot.send_message(message.chat.id, "هیچ رابطه‌ای در titleauthor ثبت نشده است.")
            return

        response = "لیست روابط کتاب و نویسنده (titleauthor):\n\n"
        for r in rows:
            response += (
                f"کتاب: {r[4]} ({r[3]})\n"
                f"نویسنده: {r[1]} {r[2]} ({r[0]})\n"
                f"ترتیب نویسنده (au_ord): {r[5] if r[5] is not None else '-'}\n"
                f"درصد سهم (royaltyper): {r[6] if r[6] is not None else '-'}\n"
                + "-" * 30 + "\n"
            )
        send_long_message(message.chat.id, response)
    except Error as e:
        bot.send_message(message.chat.id, f"خطا در دریافت اطلاعات: {e}")
    finally:
        if conn:
            conn.close()


@bot.message_handler(func=lambda message: message.text == 'ثبت رابطه کتاب-نویسنده')
@login_required
def add_ta_start(message):
    msg = bot.send_message(message.chat.id, "کد نویسنده (au_id) ثبت‌شده را وارد کنید (مثلاً 123-45-6789):")
    bot.register_next_step_handler(msg, process_ta_au_id)


def process_ta_au_id(message):
    au_id = (message.text or "").strip()
    if not AU_ID_PATTERN.match(au_id):
        bot.send_message(message.chat.id, "فرمت au_id نامعتبر است.", reply_markup=main_menu())
        return
    msg = bot.send_message(message.chat.id, "کد کتاب (title_id) ثبت‌شده را وارد کنید (مثلاً BU1032):")
    bot.register_next_step_handler(msg, process_ta_title_id, au_id)


def process_ta_title_id(message, au_id):
    title_id = (message.text or "").strip()
    msg = bot.send_message(message.chat.id, "ترتیب نویسنده (au_ord عدد >= 0، اختیاری یا -):")
    bot.register_next_step_handler(msg, process_ta_ord, au_id, title_id)


def process_ta_ord(message, au_id, title_id):
    ord_txt = parse_optional_text(message.text)
    au_ord = None
    if ord_txt is not None:
        try:
            au_ord = int(ord_txt)
            if au_ord < 0:
                raise ValueError()
        except ValueError:
            bot.send_message(message.chat.id, "au_ord باید عدد صحیح بزرگتر یا مساوی صفر باشد.", reply_markup=main_menu())
            return
    msg = bot.send_message(message.chat.id, "درصد سهم حق‌التألیف (royaltyper عدد صحیح، اختیاری یا -):")
    bot.register_next_step_handler(msg, process_ta_royaltyper, au_id, title_id, au_ord)


def process_ta_royaltyper(message, au_id, title_id, au_ord):
    rp_txt = parse_optional_text(message.text)
    royaltyper = None
    if rp_txt is not None:
        try:
            royaltyper = int(rp_txt)
        except ValueError:
            bot.send_message(message.chat.id, "royaltyper باید عدد صحیح باشد.", reply_markup=main_menu())
            return

    conn = get_db_connection()
    if conn is None:
        bot.send_message(message.chat.id, "خطا در اتصال به پایگاه داده.", reply_markup=main_menu())
        return

    try:
        cur = conn.cursor()
        cur.execute("""
            INSERT INTO titleauthor (au_id, title_id, au_ord, royaltyper)
            VALUES (%s, %s, %s, %s)
        """, (au_id, title_id, au_ord, royaltyper))
        conn.commit()
        cur.close()
        bot.send_message(message.chat.id, f"رابطه نویسنده {au_id} و کتاب {title_id} ثبت شد.", reply_markup=main_menu())
    except Error as e:
        conn.rollback()
        bot.send_message(message.chat.id, f"خطا در ثبت رابطه: {e}", reply_markup=main_menu())
    finally:
        if conn:
            conn.close()


# -------------------- گزارش ترکیبی (JOIN روی هر ۴ جدول) --------------------

@bot.message_handler(func=lambda message: message.text == 'گزارش ترکیبی کتاب‌ها (JOIN)')
@login_required
def joined_report(message):
    conn = get_db_connection()
    if conn is None:
        bot.send_message(message.chat.id, "خطا در اتصال به پایگاه داده.")
        return

    try:
        cur = conn.cursor()
        cur.execute("""
            SELECT
                t.title_id,
                t.title,
                COALESCE(p.pub_name, 'نامشخص') AS publisher_name,
                COALESCE(
                    STRING_AGG(a.au_fname || ' ' || a.au_lname, ', ' ORDER BY ta.au_ord NULLS LAST),
                    'ثبت نشده'
                ) AS authors_list,
                t.price
            FROM titles t
            LEFT JOIN publishers p ON t.pub_id = p.pub_id
            LEFT JOIN titleauthor ta ON t.title_id = ta.title_id
            LEFT JOIN authors a ON ta.au_id = a.au_id
            GROUP BY t.title_id, t.title, p.pub_name, t.price
            ORDER BY t.title_id
        """)
        rows = cur.fetchall()
        cur.close()

        if not rows:
            bot.send_message(message.chat.id, "هنوز کتابی برای گزارش ثبت نشده است.")
            return

        response = "گزارش ترکیبی کتاب‌ها، ناشران و نویسندگان:\n\n"
        for r in rows:
            price = f"{r[4]}" if r[4] is not None else '-'
            response += (
                f"کد کتاب: {r[0]}\n"
                f"عنوان: {r[1]}\n"
                f"ناشر: {r[2]}\n"
                f"نویسنده(ها): {r[3]}\n"
                f"قیمت: {price}\n"
                + "-" * 30 + "\n"
            )
        send_long_message(message.chat.id, response)
    except Error as e:
        bot.send_message(message.chat.id, f"خطا در اجرای کوئری ترکیبی: {e}")
    finally:
        if conn:
            conn.close()


if __name__ == '__main__':
    create_tables()
    print("Running .....")
    bot.polling(none_stop=True)
