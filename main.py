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
        # ---------- Top navigation ----------
        header = tk.Frame(self.root, bg="#10243A", padx=28, pady=16)
        header.grid(row=0, column=0, sticky="ew")
        header.columnconfigure(1, weight=1)

        logo = tk.Frame(header, bg="#20B875", width=42, height=42)
        logo.grid(row=0, column=0, rowspan=2, sticky="w", padx=(0, 12))
        logo.grid_propagate(False)
        tk.Label(logo, text="M", bg="#20B875", fg="#062719",
                 font=("Segoe UI", 21, "bold")).place(relx=.5, rely=.5, anchor="center")

        brand = tk.Frame(header, bg="#10243A")
        brand.grid(row=0, column=1, sticky="w")
        tk.Label(brand, text="MRSA Campaign Manager", bg="#10243A", fg="#FFFFFF",
                 font=("Segoe UI", 16, "bold")).pack(anchor="w")
        tk.Label(brand, text="WHATSAPP MESSAGING WORKSPACE", bg="#10243A", fg="#A8BACB",
                 font=("Segoe UI", 8, "bold")).pack(anchor="w", pady=(2, 0))

        account = tk.Frame(header, bg="#1B354E", padx=13, pady=8)
        account.grid(row=0, column=2, rowspan=2, sticky="e")
        tk.Label(account, text=f"{self.name}", bg="#1B354E", fg="#FFFFFF",
                 font=("Segoe UI", 9, "bold")).pack(anchor="e")
        tk.Label(account, text=f"{self.user_type.upper()} ACCOUNT  ·  LOCAL SESSION",
                 bg="#1B354E", fg="#8FE2B8",
                 font=("Segoe UI", 8, "bold")).pack(anchor="e", pady=(3, 0))

        # ---------- Main page ----------
        page = tk.Frame(self.root, bg=self.BG, padx=22, pady=18)
        page.grid(row=1, column=0, sticky="nsew")
        page.columnconfigure(0, weight=1)
        page.rowconfigure(2, weight=1)
        self.root.rowconfigure(1, weight=1)

        # ---------- Dashboard welcome and WhatsApp session status ----------
        intro = tk.Frame(page, bg=self.PANEL, padx=20, pady=15,
                         highlightthickness=1, highlightbackground=self.BORDER)
        intro.grid(row=0, column=0, sticky="ew", pady=(0, 13))
        intro.columnconfigure(0, weight=1)

        welcome = tk.Frame(intro, bg=self.PANEL)
        welcome.grid(row=0, column=0, sticky="w")
        tk.Label(welcome, text=f"Welcome back, {self.name}",
                 bg=self.PANEL, fg=self.TEXT,
                 font=("Segoe UI", 17, "bold")).pack(anchor="w")
        tk.Label(welcome, text="Your campaign workspace at a glance. Prepare your audience, "
                               "send responsibly and track delivery.",
                 bg=self.PANEL, fg=self.MUTED,
                 font=("Segoe UI", 9)).pack(anchor="w", pady=(4, 0))
        tk.Label(welcome, text=datetime.datetime.now().strftime("%A, %d %B %Y").upper(),
                 bg=self.PANEL, fg="#94A3B8",
                 font=("Segoe UI", 8, "bold")).pack(anchor="w", pady=(8, 0))

        session = tk.Frame(intro, bg="#F0FDF4", padx=15, pady=10,
                           highlightthickness=1, highlightbackground="#BBF7D0")
        session.grid(row=0, column=1, sticky="e", padx=(18, 0))
        session_head = tk.Frame(session, bg="#F0FDF4")
        session_head.pack(anchor="w")
        self.connection_dot = tk.Label(session_head, text="●", bg="#F0FDF4",
                                        fg="#D97706", font=("Segoe UI", 11, "bold"))
        self.connection_dot.pack(side="left", padx=(0, 7))
        tk.Label(session_head, text="WHATSAPP SESSION",
                 bg="#F0FDF4", fg="#166534",
                 font=("Segoe UI", 8, "bold")).pack(side="left")
        self.connection_status_label = tk.Label(
            session, text="Not connected", bg="#F0FDF4", fg="#92400E",
            font=("Segoe UI", 11, "bold"))
        self.connection_status_label.pack(anchor="w", pady=(4, 1))
        self.connection_detail_label = tk.Label(
            session, text="Chrome connects when a campaign starts",
            bg="#F0FDF4", fg="#64748B", font=("Segoe UI", 8))
        self.connection_detail_label.pack(anchor="w")


        # KPI cards
        kpis = tk.Frame(page, bg=self.BG)
        kpis.grid(row=1, column=0, sticky="ew", pady=(0, 14))
        for i in range(5):
            kpis.columnconfigure(i, weight=1, uniform="kpi")
        self.total_value = self._stat(kpis, "TOTAL CONTACTS", "0", 0, "#1D4ED8")
        self.optin_value = self._stat(kpis, "OPTED-IN", "0", 1, "#15803D")
        self.skipped_value = self._stat(kpis, "SKIPPED", "0", 2, "#B45309")
        self.sent_value = self._stat(kpis, "SUCCESS", "0", 3, "#15803D")
        self.failed_value = self._stat(kpis, "NEEDS ATTENTION", "0", 4, "#DC2626")

        # Main workspace: audience on left, message and media on right
        workspace = tk.Frame(page, bg=self.BG)
        workspace.grid(row=2, column=0, sticky="nsew")
        workspace.columnconfigure(0, weight=11, uniform="main")
        workspace.columnconfigure(1, weight=9, uniform="main")
        workspace.rowconfigure(0, weight=1)

        audience = self._panel(workspace, 15)
        audience.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        audience.columnconfigure(0, weight=1)
        audience.rowconfigure(3, weight=1)

        audience_head = tk.Frame(audience, bg=self.PANEL)
        audience_head.grid(row=0, column=0, sticky="ew")
        audience_head.columnconfigure(0, weight=1)
        tk.Label(audience_head, text="Audience", bg=self.PANEL, fg=self.TEXT,
                 font=("Segoe UI", 12, "bold")).grid(row=0, column=0, sticky="w")
        self._button(audience_head, "＋ Import contacts", self.upload_contacts,
                     primary=True, compact=True).grid(row=0, column=1, sticky="e")

        self.contact_file_label = tk.Label(
            audience, text="No contact file selected", bg=self.PANEL, fg=self.MUTED,
            font=("Segoe UI", 9), anchor="w"
        )
        self.contact_file_label.grid(row=1, column=0, sticky="ew", pady=(9, 10))

        search_row = tk.Frame(audience, bg=self.PANEL)
        search_row.grid(row=2, column=0, sticky="ew", pady=(0, 9))
        search_row.columnconfigure(0, weight=1)
        self.search_var = tk.StringVar()
        self.search_var.trace_add("write", lambda *_: self._filter_contacts())
        search = tk.Entry(
            search_row, textvariable=self.search_var, bg="#F8FAFC", fg=self.TEXT,
            insertbackground=self.TEXT, relief="flat", bd=0,
            font=("Segoe UI", 9), highlightthickness=1,
            highlightbackground=self.BORDER, highlightcolor=self.GREEN
        )
        search.grid(row=0, column=0, sticky="ew", ipady=8, padx=(0, 8))
        tk.Label(search_row, text="Search name / phone", bg=self.PANEL, fg=self.MUTED,
                 font=("Segoe UI", 8)).grid(row=0, column=1, sticky="e")

        table_wrap = tk.Frame(audience, bg=self.PANEL)
        table_wrap.grid(row=3, column=0, sticky="nsew")
        table_wrap.rowconfigure(0, weight=1)
        table_wrap.columnconfigure(0, weight=1)
        self.tree = ttk.Treeview(
            table_wrap, columns=("Name", "Phone", "OptIn"),
            show="headings", style="App.Treeview", height=12
        )
        self.tree.heading("Name", text="CONTACT NAME")
        self.tree.heading("Phone", text="PHONE NUMBER")
        self.tree.heading("OptIn", text="CONSENT")
        self.tree.column("Name", width=155, minwidth=100, anchor="w")
        self.tree.column("Phone", width=145, minwidth=110, anchor="w")
        self.tree.column("OptIn", width=95, minwidth=85, anchor="center")
        scroll = ttk.Scrollbar(table_wrap, orient="vertical", command=self.tree.yview,
                               style="App.Vertical.TScrollbar")
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        scroll.grid(row=0, column=1, sticky="ns")
        self.tree.tag_configure("allowed", foreground="#15803D")
        self.tree.tag_configure("skipped", foreground="#B45309")

        compose_col = tk.Frame(workspace, bg=self.BG)
        compose_col.grid(row=0, column=1, sticky="nsew", padx=(8, 0))
        compose_col.columnconfigure(0, weight=1)
        compose_col.rowconfigure(0, weight=1)

        composer = self._panel(compose_col, 16)
        composer.grid(row=0, column=0, sticky="nsew", pady=(0, 12))
        composer.columnconfigure(0, weight=1)
        composer.rowconfigure(2, weight=1)
        tk.Label(composer, text="Message composer", bg=self.PANEL, fg=self.TEXT,
                 font=("Segoe UI", 12, "bold")).grid(row=0, column=0, sticky="w")
        tk.Label(composer, text="Your message will be sent to opted-in contacts only.",
                 bg=self.PANEL, fg=self.MUTED, font=("Segoe UI", 9)).grid(
                     row=1, column=0, sticky="w", pady=(4, 10))
        self.message_box = tk.Text(
            composer, height=8, wrap="word", bg="#F8FAFC", fg=self.TEXT,
            insertbackground=self.TEXT, selectbackground="#DCFCE7",
            relief="flat", bd=0, font=("Segoe UI", 10),
            padx=12, pady=11, highlightthickness=1,
            highlightbackground=self.BORDER, highlightcolor=self.GREEN
        )
        self.message_box.grid(row=2, column=0, sticky="nsew")
        self.message_box.bind("<KeyRelease>", self._update_message_count)
        self.message_box.bind("<<Paste>>", lambda _e: self.root.after(50, self._update_message_count))
        self.message_box.bind("<<Cut>>", lambda _e: self.root.after(50, self._update_message_count))

        composer_footer = tk.Frame(composer, bg=self.PANEL)
        composer_footer.grid(row=3, column=0, sticky="ew", pady=(6, 0))
        composer_footer.columnconfigure(0, weight=1)
        tk.Label(composer_footer, text="Tip: Keep your message clear and relevant.",
                 bg=self.PANEL, fg=self.MUTED, font=("Segoe UI", 8)).grid(row=0, column=0, sticky="w")
        self.message_count_label = tk.Label(composer_footer, text="0 characters",
                                            bg=self.PANEL, fg=self.MUTED,
                                            font=("Segoe UI", 8))
        self.message_count_label.grid(row=0, column=1, sticky="e")

        media = self._panel(compose_col, 15)
        media.grid(row=1, column=0, sticky="ew", pady=(0, 12))
        media.columnconfigure(0, weight=1)
        media_top = tk.Frame(media, bg=self.PANEL)
        media_top.grid(row=0, column=0, sticky="ew")
        media_top.columnconfigure(0, weight=1)
        tk.Label(media_top, text="Media attachment", bg=self.PANEL, fg=self.TEXT,
                 font=("Segoe UI", 11, "bold")).grid(row=0, column=0, sticky="w")
        self._button(media_top, "Choose file", self.upload_attachment,
                     compact=True).grid(row=0, column=1, sticky="e")
        self.attachment_label = tk.Label(
            media, text="No attachment selected · optional", bg=self.PANEL,
            fg=self.MUTED, font=("Segoe UI", 9), anchor="w"
        )
        self.attachment_label.grid(row=1, column=0, sticky="ew", pady=(8, 0))

        # Delivery monitor and event log
        monitor = self._panel(page, 15)
        monitor.grid(row=3, column=0, sticky="ew", pady=(14, 0))
        monitor.columnconfigure(0, weight=1)
        monitor_top = tk.Frame(monitor, bg=self.PANEL)
        monitor_top.grid(row=0, column=0, sticky="ew")
        monitor_top.columnconfigure(0, weight=1)
        tk.Label(monitor_top, text="Campaign monitor", bg=self.PANEL, fg=self.TEXT,
                 font=("Segoe UI", 12, "bold")).grid(row=0, column=0, sticky="w")
        self.progress_text = tk.Label(monitor_top, text="Ready to launch",
                                      bg=self.PANEL, fg=self.MUTED,
                                      font=("Segoe UI", 9, "bold"))
        self.progress_text.grid(row=0, column=1, sticky="e")
        self.progress = ttk.Progressbar(
            monitor, style="App.Horizontal.TProgressbar",
            orient="horizontal", mode="determinate", maximum=100
        )
        self.progress.grid(row=1, column=0, sticky="ew", pady=(10, 9))

        log_header = tk.Frame(monitor, bg=self.PANEL)
        log_header.grid(row=2, column=0, sticky="ew", pady=(0, 5))
        tk.Label(log_header, text="ACTIVITY LOG", bg=self.PANEL, fg=self.MUTED,
                 font=("Segoe UI", 8, "bold")).pack(side="left")
        tk.Label(log_header, text="Campaign events and report location",
                 bg=self.PANEL, fg=self.MUTED, font=("Segoe UI", 8)).pack(side="right")
        self.log_box = tk.Text(
            monitor, height=5, wrap="word", state="disabled",
            bg="#F8FAFC", fg="#334155", relief="flat", bd=0,
            font=("Consolas", 9), padx=10, pady=8,
            highlightthickness=1, highlightbackground=self.BORDER
        )
        self.log_box.grid(row=3, column=0, sticky="ew")
        self.log_box.tag_configure("success", foreground="#15803D")
        self.log_box.tag_configure("warning", foreground="#B45309")
        self.log_box.tag_configure("error", foreground="#DC2626")

        # Persistent action bar
        actions = tk.Frame(page, bg=self.BG)
        actions.grid(row=4, column=0, sticky="ew", pady=(12, 0))
        actions.columnconfigure(0, weight=1)
        tk.Label(actions, text="CONSENT PROTECTED  ·  Only OptIn = Yes contacts are eligible",
                 bg=self.BG, fg=self.MUTED, font=("Segoe UI", 8, "bold")).grid(
                     row=0, column=0, sticky="w")
        self.retry_button = self._button(
            actions, "↻  Retry failed media", self.retry_images, compact=True)
        self.retry_button.grid(row=0, column=1, sticky="e", padx=(0, 8))
        self.retry_button.config(state="disabled")
        self.send_button = self._button(
            actions, "▶  Start campaign", self.start_blasting, primary=True)
        self.send_button.grid(row=0, column=2, sticky="e")

        self.log("Workspace ready · Import an opted-in audience to begin.")

    def _stat(self, parent, label, value, column, color=None):
        accent = color or self.GREEN
        card = tk.Frame(parent, bg=self.PANEL, padx=14, pady=10,
                        highlightthickness=1, highlightbackground=self.BORDER)
        card.grid(row=0, column=column, sticky="ew",
                  padx=(0 if column == 0 else 7, 0))
        tk.Frame(card, bg=accent, height=3).pack(fill="x", pady=(0, 9))
        tk.Label(card, text=label, bg=self.PANEL, fg=self.MUTED,
                 font=("Segoe UI", 8, "bold")).pack(anchor="w")
        number = tk.Label(card, text=value, bg=self.PANEL, fg=accent,
                          font=("Segoe UI", 22, "bold"))
        number.pack(anchor="w", pady=(4, 0))
        return number

    def _set_connection_status(self, status, detail, color="#92400E"):
        if not hasattr(self, "connection_status_label"):
            return
        self.connection_status_label.config(text=status, fg=color)
        self.connection_detail_label.config(text=detail)
        dot_color = "#16A34A" if color == "#166534" else (
            "#DC2626" if color == "#B91C1C" else "#D97706")
        self.connection_dot.config(fg=dot_color)

    def _filter_contacts(self):
        if self.contact_df is None:
            return
        query = self.search_var.get().strip().lower()
        self.tree.delete(*self.tree.get_children())
        for _, row in self.contact_df.iterrows():
            name = str(row.get("Name", ""))
            phone = str(row.get("Phone", ""))
            consent = str(row.get("OptIn", "")).strip()
            if query and query not in name.lower() and query not in phone.lower():
                continue
            allowed = is_opted_in(consent)
            self.tree.insert(
                "", "end",
                values=(name, phone, "OPTED IN" if allowed else "SKIPPED"),
                tags=("allowed" if allowed else "skipped",)
            )

    def _update_message_count(self, _event=None):
        if hasattr(self, "message_count_label"):
            count = len(self.message_box.get("1.0", "end-1c"))
            self.message_count_label.config(text=f"{count:,} characters")

    def _refresh_delivery_kpis(self, statuses=None):
        statuses = statuses or {}
        success = sum(1 for result in statuses.values()
                      if isinstance(result, dict) and result.get("status") == "Success")
        partial = sum(1 for result in statuses.values()
                      if isinstance(result, dict) and result.get("status") == "Partial")
        failed = sum(1 for result in statuses.values()
                     if isinstance(result, dict) and result.get("status") == "Failed")
        self.sent_value.config(text=str(success))
        self.failed_value.config(text=str(failed + partial))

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
            eligible_count = sum(1 for value in dataframe["OptIn"] if is_opted_in(value))
            self._filter_contacts()
            skipped = len(dataframe) - eligible_count
            self._refresh_delivery_kpis({})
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
        self._set_connection_status("Connecting…", "Waiting for WhatsApp Web / QR scan")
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
        self._set_connection_status("Session finished", "Campaign process has ended", "#166534")
        self.last_statuses = statuses or {}
        self.last_attachment_path = self.attachment_path
        self._refresh_delivery_kpis(self.last_statuses)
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
        self._set_connection_status("Retry in progress", "Chrome is processing failed media")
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
            self._refresh_delivery_kpis(self.last_statuses)
            self.log(
                f"Image-only retry finished · updated {len(updated)} contact(s)",
                "success",
            )

        self.send_button.config(state="normal", text="▶  Start campaign")
        self._set_connection_status("Session finished", "Image retry process has ended", "#166534")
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
