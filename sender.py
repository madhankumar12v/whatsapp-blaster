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
    """Open Attach and explicitly choose the image/video menu item."""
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

    mime, _ = mimetypes.guess_type(attachment_path)
    if not mime or not mime.lower().startswith("image/"):
        raise ValueError("This attachment flow currently supports image files only.")

    # Do not click the Photos & videos menu item: on some WhatsApp Web
    # builds that click opens the native Windows file picker and leaves it
    # in front of Chrome. Upload directly through the hidden image/* input
    # with Selenium send_keys(), which does not open a Windows dialog.
    print("🖼️ Attach menu opened; locating WhatsApp's hidden image input.")


def _select_file_input(driver, wait, attachment_path):
    """Find the image-specific hidden input after Photos & videos is selected."""
    mime, _ = mimetypes.guess_type(attachment_path)
    mime = (mime or "application/octet-stream").lower()
    expected_group = mime.split("/", 1)[0]

    def matching_input(current_driver):
        inputs = current_driver.find_elements(By.CSS_SELECTOR, "input[type='file']")
        ranked = []
        for element in inputs:
            try:
                if not element.is_enabled():
                    continue
                accept = (element.get_attribute("accept") or "").lower()
                score = 0
                if mime in accept:
                    score = 3
                elif expected_group + "/*" in accept:
                    score = 2
                elif not accept:
                    score = 1
                if score:
                    ranked.append((score, element))
            except Exception:
                continue
        if ranked:
            ranked.sort(key=lambda item: item[0])
            return ranked[-1][1]
        return False

    try:
        return WebDriverWait(driver, 12).until(matching_input)
    except TimeoutException as error:
        raise RuntimeError(
            "WhatsApp's hidden file input was not found after opening Attach. "
            "No Windows file picker was opened. Please update WhatsApp Web or "
            "check whether the attachment menu is visible."
        ) from error

def send_attachment(driver, attachment_path):
    """Upload a file and send it from WhatsApp's media/document preview."""
    absolute_path = os.path.abspath(attachment_path)
    if not os.path.isfile(absolute_path):
        raise FileNotFoundError(f"Attachment file does not exist: {absolute_path}")

    wait = WebDriverWait(driver, 25)
    _click_attachment_menu(driver, wait, absolute_path)
    file_input = _select_file_input(driver, wait, absolute_path)
    file_input.send_keys(absolute_path)

    # Wait for the media editor and locate its Send control. WhatsApp changes
    # its DOM often, so prefer known preview containers and use a strict
    # blob-image preview check as a fallback. Never click the normal composer.
    def visible_preview_send_control(current_driver):
        return current_driver.execute_script("""
            const visible = el => {
                if (!el) return false;
                const r = el.getBoundingClientRect();
                const s = getComputedStyle(el);
                return r.width > 0 && r.height > 0 &&
                       s.visibility !== 'hidden' && s.display !== 'none' &&
                       s.opacity !== '0';
            };
            const toButton = el => el?.closest(
                'button, [role="button"], [data-testid="send"]'
            ) || el;
            const sendNodes = [...document.querySelectorAll(
                'button[aria-label="Send"], [role="button"][aria-label="Send"], ' +
                '[data-testid="send"], [data-icon="send"]'
            )].map(toButton);
            const sends = [...new Set(sendNodes)].filter(
                el => visible(el) && !el.disabled &&
                      el.getAttribute('aria-disabled') !== 'true'
            );
            if (!sends.length) return null;

            const mediaSelector = 'img, video, canvas';
            const previewRoots = [...document.querySelectorAll(
                '[role="dialog"], [data-testid*="media"], ' +
                '[data-testid*="preview"], [data-testid*="media-editor"], ' +
                '[class*="media-editor"], [class*="media-attachment"]'
            )].filter(visible);

            // First choice: a known media-preview container that contains
            // both the uploaded media and its own Send button.
            for (const root of previewRoots.reverse()) {
                const media = [...root.querySelectorAll(mediaSelector)].some(el => {
                    if (!visible(el)) return false;
                    const r = el.getBoundingClientRect();
                    return r.width > 100 && r.height > 100;
                });
                if (!media) continue;
                const scoped = sends.find(btn => root.contains(btn));
                if (scoped) return scoped;
            }

            // Fallback: Selenium uploads files as blob URLs. Only use a Send
            // control when a large, visible blob image/video preview exists.
            const uploadedPreview = [...document.querySelectorAll(
                'img[src^="blob:"], video[src^="blob:"], source[src^="blob:"]'
            )].some(el => {
                if (!visible(el)) return false;
                const r = el.getBoundingClientRect();
                return r.width > 120 && r.height > 120;
            });
            if (!uploadedPreview) return null;

            // In the media composer the Send control is at the lower-right.
            const lowerRight = sends.filter(btn => {
                const r = btn.getBoundingClientRect();
                return r.right > window.innerWidth * 0.60 &&
                       r.bottom > window.innerHeight * 0.50;
            });
            return lowerRight.length ? lowerRight[lowerRight.length - 1] : null;
        """)
    
    try:
        print("⏳ Waiting for WhatsApp image preview and its Send button...")
        send_control = WebDriverWait(driver, 45).until(visible_preview_send_control)
        send_control.click()
        print("✅ Clicked the Send button belonging to the image preview.")
        # Give WhatsApp time to submit the media message.
        time.sleep(3)
        return
    except Exception as error:
        try:
            diagnostics = driver.execute_script("""
                const visible = el => {
                    const r = el.getBoundingClientRect();
                    const s = getComputedStyle(el);
                    return r.width > 0 && r.height > 0 &&
                           s.visibility !== 'hidden' && s.display !== 'none';
                };
                return [...document.querySelectorAll(
                    'button, [role="button"], [aria-label], [data-testid], [data-icon]'
                )].filter(visible).slice(-100).map(el => ({
                    tag: el.tagName,
                    aria: el.getAttribute('aria-label'),
                    title: el.getAttribute('title'),
                    testid: el.getAttribute('data-testid'),
                    icon: el.getAttribute('data-icon'),
                    text: (el.innerText || el.textContent || '').trim().slice(0, 60),
                    html: el.outerHTML.slice(0, 250)
                }));
            """)
            print("🔍 WhatsApp preview diagnostics:")
            for item in diagnostics:
                if (item.get("aria") or item.get("title") or item.get("testid")
                        or item.get("icon") or "send" in item.get("text", "").lower()):
                    print("   ", item)
        except Exception as diagnostic_error:
            print(f"⚠️ Could not collect preview diagnostics: {diagnostic_error!r}")
        raise RuntimeError(
            "Image preview was not confirmed with a safe preview Send button. "
            "The script did not click the normal chat Send button. "
            f"Original error: {error!r}"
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
