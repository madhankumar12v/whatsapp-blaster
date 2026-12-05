import csv
import os
from datetime import datetime


def save_log(entries):
    """Save a timestamped CSV report with delivery details."""
    filename = f"blast_log_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
    fieldnames = ["Name", "Phone", "Status", "Details", "Time"]
    with open(filename, "w", newline="", encoding="utf-8-sig") as file:
        writer = csv.DictWriter(file, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(entries)
    print(f"📝 Report saved: {os.path.abspath(filename)}")
    return os.path.abspath(filename)
