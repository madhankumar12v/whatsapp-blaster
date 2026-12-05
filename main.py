import datetime
import glob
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
        self.attachment_paths = []
        self.campaign_queue = queue.Queue()
        self.last_statuses = {}
        self.last_attachment_path = None
        self.contacts_dirty = False
        self._configure_window()
        self._configure_styles()
        self.create_ui()

    def _configure_window(self):
        self.root.title("MRSA | WhatsApp Campaign Manager")
        self.root.geometry("1360x880")
        self.root.minsize(1120, 740)
        self.root.configure(bg=self.BG)
        self.root.columnconfigure(0, weight=0, minsize=196)
        self.root.columnconfigure(1, weight=1)
        self.root.rowconfigure(1, weight=1)
        self.root.rowconfigure(2, weight=0)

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
        header.grid(row=0, column=0, columnspan=2, sticky="ew")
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
        # ---------- SaaS-style workspace shell ----------
        sidebar = tk.Frame(self.root, bg="#10243A", padx=14, pady=18,
                           highlightthickness=0)
        sidebar.grid(row=1, column=0, sticky="nsew")
        sidebar.grid_propagate(False)
        sidebar.configure(width=196)
        sidebar.columnconfigure(0, weight=1)

        tk.Label(sidebar, text="WORKSPACE", bg="#10243A", fg="#8FA6BB",
                 font=("Segoe UI", 8, "bold")).grid(
                     row=0, column=0, sticky="w", padx=8, pady=(2, 12))
        self._sidebar_button(sidebar, "▦   Overview", lambda: self._focus_section("overview"), 1, active=True)
        self._sidebar_button(sidebar, "♙   Contacts", lambda: self._focus_section("contacts"), 2)
        self._sidebar_button(sidebar, "✎   Message composer", lambda: self._focus_section("composer"), 3)
        self._sidebar_button(sidebar, "◷   Campaign activity", lambda: self._focus_section("activity"), 4)
        self._sidebar_button(sidebar, "▤   Campaign history", lambda: self._focus_section("history"), 5)

        tk.Frame(sidebar, bg="#294158", height=1).grid(
            row=6, column=0, sticky="ew", padx=7, pady=(18, 14))
        tk.Label(sidebar, text="CAMPAIGN SAFETY", bg="#10243A", fg="#8FA6BB",
                 font=("Segoe UI", 8, "bold")).grid(
                     row=7, column=0, sticky="w", padx=8, pady=(0, 8))
        safety = tk.Frame(sidebar, bg="#19364D", padx=11, pady=10)
        safety.grid(row=8, column=0, sticky="ew", padx=3)
        tk.Label(safety, text="✓  Consent protected", bg="#19364D",
                 fg="#8FE2B8", font=("Segoe UI", 9, "bold")).pack(anchor="w")
        tk.Label(safety, text="Only contacts marked\nOptIn = Yes are eligible.",
                 bg="#19364D", fg="#C0CFDC", justify="left",
                 font=("Segoe UI", 8)).pack(anchor="w", pady=(5, 0))

        tk.Frame(sidebar, bg="#294158", height=1).grid(
            row=9, column=0, sticky="ew", padx=7, pady=(18, 12))
        tk.Label(sidebar, text="MRSA DESKTOP", bg="#10243A", fg="#8FE2B8",
                 font=("Segoe UI", 8, "bold")).grid(
                     row=10, column=0, sticky="w", padx=8)
        tk.Label(sidebar, text="Local workspace edition",
                 bg="#10243A", fg="#8FA6BB",
                 font=("Segoe UI", 8)).grid(
                     row=11, column=0, sticky="w", padx=8, pady=(4, 0))

        # Scrollable content area: sidebar navigation moves to real sections.
        content_host = tk.Frame(self.root, bg=self.BG)
        content_host.grid(row=1, column=1, sticky="nsew")
        content_host.rowconfigure(0, weight=1)
        content_host.columnconfigure(0, weight=1)
        self.content_canvas = tk.Canvas(
            content_host, bg=self.BG, highlightthickness=0, bd=0
        )
        self.content_canvas.grid(row=0, column=0, sticky="nsew")
        content_scroll = ttk.Scrollbar(
            content_host, orient="vertical", command=self.content_canvas.yview,
            style="App.Vertical.TScrollbar"
        )
        content_scroll.grid(row=0, column=1, sticky="ns")
        self.content_canvas.configure(yscrollcommand=content_scroll.set)

        page = tk.Frame(self.content_canvas, bg=self.BG, padx=22, pady=18)
        self.page = page
        self.page_window = self.content_canvas.create_window(
            (0, 0), window=page, anchor="nw"
        )
        page.bind(
            "<Configure>",
            lambda _event: self.content_canvas.configure(
                scrollregion=self.content_canvas.bbox("all")
            )
        )
        self.content_canvas.bind(
            "<Configure>",
            lambda event: self.content_canvas.itemconfigure(
                self.page_window, width=event.width
            )
        )
        self.content_canvas.bind_all(
            "<MouseWheel>",
            lambda event: self.content_canvas.yview_scroll(
                int(-1 * (event.delta / 120)), "units"
            )
        )
        page.columnconfigure(0, weight=1)
        page.rowconfigure(2, weight=1)

        # Persistent footer status bar
        statusbar = tk.Frame(self.root, bg="#FFFFFF", padx=18, pady=7,
                             highlightthickness=1, highlightbackground=self.BORDER)
        statusbar.grid(row=2, column=0, columnspan=2, sticky="ew")
        statusbar.columnconfigure(0, weight=1)
        tk.Label(statusbar, text="●  LOCAL SESSION",
                 bg="#FFFFFF", fg="#15803D",
                 font=("Segoe UI", 8, "bold")).grid(row=0, column=0, sticky="w")
        tk.Label(statusbar, text="MRSA Campaign Manager  ·  Desktop edition",
                 bg="#FFFFFF", fg=self.MUTED,
                 font=("Segoe UI", 8)).grid(row=0, column=1, sticky="e")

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
        self.section_widgets = {"overview": intro, "contacts": audience}
        audience.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        audience.columnconfigure(0, weight=1)
        audience.rowconfigure(4, weight=1)

        audience_head = tk.Frame(audience, bg=self.PANEL)
        audience_head.grid(row=0, column=0, sticky="ew")
        audience_head.columnconfigure(0, weight=1)
        tk.Label(audience_head, text="Audience", bg=self.PANEL, fg=self.TEXT,
                 font=("Segoe UI", 12, "bold")).grid(row=0, column=0, sticky="w")
        audience_actions = tk.Frame(audience_head, bg=self.PANEL)
        audience_actions.grid(row=0, column=1, sticky="e")
        self._button(audience_actions, "＋ Add", self.add_contact,
                     compact=True).pack(side="left", padx=(0, 5))
        self._button(audience_actions, "Edit", self.edit_contact,
                     compact=True).pack(side="left", padx=(0, 5))
        self._button(audience_actions, "Delete", self.delete_contact,
                     compact=True).pack(side="left", padx=(0, 5))
        self._button(audience_actions, "Import", self.upload_contacts,
                     primary=True, compact=True).pack(side="left")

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

        contact_tools = tk.Frame(audience, bg=self.PANEL)
        contact_tools.grid(row=3, column=0, sticky="ew", pady=(0, 7))
        contact_tools.columnconfigure(0, weight=1)
        self.contact_count_label = tk.Label(
            contact_tools, text="0 contacts", bg=self.PANEL, fg=self.MUTED,
            font=("Segoe UI", 8))
        self.contact_count_label.grid(row=0, column=0, sticky="w")
        self.save_contacts_button = self._button(
            contact_tools, "Save changes", self.save_contacts, compact=True)
        self.save_contacts_button.grid(row=0, column=1, sticky="e")
        self.save_contacts_button.config(state="disabled")

        table_wrap = tk.Frame(audience, bg=self.PANEL)
        table_wrap.grid(row=4, column=0, sticky="nsew")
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
        self.section_widgets["composer"] = composer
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
        self._button(media_top, "＋ Add images", self.upload_attachment,
                     compact=True).grid(row=0, column=1, sticky="e")
        self._button(media_top, "Clear", self.clear_attachments,
                     compact=True).grid(row=0, column=2, sticky="e", padx=(6, 0))
        self.attachment_label = tk.Label(
            media, text="No images selected · optional", bg=self.PANEL,
            fg=self.MUTED, font=("Segoe UI", 9), anchor="w"
        )
        self.attachment_label.grid(row=1, column=0, sticky="ew", pady=(8, 0))

        # Delivery monitor and event log
        monitor = self._panel(page, 15)
        self.section_widgets["activity"] = monitor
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

        monitor_stats = tk.Frame(monitor, bg=self.PANEL)
        monitor_stats.grid(row=2, column=0, sticky="ew", pady=(0, 10))
        for col in range(4):
            monitor_stats.columnconfigure(col, weight=1)
        self.monitor_sent = self._monitor_metric(monitor_stats, "SENT", "0", 0, "#15803D")
        self.monitor_partial = self._monitor_metric(monitor_stats, "PARTIAL", "0", 1, "#B45309")
        self.monitor_failed = self._monitor_metric(monitor_stats, "FAILED", "0", 2, "#DC2626")
        self.monitor_skipped = self._monitor_metric(monitor_stats, "SKIPPED", "0", 3, "#64748B")

        log_header = tk.Frame(monitor, bg=self.PANEL)
        log_header.grid(row=3, column=0, sticky="ew", pady=(0, 5))
        tk.Label(log_header, text="ACTIVITY LOG", bg=self.PANEL, fg=self.MUTED,
                 font=("Segoe UI", 8, "bold")).pack(side="left")
        tk.Label(log_header, text="Campaign events and report location",
                 bg=self.PANEL, fg=self.MUTED, font=("Segoe UI", 8)).pack(side="right")
        self._button(log_header, "Clear log", self.clear_log,
                     compact=True).pack(side="right", padx=(0, 10))
        self.log_box = tk.Text(
            monitor, height=5, wrap="word", state="disabled",
            bg="#F8FAFC", fg="#334155", relief="flat", bd=0,
            font=("Consolas", 9), padx=10, pady=8,
            highlightthickness=1, highlightbackground=self.BORDER
        )
        self.log_box.grid(row=4, column=0, sticky="ew")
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

        # ---------- Campaign history ----------
        history = self._panel(page, 15)
        self.section_widgets["history"] = history
        history.grid(row=5, column=0, sticky="ew", pady=(14, 0))
        history.columnconfigure(0, weight=1)
        history_top = tk.Frame(history, bg=self.PANEL)
        history_top.grid(row=0, column=0, sticky="ew", pady=(0, 9))
        history_top.columnconfigure(0, weight=1)
        tk.Label(history_top, text="Campaign history", bg=self.PANEL,
                 fg=self.TEXT, font=("Segoe UI", 12, "bold")).grid(
                     row=0, column=0, sticky="w")
        self.history_summary = tk.Label(
            history_top, text="Previous campaign reports on this computer",
            bg=self.PANEL, fg=self.MUTED, font=("Segoe UI", 8))
        self.history_summary.grid(row=0, column=1, sticky="e", padx=(8, 10))
        self._button(history_top, "↻ Refresh", self.refresh_campaign_history,
                     compact=True).grid(row=0, column=2, sticky="e")
        history_table = tk.Frame(history, bg=self.PANEL)
        history_table.grid(row=1, column=0, sticky="ew")
        history_table.columnconfigure(0, weight=1)
        self.history_tree = ttk.Treeview(
            history_table,
            columns=("Date", "Total", "Success", "Partial", "Failed", "Skipped"),
            show="headings", style="App.Treeview", height=6
        )
        for column, heading, width in (
            ("Date", "CAMPAIGN DATE", 185), ("Total", "TOTAL", 70),
            ("Success", "SUCCESS", 85), ("Partial", "PARTIAL", 85),
            ("Failed", "FAILED", 85), ("Skipped", "SKIPPED", 85)
        ):
            self.history_tree.heading(column, text=heading)
            self.history_tree.column(column, width=width, minwidth=60,
                                     anchor="w" if column == "Date" else "center")
        history_scroll = ttk.Scrollbar(
            history_table, orient="vertical", command=self.history_tree.yview,
            style="App.Vertical.TScrollbar"
        )
        self.history_tree.configure(yscrollcommand=history_scroll.set)
        self.history_tree.grid(row=0, column=0, sticky="ew")
        history_scroll.grid(row=0, column=1, sticky="ns")
        history_actions = tk.Frame(history, bg=self.PANEL)
        history_actions.grid(row=2, column=0, sticky="ew", pady=(9, 0))
        self.history_path_label = tk.Label(
            history_actions, text="Select a campaign to view its report",
            bg=self.PANEL, fg=self.MUTED, font=("Segoe UI", 8), anchor="w"
        )
        self.history_path_label.pack(side="left", fill="x", expand=True)
        self._button(history_actions, "Open report", self.open_selected_campaign_report,
                     primary=True, compact=True).pack(side="right")

        self.log("Workspace ready · Import an opted-in audience to begin.")
        self.refresh_campaign_history()
        self.root.after(350, lambda: self._focus_section("overview"))

    def _sidebar_button(self, parent, text, command, row, active=False):
        normal_bg = "#1B354E" if active else "#10243A"
        normal_fg = "#FFFFFF" if active else "#C0CFDC"
        button = tk.Button(
            parent, text=text, command=command, anchor="w",
            bg=normal_bg, fg=normal_fg, activebackground="#24445F",
            activeforeground="#FFFFFF", relief="flat", bd=0,
            cursor="hand2", padx=12, pady=10,
            font=("Segoe UI", 9, "bold" if active else "normal")
        )
        button.grid(row=row, column=0, sticky="ew", pady=2, padx=2)
        button.bind("<Enter>", lambda _e: button.config(bg="#1B354E"))
        button.bind("<Leave>", lambda _e: button.config(bg=normal_bg))
        return button

    def _focus_section(self, section):
        target = getattr(self, "section_widgets", {}).get(section)
        if target is None or not hasattr(self, "content_canvas"):
            return
        try:
            self.root.update_idletasks()
            content_top = self.page_window
            target_y = target.winfo_y()
            total_height = max(self.page.winfo_height(), 1)
            viewport_height = max(self.content_canvas.winfo_height(), 1)
            max_scroll = max(total_height - viewport_height, 1)
            self.content_canvas.yview_moveto(
                min(max(target_y / max_scroll, 0), 1)
            )
            focus_targets = {
                "overview": self.send_button,
                "contacts": self.tree,
                "composer": self.message_box,
                "activity": self.log_box,
            }
            focus_target = focus_targets.get(section)
            if focus_target is not None:
                focus_target.focus_set()
        except (tk.TclError, AttributeError):
            pass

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

    def _monitor_metric(self, parent, label, value, column, color):
        cell = tk.Frame(parent, bg="#F8FAFC", padx=10, pady=7)
        cell.grid(row=0, column=column, sticky="ew", padx=(0 if column == 0 else 6, 0))
        tk.Label(cell, text=label, bg="#F8FAFC", fg=self.MUTED,
                 font=("Segoe UI", 7, "bold")).pack(anchor="w")
        number = tk.Label(cell, text=value, bg="#F8FAFC", fg=color,
                          font=("Segoe UI", 14, "bold"))
        number.pack(anchor="w", pady=(2, 0))
        return number

    def refresh_campaign_history(self):
        """Load timestamped campaign CSV reports from the app and current folders."""
        if not hasattr(self, "history_tree"):
            return
        self.history_tree.delete(*self.history_tree.get_children())
        search_dirs = {os.path.dirname(os.path.abspath(__file__)), os.getcwd()}
        report_paths = set()
        for folder in search_dirs:
            report_paths.update(glob.glob(os.path.join(folder, "blast_log_*.csv")))

        records = []
        for path in report_paths:
            try:
                report = pd.read_csv(path, dtype=str, keep_default_na=False)
                if "Status" not in report.columns:
                    continue
                counts = report["Status"].value_counts()
                total = len(report)
                stamp = os.path.basename(path).replace("blast_log_", "").replace(".csv", "")
                try:
                    date_label = datetime.datetime.strptime(
                        stamp, "%Y%m%d_%H%M%S"
                    ).strftime("%d %b %Y · %I:%M:%S %p")
                except ValueError:
                    date_label = stamp
                records.append({
                    "path": os.path.abspath(path),
                    "stamp": stamp,
                    "date": date_label,
                    "total": total,
                    "success": int(counts.get("Success", 0)),
                    "partial": int(counts.get("Partial", 0)),
                    "failed": int(counts.get("Failed", 0)),
                    "skipped": int(counts.get("Skipped", 0)),
                })
            except Exception as error:
                self.log(f"Could not read report {os.path.basename(path)}: {error!r}", "warning")

        records.sort(key=lambda item: item["stamp"], reverse=True)
        self.campaign_history = records
        for index, record in enumerate(records):
            self.history_tree.insert(
                "", "end", iid=str(index),
                values=(record["date"], record["total"], record["success"],
                        record["partial"], record["failed"], record["skipped"])
            )
        self.history_summary.config(
            text=f"{len(records)} saved campaign report(s)"
        )
        self.history_path_label.config(
            text="Select a campaign to view its report" if records
            else "No campaign reports found yet"
        )

    def open_selected_campaign_report(self):
        selected = self.history_tree.selection()
        if not selected:
            messagebox.showinfo("Select campaign", "Choose a campaign from the history first.")
            return
        try:
            record = self.campaign_history[int(selected[0])]
            path = record["path"]
            if not os.path.isfile(path):
                raise FileNotFoundError(path)
            self.history_path_label.config(text=os.path.basename(path))
            if hasattr(os, "startfile"):
                os.startfile(path)
            else:
                import webbrowser
                webbrowser.open("file://" + path.replace(os.sep, "/"))
        except Exception as error:
            messagebox.showerror("Could not open report", str(error))

    def clear_log(self):
        self.log_box.configure(state="normal")
        self.log_box.delete("1.0", tk.END)
        self.log_box.configure(state="disabled")
        self.log("Activity log cleared.")

    def _update_monitor_counts(self, counts=None):
        counts = counts or {}
        self.monitor_sent.config(text=str(counts.get("Success", 0)))
        self.monitor_partial.config(text=str(counts.get("Partial", 0)))
        self.monitor_failed.config(text=str(counts.get("Failed", 0)))
        self.monitor_skipped.config(text=str(counts.get("Skipped", 0)))

    def _mark_contacts_changed(self):
        self.contacts_dirty = True
        self.save_contacts_button.config(state="normal")
        self.contact_file_label.config(
            text=(os.path.basename(self.file_path) if self.file_path else "New contact list")
                 + " · unsaved changes", fg="#B45309")

    def _contact_dialog(self, title, initial=None):
        initial = initial or {"Name": "", "Phone": "", "OptIn": "No"}
        dialog = tk.Toplevel(self.root)
        dialog.title(title)
        dialog.configure(bg=self.PANEL)
        dialog.resizable(False, False)
        dialog.transient(self.root)
        dialog.grab_set()
        dialog.geometry("390x270")
        dialog.columnconfigure(0, weight=1)

        tk.Label(dialog, text=title, bg=self.PANEL, fg=self.TEXT,
                 font=("Segoe UI", 14, "bold")).grid(
                     row=0, column=0, sticky="w", padx=20, pady=(18, 14))
        fields = {}
        for row_num, field in enumerate(("Name", "Phone"), start=1):
            tk.Label(dialog, text=field, bg=self.PANEL, fg=self.MUTED,
                     font=("Segoe UI", 9, "bold")).grid(
                         row=row_num * 2 - 1, column=0, sticky="w", padx=20)
            entry = tk.Entry(dialog, font=("Segoe UI", 10), relief="flat",
                             bg="#F8FAFC", fg=self.TEXT,
                             highlightthickness=1, highlightbackground=self.BORDER)
            entry.grid(row=row_num * 2, column=0, sticky="ew", padx=20, pady=(4, 9), ipady=7)
            entry.insert(0, str(initial.get(field, "")))
            fields[field] = entry

        tk.Label(dialog, text="Consent (OptIn)", bg=self.PANEL, fg=self.MUTED,
                 font=("Segoe UI", 9, "bold")).grid(row=5, column=0, sticky="w", padx=20)
        consent = ttk.Combobox(dialog, values=("Yes", "No"), state="readonly")
        consent.grid(row=6, column=0, sticky="ew", padx=20, pady=(4, 10), ipady=3)
        consent.set("Yes" if is_opted_in(initial.get("OptIn", "")) else "No")

        result = {"value": None}
        def save():
            name = fields["Name"].get().strip()
            phone = fields["Phone"].get().strip()
            digits = self._normalized_phone(phone)
            if not name:
                messagebox.showwarning("Name required", "Enter the contact name.", parent=dialog)
                return
            if len(digits) < 8 or len(digits) > 15:
                messagebox.showwarning("Invalid phone", "Enter a phone number with 8 to 15 digits.", parent=dialog)
                return
            result["value"] = {"Name": name, "Phone": phone, "OptIn": consent.get()}
            dialog.destroy()

        buttons = tk.Frame(dialog, bg=self.PANEL)
        buttons.grid(row=7, column=0, sticky="e", padx=20, pady=(3, 16))
        self._button(buttons, "Cancel", dialog.destroy, compact=True).pack(side="right", padx=(7, 0))
        self._button(buttons, "Save contact", save, primary=True, compact=True).pack(side="right")
        dialog.wait_window()
        return result["value"]

    def add_contact(self):
        if self.contact_df is None:
            self.contact_df = pd.DataFrame(columns=["Name", "Phone", "OptIn"])
            self.file_path = None
        value = self._contact_dialog("Add contact")
        if value:
            self.contact_df = pd.concat(
                [self.contact_df, pd.DataFrame([value])], ignore_index=True)
            self._mark_contacts_changed()
            self._refresh_contact_summary()
            self._filter_contacts()
            self.log(f"Added contact: {value['Name']}", "success")

    def edit_contact(self):
        if self.contact_df is None:
            messagebox.showinfo("No contacts", "Import or add a contact first.")
            return
        selected = self.tree.selection()
        if not selected:
            messagebox.showinfo("Select contact", "Select a contact row to edit.")
            return
        index = int(selected[0])
        updated = self._contact_dialog("Edit contact", self.contact_df.iloc[index].to_dict())
        if updated:
            for key, value in updated.items():
                self.contact_df.at[index, key] = value
            self._mark_contacts_changed()
            self._refresh_contact_summary()
            self._filter_contacts()
            self.log(f"Updated contact: {updated['Name']}", "success")

    def delete_contact(self):
        if self.contact_df is None:
            return
        selected = self.tree.selection()
        if not selected:
            messagebox.showinfo("Select contact", "Select one or more contacts to delete.")
            return
        if not messagebox.askyesno("Delete contacts",
                                   f"Delete {len(selected)} selected contact(s)?"):
            return
        indexes = sorted((int(item) for item in selected), reverse=True)
        self.contact_df = self.contact_df.drop(index=indexes).reset_index(drop=True)
        self._mark_contacts_changed()
        self._refresh_contact_summary()
        self._filter_contacts()
        self.log(f"Deleted {len(indexes)} contact(s).", "warning")

    def _refresh_contact_summary(self):
        if self.contact_df is None:
            total = opted = 0
        else:
            total = len(self.contact_df)
            opted = sum(1 for value in self.contact_df["OptIn"] if is_opted_in(value))
        self.total_value.config(text=str(total))
        self.optin_value.config(text=str(opted))
        self.skipped_value.config(text=str(total - opted))
        self.contact_count_label.config(text=f"{total:,} contacts · {opted:,} opted in")

    def save_contacts(self):
        if self.contact_df is None:
            return
        target = filedialog.asksaveasfilename(
            title="Save managed contacts",
            defaultextension=".csv",
            initialfile="mrsa_contacts.csv",
            filetypes=[("CSV files", "*.csv")]
        )
        if not target:
            return
        try:
            self.contact_df.to_csv(target, index=False, encoding="utf-8-sig")
            self.file_path = target
            self.contacts_dirty = False
            self.save_contacts_button.config(state="disabled")
            self.contact_file_label.config(text=os.path.basename(target), fg=self.TEXT)
            self._refresh_contact_summary()
            self.log(f"Saved contact list: {target}", "success")
            messagebox.showinfo("Contacts saved", "Your changes are saved. Campaigns will use this updated CSV.")
        except Exception as error:
            self.log(f"Could not save contacts: {error!r}", "error")
            messagebox.showerror("Save failed", str(error))

    def _filter_contacts(self):
        if self.contact_df is None:
            self.contact_count_label.config(text="0 contacts")
            return
        query = self.search_var.get().strip().lower()
        self.tree.delete(*self.tree.get_children())
        for index, row in self.contact_df.iterrows():
            name = str(row.get("Name", ""))
            phone = str(row.get("Phone", ""))
            consent = str(row.get("OptIn", "")).strip()
            if query and query not in name.lower() and query not in phone.lower():
                continue
            allowed = is_opted_in(consent)
            self.tree.insert(
                "", "end", iid=str(index),
                values=(name, phone, "OPTED IN" if allowed else "SKIPPED"),
                tags=("allowed" if allowed else "skipped",)
            )
        self._refresh_contact_summary()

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
            self.contacts_dirty = False
            self.save_contacts_button.config(state="disabled")
            self.last_statuses = {}
            self.last_attachment_path = None
            self._update_retry_button()
            eligible_count = sum(1 for value in dataframe["OptIn"] if is_opted_in(value))
            self._filter_contacts()
            skipped = len(dataframe) - eligible_count
            self._refresh_delivery_kpis({})
            self._refresh_contact_summary()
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
        selected = filedialog.askopenfilenames(
            title="Choose one or more images",
            filetypes=[("Images", "*.jpg *.jpeg *.png *.gif *.webp *.bmp"), ("All files", "*.*")],
        )
        if selected:
            added = [path for path in selected if path not in self.attachment_paths]
            self.attachment_paths.extend(added)
            self.last_statuses = {}
            self.last_attachment_path = None
            self._update_retry_button()
            names = [os.path.basename(path) for path in self.attachment_paths]
            self.attachment_label.config(
                text=f"Selected images ({len(names)}): " + ", ".join(names), fg=self.GREEN
            )
            self.log(f"Selected {len(added)} new image(s) · {len(names)} total")

    def clear_attachments(self):
        self.attachment_paths = []
        self.last_statuses = {}
        self.last_attachment_path = None
        self._update_retry_button()
        self.attachment_label.config(text="No images selected · optional", fg=self.MUTED)
        self.log("All selected images cleared.")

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

    def _campaign_safety_check(self):
        """Review consent, phone validity and duplicate recipients before sending."""
        if self.contact_df is None or self.contact_df.empty:
            return {"eligible": 0, "invalid": 0, "duplicates": [], "no_consent": 0,
                    "missing_evidence": 0, "warnings": []}

        eligible_rows = []
        no_consent = 0
        invalid = 0
        missing_evidence = 0
        warnings = []

        has_source = "ConsentSource" in self.contact_df.columns
        has_date = "ConsentDate" in self.contact_df.columns

        for _, row in self.contact_df.iterrows():
            name = str(row.get("Name", "")).strip()
            raw_phone = str(row.get("Phone", "")).strip()
            phone = self._normalized_phone(raw_phone)

            if not is_opted_in(row.get("OptIn", "")):
                no_consent += 1
                continue

            if not name or len(phone) < 8 or len(phone) > 15:
                invalid += 1
                continue

            eligible_rows.append((name, phone))

            # Existing CSV files may only contain OptIn. Keep compatibility,
            # but clearly warn when the source/date of permission is not recorded.
            source_value = row.get("ConsentSource", "") if has_source else ""
            date_value = row.get("ConsentDate", "") if has_date else ""
            source = "" if pd.isna(source_value) else str(source_value).strip()
            consent_date = "" if pd.isna(date_value) else str(date_value).strip()
            if not source or not consent_date:
                missing_evidence += 1

        phone_counts = {}
        for _name, phone in eligible_rows:
            phone_counts[phone] = phone_counts.get(phone, 0) + 1
        duplicates = sorted(phone for phone, count in phone_counts.items() if count > 1)

        if no_consent:
            warnings.append(f"{no_consent} contact(s) have no explicit OptIn = Yes and will be skipped.")
        if invalid:
            warnings.append(f"{invalid} opted-in row(s) have a missing name or invalid phone number and will be skipped.")
        if duplicates:
            warnings.append(f"{len(duplicates)} duplicate phone number(s) found among opted-in contacts. Fix duplicates before sending.")
        if missing_evidence:
            warnings.append(
                f"{missing_evidence} opted-in contact(s) lack ConsentSource and/or ConsentDate. "
                "Confirm that you have permission for this message before proceeding."
            )

        return {
            "eligible": len(eligible_rows),
            "invalid": invalid,
            "duplicates": duplicates,
            "no_consent": no_consent,
            "missing_evidence": missing_evidence,
            "warnings": warnings,
        }

    def start_blasting(self):
        message = self.message_box.get("1.0", tk.END).strip()
        if self.contact_df is None or self.contact_df.empty or not self.file_path:
            messagebox.showwarning("Audience required", "Import a valid contact file first.")
            return
        if not message:
            messagebox.showwarning("Message required", "Enter your message before starting.")
            self.message_box.focus_set()
            return
        if self.contacts_dirty:
            messagebox.showwarning(
                "Save contact changes",
                "You have unsaved contact changes. Click Save changes before starting a campaign."
            )
            return
        missing_attachments = [path for path in self.attachment_paths if not os.path.isfile(path)]
        if missing_attachments:
            messagebox.showerror(
                "Image missing",
                "One or more selected images no longer exist:\n" +
                "\n".join(os.path.basename(path) for path in missing_attachments)
            )
            return

        safety = self._campaign_safety_check()
        if safety["eligible"] == 0:
            messagebox.showwarning(
                "No eligible contacts",
                "No valid contacts with explicit OptIn = Yes were found. Nothing will be sent."
            )
            return

        if safety["duplicates"]:
            duplicate_preview = ", ".join(safety["duplicates"][:8])
            if len(safety["duplicates"]) > 8:
                duplicate_preview += f", and {len(safety['duplicates']) - 8} more"
            messagebox.showerror(
                "Safety check blocked campaign",
                f"Found {len(safety['duplicates'])} duplicate phone number(s):\n"
                f"{duplicate_preview}\n\n"
                "Remove duplicate rows from the contact file, save the file, and run the safety check again. "
                "No messages have been sent."
            )
            self.log(
                f"Safety check blocked campaign · {len(safety['duplicates'])} duplicate phone number(s).",
                "error",
            )
            return

        warning_text = "\n".join(f"• {item}" for item in safety["warnings"])
        if warning_text:
            self.log(
                f"Safety check · {safety['eligible']} eligible · {len(safety['warnings'])} warning(s).",
                "warning",
            )
            confirm_text = (
                f"Safety check found {len(safety['warnings'])} warning(s):\n\n"
                f"{warning_text}\n\n"
                f"Valid opted-in recipients: {safety['eligible']}\n"
                "Only continue if you have valid permission to send this exact type of message.\n\n"
                "Continue to final campaign confirmation?"
            )
            if not messagebox.askyesno("Campaign safety warnings", confirm_text):
                self.log("Campaign cancelled after safety warnings. No messages were sent.", "warning")
                return

        confirmed = messagebox.askyesno(
            "Confirm campaign",
            f"Ready to send to {safety['eligible']} valid opted-in contacts.\n\n"
            "Contacts without explicit OptIn = Yes or with invalid details will be skipped.\n"
            "Continue?"
        )
        if not confirmed:
            return

        self.send_button.config(state="disabled", text="Campaign running…")
        self.progress["value"] = 0
        self.progress["maximum"] = max(
            sum(1 for value in self.contact_df["OptIn"] if is_opted_in(value)), 1)
        self._update_monitor_counts({})
        self.campaign_started_at = datetime.datetime.now()
        self.progress_text.config(text="Preparing campaign…")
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
                    self.file_path, message, self.attachment_paths,
                    progress_callback=lambda event: self.campaign_queue.put(("progress", event))
                ) or {}
                self.campaign_queue.put(("done", statuses, None))
            except Exception as error:
                self.campaign_queue.put(("done", {}, repr(error)))

        threading.Thread(target=campaign_worker, daemon=True).start()
        self.root.after(200, self._check_campaign_result)

    def _check_campaign_result(self):
        try:
            item = self.campaign_queue.get_nowait()
        except queue.Empty:
            self.root.after(200, self._check_campaign_result)
            return

        if item[0] == "progress":
            self._handle_campaign_progress(item[1])
            self.root.after(100, self._check_campaign_result)
            return

        _, statuses, error_text = item
        if error_text:
            self.log(f"Sending process stopped: {error_text}", "error")

        self.send_button.config(state="normal", text="▶  Start campaign")
        self._set_connection_status("Session finished", "Campaign process has ended", "#166534")
        self.last_statuses = statuses or {}
        self.last_attachment_path = list(self.attachment_paths)
        self._refresh_delivery_kpis(self.last_statuses)
        self._update_retry_button()
        self._finish_campaign(self.last_statuses)


    def _handle_campaign_progress(self, event):
        kind = event.get("type")
        if kind == "images":
            images = event.get("images", [])
            sent = sum(1 for item in images if item.get("status") == "Sent")
            self.log(
                f"{event.get('name', 'Contact')} · Images {sent}/{len(images)} confirmed",
                "success" if sent == len(images) else "warning",
            )
            for item in images:
                self.log(
                    f"  {item.get('filename', 'Image')} · {item.get('status', 'Unknown')} "
                    f"· {item.get('attempts', 0)} attempt(s)",
                    "success" if item.get("status") == "Sent" else "warning",
                )
            return
        if kind == "connected":
            self._set_connection_status("Connected", "WhatsApp Web is ready", "#166534")
            self.progress_text.config(text="WhatsApp connected · sending messages")
            self.log("WhatsApp Web connection established.", "success")
            return
        if kind == "contact":
            current = int(event.get("current", 0))
            total = max(int(event.get("total", 1)), 1)
            status = event.get("status", "Processing")
            self.progress.configure(maximum=total)
            self.progress["value"] = current
            self.progress_text.config(
                text=f"Sending {current}/{total} · {event.get('name', 'Contact')}")
            self.log(
                f"{current}/{total} · {event.get('name', 'Contact')} · {status}",
                "success" if status == "Success" else "warning" if status == "Partial" else "error"
            )
            return

    def _update_retry_button(self):
        retry_count = sum(
            1 for result in self.last_statuses.values()
            if isinstance(result, dict)
            and result.get("text") == "Sent"
            and (
                any(item.get("status") == "Failed" for item in result.get("images", []))
                if result.get("images") else result.get("attachment") == "Failed"
            )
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
            and (
                any(item.get("status") == "Failed" for item in result.get("images", []))
                if result.get("images") else result.get("attachment") == "Failed"
            )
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
        # Switch the progress scale from valid send targets to all imported rows
        # while the final report is being prepared.
        self.progress.configure(maximum=max(len(self.contact_df), 1))
        self.progress["value"] = 0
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

        self._update_monitor_counts(counts)
        self.log(
            "Campaign finished · " + " | ".join(
                f"{key}: {value}" for key, value in counts.items()
            ),
            "success",
        )
        elapsed = ""
        if hasattr(self, "campaign_started_at"):
            seconds = int((datetime.datetime.now() - self.campaign_started_at).total_seconds())
            elapsed = f" · Duration: {seconds // 60}m {seconds % 60}s"
        self.progress_text.config(text=f"Completed{elapsed}")
        try:
            if log_entries:
                report_path = logs.save_log(log_entries)
                self.log(f"Report saved: {report_path}", "success")
                self.refresh_campaign_history()
        except Exception as error:
            self.log(f"Could not save report: {error!r}", "error")

        messagebox.showinfo(
            "Campaign completed",
            "Success: {Success}\nPartial: {Partial}\nFailed: {Failed}\nSkipped: {Skipped}".format(**counts)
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
