from flask import Flask, request, jsonify
import time
import re

from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.chrome.options import Options

app = Flask(__name__)


CHAT_BASE = "https://web.telegram.org/k/"

def build_chat_url(chat_id_or_url: str) -> str:
    s = (chat_id_or_url or "").strip()
    # if user sends full URL, use it
    if s.startswith("http://") or s.startswith("https://"):
        return s
    # else treat as chat_id like -5047640106
    if s.startswith("#"):
        return f"{CHAT_BASE}{s}"
    return f"{CHAT_BASE}#{s}"


PROFILE_DIR = r"C:\selenium_profiles\telegram_web"  # Windows: login saved here


def find_first(wait, selectors):
    last = None
    for by, sel in selectors:
        try:
            return wait.until(EC.presence_of_element_located((by, sel)))
        except Exception as e:
            last = e
    raise last


def click_first(wait, selectors):
    last = None
    for by, sel in selectors:
        try:
            el = wait.until(EC.element_to_be_clickable((by, sel)))
            try:
                el.click()
            except Exception:
                el._parent.execute_script("arguments[0].click();", el)
            return el
        except Exception as e:
            last = e
    raise last


def set_message_js(driver, el, text: str):
    driver.execute_script(
        """
        const el = arguments[0];
        const text = arguments[1];
        el.focus();
        el.innerHTML = '';
        el.innerText = text;
        el.dispatchEvent(new InputEvent('input', { bubbles: true }));
        el.dispatchEvent(new Event('change', { bubbles: true }));
        """,
        el, text
    )


def get_message_text_nodes(driver):
    selectors = [
        "div.text-content",
        "div.message-text",
        "div[class*='text-content']",
        "div[class*='message-text']",
        "span.selectable-text",
        "div[dir='auto']",
    ]
    nodes = []
    for sel in selectors:
        for el in driver.find_elements(By.CSS_SELECTOR, sel):
            try:
                t = el.text.strip()
                if t:
                    nodes.append(t)
            except Exception:
                pass

    # unique preserve order
    out = []
    for t in nodes:
        if t not in out:
            out.append(t)
    return out


def get_last_text(driver) -> str:
    texts = get_message_text_nodes(driver)
    return texts[-1] if texts else ""


def remove_time_from_text(text: str) -> str:
    if not text:
        return ""

    # remove time like 09:30 or 17:57
    text = re.sub(r"\b\d{1,2}:\d{2}\b", "", text)

    # remove WhatsApp / UI weird symbols
    text = re.sub(r"[]", "", text)

    # clean extra lines & spaces
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    return "\n".join(lines)


def wait_for_new_last_message(driver, old_last: str, timeout: int = 20) -> str:
    end = time.time() + timeout
    while time.time() < end:
        cur = get_last_text(driver)
        cur = remove_time_from_text(cur) 
        if cur and cur != old_last:
            return cur
        time.sleep(0.5)
    return ""


def send_telegram_web_message(chat_id_or_url: str,message: str, headless: bool = False, wait_seconds: int = 15) -> dict:
    options = Options()
    options.add_argument("--start-maximized")
    options.add_argument("--disable-gpu")
    options.add_argument("--no-sandbox")
    options.add_argument("--disable-dev-shm-usage")
    options.add_argument(fr"--user-data-dir={PROFILE_DIR}")

    if headless:
        options.add_argument("--headless=new")
        options.add_argument("--window-size=1920,1080")

    driver = webdriver.Chrome(options=options)
    wait = WebDriverWait(driver, 60)

    try:
        chat_url = build_chat_url(chat_id_or_url)
        driver.get(chat_url)

        time.sleep(4)

        # ✅ last message before sending
        old_last = get_last_text(driver)

        # ✅ message box
        msg_box = find_first(wait, [
            (By.CSS_SELECTOR, "div.input-message-input[contenteditable='true']"),
            (By.XPATH, "//div[contains(@class,'input-message-input') and @contenteditable='true']"),
            (By.XPATH, "//div[@contenteditable='true' and (@data-placeholder='Message' or @aria-label='Message')]"),
        ])

        # set text
        set_message_js(driver, msg_box, message)
        time.sleep(0.4)

        # fallback typing
        current_text = driver.execute_script(
            "return arguments[0].innerText || arguments[0].textContent;", msg_box
        ) or ""
        if message.strip() not in current_text:
            msg_box.click()
            msg_box.send_keys(Keys.CONTROL, "a")
            msg_box.send_keys(Keys.BACKSPACE)
            msg_box.send_keys(message)
            time.sleep(0.2)

        # ✅ send
        click_first(wait, [
            (By.CSS_SELECTOR, "button.send"),
            (By.XPATH, "//button[contains(@class,'send')]"),
            (By.XPATH, "//button[@aria-label='Send']"),
        ])

        time.sleep(3)

        # ✅ wait until last message changes (reply)
        reply = wait_for_new_last_message(driver, old_last, timeout=wait_seconds)

        return {
            "ok": True,
            "sent_message": message,
            "reply": reply,   # empty if no reply within wait_seconds
            "url": driver.current_url,
            "title": driver.title
        }

    except Exception as e:
        return {
            "ok": False,
            "error": str(e),
            "url": driver.current_url,
            "title": driver.title,
            "active_element": driver.execute_script("return document.activeElement && document.activeElement.outerHTML;")
        }

    finally:
        driver.quit()


@app.route("/hello", methods=["GET"])
def hello():
    return jsonify({"ok": True, "msg": "Telegram Web Sender is running"})


@app.route("/telegram/send", methods=["POST"])
def telegram_send():
    data = request.get_json(silent=True) or {}
    message = data.get("message")
    headless = bool(data.get("headless", False))
    wait_seconds = int(data.get("wait_seconds", 15))
    chat = data.get("chat") or data.get("chat_id") or data.get("chat_url")
    if not chat:
     return jsonify({"ok": False, "error": "chat (chat_id or chat_url) is required"}), 400


    if not message:
        return jsonify({"ok": False, "error": "message is required"}), 400

    result = send_telegram_web_message(chat, str(message), headless=headless, wait_seconds=wait_seconds)
    return jsonify(result), (200 if result.get("ok") else 500)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=80, debug=False)

