import csv
import io
import json
import tkinter as tk
from tkinter import messagebox

import requests


SHEET_URL = (
    "https://docs.google.com/spreadsheets/d/"
    "1pDga6BhC42S9hHKPcJivnmjNAaKQTJB5yxikDIJZN-I/export?format=csv"
)


class LoginWindow:
    def __init__(self, root, on_success):
        self.root = root
        self.root.title("🔐 MRSA Login")
        self.root.geometry("400x300")
        self.root.resizable(False, False)
        self.on_success = on_success

        self.username_var = tk.StringVar()
        self.password_var = tk.StringVar()
        self.create_ui()

    def create_ui(self):
        self.frame = tk.Frame(self.root, padx=20, pady=20)
        self.frame.pack(expand=True)

        tk.Label(
            self.frame,
            text="Login to MRSA Blaster",
            font=("Arial", 16, "bold"),
        ).pack(pady=10)

        tk.Label(self.frame, text="Username").pack()
        tk.Entry(self.frame, textvariable=self.username_var).pack(pady=5)

        tk.Label(self.frame, text="Password").pack()
        tk.Entry(self.frame, textvariable=self.password_var, show="*").pack(pady=5)

        tk.Button(
            self.frame,
            text="🔓 Login",
            command=self.check_login,
        ).pack(pady=15)

    def check_login(self):
        """Validate credentials against the published Google Sheets CSV."""
        username = self.username_var.get().strip()
        password = self.password_var.get().strip()

        if not username or not password:
            messagebox.showwarning("Missing details", "Enter both username and password.")
            return

        try:
            response = requests.get(SHEET_URL, timeout=20)
            response.raise_for_status()

            # csv.reader correctly handles quoted fields and commas in names.
            csv_text = response.content.decode("utf-8-sig")
            rows = csv.reader(io.StringIO(csv_text))

            # First row contains the column headings.
            next(rows, None)

            for row in rows:
                if len(row) < 4:
                    continue

                sheet_username, sheet_password, name, role = (
                    value.strip() for value in row[:4]
                )

                if sheet_username == username and sheet_password == password:
                    session_data = {
                        "role": role,
                        "name": name,
                    }

                    with open("session.json", "w", encoding="utf-8") as session_file:
                        json.dump(session_data, session_file, ensure_ascii=False)

                    self.root.destroy()
                    self.on_success(role, name)
                    return

            messagebox.showerror(
                "Login failed",
                "Invalid username or password. Check the Google Sheet user list.",
            )

        except requests.exceptions.RequestException as error:
            messagebox.showerror(
                "Connection error",
                f"Could not reach the authentication service.\n\n{error}",
            )
        except (UnicodeError, csv.Error) as error:
            messagebox.showerror(
                "Data error",
                f"The authentication CSV could not be read.\n\n{error}",
            )
        except OSError as error:
            messagebox.showerror(
                "Session error",
                f"Could not save the login session.\n\n{error}",
            )
        except Exception as error:
            messagebox.showerror(
                "Unexpected error",
                f"Login could not be completed.\n\n{error}",
            )
