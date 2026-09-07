import sys
import ctypes
import threading
import queue
import time
import customtkinter as ctk  # The new UI library
import pygetwindow as gw
import pyautogui
import win32gui
import win32con
import win32ui
from PIL import Image

# ---------------- Configuration ----------------
ctk.set_appearance_mode("System")  # Modes: "System" (standard), "Dark", "Light"
ctk.set_default_color_theme("blue")  # Themes: "blue" (standard), "green", "dark-blue"

# ---------------- Permission ----------------
def ensure_admin():
    """Ensure the application runs with Administrator privileges."""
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

# ---------------- Main Application Class ----------------
class WindowResizerApp(ctk.CTk):
    def __init__(self):
        super().__init__()

        # Window Setup
        self.title("Window Resizer Pro")
        self.geometry("800x650")
        self.iconbitmap("resize.ico") # Ensure this file exists
        
        # Center Window
        self.center_window(800, 650)

        # Variables
        self.search_var = ctk.StringVar()
        self.search_var.trace("w", lambda *args: self.request_filter_update())
        
        self.width_var = ctk.StringVar()
        self.height_var = ctk.StringVar()
        self.status_var = ctk.StringVar(value="Select a window to resize")
        self.selected_hwnd = None
        
        # Data & Threading
        self.running = True
        self.window_data_queue = queue.Queue()
        self.cached_pil_icons = {}   # Store PIL Images (Thread-safe)
        self.ctk_icons = {}          # Store CTkImages (UI Thread only)
        self.window_buttons = {}     # Store active UI buttons (hwnd -> widget)
        
        # Build UI
        self.build_ui()

        # Start Background Thread
        self.thread = threading.Thread(target=self.monitor_windows_loop, daemon=True)
        self.thread.start()

        # Start UI Update Loop
        self.process_queue_loop()

    def center_window(self, width, height):
        screen_w, screen_h = pyautogui.size()
        x = (screen_w - width) // 2
        y = (screen_h - height) // 2
        self.geometry(f"{width}x{height}+{x}+{y}")

    def build_ui(self):
        # --- Grid Layout Configuration ---
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1) # The list takes most space

        # --- Top Bar (Title + Theme Toggle) ---
        top_frame = ctk.CTkFrame(self, fg_color="transparent")
        top_frame.grid(row=0, column=0, padx=20, pady=(20, 10), sticky="ew")
        
        title_label = ctk.CTkLabel(top_frame, text="Active Windows", font=("Roboto Medium", 20))
        title_label.pack(side="left")

        # Theme Toggle
        self.theme_switch = ctk.CTkSegmentedButton(
            top_frame, values=["Light", "Dark"], command=self.change_theme
        )
        self.theme_switch.set("Dark" if ctk.get_appearance_mode() == "Dark" else "Light")
        self.theme_switch.pack(side="right")

        # --- Search Bar ---
        self.search_entry = ctk.CTkEntry(
            self, placeholder_text="Search window by name...", 
            textvariable=self.search_var,
            height=35
        )
        self.search_entry.grid(row=1, column=0, padx=20, pady=(0, 10), sticky="ew")

        # --- Window List (Scrollable) ---
        self.scroll_frame = ctk.CTkScrollableFrame(self, label_text="Open Applications")
        self.scroll_frame.grid(row=2, column=0, padx=20, pady=(0, 20), sticky="nsew")
        self.scroll_frame.grid_columnconfigure(0, weight=1) # Buttons stretch full width

        # --- Control Panel (Bottom) ---
        ctrl_frame = ctk.CTkFrame(self, corner_radius=15)
        ctrl_frame.grid(row=3, column=0, padx=20, pady=20, sticky="ew")
        ctrl_frame.grid_columnconfigure((0, 1, 2, 3), weight=1)

        # Preset Dropdown
        self.preset_combo = ctk.CTkComboBox(
            ctrl_frame, 
            values=[
                "640x480", "800x600", "1024x768", "1280x720", 
                "1366x768", "1600x900", "1920x1080", "2560x1080", "3840x2160"
            ],
            command=self.apply_preset
        )
        self.preset_combo.set("1920x1080")
        self.preset_combo.grid(row=0, column=0, padx=10, pady=15)

        # Custom Size Inputs
        size_frame = ctk.CTkFrame(ctrl_frame, fg_color="transparent")
        size_frame.grid(row=0, column=1, padx=10, pady=15)
        
        self.w_entry = ctk.CTkEntry(size_frame, textvariable=self.width_var, width=70, placeholder_text="W")
        self.w_entry.pack(side="left", padx=5)
        ctk.CTkLabel(size_frame, text="x").pack(side="left")
        self.h_entry = ctk.CTkEntry(size_frame, textvariable=self.height_var, width=70, placeholder_text="H")
        self.h_entry.pack(side="left", padx=5)

        # Apply Preset to vars immediately
        self.apply_preset("1920x1080")

        # Resize Button
        self.resize_btn = ctk.CTkButton(
            ctrl_frame, text="Resize Window", 
            font=("Roboto Medium", 14), 
            height=40,
            fg_color="#007AFF", hover_color="#005ecb", # macOS Blue style
            command=self.resize_window
        )
        self.resize_btn.grid(row=0, column=2, padx=10, pady=15, sticky="ew")
        
        # Status Label
        self.status_label = ctk.CTkLabel(self, textvariable=self.status_var, text_color="gray")
        self.status_label.grid(row=4, column=0, pady=(0, 10))

    # ---------------- Logic ----------------
    def change_theme(self, value):
        ctk.set_appearance_mode(value)

    def get_window_icon_pil(self, hwnd, size=32):
        """Extract icon as PIL Image (Thread Safe)."""
        try:
            hicon = win32gui.SendMessage(hwnd, win32con.WM_GETICON, win32con.ICON_BIG, 0)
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
            
            win32gui.DeleteObject(hbmp.GetHandle())
            hdc_mem.DeleteDC()
            hdc.DeleteDC()
            return image
        except:
            return None

    def monitor_windows_loop(self):
        """Background thread: Scans open windows."""
        while self.running:
            windows_snapshot = []
            
            # Using win32gui to iterate windows is cleaner for HWND than pygetwindow sometimes
            def enum_handler(hwnd, ctx):
                if win32gui.IsWindowVisible(hwnd) and win32gui.GetWindowText(hwnd).strip():
                    title = win32gui.GetWindowText(hwnd)
                    # Filter out Program Manager etc
                    if title not in ["Program Manager", "Window Resizer Pro"]:
                        ctx.append({"hwnd": hwnd, "title": title})
            
            curr_list = []
            win32gui.EnumWindows(enum_handler, curr_list)

            for item in curr_list:
                hwnd = item['hwnd']
                # Cache Icon if missing
                if hwnd not in self.cached_pil_icons:
                    self.cached_pil_icons[hwnd] = self.get_window_icon_pil(hwnd)
                
                windows_snapshot.append(item)
            
            self.window_data_queue.put(windows_snapshot)
            time.sleep(1.0)

    def process_queue_loop(self):
        """Updates UI based on thread data."""
        try:
            # Get latest data (drain queue)
            latest_data = None
            while not self.window_data_queue.empty():
                latest_data = self.window_data_queue.get_nowait()
            
            if latest_data is not None:
                self.update_window_list_ui(latest_data)
        
        except queue.Empty:
            pass
        finally:
            self.after(500, self.process_queue_loop)

    def request_filter_update(self):
        """Called when search text changes to force re-render logic next loop."""
        pass # The loop picks up the filter variable automatically

    def update_window_list_ui(self, window_list):
        search_query = self.search_var.get().lower()
        
        current_hwnds = set()
        
        for win in window_list:
            hwnd = win['hwnd']
            title = win['title']
            
            # Filter
            if search_query and search_query not in title.lower():
                continue
            
            current_hwnds.add(hwnd)

            # 1. Create CTkImage if missing
            if hwnd not in self.ctk_icons:
                pil_img = self.cached_pil_icons.get(hwnd)
                if pil_img:
                    self.ctk_icons[hwnd] = ctk.CTkImage(light_image=pil_img, dark_image=pil_img, size=(20, 20))
                else:
                    self.ctk_icons[hwnd] = None

            # 2. Add Button if not exists
            if hwnd not in self.window_buttons:
                btn = ctk.CTkButton(
                    self.scroll_frame, 
                    text=f"  {title}", 
                    image=self.ctk_icons.get(hwnd),
                    anchor="w",
                    fg_color="transparent",
                    text_color=("black", "white"),
                    hover_color=("gray85", "gray25"),
                    height=40,
                    command=lambda h=hwnd: self.select_window(h)
                )
                btn.pack(fill="x", padx=5, pady=2)
                self.window_buttons[hwnd] = btn
            else:
                # Update text if title changed
                self.window_buttons[hwnd].configure(text=f"  {title}")

        # 3. Remove closed/filtered windows
        active_widgets = list(self.window_buttons.keys())
        for hwnd in active_widgets:
            if hwnd not in current_hwnds:
                self.window_buttons[hwnd].destroy()
                del self.window_buttons[hwnd]
                
        # 4. Refresh selection highlight
        self.highlight_selection()

    def select_window(self, hwnd):
        self.selected_hwnd = hwnd
        self.highlight_selection()
        
        # Update Status
        try:
            rect = win32gui.GetWindowRect(hwnd)
            w = rect[2] - rect[0]
            h = rect[3] - rect[1]
            title = win32gui.GetWindowText(hwnd)
            self.status_var.set(f"Selected: {title} ({w}x{h})")
        except:
            self.status_var.set("Selected window not found")

    def highlight_selection(self):
        """Visual feedback for the selected row."""
        for hwnd, btn in self.window_buttons.items():
            if hwnd == self.selected_hwnd:
                # Highlight color
                btn.configure(fg_color=("#3A91E8", "#1F6AA5"), text_color="white")
            else:
                # Transparent default
                btn.configure(fg_color="transparent", text_color=("black", "white"))

    def apply_preset(self, value):
        res = value.split(" ")[0]
        w, h = res.split("x")
        self.width_var.set(w)
        self.height_var.set(h)

    def resize_window(self):
        if not self.selected_hwnd:
            self.status_var.set("Error: No window selected!")
            return

        try:
            target_w = int(self.width_var.get())
            target_h = int(self.height_var.get())
            
            # Use Win32GUI for reliable handle-based movement
            hwnd = self.selected_hwnd
            
            if win32gui.IsIconic(hwnd):
                win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
            
            screen_w, screen_h = pyautogui.size()
            x = (screen_w - target_w) // 2
            y = (screen_h - target_h) // 2
            
            win32gui.MoveWindow(hwnd, x, y, target_w, target_h, True)
            
            self.status_var.set(f"Resized to {target_w}x{target_h}")
            
            # Flash success color on button temporarily (optional UX touch)
            self.resize_btn.configure(fg_color="green")
            self.after(1000, lambda: self.resize_btn.configure(fg_color="#007AFF"))
            
        except Exception as e:
            self.status_var.set(f"Error: {e}")

if __name__ == "__main__":
    ensure_admin()
    app = WindowResizerApp()
    app.mainloop()