import os
import time
import datetime
import random
import threading
import sqlite3
import vk_api
from vk_api.bot_longpoll import VkBotLongPoll, VkBotEventType
from http.server import HTTPServer, BaseHTTPRequestHandler

# --- ВЕБ-СЕРВЕР ДЛЯ БЕСПЛАТНОГО ТАРИФА RENDER (прохождение Port Scan) ---
class HealthCheckHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"Bot is alive!")

    def log_message(self, format, *args):
        return  # Отключаем спам логов в консоли

def run_health_server():
    port = int(os.environ.get("PORT", 10000))
    try:
        server = HTTPServer(('0.0.0.0', port), HealthCheckHandler)
        print(f"✅ Веб-сервер запущен на порту {port}")
        server.serve_forever()
    except Exception as e:
        print(f"Ошибка запуска веб-сервера: {e}")

# Запускаем веб-сервер в отдельном фоновом потоке
threading.Thread(target=run_health_server, daemon=True).start()

# ==================== НАСТРОЙКИ ====================
TOKEN = "vk1.a.mqd-ka88OsZF-T2VZbSIuXIDi4QFc1aXq2PbElYYiCnFG_qC3z5WlJ2sxB9RhGtR5JH09uwBiH8JnIX7b4a4FY_eNky9fsp-tUceh49XHlD8ZE59uPkYqBvy80vMQlh25o6_Clg_h6oIow-lTsPa8bN2TZLPwxYDBAcnrUSCFvhGV3bb7fYR3fSK1cIjLviNn5RXkxCMEIw196_bdfCRgw"
OWNER_ID = 827394404
GROUP_ID = 240834917  # ID Группы
# ===================================================

class PRBot:
    def __init__(self, token, owner_id, group_id):
        self.token = token
        self.owner_id = owner_id
        self.group_id = group_id
        
        self.vk_session = vk_api.VkApi(token=self.token)
        self.vk = self.vk_session.get_api()
        
        self.longpoll = VkBotLongPoll(self.vk_session, self.group_id)

        self.db_conn = sqlite3.connect('pr_bot_database.db', check_same_thread=False)
        self.db_conn.row_factory = sqlite3.Row
        self.db_cursor = self.db_conn.cursor()

        self.db_cursor.execute('''
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT
            )
        ''')
        self.db_cursor.execute('''
            CREATE TABLE IF NOT EXISTS active_chats (
                peer_id INTEGER PRIMARY KEY
            )
        ''')
        self.db_conn.commit()

        default_text = (
            "💥 ОТКРЫТИЕ GROZOV RUSSIA!\n\n"
            "Мечтал о качественной игре с бонусом и функционалом? Твое время пришло! "
            "GROZOV RUSSIA — полная копия Black Russia для комфортной игры!\n\n"
            "🔥 ЧТО ЖДЕТ? Топовый стартовый бонус. Красивый форум. Уникальные роли. "
            "Стабильный онлайн и поддержка.\n\n"
            "⚡ ТРЕБУЮТСЯ: Администраторы. Лидеры гос. и крим. организаций. Медиа-партнёры. "
            "Технические специалисты.\n\n"
            "📌 ТРЕБОВАНИЯ: 13+. Грамотность. Адекватность. Желание развивать проект.\n\n"
            "🎁 МЫ ДАЕМ: Комфортную среду. Дружный коллектив. Зарплату в донат-валюте.\n\n"
            "🚀 ПОДАВАЙ ЗАЯВКУ!\n\n"
            "📝 Админы: http://forum.wh33494.web2.maze-tech.ru/index.php?forums/Администраторы.69/\n"
            "👑 Лидеры: http://forum.wh33494.web2.maze-tech.ru/index.php?forums/Лидеры.70/\n"
            "📹 Медиа/Тех: @leowyxx\n\n"
            "🌐 ССЫЛКИ:\n"
            "📢 VK: https://vk.ru/grozovrussia\n"
            "📱 TG: https://t.me/grozovrussiagame\n"
            "💻 Форум: http://forum.wh33494.web2.maze-tech.ru/index.php\n\n"
            "🏆 Присоединяйся!"
        )

        self.is_running = self.load_setting('is_running', '0') == '1'
        self.chat_delay = int(self.load_setting('chat_delay', '4'))
        self.loop_interval = int(self.load_setting('loop_interval', '30'))
        self.work_duration = int(self.load_setting('work_duration', '60'))
        self.text = self.load_setting('pr_text', default_text)
        
        self.stop_time = None
        self.worker_thread = None

        # Первичное сканирование бесед из ВК
        self.scan_chats_from_vk()

        if self.is_running:
            self.start_broadcast_thread()

    def load_setting(self, key, default):
        self.db_cursor.execute('SELECT value FROM settings WHERE key = ?', (key,))
        res = self.db_cursor.fetchone()
        return res['value'] if res else default

    def save_setting(self, key, value):
        self.db_cursor.execute('INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)', (key, str(value)))
        self.db_conn.commit()

    def get_active_chats(self):
        self.db_cursor.execute('SELECT peer_id FROM active_chats')
        return {row['peer_id'] for row in self.db_cursor.fetchall()}

    def add_chat_to_db(self, peer_id):
        try:
            self.db_cursor.execute('INSERT OR IGNORE INTO active_chats (peer_id) VALUES (?)', (peer_id,))
            self.db_conn.commit()
            return True
        except Exception:
            return False

    def remove_chat_from_db(self, peer_id):
        try:
            self.db_cursor.execute('DELETE FROM active_chats WHERE peer_id = ?', (peer_id,))
            self.db_conn.commit()
            return True
        except Exception:
            return False

    def scan_chats_from_vk(self):
        """Запрос списка диалогов напрямую через VK API"""
        added_count = 0
        try:
            res = self.vk.messages.getConversations(count=200)
            items = res.get('items', [])
            for item in items:
                peer_id = item['conversation']['peer']['id']
                if peer_id > 2000000000:
                    if self.add_chat_to_db(peer_id):
                        added_count += 1
            print(f"🔍 Завершен скан ВК: всего бесед {len(self.get_active_chats())}")
        except Exception as e:
            print(f"Ошибка при сканировании чатов из ВК: {e}")
        return len(self.get_active_chats()), added_count

    def send_owner(self, msg):
        try:
            self.vk.messages.send(
                user_id=self.owner_id,
                message=msg,
                random_id=random.randint(1, 2147483647)
            )
        except Exception as e:
            print(f"Ошибка отправки сообщения владельцу: {e}")

    def randomize_text(self, original_text):
        if not original_text:
            return ""
        invisible_chars = ['\u200b', '\u200c', '\u200d', '\ufeff']
        invisible_suffix = "".join(random.choices(invisible_chars, k=random.randint(5, 12)))
        return f"{original_text}\n{invisible_suffix}"

    def broadcast_loop(self):
        self.send_owner("🚀 Рассылка запущена!")
        start_timestamp = time.time()
        self.stop_time = start_timestamp + (self.work_duration * 60)

        while self.is_running:
            if time.time() >= self.stop_time:
                self.is_running = False
                self.save_setting('is_running', '0')
                self.send_owner("⏰ Время работы истекло. Рассылка автоматически остановлена.")
                break

            try:
                self.scan_chats_from_vk()
                active_chats = self.get_active_chats()
                sent_count = 0

                if not active_chats:
                    self.send_owner("⚠️ Список активных бесед пуст. Используйте !скан_чатов или !добавить_чат!")
                    time.sleep(60)
                    continue

                for peer_id in list(active_chats):
                    if not self.is_running or time.time() >= self.stop_time:
                        break

                    try:
                        final_text = self.randomize_text(self.text)
                        self.vk.messages.send(
                            peer_id=peer_id,
                            message=final_text,
                            random_id=random.randint(1, 2147483647)
                        )
                        sent_count += 1
                        print(f"[+] Отправлено в чат {peer_id}")
                        time.sleep(self.chat_delay)
                    except vk_api.exceptions.ApiError as e:
                        print(f"[-] Ошибка в {peer_id}: {e}")
                        if e.code in [900, 901, 902, 917]:
                            self.remove_chat_from_db(peer_id)

                now_str = datetime.datetime.now().strftime("%H:%M:%S")
                self.send_owner(
                    f"✅ Круг завершен! ({now_str})\n"
                    f"• Отправлено сообщений: {sent_count}\n"
                    f"• Активных бесед: {len(self.get_active_chats())}\n"
                    f"• Следующий круг через: {self.loop_interval} мин."
                )

            except Exception as e:
                print(f"Ошибка в цикле рассылки: {e}")

            sleep_seconds = self.loop_interval * 60
            for _ in range(sleep_seconds):
                if not self.is_running or time.time() >= self.stop_time:
                    break
                time.sleep(1)

    def start_broadcast_thread(self):
        if not self.worker_thread or not self.worker_thread.is_alive():
            self.worker_thread = threading.Thread(target=self.broadcast_loop, daemon=True)
            self.worker_thread.start()

    def process_command(self, raw_text):
        cmd = raw_text.split()[0].lower()
        args = raw_text.split()[1:]

        if cmd == "!помощь":
            help_msg = (
                "📌 Меню команд бота:\n\n"
                "Основные:\n"
                "• !статус — Состояние и настройки\n"
                "• !текст [текст] — Изменить текст рассылки (сохраняет переносы)\n"
                "• !удалить_текст — Очистить текст рассылки\n"
                "• !чат_пауза [сек] — Задержка между чатами\n"
                "• !круг_пауза [мин] — Задержка между кругами\n"
                "• !время_работы [мин] — Таймер авто-остановки\n"
                "• !старт — Запустить рассылку\n"
                "• !стоп — Остановить рассылку\n\n"
                "Управление чатами:\n"
                "• !скан_чатов — Авто-сканирование всех бесед бота\n"
                "• !список_чатов — Посмотреть все беседы\n"
                "• !добавить_чат [id] — Добавить чат вручную\n"
                "• !удалить_чат [id] — Удалить чат из списка\n"
                "• !очистить_чаты — Удалить ВСЕ чаты из базы"
            )
            self.send_owner(help_msg)

        elif cmd == "!статус":
            status_str = "🟢 РАБОТАЕТ" if self.is_running else "🔴 ОСТАНОВЛЕН"
            remaining = "—"
            if self.is_running and self.stop_time and time.time() < self.stop_time:
                rem_sec = int(self.stop_time - time.time())
                remaining = f"{rem_sec // 60} мин. {rem_sec % 60} сек."

            status_msg = (
                f"⚙️ Статус бота: {status_str}\n\n"
                f"⏱ Пауза между чатами: {self.chat_delay} сек.\n"
                f"🔄 Пауза между кругами: {self.loop_interval} мин.\n"
                f"⏳ Время работы: {self.work_duration} мин. (Осталось: {remaining})\n"
                f"📊 Активных бесед в базе: {len(self.get_active_chats())}"
            )
            self.send_owner(status_msg)
            self.send_owner("📝 Текущий текст:\n\n" + (self.text if self.text else "*(Текст не задан)*"))

        elif cmd == "!текст":
            new_text = raw_text[len("!текст"):].strip()
            if not new_text:
                self.send_owner("⚠️ Укажите текст после команды! Пример:\n!текст Набор в армию!")
                return
            self.text = new_text
            self.save_setting('pr_text', self.text)
            self.send_owner("✅ Текст рассылки успешно сохранен со всеми переносами и абзацами!")

        elif cmd == "!удалить_текст":
            self.text = ""
            self.save_setting('pr_text', "")
            self.send_owner("🗑️ Текст рассылки удалён! Используй !текст [новый текст] чтобы задать новый.")

        elif cmd == "!чат_пауза":
            if args and args[0].isdigit():
                val = max(2, int(args[0]))
                self.chat_delay = val
                self.save_setting('chat_delay', self.chat_delay)
                self.send_owner(f"✅ Задержка между чатами установлена на {val} сек.")
            else:
                self.send_owner("⚠️ Укажите число в секундах! Пример: !чат_пауза 5")

        elif cmd == "!круг_пауза":
            if args and args[0].isdigit():
                self.loop_interval = int(args[0])
                self.save_setting('loop_interval', self.loop_interval)
                self.send_owner(f"✅ Задержка между кругами установлена на {args[0]} мин.")
            else:
                self.send_owner("⚠️ Укажите число в минутах! Пример: !круг_пауза 30")

        elif cmd == "!время_работы":
            if args and args[0].isdigit():
                self.work_duration = int(args[0])
                self.save_setting('work_duration', self.work_duration)
                self.send_owner(f"✅ Время работы установлено на {args[0]} мин.")
            else:
                self.send_owner("⚠️ Укажите число в минутах! Пример: !время_работы 60")

        elif cmd == "!старт":
            if self.is_running:
                self.send_owner("⚠️ Рассылка уже запущена!")
                return
            self.is_running = True
            self.save_setting('is_running', '1')
            self.start_broadcast_thread()
            self.send_owner("✅ Рассылка запущена!")

        elif cmd == "!стоп":
            if not self.is_running:
                self.send_owner("⚠️ Рассылка и так остановлена!")
                return
            self.is_running = False
            self.save_setting('is_running', '0')
            self.send_owner("🛑 Рассылка остановлена.")

        elif cmd == "!скан_чатов":
            total, added = self.scan_chats_from_vk()
            self.send_owner(f"🔍 Сканирование завершено!\n• Найдено и добавлено новых чатов: {added}\n• Всего активных чатов в базе: {total}")

        elif cmd == "!добавить_чат":
            if not args or not args[0].isdigit():
                self.send_owner("⚠️ Укажите корректный peer_id! Пример: !добавить_чат 2000000001")
                return
            peer_id = int(args[0])
            if peer_id < 2000000000:
                self.send_owner("⚠️ Это не ID беседы! ID беседы начинается с 2000000000")
                return
            if self.add_chat_to_db(peer_id):
                self.send_owner(f"✅ Чат {peer_id} успешно добавлен в список!")
            else:
                self.send_owner("❌ Ошибка при добавлении чата")

        elif cmd == "!удалить_чат":
            if not args or not args[0].isdigit():
                self.send_owner("⚠️ Укажите корректный peer_id! Пример: !удалить_чат 2000000001")
                return
            peer_id = int(args[0])
            if self.remove_chat_from_db(peer_id):
                self.send_owner(f"✅ Чат {peer_id} успешно удален из списка!")
            else:
                self.send_owner("❌ Ошибка при удалении чата или чат не найден")

        elif cmd == "!очистить_чаты":
            try:
                self.db_cursor.execute('DELETE FROM active_chats')
                self.db_conn.commit()
                self.send_owner("🗑️ Все чаты очищены!")
            except Exception as e:
                self.send_owner(f"❌ Ошибка при очистке: {e}")

        elif cmd == "!список_чатов":
            chats = self.get_active_chats()
            if chats:
                chat_list_str = "\n".join([f"• {chat_id}" for chat_id in chats])
                self.send_owner(f"📊 Список активных чатов: ({len(chats)} шт.)\n{chat_list_str}")
            else:
                self.send_owner("⚠️ В базе пока нет ни одного активного чата.")

    def run(self):
        print(f"✅ Бот успешно запущен на Render! (ID группы: {self.group_id})")
        self.send_owner("🤖 Бот ВК онлайн на Render! Напишите !помощь в ЛС группе.")

        while True:
            try:
                for event in self.longpoll.listen():
                    if event.type == VkBotEventType.MESSAGE_NEW:
                        msg = event.object.message
                        peer_id = msg['peer_id']
                        from_id = msg['from_id']
                        raw_text = msg['text']
                        action = msg.get('action')

                        # === ПРОВЕРКА ДОБАВЛЕНИЯ БОТА В ЧАТ ===
                        if peer_id > 2000000000:
                            # Регистрируем беседy в БД
                            self.add_chat_to_db(peer_id)

                            if action:
                                act_type = action.get('type')
                                member_id = action.get('member_id')

                                # Если добавили бота (member_id == -group_id) или зашли по ссылке
                                if (act_type == 'chat_invite_user' and member_id == -self.group_id) or act_type == 'chat_invite_user_by_link':
                                    try:
                                        user_info = self.vk.users.get(user_ids=from_id)[0]
                                        user_name = f"{user_info['first_name']} {user_info['last_name']}"
                                    except Exception:
                                        user_name = f"id{from_id}"

                                    notify_msg = f"🎉 Пользователь [id{from_id}|{user_name}] добавил бота в чат `{peer_id}`!"
                                    self.send_owner(notify_msg)

                        # Обслуживание команд из ЛС от владельца
                        if peer_id < 2000000000 and from_id == self.owner_id:
                            if raw_text.strip().startswith("!"):
                                self.process_command(raw_text)

            except Exception as e:
                print(f"Ошибка соединения: {e}. Перезапуск через 5 сек...")
                time.sleep(5)

if __name__ == "__main__":
    bot = PRBot(token=TOKEN, owner_id=OWNER_ID, group_id=GROUP_ID)
    bot.run()
