import datetime
import os
import queue
import threading
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

import pandas as pd

from login import LoginWindow
from sender import start_whatsapp_blast, retry_failed_attachments, is_opted_in
import logs


class WhatsAppBlasterApp:
    BG = "#F3F6FA"
    PANEL = "#FFFFFF"
    PANEL_LIGHT = "#F8FAFC"
    TEXT = "#172B4D"
    MUTED = "#64748B"
    GREEN = "#16A34A"
    GREEN_DARK = "#DCFCE7"
    BORDER = "#E2E8F0"

    def __init__(self, root, user_type, name):
        self.root = root
        self.user_type = user_type
        self.name = name
        self.contact_df = None
        self.file_path = None
        self.attachment_path = None
        self.campaign_queue = queue.Queue()
        self.last_statuses = {}
        self.last_attachment_path = None
        self._configure_window()
        self._configure_styles()
        self.create_ui()

    def _configure_window(self):
        self.root.title("MRSA | WhatsApp Campaign Manager")
        self.root.geometry("1360x880")
        self.root.minsize(1120, 740)
        self.root.configure(bg=self.BG)
        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(1, weight=1)

    def _configure_styles(self):
        style = ttk.Style()
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass

        style.configure(
            "App.Treeview",
            background=self.PANEL,
            fieldbackground=self.PANEL,
            foreground=self.TEXT,
            rowheight=38,
            borderwidth=0,
            font=("Segoe UI", 10),
        )
        style.configure(
            "App.Treeview.Heading",
            background=self.PANEL_LIGHT,
            foreground="#475569",
            relief="flat",
            borderwidth=0,
            font=("Segoe UI", 9, "bold"),
            padding=(12, 11),
        )
        style.map(
            "App.Treeview",
            background=[("selected", "#DCFCE7")],
            foreground=[("selected", "#166534")],
        )
        style.configure(
            "App.Vertical.TScrollbar",
            background=self.PANEL_LIGHT,
            troughcolor=self.PANEL,
            bordercolor=self.PANEL,
            arrowcolor=self.MUTED,
        )
        style.configure(
            "App.Horizontal.TProgressbar",
            troughcolor="#E2E8F0",
            background=self.GREEN,
            bordercolor="#E2E8F0",
            lightcolor=self.GREEN,
            darkcolor=self.GREEN,
            thickness=9,
        )

    def _panel(self, parent, padding=16):
        return tk.Frame(
            parent, bg=self.PANEL, padx=padding, pady=padding,
            highlightthickness=1, highlightbackground=self.BORDER
        )

    def _label(self, parent, text, size=10, color=None, bold=False, **kwargs):
        return tk.Label(
            parent, text=text, bg=kwargs.pop("bg", self.PANEL),
            fg=color or self.TEXT,
            font=("Segoe UI", size, "bold" if bold else "normal"),
            **kwargs
        )

    def _button(self, parent, text, command, primary=False, compact=False):
        bg = self.GREEN if primary else self.PANEL_LIGHT
        fg = "#FFFFFF" if primary else self.TEXT
        hover_bg = "#15803D" if primary else "#EEF2F7"
        button = tk.Button(
            parent, text=text, command=command,
            bg=bg, fg=fg, activebackground=hover_bg,
            activeforeground=fg, relief="flat", bd=0, cursor="hand2",
            padx=16 if compact else 21, pady=9 if compact else 12,
            font=("Segoe UI", 9, "bold"),
            highlightthickness=1, highlightbackground=self.BORDER,
        )
        button.bind("<Enter>", lambda _event: button.config(bg=hover_bg) if str(button["state"]) != "disabled" else None)
        button.bind("<Leave>", lambda _event: button.config(bg=bg) if str(button["state"]) != "disabled" else None)
        return button

    def create_ui(self):
        # Header
        header = tk.Frame(self.root, bg=self.PANEL, padx=28, pady=18,
                          highlightthickness=0)
        header.grid(row=0, column=0, sticky="ew")
        header.columnconfigure(1, weight=1)
        brand_mark = tk.Frame(header, bg="#DCFCE7", width=48, height=48)
        brand_mark.grid(row=0, column=0, rowspan=2, sticky="w", padx=(0, 13))
        brand_mark.grid_propagate(False)
        self._label(brand_mark, "M", 22, "#166534", True, bg="#DCFCE7").place(relx=.5, rely=.5, anchor="center")
        brand = tk.Frame(header, bg=self.PANEL)
        brand.grid(row=0, column=1, sticky="w")
        self._label(brand, "MRSA Campaign Manager", 17, self.TEXT, True, bg=self.PANEL).pack(anchor="w")
        self._label(brand, "WHATSAPP CAMPAIGNS  ·  CONSENT-FIRST WORKSPACE", 8, self.MUTED, True, bg=self.PANEL).pack(anchor="w", pady=(3, 0))

        account = tk.Frame(header, bg=self.PANEL_LIGHT, padx=14, pady=9,
                           highlightthickness=1, highlightbackground=self.BORDER)
        account.grid(row=0, column=2, rowspan=2, sticky="e")
        self._label(account, f"Signed in as  {self.name}", 9, self.TEXT, True, bg=self.PANEL_LIGHT).pack(anchor="e")
        self._label(account, self.user_type.upper(), 8, self.GREEN, True, bg=self.PANEL_LIGHT).pack(anchor="e", pady=(3, 0))

        accent = tk.Frame(self.root, bg=self.GREEN, height=2)
        accent.grid(row=0, column=0, sticky="sew")

        # Main two-column workspace
        body = tk.Frame(self.root, bg=self.BG, padx=24, pady=22)
        body.grid(row=1, column=0, sticky="nsew")
        body.columnconfigure(0, weight=5, uniform="workspace")
        body.columnconfigure(1, weight=4, uniform="workspace")
        body.rowconfigure(0, weight=1)

        left = tk.Frame(body, bg=self.BG)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 9))
        left.rowconfigure(1, weight=1)
        left.columnconfigure(0, weight=1)

        right = tk.Frame(body, bg=self.BG)
        right.grid(row=0, column=1, sticky="nsew", padx=(9, 0))
        right.rowconfigure(3, weight=1)
        right.columnconfigure(0, weight=1)

        # Contacts card
        contacts_card = self._panel(left, 16)
        contacts_card.grid(row=0, column=0, sticky="ew", pady=(0, 12))
        contacts_card.columnconfigure(0, weight=1)

        top = tk.Frame(contacts_card, bg=self.PANEL)
        top.grid(row=0, column=0, sticky="ew")
        top.columnconfigure(0, weight=1)
        self._label(top, "01  /  AUDIENCE", 10, self.GREEN, True).grid(
            row=0, column=0, sticky="w"
        )
        self._button(top, "＋  Import CSV / Excel", self.upload_contacts, primary=True, compact=True).grid(
            row=0, column=1, sticky="e"
        )

        self.contact_file_label = self._label(
            contacts_card, "No contact file selected", 9, self.MUTED
        )
        self.contact_file_label.grid(row=1, column=0, sticky="w", pady=(10, 8))

        stats = tk.Frame(contacts_card, bg=self.PANEL)
        stats.grid(row=2, column=0, sticky="ew")
        for i in range(3):
            stats.columnconfigure(i, weight=1)
        self.total_value = self._stat(stats, "TOTAL", "0", 0)
        self.optin_value = self._stat(stats, "OPTED IN", "0", 1, self.GREEN)
        self.skipped_value = self._stat(stats, "SKIPPED", "0", 2, "#B45309")

        # Table card
        table_card = self._panel(left, 10)
        table_card.grid(row=1, column=0, sticky="nsew")
        table_card.rowconfigure(1, weight=1)
        table_card.columnconfigure(0, weight=1)
        self._label(table_card, "CONTACT PREVIEW", 9, self.MUTED, True).grid(
            row=0, column=0, sticky="w", padx=5, pady=(0, 10)
        )

        table_wrap = tk.Frame(table_card, bg=self.PANEL)
        table_wrap.grid(row=1, column=0, sticky="nsew")
        table_wrap.rowconfigure(0, weight=1)
        table_wrap.columnconfigure(0, weight=1)
        self.tree = ttk.Treeview(
            table_wrap, columns=("Name", "Phone", "OptIn"),
            show="headings", style="App.Treeview", height=13
        )
        for col, width in (("Name", 145), ("Phone", 145), ("OptIn", 75)):
            self.tree.heading(col, text=col.upper())
            self.tree.column(col, width=width, anchor="w")
        scrollbar = ttk.Scrollbar(
            table_wrap, orient="vertical", command=self.tree.yview,
            style="App.Vertical.TScrollbar"
        )
        self.tree.configure(yscrollcommand=scrollbar.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        scrollbar.grid(row=0, column=1, sticky="ns")

        # Message card
        message_card = self._panel(right, 16)
        message_card.grid(row=0, column=0, sticky="ew", pady=(0, 12))
        message_card.columnconfigure(0, weight=1)
        self._label(message_card, "02  /  MESSAGE COMPOSER", 10, self.GREEN, True).grid(
            row=0, column=0, sticky="w"
        )
        self._label(
            message_card, "Write the message you want to send to opted-in contacts.",
            9, self.MUTED
        ).grid(row=1, column=0, sticky="w", pady=(4, 10))

        self.message_box = tk.Text(
            message_card, height=6, wrap="word",
            bg="#F8FAFC", fg=self.TEXT, insertbackground=self.TEXT,
            selectbackground="#DCFCE7", relief="flat", bd=0,
            font=("Segoe UI", 10), padx=12, pady=10,
            highlightthickness=1, highlightbackground=self.BORDER,
            highlightcolor=self.GREEN,
        )
        self.message_box.grid(row=2, column=0, sticky="ew")
        self.message_box.insert("1.0", "")

        # Attachment card
        attachment_card = self._panel(right, 16)
        attachment_card.grid(row=1, column=0, sticky="ew", pady=(0, 12))
        attachment_card.columnconfigure(0, weight=1)
        self._label(attachment_card, "03  /  ATTACHMENTS", 10, self.GREEN, True).grid(
            row=0, column=0, sticky="w"
        )
        attachment_row = tk.Frame(attachment_card, bg=self.PANEL)
        attachment_row.grid(row=1, column=0, sticky="ew", pady=(9, 0))
        attachment_row.columnconfigure(0, weight=1)
        self.attachment_label = self._label(
            attachment_row, "No file attached · optional", 9, self.MUTED
        )
        self.attachment_label.grid(row=0, column=0, sticky="w")
        self._button(
            attachment_row, "Choose file", self.upload_attachment, compact=True
        ).grid(row=0, column=1, sticky="e")

        # Activity card
        activity_card = self._panel(right, 16)
        activity_card.grid(row=2, column=0, sticky="ew", pady=(0, 12))
        activity_card.columnconfigure(0, weight=1)
        activity_top = tk.Frame(activity_card, bg=self.PANEL)
        activity_top.grid(row=0, column=0, sticky="ew")
        activity_top.columnconfigure(0, weight=1)
        self._label(activity_top, "04  /  DELIVERY MONITOR", 10, self.GREEN, True).grid(
            row=0, column=0, sticky="w"
        )
        self.progress_text = self._label(
            activity_top, "Ready", 9, self.MUTED, True
        )
        self.progress_text.grid(row=0, column=1, sticky="e")
        self.progress = ttk.Progressbar(
            activity_card, style="App.Horizontal.TProgressbar",
            orient="horizontal", mode="determinate", maximum=100
        )
        self.progress.grid(row=1, column=0, sticky="ew", pady=(10, 0))

        # Logs card
        logs_card = self._panel(right, 12)
        logs_card.grid(row=3, column=0, sticky="nsew", pady=(0, 12))
        logs_card.rowconfigure(1, weight=1)
        logs_card.columnconfigure(0, weight=1)
        self._label(logs_card, "CAMPAIGN ACTIVITY", 9, self.MUTED, True).grid(
            row=0, column=0, sticky="w", padx=4, pady=(0, 9)
        )
        self.log_box = tk.Text(
            logs_card, height=9, wrap="word", state="disabled",
            bg="#F8FAFC", fg="#334155", relief="flat", bd=0,
            font=("Consolas", 9), padx=10, pady=9,
            highlightthickness=1, highlightbackground=self.BORDER,
        )
        self.log_box.grid(row=1, column=0, sticky="nsew")
        self.log_box.tag_configure("success", foreground="#16A34A")
        self.log_box.tag_configure("warning", foreground="#B45309")
        self.log_box.tag_configure("error", foreground="#DC2626")

        # Footer action area
        footer = tk.Frame(right, bg=self.BG)
        footer.grid(row=4, column=0, sticky="ew")
        footer.columnconfigure(0, weight=1)
        self._label(
            footer, "Only contacts with explicit OptIn = Yes are processed.",
            8, self.MUTED, bg=self.BG
        ).grid(row=0, column=0, sticky="w")
        self.retry_button = self._button(
            footer, "↻  Retry failed images", self.retry_images, compact=True
        )
        self.retry_button.grid(row=0, column=1, sticky="e", padx=(0, 8))
        self.retry_button.config(state="disabled")
        self.send_button = self._button(
            footer, "▶  Start campaign", self.start_blasting, primary=True
        )
        self.send_button.grid(row=0, column=2, sticky="e")

        # Initial log and status
        self.log("Workspace ready · Import your opted-in audience to begin.")

    def _stat(self, parent, label, value, column, color=None):
        box = tk.Frame(
            parent, bg=self.PANEL_LIGHT, padx=11, pady=9,
            highlightthickness=1, highlightbackground=self.BORDER
        )
        box.grid(row=0, column=column, sticky="ew", padx=(0 if column == 0 else 5, 5))
        tk.Label(
            box, text=label, bg=self.PANEL_LIGHT, fg=self.MUTED,
            font=("Segoe UI", 8, "bold")
        ).pack(anchor="w")
        value_label = tk.Label(
            box, text=value, bg=self.PANEL_LIGHT, fg=color or self.TEXT,
            font=("Segoe UI", 17, "bold")
        )
        value_label.pack(anchor="w", pady=(2, 0))
        return value_label

    @staticmethod
    def _read_contact_file(file_path):
        if file_path.lower().endswith(".csv"):
            return pd.read_csv(file_path, dtype=str, keep_default_na=False)
        return pd.read_excel(file_path, dtype=str, keep_default_na=False)

    def upload_contacts(self):
        file_path = filedialog.askopenfilename(
            filetypes=[
                ("CSV files", "*.csv"),
                ("Excel files", "*.xlsx *.xls"),
                ("All files", "*.*"),
            ]
        )
        if not file_path:
            return

        try:
            dataframe = self._read_contact_file(file_path)
            required = {"Name", "Phone", "OptIn"}
            missing = required.difference(dataframe.columns)
            if missing:
                raise ValueError(
                    "Required columns: Name, Phone, OptIn.\n"
                    "Add OptIn = Yes only when the person has explicitly agreed."
                )

            self.contact_df = dataframe
            self.file_path = file_path
            self.last_statuses = {}
            self.last_attachment_path = None
            self._update_retry_button()
            self.tree.delete(*self.tree.get_children())
            eligible_count = 0

            for _, row in dataframe.iterrows():
                opt_in = str(row.get("OptIn", "")).strip()
                allowed = is_opted_in(opt_in)
                eligible_count += int(allowed)
                self.tree.insert(
                    "", "end",
                    values=(
                        row.get("Name", ""),
                        row.get("Phone", ""),
                        "YES" if allowed else "NO / SKIP",
                    ),
                    tags=("allowed" if allowed else "skipped",),
                )

            self.tree.tag_configure("allowed", foreground="#16A34A")
            self.tree.tag_configure("skipped", foreground="#B45309")
            skipped = len(dataframe) - eligible_count
            self.total_value.config(text=str(len(dataframe)))
            self.optin_value.config(text=str(eligible_count))
            self.skipped_value.config(text=str(skipped))
            self.contact_file_label.config(
                text=os.path.basename(file_path), fg=self.TEXT
            )
            self.log(
                f"Imported {len(dataframe)} rows · {eligible_count} eligible · {skipped} skipped",
                "success",
            )
            messagebox.showinfo(
                "Audience imported",
                f"Total rows: {len(dataframe)}\n"
                f"Opted in: {eligible_count}\n"
                f"Skipped: {skipped}",
            )
        except Exception as error:
            self.contact_df = None
            self.file_path = None
            self.log(f"Contact import failed: {error}", "error")
            messagebox.showerror("Contact file error", str(error))

    def upload_attachment(self):
        attachment_file = filedialog.askopenfilename(
            filetypes=[
                ("Images", "*.jpg *.jpeg *.png *.gif *.webp *.bmp"),
                ("Documents", "*.pdf *.doc *.docx *.xls *.xlsx *.txt"),
                ("All files", "*.*"),
            ]
        )
        if attachment_file:
            self.attachment_path = attachment_file
            self.last_statuses = {}
            self.last_attachment_path = None
            self._update_retry_button()
            self.attachment_label.config(
                text=os.path.basename(attachment_file), fg=self.GREEN
            )
            self.log(f"Attachment selected: {os.path.basename(attachment_file)}")

    def log(self, message, level="info"):
        self.log_box.configure(state="normal")
        prefix = {
            "success": "✓ ",
            "warning": "! ",
            "error": "✕ ",
            "info": "· ",
        }.get(level, "· ")
        self.log_box.insert(tk.END, prefix + message + "\n", level)
        self.log_box.see(tk.END)
        self.log_box.configure(state="disabled")
        self.root.update_idletasks()

    @staticmethod
    def _normalized_phone(value):
        return "".join(ch for ch in str(value) if ch.isdigit())

    def start_blasting(self):
        message = self.message_box.get("1.0", tk.END).strip()
        if self.contact_df is None or self.contact_df.empty or not self.file_path:
            messagebox.showwarning("Audience required", "Import a valid contact file first.")
            return
        if not message:
            messagebox.showwarning("Message required", "Enter your message before starting.")
            self.message_box.focus_set()
            return
        if self.attachment_path and not os.path.isfile(self.attachment_path):
            messagebox.showerror("Attachment missing", "The selected attachment no longer exists.")
            return

        eligible = self.contact_df[self.contact_df["OptIn"].apply(is_opted_in)]
        if eligible.empty:
            messagebox.showwarning(
                "No eligible contacts",
                "No rows have explicit OptIn = Yes. Nothing will be sent."
            )
            return

        confirmed = messagebox.askyesno(
            "Confirm campaign",
            f"Ready to send to {len(eligible)} opted-in contacts.\\n\\n"
            "Contacts without explicit OptIn = Yes will be skipped.\\n"
            "Continue?"
        )
        if not confirmed:
            return

        self.send_button.config(state="disabled", text="Campaign running…")
        self.progress["value"] = 0
        self.progress["maximum"] = max(len(self.contact_df), 1)
        self.progress_text.config(text="Connecting to WhatsApp…")
        self.log(
            "Campaign started. The window will remain responsive while Chrome works.",
            "warning",
        )

        # Selenium can wait up to 120 seconds for WhatsApp Web. Run it outside
        # Tkinter's UI thread so Windows does not mark the campaign window
        # as Not Responding while Chrome loads or the QR code is scanned.
        def campaign_worker():
            try:
                statuses = start_whatsapp_blast(
                    self.file_path, message, self.attachment_path
                ) or {}
                self.campaign_queue.put(("done", statuses, None))
            except Exception as error:
                self.campaign_queue.put(("done", {}, repr(error)))

        threading.Thread(target=campaign_worker, daemon=True).start()
        self.root.after(200, self._check_campaign_result)

    def _check_campaign_result(self):
        try:
            _, statuses, error_text = self.campaign_queue.get_nowait()
        except queue.Empty:
            self.root.after(200, self._check_campaign_result)
            return

        if error_text:
            self.log(f"Sending process stopped: {error_text}", "error")

        self.send_button.config(state="normal", text="▶  Start campaign")
        self.last_statuses = statuses or {}
        self.last_attachment_path = self.attachment_path
        self._update_retry_button()
        self._finish_campaign(self.last_statuses)


    def _update_retry_button(self):
        retry_count = sum(
            1 for result in self.last_statuses.values()
            if isinstance(result, dict)
            and result.get("text") == "Sent"
            and result.get("attachment") == "Failed"
        )
        can_retry = bool(self.last_attachment_path and retry_count)
        self.retry_button.config(
            state="normal" if can_retry else "disabled"
        )
        if can_retry:
            self.retry_button.config(text=f"↻  Retry failed images ({retry_count})")
        else:
            self.retry_button.config(text="↻  Retry failed images")

    def retry_images(self):
        retry_count = sum(
            1 for result in self.last_statuses.values()
            if isinstance(result, dict)
            and result.get("text") == "Sent"
            and result.get("attachment") == "Failed"
        )
        if not retry_count:
            messagebox.showinfo("No failed images", "There are no failed images eligible for retry.")
            return

        confirmed = messagebox.askyesno(
            "Confirm image-only retry",
            f"Retry images for {retry_count} contacts?\n\n"
            "Previously sent text messages will NOT be sent again.\n"
            "If an image actually reached WhatsApp but its confirmation timed out, "
            "retrying could send a duplicate image. Check the chat first if delivery is uncertain.\n\n"
            "Continue?"
        )
        if not confirmed:
            return

        self.send_button.config(state="disabled")
        self.retry_button.config(state="disabled", text="Retrying images…")
        self.progress_text.config(text="Retrying failed images…")
        self.log(
            f"Image-only retry started for {retry_count} contacts. Text messages will not be resent.",
            "warning",
        )

        def retry_worker():
            try:
                updated = retry_failed_attachments(
                    self.file_path, self.last_attachment_path, self.last_statuses
                ) or {}
                self.campaign_queue.put(("retry_done", updated, None))
            except Exception as error:
                self.campaign_queue.put(("retry_done", {}, repr(error)))

        threading.Thread(target=retry_worker, daemon=True).start()
        self.root.after(200, self._check_retry_result)

    def _check_retry_result(self):
        try:
            _, updated, error_text = self.campaign_queue.get_nowait()
        except queue.Empty:
            self.root.after(200, self._check_retry_result)
            return

        if error_text:
            self.log(f"Image retry stopped: {error_text}", "error")
        else:
            self.last_statuses.update(updated)
            self.log(
                f"Image-only retry finished · updated {len(updated)} contact(s)",
                "success",
            )

        self.send_button.config(state="normal", text="▶  Start campaign")
        self._update_retry_button()
        self._finish_campaign(self.last_statuses)

    def _finish_campaign(self, statuses):
        log_entries = []
        counts = {"Success": 0, "Partial": 0, "Failed": 0, "Skipped": 0}
        for index, (_, row) in enumerate(self.contact_df.iterrows(), start=1):
            name = str(row.get("Name", "")).strip()
            raw_phone = str(row.get("Phone", "")).strip()
            phone = self._normalized_phone(raw_phone)

            if not is_opted_in(row.get("OptIn", "")):
                status, detail = "Skipped", "No explicit OptIn = Yes"
            elif len(phone) < 8 or len(phone) > 15 or not name:
                status, detail = "Failed", "Invalid name or phone number"
            else:
                result = statuses.get(phone, {})
                status = result.get("status", "Failed") if isinstance(result, dict) else "Failed"
                detail = result.get("detail", "") if isinstance(result, dict) else ""
                if status == "Success":
                    self.log(f"{name} ({phone}) · text and attachment sent", "success")
                elif status == "Partial":
                    self.log(f"{name} ({phone}) · text sent, attachment failed", "warning")
                else:
                    self.log(f"{name} ({phone}) · message failed: {detail or 'unknown error'}", "error")

            counts[status] = counts.get(status, 0) + 1
            log_entries.append({
                "Name": name,
                "Phone": raw_phone,
                "Status": status,
                "Details": detail,
                "Time": str(datetime.datetime.now()),
            })
            self.progress["value"] = index
            self.progress_text.config(text=f"Reporting {index}/{len(self.contact_df)}")
            self.root.update_idletasks()

        self.log(
            "Campaign finished · " + " | ".join(
                f"{key}: {value}" for key, value in counts.items()
            ),
            "success",
        )
        self.progress_text.config(text="Completed")
        try:
            if log_entries:
                report_path = logs.save_log(log_entries)
                self.log(f"Report saved: {report_path}", "success")
        except Exception as error:
            self.log(f"Could not save report: {error!r}", "error")

        messagebox.showinfo(
            "Campaign completed",
            "Success: {Success}\\nPartial: {Partial}\\nFailed: {Failed}\\nSkipped: {Skipped}".format(**counts)
        )

    def run(self):
        self.root.mainloop()


def open_main_panel(user_type, name):
    root = tk.Tk()
    app = WhatsAppBlasterApp(root, user_type, name)
    app.run()


if __name__ == "__main__":
    def launch_main_app(role, name):
        open_main_panel(role, name)

    root_login = tk.Tk()
    LoginWindow(root_login, on_success=launch_main_app)
    root_login.mainloop()
