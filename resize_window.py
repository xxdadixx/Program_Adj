import sys, ctypes, os
import tkinter as tk
from tkinter import ttk, messagebox
import pygetwindow as gw
import pyautogui
import win32gui, win32con, win32ui
from PIL import Image, ImageTk

# ---------------- Permission ----------------
def ensure_admin():
    try:
        is_admin = ctypes.windll.shell32.IsUserAnAdmin()
    except:
        is_admin = False
    if not is_admin:
        params = " ".join(f'"{arg}"' for arg in sys.argv[1:])
        ctypes.windll.shell32.ShellExecuteW(
            None, "runas", sys.executable, f'"{sys.argv[0]}" {params}', None, 1
        )
        sys.exit()
ensure_admin()

# ---------------- Helper ----------------
def get_window_icon(hwnd, size=16):
    """ดึง icon ของหน้าต่างมาแสดง"""
    hicon = win32gui.SendMessage(hwnd, win32con.WM_GETICON, win32con.ICON_SMALL, 0)
    if hicon == 0:
        hicon = win32gui.GetClassLong(hwnd, win32con.GCL_HICON)
    if hicon == 0:
        return None

    hdc = win32ui.CreateDCFromHandle(win32gui.GetDC(0))
    hbmp = win32ui.CreateBitmap()
    hbmp.CreateCompatibleBitmap(hdc, size, size)
    hdc_mem = hdc.CreateCompatibleDC()
    hdc_mem.SelectObject(hbmp)
    win32gui.DrawIconEx(hdc_mem.GetHandleOutput(), 0, 0, hicon, size, size, 0, None, win32con.DI_NORMAL)

    bmpinfo = hbmp.GetInfo()
    bmpstr = hbmp.GetBitmapBits(True)
    image = Image.frombuffer('RGB', (bmpinfo['bmWidth'], bmpinfo['bmHeight']),
                             bmpstr, 'raw', 'BGRX', 0, 1)
    return ImageTk.PhotoImage(image)

# ---------------- Functions ----------------
def refresh_windows():
    """โหลดรายชื่อหน้าต่างทั้งหมด"""
    for item in window_tree.get_children():
        window_tree.delete(item)
    global icon_cache
    icon_cache.clear()
    for title in gw.getAllTitles():
        if title.strip():
            try:
                hwnd = gw.getWindowsWithTitle(title)[0]._hWnd
                icon = get_window_icon(hwnd)
                if icon:
                    icon_cache[title] = icon
                    window_tree.insert("", "end", iid=title, text=title, image=icon)
                else:
                    window_tree.insert("", "end", iid=title, text=title)
            except:
                pass

def get_selected_window():
    try:
        selected = window_tree.selection()[0]
        return gw.getWindowsWithTitle(selected)[0]
    except:
        return None

def resize_window():
    """ปรับขนาดหน้าต่างตรงตาม preset"""
    window = get_selected_window()
    if not window:
        messagebox.showwarning("No selection", "Please select a window first")
        return

    try:
        preset_text = resolution_var.get().split()[0]
        target_w, target_h = map(int, preset_text.split("x"))
    except:
        messagebox.showerror("Error", "Invalid preset selected")
        return

    try:
        screen_w, screen_h = pyautogui.size()
        x = (screen_w - target_w) // 2
        y = (screen_h - target_h) // 2

        window.moveTo(x, y)
        window.resizeTo(target_w, target_h)
        messagebox.showinfo("Success", f"{window.title} resized to {target_w}x{target_h}")

        update_window_status()
    except Exception as e:
        messagebox.showerror("Error", f"Cannot resize window\n\nReason: {e}")

def update_window_status(event=None):
    window = get_selected_window()
    if window:
        status_label.config(text=f"Current window size: {window.width}x{window.height}")
    else:
        status_label.config(text="Current window size: -")

# ---------------- GUI Build ----------------
def build_main_ui():
    global window_tree, width_entry, height_entry, status_label, resolution_var, icon_cache

    icon_cache = {}

    frame = tk.Frame(root)
    frame.pack(padx=10, pady=10, fill=tk.BOTH, expand=True)

    window_tree = ttk.Treeview(frame, show="tree", selectmode="browse", height=15)
    window_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=5, pady=5)

    scrollbar = tk.Scrollbar(frame, orient="vertical", command=window_tree.yview)
    scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
    window_tree.config(yscrollcommand=scrollbar.set)

    window_tree.bind("<<TreeviewSelect>>", update_window_status)

    # ---------- Resolution Options ----------
    resolutions = [
        "640x480 (VGA)", "800x600 (SVGA)", "1024x768 (XGA)",
        "1280x720 (HD)", "1366x768 (HD+)", "1600x900 (HD+)",
        "1920x1080 (Full HD)", "2560x1080 (Ultrawide FHD)",
        "3440x1440 (Ultrawide QHD)", "3840x2160 (4K)"
    ]
    resolution_var = tk.StringVar(value=resolutions[6])

    res_frame = tk.Frame(root)
    res_frame.pack(pady=5)

    tk.Label(res_frame, text="Preset:").grid(row=0, column=0)
    preset_menu = tk.OptionMenu(res_frame, resolution_var, *resolutions)
    preset_menu.grid(row=0, column=1, padx=5)

    status_label = tk.Label(root, text="Current window size: -", fg="blue")
    status_label.pack(pady=5)

    btn_frame = tk.Frame(root)
    btn_frame.pack(pady=5)

    refresh_btn = tk.Button(btn_frame, text="Refresh Windows", command=refresh_windows)
    refresh_btn.grid(row=0, column=0, padx=5)

    resize_btn = tk.Button(btn_frame, text="Resize to Preset", command=resize_window)
    resize_btn.grid(row=0, column=1, padx=5)

    refresh_windows()

# ---------------- Run ----------------
root = tk.Tk()
root.title("Window Resizer - Fixed Preset Size")
root.iconbitmap("resize.ico")

# --- ตั้งให้โปรแกรมเปิดกลางหน้าจอ ---
import pyautogui
app_width, app_height = 700, 550
screen_width, screen_height = pyautogui.size()
x = (screen_width // 2) - (app_width // 2)
y = (screen_height // 2) - (app_height // 2)
root.geometry(f"{app_width}x{app_height}+{x}+{y}")

build_main_ui()
root.mainloop()
