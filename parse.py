# -*- coding: utf-8 -*-
from telethon import TelegramClient
import os
import asyncio
from dotenv import load_dotenv
import json
import re
import platform

load_dotenv()

async def print_messages(messages, me_id):
    for msg in messages:
        sender = "Me" if msg.sender_id == me_id else f"Bot ({msg.sender_id})"
        print(f"Sender: {sender}")
        print(f"Text: {msg.text}")
        if msg.buttons:
            print("Inline Buttons:", [[button.text for button in row] for row in msg.buttons])
        print("---")

async def click_button_by_callback_data(messages, callback_data):
    for msg in messages:
        if msg.buttons:
            for row_idx, row in enumerate(msg.buttons):
                for col_idx, button in enumerate(row):
                    if hasattr(button, 'data') and button.data == callback_data:
                        await msg.click(row_idx, col_idx)
                        print(f"Clicked inline button by callback data: {callback_data} (text: {button.text})")
                        return True
    return False

async def wait_for_message_with_text(client, chat, target_text, timeout=10, check_interval=1):
    for _ in range(timeout):
        messages = await client.get_messages(chat, limit=5)
        for msg in messages:
            if target_text in (msg.text or ""):
                print(f"Найдено сообщение с текстом: {target_text}")
                return messages
        await asyncio.sleep(check_interval)
    print(f"Таймаут ожидания текста: {target_text}")
    return None

async def parse_product_message(message_text):
    print(f"Полный текст сообщения: {message_text}")
    message_text = message_text.replace('\u00A0', ' ')

    if "Объявление" in message_text:
        lines_with_announcement = [line for line in message_text.split('\n') if 'Объявление' in line]
        print(f"Найдена строка с 'Объявление': {lines_with_announcement}")
    if "Фото" in message_text:
        lines_with_photo = [line for line in message_text.split('\n') if 'Фото' in line]
        print(f"Найдена строка с 'Фото': {lines_with_photo}")

    product_data = {}
    try:
        product_match = re.search(r'📦\s*Товар:\s*(.+?)\n', message_text)
        if product_match:
            product_data['product'] = product_match.group(1).strip()

        price_match = re.search(r'💶\s*Цена:\s*(.+?)\n', message_text)
        if price_match:
            product_data['price'] = price_match.group(1).strip()

        photo_match = re.search(r'🔗\s*\**Фото\**:\s*\[Клик\]\((https?://[^\s)]+)\)', message_text)
        if photo_match:
            product_data['photo_url'] = photo_match.group(1).strip()
            print(f"Найден URL фото: {product_data['photo_url']}")
        else:
            product_data['photo_url'] = None
            print("URL фото не найден")

        listing_match = re.search(r'🔗\s*.*Объявление.*?:\s*\[Клик\]\((https?://[^\s)]+)\)', message_text)

        if not listing_match:
            print("Не удалось найти URL объявления. Поиск по шаблону:")
            for line in message_text.split('\n'):
                if 'Объявление' in line:
                    print("Строка с 'Объявление':", repr(line))
                    url_match = re.search(r'\((https?://[^\s)]+)\)', line)
                    if url_match:
                        print("Найден URL в строке:", url_match.group(1))
                        product_data['listing_url'] = url_match.group(1).strip()
                        print(f"Найден URL объявления: {product_data['listing_url']}")
                        break
            else:
                product_data['listing_url'] = None
                print("URL объявления не найден")

        location_match = re.search(r'📍\s*Местоположение товара:\s*(.+?)\n', message_text)
        if location_match:
            product_data['location'] = location_match.group(1).strip()

        shop_match = re.search(r'🏪\s*Магазин:\s*(.+?)\n', message_text)
        if shop_match:
            shop_name = shop_match.group(1).strip().replace('`', '').lower()
            product_data['shop'] = shop_name
            product_data['email'] = f'{shop_name}@gmail.com'
        else:
            product_data['shop'] = None
            product_data['email'] = None

        created_match = re.search(r'🕒\s*Дата создания объявления:\s*(.+?)\n', message_text)
        if created_match:
            product_data['created_date'] = created_match.group(1).strip()

        registered_match = re.search(r'🕒\s*Дата регистрации продавца:\s*(.+?)\n', message_text)
        if registered_match:
            product_data['seller_registered'] = registered_match.group(1).strip()

        listings_match = re.search(r'🗂\s*Кол-во объявлений продавца:\s*(\d+)', message_text)
        if listings_match:
            product_data['seller_listings'] = int(listings_match.group(1))

        sold_match = re.search(r'🗂\s*Кол-во проданных товаров продавцом:\s*(\d+)', message_text)
        if sold_match:
            product_data['seller_sold'] = int(sold_match.group(1))

        rating_match = re.search(r'⭐️\s*Рейтинг продавца:\s*(.+?)\n', message_text)
        if rating_match:
            product_data['seller_rating'] = rating_match.group(1).strip()

        workers_match = re.search(r'👷\s*Кол-во воркеров видело объявление:\s*(\d+)', message_text)
        if workers_match:
            product_data['workers_seen'] = int(workers_match.group(1))

        print("Данные товара успешно распарсены")
        return product_data

    except Exception as e:
        print(f"Ошибка при парсинге сообщения: {e}")
        return None

async def save_product_to_json(product_data, filename="products.json"):
    try:
        existing_data = []
        existing_urls = set()

        if os.path.exists(filename):
            try:
                with open(filename, 'r', encoding='utf-8') as f:
                    file_content = f.read().strip()
                    if file_content:
                        existing_data = json.loads(file_content)
                        if isinstance(existing_data, list):
                            for product in existing_data:
                                if 'listing_url' in product and product['listing_url']:
                                    existing_urls.add(product['listing_url'])
                        else:
                            print(f"Ошибка: {filename} содержит некорректный формат (ожидается список)")
                            existing_data = []
                    else:
                        print(f"Файл {filename} пуст, инициализируем пустым списком")
            except json.JSONDecodeError as e:
                print(f"Ошибка чтения JSON из {filename}: {e}. Инициализируем пустым списком")
                existing_data = []

        new_product_url = product_data.get('listing_url')
        if new_product_url and new_product_url in existing_urls:
            print(f"Товар с URL {new_product_url} уже существует. Пропускаем.")
            return True

        existing_data.append(product_data)
        with open(filename, 'w', encoding='utf-8') as f:
            json.dump(existing_data, f, ensure_ascii=False, indent=2)

        print(f"Данные сохранены в {filename} (всего товаров: {len(existing_data)})")
        return True

    except Exception as e:
        print(f"Ошибка при сохранении в JSON: {e}")
        return False

async def continuous_product_parsing(client, chat, stop_phrase="Всего проверено обьявлений"):
    print("Начинаем непрерывный парсинг новых товаров...")
    
    try:
        last_messages = await client.get_messages(chat, limit=1)
        last_message_id = last_messages[0].id if last_messages else 0
        print(f"Начинаем парсинг с сообщения после ID: {last_message_id}")
    except Exception as e:
        print(f"Не удалось получить последнее сообщение: {e}")
        last_message_id = 0

    parsed_count = 0

    while True:
        messages = await client.get_messages(chat, limit=100, min_id=last_message_id)

        if messages:
            print(f"Найдено {len(messages)} новых сообщений.")
            last_message_id = messages[-1].id

            product_found_in_batch = False
            for msg in reversed(messages):
                if msg.text:
                    if stop_phrase in msg.text:
                        print(f"Найдена стоп-фраза: '{stop_phrase}'. Завершаем парсинг.")
                        return True

                    if "📦 Товар:" in msg.text and "💶 Цена:" in msg.text:
                        print(f"Найдено сообщение с товаром (ID: {msg.id}). Парсим...")
                        product_data = await parse_product_message(msg.text)
                        if product_data:
                            await save_product_to_json(product_data)
                            parsed_count += 1
                            product_found_in_batch = True
            
            if not product_found_in_batch:
                print("В этой пачке новых сообщений товары не найдены.")
        else:
            print("Новых сообщений нет, ждем...")

        await asyncio.sleep(5)

async def run_parser(client):
    await client.start()
    await client.start()
    me = await client.get_me()
    print(f"Logged in as {me.username} (ID: {me.id})\n")

    bot_username = "rocket2parser_bot"
    chat = await client.get_entity(bot_username)

    await client.send_message(chat, "/repeat")
    print("Sent /repeat")
    await continuous_product_parsing(client, chat)
    return True



async def main():
    if platform.system() == 'Windows':
        asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())

    api_id = int(os.getenv("TELEGRAM_API_ID", "2040"))
    api_hash = os.getenv("TELEGRAM_API_HASH", "b18441a1ff607e10a989891a5462e627")

    client = TelegramClient("my_session", api_id, api_hash)

    success = await run_parser(client)
    if success:
        print("Парсинг завершен успешно!")
    else:
        print("Парсинг завершен с ошибками!")
    
    await client.disconnect()

if __name__ == "__main__":
    asyncio.run(main())