import datetime
import os
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

import pandas as pd

from login import LoginWindow
from sender import start_whatsapp_blast, is_opted_in
import logs


class WhatsAppBlasterApp:
    def __init__(self, root, user_type, name):
        self.root = root
        self.user_type = user_type
        self.name = name
        self.root.title("MRSA WhatsApp Blaster - Premium")
        self.root.geometry("1100x680")
        self.root.configure(bg="#1e1e2f")
        self.contact_df = None
        self.file_path = None
        self.attachment_path = None
        self.create_ui()

    def create_ui(self):
        self.root.columnconfigure(0, weight=1)
        self.root.columnconfigure(1, weight=1)
        self.root.rowconfigure(0, weight=1)

        left_frame = ttk.Frame(self.root, padding=16)
        left_frame.grid(row=0, column=0, sticky="nsew")

        ttk.Label(
            left_frame, text="Upload Contact File (CSV/Excel)",
            font=("Arial", 14, "bold")
        ).pack(pady=5)
        ttk.Button(left_frame, text="Upload Contacts", command=self.upload_contacts).pack(pady=5)

        self.contact_summary = ttk.Label(
            left_frame, text="Required columns: Name, Phone, OptIn"
        )
        self.contact_summary.pack(pady=5)

        table_frame = ttk.Frame(left_frame)
        table_frame.pack(fill="both", expand=True, pady=5)
        self.tree = ttk.Treeview(
            table_frame, columns=("Name", "Phone", "OptIn"),
            show="headings", height=18
        )
        for column, width in (("Name", 150), ("Phone", 150), ("OptIn", 80)):
            self.tree.heading(column, text=column)
            self.tree.column(column, width=width, anchor="w")
        scrollbar = ttk.Scrollbar(table_frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scrollbar.set)
        self.tree.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        right_frame = ttk.Frame(self.root, padding=16)
        right_frame.grid(row=0, column=1, sticky="nsew")

        ttk.Label(
            right_frame, text=f"Logged in as: {self.name} ({self.user_type})",
            font=("Arial", 14, "bold")
        ).pack(pady=5)
        ttk.Label(right_frame, text="Message Template", font=("Arial", 12, "bold")).pack(pady=10)

        self.message_box = tk.Text(right_frame, height=5, width=55, wrap="word")
        self.message_box.pack(pady=5, fill="x")

        ttk.Label(right_frame, text="Attach File (Optional)", font=("Arial", 12, "bold")).pack(pady=10)
        ttk.Button(right_frame, text="Upload Attachment", command=self.upload_attachment).pack(pady=5)
        self.attachment_label = ttk.Label(right_frame, text="No file attached")
        self.attachment_label.pack(pady=5)

        self.progress = ttk.Progressbar(
            right_frame, orient="horizontal", length=420, mode="determinate"
        )
        self.progress.pack(pady=12, fill="x")

        self.log_box = tk.Text(right_frame, height=18, width=55, bg="#252526", fg="white")
        self.log_box.pack(pady=5, fill="both", expand=True)

        ttk.Button(
            right_frame, text="Start Sending", command=self.start_blasting
        ).pack(pady=8)

        ttk.Label(
            right_frame,
            text="Consent rule: only rows with OptIn = Yes are eligible.",
            foreground="#a33"
        ).pack(pady=4)

    @staticmethod
    def _read_contact_file(file_path):
        if file_path.lower().endswith(".csv"):
            dataframe = pd.read_csv(file_path, dtype=str, keep_default_na=False)
        else:
            dataframe = pd.read_excel(file_path, dtype=str, keep_default_na=False)
        return dataframe

    def upload_contacts(self):
        file_path = filedialog.askopenfilename(
            filetypes=[("CSV files", "*.csv"), ("Excel files", "*.xlsx *.xls")]
        )
        if not file_path:
            return

        try:
            dataframe = self._read_contact_file(file_path)
            required = {"Name", "Phone", "OptIn"}
            missing = required.difference(dataframe.columns)
            if missing:
                raise ValueError(
                    "Missing required columns: " + ", ".join(sorted(missing))
                    + ". Add an OptIn column and enter Yes only for people who explicitly agreed."
                )

            self.contact_df = dataframe
            self.file_path = file_path
            self.tree.delete(*self.tree.get_children())

            eligible_count = 0
            for _, row in dataframe.iterrows():
                opt_in = str(row.get("OptIn", "")).strip()
                if is_opted_in(opt_in):
                    eligible_count += 1
                self.tree.insert(
                    "", "end",
                    values=(row.get("Name", ""), row.get("Phone", ""), opt_in or "No")
                )

            skipped_count = len(dataframe) - eligible_count
            self.contact_summary.config(
                text=f"Total: {len(dataframe)} | Opted in: {eligible_count} | Not opted in: {skipped_count}"
            )
            messagebox.showinfo(
                "Contacts loaded",
                f"Loaded {len(dataframe)} rows.\n"
                f"Eligible (OptIn = Yes): {eligible_count}\n"
                f"Will be skipped: {skipped_count}"
            )
        except Exception as error:
            self.contact_df = None
            self.file_path = None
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
            self.attachment_label.config(text=f"Selected: {os.path.basename(attachment_file)}")

    def log(self, message):
        self.log_box.insert(tk.END, message + "\n")
        self.log_box.see(tk.END)
        self.root.update_idletasks()

    @staticmethod
    def _normalized_phone(value):
        return "".join(ch for ch in str(value) if ch.isdigit())

    def start_blasting(self):
        message = self.message_box.get("1.0", tk.END).strip()
        if self.contact_df is None or self.contact_df.empty or not self.file_path:
            messagebox.showwarning("Contacts required", "Please upload a valid contact file first.")
            return
        if not message:
            messagebox.showwarning("Message required", "Please enter a message.")
            return
        if self.attachment_path and not os.path.isfile(self.attachment_path):
            messagebox.showerror("Attachment missing", "The selected attachment file no longer exists.")
            return

        eligible = self.contact_df[self.contact_df["OptIn"].apply(is_opted_in)]
        if eligible.empty:
            messagebox.showwarning(
                "No opted-in contacts",
                "No contacts have explicit OptIn = Yes. Nothing will be sent."
            )
            return

        if not messagebox.askyesno(
            "Confirm sending",
            f"Send to {len(eligible)} opted-in contacts only?\n"
            "Rows without explicit OptIn = Yes will be skipped."
        ):
            return

        self.log_box.delete("1.0", tk.END)
        self.progress["value"] = 0
        self.progress["maximum"] = max(len(self.contact_df), 1)
        self.log("Starting WhatsApp sending. Only opted-in contacts will be processed.")

        statuses = {}
        try:
            statuses = start_whatsapp_blast(
                self.file_path, message, self.attachment_path
            ) or {}
        except Exception as error:
            self.log(f"Sending process stopped: {error!r}")

        log_entries = []
        counts = {"Success": 0, "Partial": 0, "Failed": 0, "Skipped": 0}
        for index, (_, row) in enumerate(self.contact_df.iterrows(), start=1):
            name = str(row.get("Name", "")).strip()
            raw_phone = str(row.get("Phone", "")).strip()
            phone = self._normalized_phone(raw_phone)

            if not is_opted_in(row.get("OptIn", "")):
                status = "Skipped"
                detail = "No explicit OptIn = Yes"
            elif len(phone) < 8 or len(phone) > 15 or not name:
                status = "Failed"
                detail = "Invalid name or phone number"
            else:
                result = statuses.get(phone, {})
                status = result.get("status", "Failed") if isinstance(result, dict) else "Failed"
                detail = result.get("detail", "") if isinstance(result, dict) else ""
                if status == "Success":
                    self.log(f"SUCCESS: {name} ({phone}) - text and attachment status OK")
                elif status == "Partial":
                    self.log(f"PARTIAL: {name} ({phone}) - text sent, attachment failed")
                else:
                    self.log(f"FAILED: {name} ({phone}) - {detail or 'Message not sent'}")

            counts[status] = counts.get(status, 0) + 1
            log_entries.append({
                "Name": name,
                "Phone": raw_phone,
                "Status": status,
                "Details": detail,
                "Time": str(datetime.datetime.now()),
            })
            self.progress["value"] = index
            self.root.update_idletasks()

        self.log("")
        self.log("SUMMARY")
        for status, count in counts.items():
            self.log(f"{status}: {count}")

        if log_entries:
            try:
                logs.save_log(log_entries)
            except Exception as error:
                self.log(f"Could not save report: {error!r}")

        messagebox.showinfo(
            "Sending completed",
            "Success: {Success}\nPartial: {Partial}\nFailed: {Failed}\nSkipped: {Skipped}".format(**counts)
        )


def open_main_panel(user_type, name):
    root = tk.Tk()
    WhatsAppBlasterApp(root, user_type, name)
    root.mainloop()


if __name__ == "__main__":
    def launch_main_app(role, name):
        open_main_panel(role, name)

    root_login = tk.Tk()
    LoginWindow(root_login, on_success=launch_main_app)
    root_login.mainloop()
