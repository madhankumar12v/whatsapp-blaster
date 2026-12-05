import mimetypes
import ctypes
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
    """Open Attach, mark existing inputs, then explicitly choose Photos & videos."""
    mime, _ = mimetypes.guess_type(attachment_path)
    if not mime or not mime.lower().startswith("image/"):
        raise ValueError("This attachment flow currently supports image files only.")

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

    # Mark all existing file inputs. After selecting Photos & videos, the
    # intended upload input should be newly created by that menu action.
    driver.execute_script("""
        document.querySelectorAll("input[type='file']").forEach(el => {
            el.setAttribute("data-mrsa-existing-input", "1");
        });
    """)

    photos_item = WebDriverWait(driver, 12).until(
        EC.element_to_be_clickable((
            By.XPATH,
            "//*[@role='button' or @role='menuitem' or self::button]"
            "[contains(translate(normalize-space(.),"
            "'PHOTOS & VIDEOS','photos & videos'),'photos & videos')]"
        ))
    )
    photos_item.click()
    print("🖼️ Selected WhatsApp Photos & videos.")


def _select_file_input(driver, wait, attachment_path):
    """Use only the new image input created by Photos & videos, not an older sticker input."""
    def image_input(current_driver):
        inputs = current_driver.find_elements(
            By.CSS_SELECTOR,
            "input[type='file']:not([data-mrsa-existing-input='1'])"
        )
        details = []
        for element in inputs:
            try:
                accept = (element.get_attribute("accept") or "").lower().replace(" ", "")
                details.append({
                    "accept": accept,
                    "multiple": element.get_attribute("multiple"),
                    "name": element.get_attribute("name"),
                    "class": (element.get_attribute("class") or "")[:100],
                })
                if "image/*" in accept:
                    print(f"📎 Selected new Photos & videos input: accept={accept!r}")
                    return element
            except Exception:
                continue
        if details:
            print(f"🔍 New file inputs after Photos & videos: {details}")
        return False

    try:
        return WebDriverWait(driver, 15).until(image_input)
    except TimeoutException as error:
        raise RuntimeError(
            "WhatsApp did not create a new image/* input after Photos & videos "
            "was selected. Existing file inputs were deliberately ignored to "
            "avoid routing the image through the sticker/document composer."
        ) from error


def _close_windows_file_picker():
    """Close the native Windows Open dialog after Selenium sets the file input."""
    if os.name != "nt":
        return

    try:
        user32 = ctypes.windll.user32
        dialog = user32.FindWindowW("#32770", None)
        if not dialog:
            print("ℹ️ No Windows file picker dialog is open.")
            return

        # Bring the native dialog forward and press Escape to dismiss it.
        user32.SetForegroundWindow(dialog)
        time.sleep(0.15)
        user32.keybd_event(0x1B, 0, 0, 0)  # VK_ESCAPE down
        user32.keybd_event(0x1B, 0, 0x0002, 0)  # VK_ESCAPE up

        for _ in range(20):
            if not user32.IsWindow(dialog):
                print("✅ Closed the Windows image file picker.")
                return
            time.sleep(0.1)

        # Fallback: ask the still-open common dialog to close.
        user32.PostMessageW(dialog, 0x0010, 0, 0)  # WM_CLOSE
        time.sleep(0.2)
        if not user32.IsWindow(dialog):
            print("✅ Closed the Windows image file picker.")
        else:
            print("⚠️ Windows file picker is still open; it may need to be closed manually.")
    except Exception as error:
        print(f"⚠️ Could not automatically close Windows file picker: {error!r}")


def _send_single_attachment(driver, attachment_path):
    """Upload and confirm exactly one image; never batch file paths."""
    absolute_path = os.path.abspath(attachment_path)
    if not os.path.isfile(absolute_path):
        raise FileNotFoundError(f"Attachment file does not exist: {absolute_path}")
    wait = WebDriverWait(driver, 25)
    _click_attachment_menu(driver, wait, absolute_path)
    file_input = _select_file_input(driver, wait, absolute_path)
    baseline_media_count = driver.execute_script("""
        const panel = document.querySelector('[data-testid="conversation-panel-messages"]');
        return panel ? panel.querySelectorAll(
            '[data-testid="image-thumb"], [data-testid="media-url-provider"]'
        ).length : 0;
    """)
    # Select exactly one image for this upload attempt.
    file_input.send_keys(absolute_path)
    # Photos & videos may also open the native Windows file picker.
    # Selenium sets the input directly; dismiss that leftover dialog afterward.
    _close_windows_file_picker()

    # Wait for WhatsApp's media composer. WhatsApp Web changes its markup
    # frequently; identify the preview outside the chat-history panel and only
    # click a Send control that belongs to that preview. Never click the
    # regular message-composer Send button.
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
            const history = document.querySelector(
                '[data-testid="conversation-panel-messages"]'
            );
            const media = [...document.querySelectorAll('img, video, canvas')]
                .filter(el => {
                    if (!visible(el) || (history && history.contains(el))) return false;
                    const r = el.getBoundingClientRect();
                    return r.width > 120 && r.height > 120;
                });
            if (!media.length) return null;

            // Require the normal photo caption field. Sticker composers do
            // not expose the "Add a caption" field used by photo attachments.
            const caption = [...document.querySelectorAll(
                '[contenteditable="true"], textarea, input'
            )].find(el => {
                if (!visible(el)) return false;
                const label = [
                    el.getAttribute('aria-label') || '',
                    el.getAttribute('data-placeholder') || '',
                    el.getAttribute('placeholder') || '',
                    el.getAttribute('title') || ''
                ].join(' ');
                return /add a caption|caption/i.test(label);
            });
            if (!caption) return null;

            const sendButtons = [...document.querySelectorAll(
                'button, [role="button"], [data-testid="send"]'
            )].filter(el => {
                if (!visible(el) || el.disabled ||
                    el.getAttribute('aria-disabled') === 'true') return false;
                const label = [
                    el.getAttribute('aria-label') || '',
                    el.getAttribute('title') || '',
                    el.getAttribute('data-testid') || '',
                    el.innerText || el.textContent || ''
                ].join(' ');
                return /send/i.test(label);
            });

            // Find the smallest visible ancestor containing both the large
            // photo preview and caption field; only use its explicit Send.
            let root = caption;
            for (let depth = 0; root && depth < 12; depth++, root = root.parentElement) {
                if (!media.some(img => root.contains(img))) continue;
                const scopedSend = sendButtons.find(btn => root.contains(btn));
                if (scopedSend) return scopedSend;
            }
            return null;
        """)

    send_clicked = False
    try:
        print(f"⏳ Waiting for WhatsApp preview for {os.path.basename(absolute_path)}...")
        send_control = WebDriverWait(driver, 45).until(visible_preview_send_control)
        send_control.click()
        send_clicked = True
        print("✅ Clicked the Send button belonging to the image preview.")
        # Confirm the media appears in chat history before reporting success.
        def media_message_appeared(current_driver):
            return current_driver.execute_script("""
                const panel = document.querySelector(
                    '[data-testid="conversation-panel-messages"]'
                );
                if (!panel) return false;
                return panel.querySelectorAll(
                    '[data-testid="image-thumb"], [data-testid="media-url-provider"]'
                ).length > arguments[0];
            """, baseline_media_count)
        WebDriverWait(driver, 20).until(media_message_appeared)
        print("✅ WhatsApp shows image media in the chat history.")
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
                return {
                    controls: [...document.querySelectorAll(
                        'button, [role="button"], [aria-label], [data-testid]'
                    )].filter(visible).slice(-80).map(el => ({
                        tag: el.tagName,
                        role: el.getAttribute('role'),
                        aria: el.getAttribute('aria-label'),
                        title: el.getAttribute('title'),
                        testid: el.getAttribute('data-testid'),
                        text: (el.innerText || el.textContent || '').trim().slice(0, 50),
                        rect: (() => { const r = el.getBoundingClientRect();
                            return {x: Math.round(r.x), y: Math.round(r.y),
                                    w: Math.round(r.width), h: Math.round(r.height)}; })()
                    })),
                    previewImages: [...document.querySelectorAll('img, video, canvas')]
                        .filter(el => visible(el) &&
                            !el.closest('[data-testid="conversation-panel-messages"]'))
                        .map(el => {
                            const r = el.getBoundingClientRect();
                            return {tag: el.tagName, src: (el.currentSrc || el.src || '').slice(0, 80),
                                    w: Math.round(r.width), h: Math.round(r.height)};
                        })
                };
            """)
            print("🔍 WhatsApp attachment diagnostics:")
            print("   Visible controls:")
            for item in diagnostics.get("controls", []):
                if item.get("aria") or item.get("title") or item.get("testid"):
                    print("   ", item)
            print("   Images outside chat history:")
            for item in diagnostics.get("previewImages", []):
                print("   ", item)
        except Exception as diagnostic_error:
            print(f"⚠️ Could not collect preview diagnostics: {diagnostic_error!r}")
        raise RuntimeError(
            "WhatsApp image preview/send could not be safely confirmed. "
            + ("The image preview Send button was clicked, but chat-history confirmation timed out. "
               "Do not retry automatically because this may duplicate the image. "
               if send_clicked else
               "The script did not click the normal chat Send button. ")
            + ("SEND_CLICKED_UNCONFIRMED: " if send_clicked else "")
            + f"Original error: {error!r}"
        ) from error

def send_attachment(driver, attachment_paths, max_retries=2):
    """
    Send images one at a time and return an independent result for each file.
    max_retries counts retries after the first attempt (default: two).
    An uncertain result after clicking Send is never retried automatically,
    because doing so could create a duplicate message.
    """
    if isinstance(attachment_paths, (str, os.PathLike)):
        attachment_paths = [str(attachment_paths)]
    paths = [os.path.abspath(path) for path in (attachment_paths or [])]
    if not paths:
        raise ValueError("No image attachments were selected.")
    missing = [path for path in paths if not os.path.isfile(path)]
    if missing:
        raise FileNotFoundError("Attachment file(s) do not exist: " + ", ".join(missing))

    results = []
    for index, path in enumerate(paths, 1):
        item = {
            "path": path,
            "filename": os.path.basename(path),
            "status": "Failed",
            "attempts": 0,
            "detail": "",
        }
        for attempt in range(1, max(0, int(max_retries)) + 2):
            item["attempts"] = attempt
            try:
                print(f"🖼️ Image {index}/{len(paths)} · {item['filename']} · attempt {attempt}")
                _send_single_attachment(driver, path)
                item["status"] = "Sent"
                item["detail"] = ""
                print(f"✅ Image {index}/{len(paths)} confirmed in chat history.")
                break
            except Exception as error:
                item["detail"] = repr(error)
                if "SEND_CLICKED_UNCONFIRMED:" in str(error):
                    item["status"] = "Unconfirmed"
                    print("⚠️ Send was clicked but delivery confirmation is uncertain; not retrying to avoid duplicates.")
                    break
                if attempt <= max_retries:
                    print(f"↻ Image upload failed before Send; retrying {item['filename']} ({attempt}/{max_retries}).")
                    time.sleep(1.5)
                else:
                    item["status"] = "Failed"
                    print(f"❌ Image failed after {attempt} attempt(s): {item['filename']}")
                    traceback.print_exc()
        results.append(item)
    return results


def send_message(driver, phone_number, message, attachment_paths=None):
    """Send text and optional image batch; return separate delivery statuses."""
    if isinstance(attachment_paths, (str, os.PathLike)):
        attachment_paths = [str(attachment_paths)]
    attachment_paths = list(attachment_paths or [])
    result = {
        "text": "Failed",
        "attachment": "Not requested" if not attachment_paths else "Failed",
        "attachment_count": len(attachment_paths),
        "images": [],
        "status": "Failed",
        "detail": "",
    }
    try:
        encoded_message = quote(message, safe="")
        url = f"https://web.whatsapp.com/send?phone={phone_number}&text={encoded_message}"
        driver.get(url)
        print(f"🌐 Opening chat with {phone_number}...")

        wait = WebDriverWait(driver, 45)

        # WhatsApp Web changes its button markup periodically. First wait for
        # the actual chat and its message composer, then find the Send control
        # within that chat footer rather than relying on one exact XPath.
        wait.until(EC.presence_of_element_located((By.CSS_SELECTOR, "#main")))
        wait.until(lambda current_driver: current_driver.execute_script("""
            const main = document.querySelector('#main');
            const footer = main && main.querySelector('footer');
            if (!footer) return false;
            return !!footer.querySelector(
                '[contenteditable="true"], [role="textbox"], textarea'
            );
        """))

        def find_chat_send_button(current_driver):
            return current_driver.execute_script("""
                const main = document.querySelector('#main');
                const footer = main && main.querySelector('footer');
                if (!footer) return null;
                const visible = el => {
                    if (!el) return false;
                    const r = el.getBoundingClientRect();
                    const s = getComputedStyle(el);
                    return r.width > 0 && r.height > 0 &&
                           s.display !== 'none' && s.visibility !== 'hidden';
                };
                const buttons = [...footer.querySelectorAll(
                    'button, [role="button"], [data-testid="send"]'
                )];
                for (const button of buttons) {
                    if (!visible(button) || button.disabled ||
                        button.getAttribute('aria-disabled') === 'true') continue;
                    const label = [
                        button.getAttribute('aria-label') || '',
                        button.getAttribute('title') || '',
                        button.getAttribute('data-testid') || '',
                        button.innerText || button.textContent || ''
                    ].join(' ');
                    if (/send/i.test(label) ||
                        button.querySelector('[data-icon="send"], [data-testid="send"]')) {
                        return button;
                    }
                }
                // Some builds put the accessible label on the icon itself.
                const icon = footer.querySelector(
                    '[data-icon="send"], [aria-label*="Send" i]'
                );
                if (icon && visible(icon)) {
                    const button = icon.closest('button, [role="button"]');
                    if (button && visible(button) && !button.disabled) return button;
                }
                return null;
            """);

        send_button = wait.until(find_chat_send_button)
        send_button.click()
        result["text"] = "Sent"
        print(f"✅ Text message sent to {phone_number}")

        if attachment_paths:
            try:
                print(f"📎 Attaching {len(attachment_paths)} image(s) to {phone_number}")
                image_results = send_attachment(driver, attachment_paths, max_retries=2)
                result["images"] = image_results
                sent_count = sum(1 for item in image_results if item.get("status") == "Sent")
                uncertain_count = sum(1 for item in image_results if item.get("status") == "Unconfirmed")
                if sent_count == len(image_results):
                    result["attachment"] = "Sent"
                elif sent_count or uncertain_count:
                    result["attachment"] = "Partial"
                else:
                    result["attachment"] = "Failed"
                print(f"📊 Image result for {phone_number}: {sent_count}/{len(image_results)} confirmed sent")
            except Exception as attachment_error:
                result["attachment"] = "Failed"
                result["detail"] = repr(attachment_error)
                result["images"] = [
                    {"path": path, "filename": os.path.basename(path),
                     "status": "Failed", "attempts": 0,
                     "detail": repr(attachment_error)}
                    for path in attachment_paths
                ]
                print(f"⚠️ Text sent, attachment failed for {phone_number}: {attachment_error!r}")
                traceback.print_exc()

        result["status"] = (
            "Success" if result["text"] == "Sent" and result["attachment"] in ("Sent", "Not requested")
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


def start_whatsapp_blast(file_path, message, attachment_paths=None, progress_callback=None):
    """Send only to explicitly opted-in contacts and return detailed statuses."""
    if isinstance(attachment_paths, (str, os.PathLike)):
        attachment_paths = [str(attachment_paths)]
    attachment_paths = list(attachment_paths or [])
    print("🚀 Starting WhatsApp Blaster...")
    contacts = load_contacts(file_path)
    if not contacts:
        print("⚠️ No explicitly opted-in, valid contacts found. Nothing was sent.")
        return {}

    missing_attachments = [path for path in attachment_paths if not os.path.isfile(path)]
    if missing_attachments:
        raise FileNotFoundError("Attachment file(s) not found: " + ", ".join(missing_attachments))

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
        if progress_callback:
            progress_callback({"type": "connected"})

        # Keep Chrome visible during Selenium interaction. A minimized Chrome
        # window can cause ElementNotInteractableException on WhatsApp controls.
        try:
            driver.maximize_window()
            print("🪟 Chrome will remain visible while the campaign runs.")
        except WebDriverException as window_error:
            print(f"⚠️ Could not maximize Chrome: {window_error!r}")

        for index, contact in enumerate(contacts, 1):
            phone = contact["phone"]
            print(f"📤 Sending to {contact['name']} ({phone}) ({index}/{len(contacts)})...")
            statuses[phone] = send_message(driver, phone, message, attachment_paths)
            print(f"📋 {index}/{len(contacts)}: {statuses[phone]['status']}")
            if progress_callback and statuses[phone].get("images"):
                progress_callback({
                    "type": "images",
                    "name": contact["name"],
                    "phone": phone,
                    "images": statuses[phone]["images"],
                })
            if progress_callback:
                progress_callback({
                    "type": "contact",
                    "current": index,
                    "total": len(contacts),
                    "name": contact["name"],
                    "phone": phone,
                    "status": statuses[phone].get("status", "Failed"),
                })

        print("🎉 Sending process completed.")
        return statuses
    finally:
        driver.quit()


def retry_failed_attachments(file_path, attachment_paths, previous_statuses):
    """Retry the selected image batch only for contacts whose text was already sent."""
    if isinstance(attachment_paths, (str, os.PathLike)):
        attachment_paths = [str(attachment_paths)]
    attachment_paths = list(attachment_paths or [])
    if not attachment_paths:
        raise FileNotFoundError("No image attachments are available for retry.")
    missing_attachments = [path for path in attachment_paths if not os.path.isfile(path)]
    if missing_attachments:
        raise FileNotFoundError("Attachment file(s) not found: " + ", ".join(missing_attachments))

    contacts = load_contacts(file_path)
    retry_contacts = [
        contact for contact in contacts
        if isinstance(previous_statuses.get(contact["phone"]), dict)
        and previous_statuses[contact["phone"]].get("text") == "Sent"
        and (
            any(item.get("status") == "Failed"
                for item in previous_statuses[contact["phone"]].get("images", []))
            if previous_statuses[contact["phone"]].get("images")
            else previous_statuses[contact["phone"]].get("attachment") == "Failed"
        )
    ]
    if not retry_contacts:
        print("ℹ️ No contacts qualify for image-only retry.")
        return {}

    driver = get_driver()
    updated = {}
    try:
        driver.get("https://web.whatsapp.com")
        print("🕒 Waiting for WhatsApp Web before image-only retry...")
        WebDriverWait(driver, 120).until(
            EC.presence_of_element_located((
                By.XPATH,
                "//*[@id='pane-side'] | //*[@aria-label='Chat list']"
            ))
        )
        time.sleep(3)
        # Keep Chrome visible so WhatsApp's preview and send controls remain interactable.
        try:
            driver.maximize_window()
            print("🪟 Chrome will remain visible during image retry.")
        except WebDriverException as window_error:
            print(f"⚠️ Could not maximize Chrome: {window_error!r}")

        for index, contact in enumerate(retry_contacts, 1):
            phone = contact["phone"]
            print(f"🖼️ Retrying image only for {contact['name']} ({phone}) ({index}/{len(retry_contacts)})...")
            try:
                # Navigate to the chat without composing or resending the text.
                driver.get(f"https://web.whatsapp.com/send?phone={phone}")
                WebDriverWait(driver, 40).until(
                    EC.presence_of_element_located((
                        By.XPATH,
                        "//*[@id='main']"
                    ))
                )
                previous = previous_statuses[phone]
                image_states = {
                    item.get("path"): item
                    for item in previous.get("images", [])
                }
                failed_paths = [
                    item.get("path") for item in previous.get("images", [])
                    if item.get("status") == "Failed" and item.get("path")
                ] or (attachment_paths if not previous.get("images") else [])
                retry_results = send_attachment(driver, failed_paths, max_retries=2) if failed_paths else []
                for item in retry_results:
                    image_states[item["path"]] = item
                merged_images = [
                    image_states.get(os.path.abspath(path), {
                        "path": os.path.abspath(path),
                        "filename": os.path.basename(path),
                        "status": "Failed",
                        "attempts": 0,
                        "detail": "No retry result was recorded.",
                    })
                    for path in attachment_paths
                ]
                sent_count = sum(1 for item in merged_images if item.get("status") == "Sent")
                attachment_state = "Sent" if sent_count == len(merged_images) else (
                    "Partial" if sent_count or any(item.get("status") == "Unconfirmed" for item in merged_images)
                    else "Failed"
                )
                updated[phone] = {
                    **previous,
                    "images": merged_images,
                    "attachment": attachment_state,
                    "status": "Success" if attachment_state == "Sent" else "Partial",
                    "detail": "",
                }
                print(f"✅ Image-only retry succeeded for {phone}")
            except Exception as error:
                previous = previous_statuses[phone]
                updated[phone] = {
                    **previous,
                    "attachment": "Failed",
                    "status": "Partial",
                    "detail": repr(error),
                }
                print(f"❌ Image-only retry failed for {phone}: {error!r}")
                traceback.print_exc()

        return updated
    finally:
        driver.quit()
