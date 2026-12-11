import os
from openai import OpenAI
import pyperclip
import json
from ctypes import windll
from queue import SimpleQueue
from threading import Event, Thread
from time import sleep
from pynput import keyboard

base_url = "https://api.wikivibe.dev/v1"
model ="gpt-6.2-sol"
kb = keyboard.Controller()



def req_prompt_code(api_key, base_url, model, request):
    context = "Ниже я представил тебе задание. Твоя задача написать код на C++. Т.к. код включает в себя несколько скриптом, ты должен отправить все в формате json без контекста и комменатриев (в коде тоже). Задания выполняешь как сказано в самом задании, в том же порядке. Потом ты выдаешь мне json, где в качестве ключа - название файла. Первые всегда идут .h, потом .cpp, потом cpp., и в самом конце main.cpp. Вот задание: "
    client = OpenAI(
        api_key=api_key.strip(),
        base_url=base_url.strip(),
    )

    question = context + request
    print("Ожидайте, идет генерация кода...")
    response = client.chat.completions.create(
        model=model,
        messages=[{"role": "user", "content": question}],
    )

    data = json.loads(response.choices[0].message.content or "")
    if isinstance(data, str):
        return data
    if not isinstance(data, dict) or not data or not all(
        isinstance(code, str) for code in data.values()
    ):
        raise ValueError('Gemini должен вернуть JSON-объект, где ключи — имена файлов, а значения — текст кода.')
    return "\n\n".join(data.values())

def on_key_press(character):
    print("Клавиша нажата", flush=True)
    kb.type(character)



def run_keyboard_switch(callback, actual_code):
    capture_session = None
    position = 0
    pressed = set()
    blocked = set()
    events = SimpleQueue()
    stopping = Event()

    def worker():
        nonlocal position

        while True:
            session = events.get()
            if stopping.is_set():
                return

            if session is not capture_session or position >= len(actual_code):
                continue
            try:
                callback(actual_code[position])
                position += 1
                if position == len(actual_code):
                    print('Текст закончился. Обычный ввод восстановлен.', flush=True)
            except Exception as error:
                print(f"Ошибка в обработчике: {type(error).__name__}: {error}", flush=True)

    ctrl_keys = {0x11, 0xA2, 0xA3}
    f9 = 0x78
    f10 = 0x79

    def handle_event(message, data):
        nonlocal capture_session

        if data.flags & 0x10:  # Пропускаем ввод через keyboard.Controller
            return

        key = data.vkCode

        if message in (0x0100, 0x0104):  # Нажатие
            if key not in pressed:
                pressed.add(key)
                ctrl_pressed = not pressed.isdisjoint(ctrl_keys)

                if not stopping.is_set():
                    if ctrl_pressed and key == f10:
                        stopping.set()
                        blocked.add(key)
                    elif ctrl_pressed and key == f9:
                        blocked.add(key)
                        if position >= len(actual_code):
                            print('Текст закончился. Обычный ввод восстановлен.', flush=True)
                        elif capture_session is None:
                            capture_session = object()
                            print('Перехват включён. Печать продолжится с текущего символа.', flush=True)
                        else:
                            capture_session = None
                            print('Пауза. Обычный ввод включён.', flush=True)
                    elif (
                        capture_session is not None
                        and position < len(actual_code)
                        and key not in ctrl_keys
                    ):
                        blocked.add(key)
                        events.put(capture_session)

            if key in blocked:
                listener.suppress_event()

        elif message in (0x0101, 0x0105):  # Отпускание
            pressed.discard(key)
            if key in blocked:
                blocked.remove(key)
                if stopping.is_set() and not blocked:
                    listener.stop()
                listener.suppress_event()

    listener = keyboard.Listener(win32_event_filter=handle_event)
    Thread(target=worker, daemon=True).start()

    try:
        with listener:
            print('Ctrl+F9 — пауза или продолжение, Ctrl+F10 — выход', flush=True)
            listener.join()
    finally:
        stopping.set()
        events.put(None)  # Будим поток, если он ждёт события

if __name__ == "__main__":
    api_key = os.environ.get("WIKIVIBE_API_KEY", "").strip()
    if not api_key:
        raise SystemExit("Set the WIKIVIBE_API_KEY environment variable before running this script.")

    get_key_state = windll.user32.GetAsyncKeyState
    vk_ctrl = 0x11
    vk_l = 0x4C
    key_down = 0x8000
    was_pressed = False

    while True:
        ctrl_l_pressed = bool(get_key_state(vk_ctrl) & key_down and get_key_state(vk_l) & key_down)
        just_pressed = ctrl_l_pressed and not was_pressed
        was_pressed = ctrl_l_pressed

        if just_pressed:
            print("Ctrl+L нажата, генерируем код...", flush=True)
            req = pyperclip.paste()
            print("Запрос получен, ожидайте...", flush=True)
            try:
                actual_code = req_prompt_code(api_key, base_url, model, req)
            except ValueError as error:
                print(f"{type(error).__name__}: {error}", flush=True)
                continue
            print("Код сгенерирован, нажмите Ctrl+F9 для включения перехвата клавиатуры", flush=True)
            run_keyboard_switch(on_key_press, actual_code)
        sleep(0.02)
