import json
import os
import asyncio
import sys
import time
from telethon import TelegramClient
import platform

api_id = 2040
api_hash = 'b18441a1ff607e10a989891a5462e627'
PROGRESS_FILE = "progress.json"
CONFIG_FILE = "config.json"

def save_progress(index, failures):
    with open(PROGRESS_FILE, 'w', encoding='utf-8') as f:
        json.dump({"next_item_index": index, "consecutive_failures": failures}, f, ensure_ascii=False)

def load_progress():
    if os.path.exists(PROGRESS_FILE):
        try:
            with open(PROGRESS_FILE, 'r', encoding='utf-8') as f:
                data = json.load(f)
                return data.get("next_item_index", 0), data.get("consecutive_failures", 0)
        except:
            return 0, 0
    return 0, 0

def load_config():
    defaults = {"error_cooldown_minutes": 5, "max_cooldown_multiplier": 3}
    try:
        with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
            config = json.load(f)
            defaults.update(config)
            return defaults["error_cooldown_minutes"], defaults["max_cooldown_multiplier"]
    except FileNotFoundError:
        print(f"Файл {CONFIG_FILE} не найден. Используются значения по умолчанию.")
        return defaults["error_cooldown_minutes"], defaults["max_cooldown_multiplier"]
    except json.JSONDecodeError:
        print(f"Ошибка в {CONFIG_FILE}. Используются значения по умолчанию.")
        return defaults["error_cooldown_minutes"], defaults["max_cooldown_multiplier"]

async def load_products_from_json(filename="products.json"):
    try:
        if os.path.exists(filename) and os.path.getsize(filename) > 0:
            with open(filename, 'r', encoding='utf-8') as f:
                data = json.load(f)
                if isinstance(data, dict):
                    products = [data]
                else:
                    products = data
                
                valid_products = [p for p in products if p.get('email_valid') is True]
                print(f"✅ Загружено {len(valid_products)} товаров с валидной почтой из {filename}")
                return valid_products
        else:
            print(f"❌ Файл {filename} не найден или пуст.")
            return []
    except Exception as e:
        print(f"❌ Ошибка загрузки {filename}: {e}")
        return []

async def send_products_to_bot(client, chat, products):
    print(f"\n=== ОТПРАВКА ТОВАРОВ БОТУ ===")
    print(f"Количество товаров для отправки: {len(products)}")
    for i, product in enumerate(products, 1):
        print(f"\n📦 Товар {i}/{len(products)}:")
        product_name = product.get('product', 'N/A')
        if product_name != 'N/A':
            product_name = product_name.replace('`', '').strip()
            print(f"   -> Отправка названия: {product_name}")
            await client.send_message(chat, product_name)
            await asyncio.sleep(2)
        price = product.get('price', 'N/A')
        if price != 'N/A':
            price_cleaned = price.replace('`', '').replace('$', '').strip()
            formatted_price = f"{price_cleaned}$"
            print(f"   -> Отправка цены: {formatted_price}")
            await client.send_message(chat, formatted_price)
            await asyncio.sleep(2)

        photo_url = product.get('photo_url')
        if photo_url and photo_url != 'N/A':
            print(f"   -> Отправка фото: {photo_url}")
            await client.send_message(chat, photo_url)
            await asyncio.sleep(2)
    print(f"\n✅ Все товары отправлены!")

async def click_button_by_callback_data(client, messages, callback_data):
    for msg in messages:
        if msg.buttons:
            for row_idx, row in enumerate(msg.buttons):
                for col_idx, button in enumerate(row):
                    if hasattr(button, 'data') and button.data == callback_data:
                        await msg.click(row_idx, col_idx)
                        print(f"✅ Нажата кнопка с callback: {callback_data}")
                        return True
    return False

async def click_button_by_partial_callback_data(client, messages, partial_callback_data):
    for msg in messages:
        if msg.buttons:
            for row_idx, row in enumerate(msg.buttons):
                for col_idx, button in enumerate(row):
                    if hasattr(button, 'data') and button.data.startswith(partial_callback_data):
                        await msg.click(row_idx, col_idx)
                        print(f"✅ Нажата кнопка с частичным callback: {partial_callback_data}")
                        return True
    return False

async def send_message_and_wait(client, chat, message):
    await client.send_message(chat, message)
    await asyncio.sleep(3)

async def print_all_messages(client, chat, limit):
    messages = await client.get_messages(chat, limit=limit)
    for i, message in enumerate(messages):
        sender = "Мы" if message.out else "Бот"
        print(f"{i+1}. [{sender}] {message.text}")
        if message.buttons:
            print("   Кнопки:")
            for row_idx, row in enumerate(message.buttons):
                for col_idx, button in enumerate(row):
                    button_info = f"     [{row_idx},{col_idx}] '{button.text}'"
                    if hasattr(button, 'data') and button.data:
                        button_info += f" (callback: {button.data})"
                    print(button_info)
    return messages

async def click_button_by_text(client, messages, text):
    for msg in messages:
        if msg.buttons:
            for row_idx, row in enumerate(msg.buttons):
                for col_idx, button in enumerate(row):
                    if button.text == text:
                        await msg.click(row_idx, col_idx)
                        print(f"✅ Нажата кнопка: '{text}'")
                        return True
    return False

async def wait_for_bot_message(client, chat, expected_text, timeout=30):
    print(f"⏳ Ожидание сообщения от бота, содержащего: '{expected_text}' (таймаут: {timeout}с)")
    start_time = asyncio.get_event_loop().time()
    while True:
        if asyncio.get_event_loop().time() - start_time > timeout:
            print("❌ Время ожидания сообщения от бота истекло.")
            return False
        last_message = await client.get_messages(chat, limit=1)
        if last_message and not last_message[0].out and expected_text in last_message[0].text:
            print(f"✅ Получено ожидаемое сообщение от бота: '{last_message[0].text}'")
            return True
        await asyncio.sleep(3)

async def check_for_error_message(client, chat, error_text):
    last_message = await client.get_messages(chat, limit=1)
    if last_message and not last_message[0].out and error_text in last_message[0].text:
        print(f"❌ Обнаружено сообщение об ошибке от бота: '{last_message[0].text}'")
        return True
    return False

async def run_main_bot(client):
    await client.start(phone="+447393154631")
    me = await client.get_me()
    print(f"🔑 Авторизован как: {me.username} (ID: {me.id})")
    print("=" * 50)
    bot_username = "Kartatai_RO_BOT"
    chat = await client.get_entity(bot_username)
    
    print("\n" + "="*50)
    print("ШАГ 1: ЗАГРУЗКА ТОВАРОВ ИЗ products.json")
    print("="*50)
    products = await load_products_from_json()
    if not products:
        print("❌ Нет товаров для отправки!")
        return True

    base_cooldown_minutes, max_multiplier = load_config()

    i, consecutive_failures = load_progress()
    if i > 0:
        print(f"🔄 Возобновляем с товара №{i + 1}")

    while i < len(products):
        try:
            product = products[i]
            print("\n" + "#"*60)
            print(f"### НАЧАЛО ОБРАБОТКИ ТОВАРА {i + 1}/{len(products)} (Попытка: {consecutive_failures + 1}) ###")
            print("#"*60)
            
            # ... (весь ваш код обработки одного товара, начиная с ШАГ 2)
            print("\n" + "="*50)
            print("ШАГ 2: СБРОС СОСТОЯНИЯ (ПОИСК КНОПКИ ОТМЕНЫ ИЛИ /menu)")
            print("="*50)
            messages = await print_all_messages(client, chat, 5)
            cancel_button_found = await click_button_by_callback_data(client, messages, b"cancel")
            if cancel_button_found:
                print("✅ Нажата кнопка отмены по callback. Ожидаем обновления меню...")
                await asyncio.sleep(3)
            else:
                print("Кнопка отмены по callback не найдена, отправляем /menu")
                await send_message_and_wait(client, chat, "/menu")
            print("\n" + "="*50)
            print("ШАГ 3: ПОИСК ГЛАВНОГО МЕНЮ")
            print("="*50)
            messages = await print_all_messages(client, chat, 5)
            print("\n" + "="*50)
            print("ШАГ 4: НАЖАТИЕ КНОПКИ ETSY")
            print("="*50)
            button_found = await click_button_by_callback_data(client, messages, b"create_link_service_etsy_uk_1")
            if not button_found:
                print("\n⚠️ Кнопка Etsy не найдена по callback, пробуем найти по тексту...")
                messages = await print_all_messages(client, chat, 5)
                possible_button_texts = ["Etsy UK", "UK", "Etsy", "Создать ссылку", "Create Link"]
                for button_text in possible_button_texts:
                    if await click_button_by_text(client, messages, button_text):
                        print(f"✅ Нажата кнопка по тексту: {button_text}")
                        button_found = True
                        break
                if not button_found:
                    print("❌ Не удалось найти подходящую кнопку Etsy. Пропускаем товар.")
                    i += 1
                    consecutive_failures = 0
                    save_progress(i, consecutive_failures)
                    continue
            await asyncio.sleep(4)
            print("\n" + "="*50)
            print("ШАГ 5: ОТПРАВКА ДАННЫХ О ТОВАРЕ (НАЗВАНИЕ, ЦЕНА, ФОТО)")
            print("="*50)
            await send_products_to_bot(client, chat, [product])
            messages = await print_all_messages(client, chat, 5)
            print("\n" + "="*50)
            print("ШАГ 6: ПОИСК КНОПКИ 'МАЙЛЕРЫ'")
            print("="*50)
            mailers_button_found = await click_button_by_text(client, messages, "💌МАЙЛЕРЫ")
            if not mailers_button_found:
                mailers_button_found = await click_button_by_text(client, messages, "💌 МАЙЛЕРЫ")
            if mailers_button_found:
                print("✅ Нажата кнопка 'МАЙЛЕРЫ'. Ожидаем...")
                await asyncio.sleep(3)
                messages = await print_all_messages(client, chat, 5)
                print("\n" + "="*50)
                print("ШАГ 6.5: ПОИСК КНОПКИ 'Hype Mailer'")
                print("="*50)
                hype_mailer_text_button_found = await click_button_by_text(client, messages, "💌 Hype Mailer (10%)")
                if not hype_mailer_text_button_found:
                    print("⚠️ Кнопка 'Hype Mailer' по тексту не найдена. Пропускаем отправку почты.")
                else:
                    print("✅ Нажата кнопка 'Hype Mailer' по тексту.")
                    await asyncio.sleep(3)
                    messages = await print_all_messages(client, chat, 5)
                    print("\n" + "="*50)
                    print("ШАГ 7: ОЖИДАНИЕ ПРИГЛАШЕНИЯ ДЛЯ ВВОДА ПОЧТЫ")
                    print("="*50)
                    got_prompt_for_email = await wait_for_bot_message(client, chat, "💌 Введите почту для отправки:")
                    if got_prompt_for_email:
                        print("\n" + "="*50)
                        print("ШАГ 7.5: ОТПРАВКА НАЗВАНИЯ МАГАЗИНА С ПОЧТОЙ")
                        print("="*50)
                        shop_name = product.get('shop', 'N/A')
                        if shop_name != 'N/A':
                            shop_name = shop_name.replace('`', '').strip()
                            message_to_send = f"{shop_name}@gmail.com"
                            print(f"   -> Отправка сообщения: {message_to_send}")
                            await client.send_message(chat, message_to_send)
                            await asyncio.sleep(4)
                            
                            if await check_for_error_message(client, chat, "Неверный формат электронной почты"):
                                print("Обнаружена ошибка формата email. Отправляю /cancel и перехожу к следующему товару.")
                                await client.send_message(chat, "/cancel")
                                await asyncio.sleep(3)
                                i += 1
                                consecutive_failures = 0
                                save_progress(i, consecutive_failures)
                                continue
                            
                            messages = await print_all_messages(client, chat, 5)
                        else:
                            print("⚠️ Название магазина не найдено в продукте.")
                    else:
                        print("❌ Бот не прислал приглашение для ввода почты.")
                    print("\n" + "="*50)
                    print("ШАГ 8: ПОИСК КНОПКИ send_Hype_Mailer")
                    print("="*50)
                    send_hype_mailer_button_found = await click_button_by_partial_callback_data(client, messages, b"send_Hype_Mailer")
                    if send_hype_mailer_button_found:
                        print("✅ Нажата кнопка send_Hype_Mailer по частичному callback.")
                        await asyncio.sleep(3)
                    else:
                        print("⚠️ Кнопка send_Hype_Mailer не найдена.")
            else:
                print("⚠️ Кнопка 'МАЙЛЕРЫ' не найдена. Пропускаем шаги.")

            print("\n" + "="*50)
            print("ШАГ 10: ПРОВЕРКА НАЛИЧИЯ ОШИБОК")
            print("="*50)
            if await check_for_error_message(client, chat, "Возникла ошибка"):
                print("❌ Обнаружена ошибка. Пропускаю текущий товар и перехожу к следующему.")
                i += 1
                consecutive_failures = 0
                save_progress(i, consecutive_failures)
                continue
            else:
                print("✅ Ошибок не найдено, товар успешно обработан.")
                i += 1
                consecutive_failures = 0
                save_progress(i, consecutive_failures)
        except Exception as e:
            print(f"\n❌ КРИТИЧЕСКАЯ ОШИБКА В ЦИКЛЕ: {e}. Пропускаю текущий товар и перехожу к следующему.")
            i += 1
            consecutive_failures = 0
            save_progress(i, consecutive_failures)
            continue

    print("\n" + "="*50)
    print("✅ ВСЕ ОПЕРАЦИИ ВЫПОЛНЕНЫ!")
    print("="*50)
    if os.path.exists(PROGRESS_FILE):
        os.remove(PROGRESS_FILE)
        print("🗑️ Файл прогресса удален.")
    return True

async def main():
    if platform.system() == 'Windows':
        asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())
    
    client = TelegramClient('my_session', api_id, api_hash)
    success = False
    try:
        success = await run_main_bot(client)
    finally:
        await client.disconnect()
        print("🔌 Соединение с Telegram разорвано.")

    if success:
        print("🎉 Все операции выполнены успешно!")
        sys.exit(0)
    else:
        print("❗️ Операции завершены с ошибками.")
        sys.exit(1)

if __name__ == "__main__":
    asyncio.run(main())
