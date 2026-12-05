import os
import time
from urllib.parse import quote

import pandas as pd
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.chrome.options import Options
from selenium.common.exceptions import WebDriverException, TimeoutException
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC


def get_driver():
    """Start Chrome with this project's ChromeDriver and existing WhatsApp profile."""
    chrome_options = Options()
    chrome_options.add_argument("--no-sandbox")
    chrome_options.add_argument("--disable-dev-shm-usage")
    chrome_options.add_argument("--disable-extensions")
    chrome_options.add_argument("--disable-gpu")
    chrome_options.add_argument("--start-maximized")

    profile_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "chrome-data")
    chrome_options.add_argument(f"--user-data-dir={profile_path}")

    driver_path = os.path.join(
        os.path.dirname(os.path.abspath(__file__)),
        "chromedriver.exe",
    )

    if not os.path.isfile(driver_path):
        raise FileNotFoundError(
            f"Project ChromeDriver was not found: {driver_path}"
        )

    try:
        service = Service(executable_path=driver_path)
        driver = webdriver.Chrome(service=service, options=chrome_options)
        print(f"✅ Chrome started with project ChromeDriver: {driver_path}")
        return driver
    except WebDriverException as error:
        print(f"❌ Chrome startup error: {error}")
        raise


def load_contacts(file_path):
    """Load phone numbers from a CSV or Excel file."""
    print(f"📄 Loading contacts from file: {file_path}")
    extension = os.path.splitext(file_path)[1].lower()

    if extension == ".csv":
        dataframe = pd.read_csv(file_path, dtype={"Phone": str})
    elif extension in (".xls", ".xlsx"):
        dataframe = pd.read_excel(file_path, dtype={"Phone": str})
    else:
        raise ValueError("Unsupported file format. Please use .csv or .xlsx")

    if "Phone" not in dataframe.columns:
        raise ValueError("Contact file must contain a 'Phone' column")

    phones = dataframe["Phone"].dropna().astype(str).str.strip().tolist()
    phones = [phone for phone in phones if phone]
    print(f"✅ Loaded {len(phones)} contacts.")
    return phones


def send_message(driver, phone_number, message, attachment_path=None):
    """Send a message and optionally an attachment; return whether text was sent."""
    try:
        encoded_message = quote(message, safe="")
        url = (
            "https://web.whatsapp.com/send"
            f"?phone={phone_number}&text={encoded_message}"
        )
        driver.get(url)
        print(f"🌐 Opening chat with {phone_number}...")

        wait = WebDriverWait(driver, 30)
        send_button = wait.until(
            EC.element_to_be_clickable(
                (By.XPATH, "//button[@aria-label='Send']")
            )
        )
        send_button.click()
        print(f"✅ Text message sent to {phone_number}")

        if attachment_path:
            absolute_attachment = os.path.abspath(attachment_path)
            if not os.path.isfile(absolute_attachment):
                print(f"❌ Attachment file does not exist: {absolute_attachment}")
                return True

            try:
                print(f"📎 Attaching file: {absolute_attachment}")
                attach_icon = wait.until(
                    EC.element_to_be_clickable((By.XPATH, "//div[@title='Attach']"))
                )
                attach_icon.click()

                file_input = wait.until(
                    EC.presence_of_element_located(
                        (By.CSS_SELECTOR, "input[type='file']")
                    )
                )
                file_input.send_keys(absolute_attachment)

                send_attachment_button = wait.until(
                    EC.element_to_be_clickable(
                        (By.XPATH, "//span[@data-icon='send']")
                    )
                )
                send_attachment_button.click()
                print(f"📎 Attachment sent to {phone_number}")
            except Exception as attachment_error:
                print(
                    f"⚠️ Text was sent, but attachment failed for "
                    f"{phone_number}: {attachment_error}"
                )

        time.sleep(2)
        return True

    except TimeoutException:
        print(f"⚠️ Send button was not available for {phone_number}.")
        return False
    except Exception as error:
        print(f"❌ Error sending to {phone_number}: {error}")
        return False


def start_whatsapp_blast(file_path, message, attachment_path=None):
    """Send to the supplied contact list and return a per-phone status dictionary."""
    print("🚀 Starting WhatsApp Blaster...")

    phones = load_contacts(file_path)
    if not phones:
        print("❌ No valid contacts found!")
        return {}

    driver = get_driver()
    status_dict = {}

    try:
        driver.get("https://web.whatsapp.com")
        print("🕒 If required, scan the WhatsApp Web QR code and wait for chats to load.")
        time.sleep(25)

        for index, phone in enumerate(phones, 1):
            print(f"📤 Sending to {phone} ({index}/{len(phones)})...")
            success = send_message(driver, phone, message, attachment_path)
            status_dict[phone] = "Success" if success else "Failed"

            if success:
                print(f"✅ {index}/{len(phones)} complete")
            else:
                print(f"❌ {index}/{len(phones)} failed")

        print("🎉 Blasting completed!")
        return status_dict

    finally:
        driver.quit()


# Use only for contacts who have explicitly agreed to receive your messages.
