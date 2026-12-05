import mimetypes
import os
import time
import traceback
from urllib.parse import quote

import pandas as pd
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.chrome.options import Options
from selenium.common.exceptions import TimeoutException, WebDriverException
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC


OPT_IN_VALUES = {"yes", "y", "true", "1", "opt-in", "opted-in", "opted in"}


def is_opted_in(value):
    """Only explicit affirmative consent values are eligible for messaging."""
    return str(value).strip().lower() in OPT_IN_VALUES


def load_contacts(file_path):
    """Load and validate contacts; return only contacts with explicit OptIn consent."""
    if not file_path or not os.path.isfile(file_path):
        raise FileNotFoundError(f"Contact file not found: {file_path}")

    print(f"📄 Loading contacts from file: {file_path}")
    extension = os.path.splitext(file_path)[1].lower()
    if extension == ".csv":
        dataframe = pd.read_csv(file_path, dtype=str, keep_default_na=False)
    elif extension in (".xls", ".xlsx"):
        dataframe = pd.read_excel(file_path, dtype=str, keep_default_na=False)
    else:
        raise ValueError("Unsupported file format. Please use .csv, .xls or .xlsx.")

    required = {"Name", "Phone", "OptIn"}
    missing = required.difference(dataframe.columns)
    if missing:
        raise ValueError("Contact file must contain these columns: Name, Phone, OptIn.")

    eligible = []
    skipped = 0
    for _, row in dataframe.iterrows():
        name = str(row.get("Name", "")).strip()
        phone = str(row.get("Phone", "")).strip()
        if not is_opted_in(row.get("OptIn", "")):
            skipped += 1
            continue
        digits = "".join(ch for ch in phone if ch.isdigit())
        if not name or len(digits) < 8 or len(digits) > 15:
            print(f"⚠️ Skipping opted-in row with invalid name/phone: {name!r}, {phone!r}")
            skipped += 1
            continue
        eligible.append({"name": name, "phone": digits})

    print(f"✅ Eligible opted-in contacts: {len(eligible)} | Skipped: {skipped}")
    return eligible


def get_driver():
    """Start Chrome using Selenium Manager and preserve this project's WhatsApp profile."""
    base_dir = os.path.dirname(os.path.abspath(__file__))
    profile_path = os.path.join(base_dir, "chrome-data")
    os.makedirs(profile_path, exist_ok=True)

    options = Options()
    options.add_argument("--no-sandbox")
    options.add_argument("--disable-dev-shm-usage")
    options.add_argument("--disable-extensions")
    options.add_argument("--disable-gpu")
    options.add_argument("--start-maximized")
    options.add_argument(f"--user-data-dir={profile_path}")

    try:
        # Let Selenium Manager resolve a ChromeDriver compatible with the
        # installed Chrome version. Do not force the bundled, potentially
        # outdated chromedriver.exe.
        print("🔎 Resolving a compatible ChromeDriver with Selenium Manager...")
        driver = webdriver.Chrome(options=options)
        print("✅ Chrome started using Selenium Manager.")
        return driver
    except WebDriverException as error:
        print(f"❌ Chrome startup error: {error!r}")
        print("💡 Check that Chrome is closed and that this PC can access the internet.")
        raise


def _click_attachment_menu(driver, wait, attachment_path):
    """Open WhatsApp's attachment menu and choose the appropriate upload type."""
    attach_candidates = [
        (By.XPATH, "//button[@aria-label='Attach']"),
        (By.XPATH, "//div[@title='Attach']"),
        (By.XPATH, "//*[@data-icon='plus-rounded']/ancestor::button"),
        (By.XPATH, "//*[@data-icon='plus']/ancestor::button"),
    ]
    last_error = None
    for locator in attach_candidates:
        try:
            element = WebDriverWait(driver, 8).until(EC.element_to_be_clickable(locator))
            element.click()
            break
        except Exception as error:
            last_error = error
    else:
        raise RuntimeError(f"Could not open WhatsApp attachment menu: {last_error!r}")

    extension = os.path.splitext(attachment_path)[1].lower()
    is_image = extension in {".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp"}
    menu_labels = (
        ["Photos", "Photos & videos", "Photos and videos"]
        if is_image else ["Document"]
    )
    for label in menu_labels:
        try:
            item = WebDriverWait(driver, 3).until(
                EC.element_to_be_clickable((
                    By.XPATH,
                    f"//*[self::span or self::div][normalize-space()='{label}']"
                    " | //*[@aria-label='" + label + "']"
                ))
            )
            item.click()
            return
        except Exception:
            pass
    # Some WhatsApp versions open the file picker immediately or expose inputs
    # without a separately clickable menu item.


def _select_file_input(driver, wait, attachment_path):
    """Select the file input whose accept filter best matches the attachment."""
    inputs = wait.until(
        lambda d: [el for el in d.find_elements(By.CSS_SELECTOR, "input[type='file']") if el.is_enabled()]
    )
    if not inputs:
        raise RuntimeError("WhatsApp did not expose a file upload input.")

    mime, _ = mimetypes.guess_type(attachment_path)
    mime = mime or "application/octet-stream"
    for element in inputs:
        accept = (element.get_attribute("accept") or "").lower()
        if accept and (mime in accept or mime.split("/")[0] + "/*" in accept):
            return element
    return inputs[-1]


def send_attachment(driver, attachment_path):
    """Upload a file and send it from WhatsApp's media/document preview."""
    absolute_path = os.path.abspath(attachment_path)
    if not os.path.isfile(absolute_path):
        raise FileNotFoundError(f"Attachment file does not exist: {absolute_path}")

    wait = WebDriverWait(driver, 25)
    _click_attachment_menu(driver, wait, absolute_path)
    file_input = _select_file_input(driver, wait, absolute_path)
    file_input.send_keys(absolute_path)

    # WhatsApp Web changes its preview markup periodically. In some versions
    # the preview Send control is a div/role=button or an icon rather than a
    # native button inside a role=dialog. Find visible Send controls in one
    # wait instead of timing out separately on several obsolete selectors.
    def visible_send_control(current_driver):
        candidates = current_driver.find_elements(
            By.XPATH,
            "//*[@data-testid='send' or @aria-label='Send' or @data-icon='send']"
        )
        for candidate in reversed(candidates):
            try:
                if candidate.is_displayed() and candidate.is_enabled():
                    return candidate
            except Exception:
                continue
        return False

    try:
        send_control = WebDriverWait(driver, 35).until(visible_send_control)
        send_control.click()
        print("✅ WhatsApp attachment preview Send control clicked.")
        return
    except Exception as error:
        raise RuntimeError(
            "WhatsApp attachment preview appeared, but no visible Send control "
            f"could be clicked: {error!r}"
        ) from error


def send_message(driver, phone_number, message, attachment_path=None):
    """Send text and optional attachment; return separate delivery statuses."""
    result = {
        "text": "Failed",
        "attachment": "Not requested" if not attachment_path else "Failed",
        "status": "Failed",
        "detail": "",
    }
    try:
        encoded_message = quote(message, safe="")
        url = f"https://web.whatsapp.com/send?phone={phone_number}&text={encoded_message}"
        driver.get(url)
        print(f"🌐 Opening chat with {phone_number}...")

        wait = WebDriverWait(driver, 40)
        send_button = wait.until(
            EC.element_to_be_clickable((By.XPATH, "//button[@aria-label='Send']"))
        )
        send_button.click()
        result["text"] = "Sent"
        print(f"✅ Text message sent to {phone_number}")

        if attachment_path:
            try:
                print(f"📎 Attaching file: {os.path.abspath(attachment_path)}")
                send_attachment(driver, attachment_path)
                result["attachment"] = "Sent"
                print(f"✅ Attachment sent to {phone_number}")
            except Exception as attachment_error:
                result["attachment"] = "Failed"
                result["detail"] = repr(attachment_error)
                print(f"⚠️ Text sent, attachment failed for {phone_number}: {attachment_error!r}")
                traceback.print_exc()

        result["status"] = (
            "Success" if result["text"] == "Sent" and result["attachment"] != "Failed"
            else "Partial" if result["text"] == "Sent"
            else "Failed"
        )
        time.sleep(2)
        return result

    except TimeoutException as error:
        result["detail"] = f"Timed out waiting for WhatsApp: {error!r}"
        print(f"⚠️ WhatsApp send timed out for {phone_number}: {error!r}")
        return result
    except Exception as error:
        result["detail"] = repr(error)
        print(f"❌ Error sending to {phone_number}: {error!r}")
        traceback.print_exc()
        return result


def start_whatsapp_blast(file_path, message, attachment_path=None):
    """Send only to explicitly opted-in contacts and return detailed statuses."""
    print("🚀 Starting WhatsApp Blaster...")
    contacts = load_contacts(file_path)
    if not contacts:
        print("⚠️ No explicitly opted-in, valid contacts found. Nothing was sent.")
        return {}

    if attachment_path and not os.path.isfile(attachment_path):
        raise FileNotFoundError(f"Attachment file not found: {attachment_path}")

    driver = get_driver()
    statuses = {}
    try:
        driver.get("https://web.whatsapp.com")
        print("🕒 If required, scan the QR code and wait for WhatsApp Web to load.")
        WebDriverWait(driver, 120).until(
            EC.presence_of_element_located((
                By.XPATH,
                "//*[@id='pane-side'] | //*[@aria-label='Chat list']"
            ))
        )
        time.sleep(3)

        for index, contact in enumerate(contacts, 1):
            phone = contact["phone"]
            print(f"📤 Sending to {contact['name']} ({phone}) ({index}/{len(contacts)})...")
            statuses[phone] = send_message(driver, phone, message, attachment_path)
            print(f"📋 {index}/{len(contacts)}: {statuses[phone]['status']}")

        print("🎉 Sending process completed.")
        return statuses
    finally:
        driver.quit()
