from flask import Flask, request, jsonify
import time

from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.chrome.options import Options


app = Flask(__name__)

CHAT_URL = "https://web.telegram.org/k/#-5047640106"
PROFILE_DIR = r"C:\selenium_profiles\telegram_web"  # login saved here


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
    # JS injection for contenteditable + fire events
    driver.execute_script(
        """
        const el = arguments[0];
        const text = arguments[1];
        el.focus();
        // clear
        el.innerHTML = '';
        // set
        el.innerText = text;
        el.dispatchEvent(new InputEvent('input', { bubbles: true }));
        el.dispatchEvent(new Event('change', { bubbles: true }));
        """,
        el, text
    )


def send_telegram_web_message(message: str, headless: bool = False) -> dict:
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
        driver.get(CHAT_URL)
        time.sleep(4)

        #  message box selectors (Telegram web changes often)
        msg_box = find_first(wait, [
            (By.CSS_SELECTOR, "div.input-message-input[contenteditable='true']"),
            (By.XPATH, "//div[contains(@class,'input-message-input') and @contenteditable='true']"),
            (By.XPATH, "//div[@contenteditable='true' and (@data-placeholder='Message' or @aria-label='Message')]"),
        ])

        # Try JS set
        set_message_js(driver, msg_box, message)
        time.sleep(0.5)

        # If still empty, fallback: click + send_keys
        current_text = driver.execute_script("return arguments[0].innerText || arguments[0].textContent;", msg_box) or ""
        if message.strip() not in current_text:
            msg_box.click()
            # Ctrl+A clear
            msg_box.send_keys(Keys.CONTROL, "a")
            msg_box.send_keys(Keys.BACKSPACE)
            msg_box.send_keys(message)
            time.sleep(0.3)

        #  Send button selectors
        click_first(wait, [
            (By.CSS_SELECTOR, "button.send"),
            (By.XPATH, "//button[contains(@class,'send')]"),
            (By.XPATH, "//button[@aria-label='Send']"),
        ])

        time.sleep(1)

        return {
            "ok": True,
            "sent": True,
            "url": driver.current_url,
            "title": driver.title,
            "active_element": driver.execute_script("return document.activeElement && document.activeElement.outerHTML;")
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


@app.route("/telegram/send", methods=["POST"])
def telegram_send():
    data = request.get_json(silent=True) or {}
    message = data.get("message")
    headless = bool(data.get("headless", False))

    if not message:
        return jsonify({"ok": False, "error": "message is required"}), 400

    result = send_telegram_web_message(str(message), headless=headless)
    return jsonify(result), (200 if result.get("ok") else 500)


@app.route("/hello", methods=["GET"])
def hello():
    return jsonify({"ok": True, "msg": "Telegram Web Sender is running"})


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)
