import json
import time
import os
import re
import sys
import threading
from datetime import datetime
import boto3
import serial
import serial.tools.list_ports
import tkinter as tk

# ================= EXE SAFE PATH =================
def get_app_dir():
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))

APP_DIR = get_app_dir()
CONFIG_FILE = os.path.join(APP_DIR, "config.json")

# ================= CONFIG =================
BUCKET_NAME = "foundry.prod"          # 👈 PROD
BAUD_RATE = 9600
READ_TIMEOUT = 3

BG = "#D9E8FF"
PRIMARY = "#0B5ED7"
SUCCESS = "#198754"
ERROR = "#DC3545"
SUBTLE = "#6C757D"

s3 = boto3.client("s3")

# ================= GLOBALS =================
MACHINE_ID = None
WAREHOUSE_ID = None
FOLDER = None
ACTIVE_KEY = None

ser = None
reading = False

# UI refs
root = None
weight_label = None
status_label = None
last_upload_label = None
active_file_label = None
port_var = None
connect_btn = None


# ================= CONFIG =================
def load_config():
    try:
        with open(CONFIG_FILE, "r") as f:
            return json.load(f)
    except:
        return None


def create_config():
    with open(CONFIG_FILE, "w") as f:
        json.dump({"machine_id": "", "warehouse_id": ""}, f, indent=4)


# ================= UI HELPERS =================
def ui(fn, *args):
    if root:
        root.after(0, lambda: fn(*args))


def set_weight(w):
    weight_label.config(text=f"{w:.3f} g")


def set_status(t, c=SUBTLE):
    status_label.config(text=t, fg=c)


def set_last_upload():
    last_upload_label.config(
        text=f"Last Upload: {datetime.now().strftime('%d-%m-%Y %H:%M:%S')}"
    )


def set_active_file():
    if ACTIVE_KEY:
        active_file_label.config(
            text=f"Active File: {ACTIVE_KEY.split('/')[-1]}"
        )
    else:
        active_file_label.config(text="Active File: Not found")


# ================= SERIAL =================
def list_ports():
    return [p.device for p in serial.tools.list_ports.comports()]


def connect_scale():
    global ser, reading
    try:
        ser = serial.Serial(port_var.get(), BAUD_RATE, timeout=READ_TIMEOUT)
        reading = True
        connect_btn.config(text="Disconnect", bg=ERROR)
        set_status("Scale connected – press PRINT", SUCCESS)
        threading.Thread(target=read_loop, daemon=True).start()
    except Exception as e:
        set_status(str(e), ERROR)


def disconnect_scale():
    global ser, reading
    reading = False
    try:
        if ser:
            ser.close()
    except:
        pass
    ser = None
    connect_btn.config(text="Connect Scale", bg=PRIMARY)
    set_status("Disconnected")


def toggle_connection():
    if ser:
        disconnect_scale()
    else:
        connect_scale()


def read_weight_from_scale():
    raw = b""
    start = time.time()

    while time.time() - start < READ_TIMEOUT:
        if ser.in_waiting:
            raw += ser.read(ser.in_waiting)
        time.sleep(0.05)

    if not raw:
        return None

    text = raw.decode(errors="ignore")
    match = re.search(r"([+-]?\d+(\.\d+)?)", text)
    return float(match.group(1)) if match else None


# ================= S3 =================
def refresh_active_file():
    global ACTIVE_KEY
    res = s3.list_objects_v2(Bucket=BUCKET_NAME, Prefix=FOLDER)
    if "Contents" not in res:
        ACTIVE_KEY = None
        return

    ACTIVE_KEY = sorted(
        res["Contents"], key=lambda x: x["LastModified"], reverse=True
    )[0]["Key"]

    ui(set_active_file)


def upload_to_s3(weight):
    refresh_active_file()

    if not ACTIVE_KEY:
        set_status("No file in S3", ERROR)
        return

    payload = {
        "machine_id": MACHINE_ID,
        "warehouse_id": WAREHOUSE_ID,
        "box_weight": weight,
        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "timestamp_unix": time.time(),
    }

    s3.put_object(
        Bucket=BUCKET_NAME,
        Key=ACTIVE_KEY,
        Body=json.dumps(payload),
        ContentType="application/json",
    )

    ui(set_weight, weight)
    ui(set_last_upload)
    ui(set_status, "Weight uploaded", SUCCESS)


def read_loop():
    while reading:
        w = read_weight_from_scale()
        if w is not None:
            upload_to_s3(w)
        time.sleep(0.2)


# ================= UI =================
def open_main():
    global root, weight_label, status_label, last_upload_label
    global active_file_label, port_var, connect_btn

    root = tk.Tk()
    root.title("ManufApp | Box Weighing")
    root.geometry("540x560")
    root.configure(bg=BG)

    tk.Label(root, text="BOX WEIGHING", font=("Segoe UI", 15, "bold"), bg=BG).pack(pady=12)

    weight_label = tk.Label(root, text="0.000 g", font=("Segoe UI", 32, "bold"), bg=BG)
    weight_label.pack()

    last_upload_label = tk.Label(root, text="Last Upload: -", bg=BG)
    last_upload_label.pack(pady=4)

    active_file_label = tk.Label(root, text="Active File: -", bg=BG)
    active_file_label.pack(pady=4)

    frame = tk.Frame(root, bg=BG)
    frame.pack(pady=12)

    tk.Label(frame, text="COM Port", bg=BG).grid(row=0, column=0)
    port_var = tk.StringVar()
    ports = list_ports()
    if ports:
        port_var.set(ports[0])
    tk.OptionMenu(frame, port_var, *ports).grid(row=0, column=1, padx=6)

    connect_btn = tk.Button(frame, text="Connect Scale", bg=PRIMARY, fg="white", command=toggle_connection)
    connect_btn.grid(row=0, column=2, padx=6)

    tk.Button(
        root,
        text="Refresh Active File",
        bg="#0d6efd",
        fg="white",
        width=20,
        command=refresh_active_file
    ).pack(pady=10)

    status_label = tk.Label(root, text="Waiting...", bg=BG)
    status_label.pack(pady=10)

    refresh_active_file()
    root.mainloop()


# ================= ENTRY =================
def first_setup():
    win = tk.Tk()
    win.title("Initial Setup")
    win.geometry("360x240")

    tk.Label(win, text="Machine ID").pack()
    m = tk.Entry(win); m.pack()

    tk.Label(win, text="Warehouse ID").pack()
    w = tk.Entry(win); w.pack()

    def save():
        with open(CONFIG_FILE, "w") as f:
            json.dump({"machine_id": m.get(), "warehouse_id": w.get()}, f, indent=4)
        win.destroy()
        start_app()

    tk.Button(win, text="Save", command=save).pack(pady=16)
    win.mainloop()


def start_app():
    global MACHINE_ID, WAREHOUSE_ID, FOLDER

    if not os.path.exists(CONFIG_FILE):
        create_config()
        first_setup()
        return

    cfg = load_config()
    if not cfg["machine_id"] or not cfg["warehouse_id"]:
        first_setup()
        return

    MACHINE_ID = cfg["machine_id"]
    WAREHOUSE_ID = cfg["warehouse_id"]
    FOLDER = f"bundle_weighing/{WAREHOUSE_ID}/"

    open_main()


if __name__ == "__main__":
    start_app()
