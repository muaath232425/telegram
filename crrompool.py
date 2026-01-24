import os
import time
import traceback
from typing import Any, Dict

from flask import Flask, jsonify, request
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.common.action_chains import ActionChains
from selenium.webdriver.common.keys import Keys

app = Flask(__name__)

SHOP_URL = "https://carrompool.co/en/shop"
PROFILE_DIR = os.path.abspath("./chrome_profile")
DEFAULT_WAIT_SECONDS = 15


def login_and_click_product_name(
    user_id: str,
    product_name: str,
    headless: bool = False,
    wait_seconds: int = DEFAULT_WAIT_SECONDS,
) -> Dict[str, Any]:
    steps = []
    options = Options()
    options.add_argument("--start-maximized")
    options.add_argument("--disable-gpu")
    options.add_argument("--no-sandbox")
    options.add_argument("--disable-dev-shm-usage")
    options.add_argument(rf"--user-data-dir={PROFILE_DIR}")
    options.add_argument("--log-level=3")

    if headless:
        options.add_argument("--headless=new")
        options.add_argument("--window-size=1920,1080")

    driver = webdriver.Chrome(options=options)
    wait = WebDriverWait(driver, 40)

    try:
        # 1) Open shop
        steps.append("open_shop")
        driver.get(SHOP_URL)
        wait.until(lambda d: d.execute_script("return document.readyState") == "complete")
        time.sleep(1.5)

        # 2) Login modal
        steps.append("click_login_modal")
        login_btn = wait.until(
            EC.element_to_be_clickable((By.CSS_SELECTOR, '[data-testid="btn-login-modal"]'))
        )
        driver.execute_script("arguments[0].click();", login_btn)

        # 3) Fill unique id
        steps.append("fill_unique_id")
        uid_input = wait.until(
            EC.visibility_of_element_located((By.CSS_SELECTOR, '[data-testid="input-unique-id"]'))
        )
        uid_input.clear()
        uid_input.send_keys(str(user_id))

        # 4) Go
        steps.append("click_go")
        go_btn = wait.until(
            EC.element_to_be_clickable((By.CSS_SELECTOR, '[data-testid="btn-user-go"]'))
        )
        driver.execute_script("arguments[0].click();", go_btn)

        steps.append("wait_after_go")
        time.sleep(2)

        # 5) Refresh (SPA login state)
        steps.append("refresh_after_go")
        driver.refresh()
        wait.until(lambda d: d.execute_script("return document.readyState") == "complete")
        time.sleep(3)

        # 6) Click product name only
        wanted = str(product_name).strip().lower()
        if not wanted:
            return {"ok": False, "error": "product_name empty", "steps": steps}

        steps.append("find_product_name_el")

        name_xpath = (
            f'('
            f'//*[@data-testid="text-bundle-title" and contains(translate(normalize-space(.),'
            f'"ABCDEFGHIJKLMNOPQRSTUVWXYZ","abcdefghijklmnopqrstuvwxyz"), "{wanted}")]'
            f'|'
            f'//h3[contains(translate(normalize-space(.),'
            f'"ABCDEFGHIJKLMNOPQRSTUVWXYZ","abcdefghijklmnopqrstuvwxyz"), "{wanted}")]'
            f')[1]'
        )

        name_el = wait.until(EC.element_to_be_clickable((By.XPATH, name_xpath)))

        steps.append("scroll_to_name")
        driver.execute_script("arguments[0].scrollIntoView({block:'center'});", name_el)
        time.sleep(0.4)

        steps.append("click_name")
        driver.execute_script("arguments[0].click();", name_el)



        # ✅ 7) MODAL-ல Rs button click
        steps.append("wait_modal_open")
        wait.until(
            EC.visibility_of_element_located(
                (By.CSS_SELECTOR, '#modals-container [role="dialog"]')
            )
        )
        time.sleep(3)

        steps.append("click_rs_btn_xpath")
        rs_xpath = '//*[@id="modals-container"]/div/div[2]/div/div/div[3]/button'
        rs_btn = wait.until(EC.presence_of_element_located((By.XPATH, rs_xpath)))

        driver.execute_script("arguments[0].scrollIntoView({block:'center'});", rs_btn)
        time.sleep(0.3)

        # ✅ IMPORTANT: capture handles BEFORE clicking Rs
        steps.append("capture_handles_before_rs_click")
        handles_before = driver.window_handles[:]
        current_handle = driver.current_window_handle

        driver.execute_script("arguments[0].click();", rs_btn)

        # ❌ time.sleep(30) REMOVE (too late + breaks handle detection)
        time.sleep(2)

        # 8) Payment page/tab switch
        steps.append("switch_to_payment_window_if_any")

        end = time.time() + 12
        target_handle = current_handle

        while time.time() < end:
            handles_now = driver.window_handles

            # new window opened?
            if len(handles_now) > len(handles_before):
                new_handles = [h for h in handles_now if h not in handles_before]
                target_handle = new_handles[-1]
                break

            # same window but navigated?
            driver.switch_to.window(current_handle)
            if driver.find_elements(By.ID, "_number"):
                target_handle = current_handle
                break

            time.sleep(0.3)

        driver.switch_to.window(target_handle)

        # ✅ wait for card input
        steps.append("card_number_by_id")
        card_input = wait.until(EC.presence_of_element_located((By.ID, "_number")))

        # focus + type (TEST ONLY)
        driver.execute_script("arguments[0].scrollIntoView({block:'center'});", card_input)
        driver.execute_script("arguments[0].focus();", card_input)
        ActionChains(driver).move_to_element(card_input).click().perform()
        time.sleep(0.2)

        # clear: CTRL+A then BACKSPACE
        ActionChains(driver).key_down(Keys.CONTROL).send_keys("a").key_up(Keys.CONTROL).send_keys(Keys.BACKSPACE).perform()
        time.sleep(0.2)

        test_card = "4111111111111111"
        for ch in test_card:
            ActionChains(driver).send_keys(ch).perform()   # active element typing
            time.sleep(0.12)

        time.sleep(1)

        # optional wait after click
        if wait_seconds and wait_seconds > 0:
            time.sleep(min(int(wait_seconds), 5))

        return {
            "ok": True,
            "steps": steps,
            "user_id": str(user_id),
            "product_name": str(product_name),
            "url": driver.current_url,
            "title": driver.title,
        }

    except Exception as e:
        return {
            "ok": False,
            "error": str(e),
            "traceback": traceback.format_exc(),
            "steps": steps,
            "url": driver.current_url if driver else "",
            "title": driver.title if driver else "",
        }
    finally:
        driver.quit()


@app.route("/crrompool/order", methods=["POST"])
def crrompool_order():
    data = request.get_json(silent=True) or {}

    user_id = data.get("user_id") or data.get("userid") or data.get("userId")
    product_name = data.get("product_name") or data.get("product") or data.get("productName")
    headless = bool(data.get("headless", False))
    wait_seconds = int(data.get("wait_seconds", DEFAULT_WAIT_SECONDS))

    if not user_id:
        return jsonify({"ok": False, "error": "user_id is required"}), 400
    if not product_name:
        return jsonify({"ok": False, "error": "product_name is required"}), 400

    result = login_and_click_product_name(
        user_id=str(user_id),
        product_name=str(product_name),
        headless=headless,
        wait_seconds=wait_seconds,
    )

    return jsonify(result), (200 if result.get("ok") else 500)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)
