import subprocess
import sys
import os
import time

def run_script(script_name):
    """Запускает указанный скрипт и возвращает True, если он завершился успешно."""
    print("=" * 60)
    print(f"🚀 Запуск скрипта: {script_name}")
    print("=" * 60)

    try:
        process = subprocess.run([sys.executable, script_name], text=True, encoding='utf-8')

        if process.returncode == 0:
            print("\n" + "=" * 60)
            print(f"✅ Скрипт {script_name} успешно завершен.")
            print("=" * 60 + "\n")
            return True
        else:
            print("\n" + "=" * 60)
            print(f"❌ Скрипт {script_name} завершился с ошибкой (код {process.returncode}).")
            print("=" * 60 + "\n")
            return False

    except Exception as e:
        print(f"⚠️ Ошибка при запуске {script_name}: {e}")
        return False


def main():
    """Основная логика: parse → email_validation → main_KT"""
    if sys.version_info < (3, 9):
        print("❌ Требуется Python 3.9 или выше.")
        print(f"Ваша версия: {sys.version}")
        return

    # --- Шаг 1: Парсинг товаров ---
    if not run_script("parse.py"):
        print("⛔ parse.py завершился с ошибкой, пропускаем цикл.")
        return

    # --- Шаг 2: Проверка email ---
    if not run_script("email_validation.py"):
        print("⛔ email_validation.py завершился с ошибкой, пропускаем цикл.")
        return

    # --- Шаг 3: Основная обработка ---
    products_file = "products.json"
    if os.path.exists(products_file) and os.path.getsize(products_file) > 2:
        if run_script("main_KT.py"):
            print("🎉 main_KT.py успешно обработал все товары.")
        else:
            print("⚠️ Ошибка при выполнении main_KT.py.")
    else:
        print("❌ Файл products.json не найден или пуст. Пропускаем обработку.")

    # --- Очистка ---
    if os.path.exists(products_file):
        try:
            os.remove(products_file)
            print(f"🗑️ Файл {products_file} удален.")
        except Exception as e:
            print(f"⚠️ Ошибка при удалении {products_file}: {e}")

    print("\n" + "#" * 60)
    print("### ✅ ВСЕ ЗАДАЧИ ЦИКЛА ВЫПОЛНЕНЫ ###")
    print("#" * 60 + "\n")


if __name__ == "__main__":
    while True:
        print("\n==================================================")
        print("♻️  Запуск нового цикла обработки (24/7 режим)")
        print("==================================================\n")

        main()

        print("\n==================================================")
        print("✅ Цикл завершён. Следующий запуск через 5 минут...")
        print("==================================================\n")

        # пауза между циклами
        time.sleep(300)  # 300 секунд = 5 минут
