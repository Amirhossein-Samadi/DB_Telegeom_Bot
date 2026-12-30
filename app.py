import telebot
from telebot import types
import psycopg2
from psycopg2 import Error
from datetime import datetime, timedelta
import os
from dotenv import load_dotenv
from functools import wraps

load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN")
DB_URI = os.getenv("DB_URI")

ADMIN_USERNAME = os.getenv("ADMIN_USERNAME")
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD")

bot = telebot.TeleBot(BOT_TOKEN)

user_sessions = {}

def check_login(chat_id):
    return user_sessions.get(chat_id, False)

def login_required(func):
    pass