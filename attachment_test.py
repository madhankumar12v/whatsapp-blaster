import os
import re
import sys
import time

from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC

from sender import get_driver, send_attachment


def main():
    print("MRSA WhatsApp attachment-only test")
    print("This test sends NO text message.")
    phone = input("Enter your own WhatsApp number with country code (digits only): ").strip()
    phone = re.sub(r"\\D", "", phone)
    if not 8 <= len(phone) <= 15:
        print("Invalid phone number. Include country code, e.g. 91XXXXXXXXXX.")
        return

    attachment = input("Paste the full image file path: ").strip().strip('"')
    attachment = os.path.abspath(os.path.expandvars(attachment))
    if not os.path.isfile(attachment):
        print(f"Image file not found: {attachment}")
        return

    driver = get_driver()
    try:
        driver.get(f"https://web.whatsapp.com/send?phone={phone}")
        print("Waiting for WhatsApp chat to load...")
        WebDriverWait(driver, 120).until(
            EC.presence_of_element_located((By.ID, "main"))
        )
        time.sleep(3)
        print(f"Uploading image to chat ending in {phone[-4:]}...")
        send_attachment(driver, attachment)
        print("Attachment Send action completed. Check the WhatsApp chat.")
    except Exception as error:
        print(f"Attachment test failed: {error!r}")
        raise
    finally:
        input("Press Enter to close the automated Chrome window...")
        driver.quit()


if __name__ == "__main__":
    main()
