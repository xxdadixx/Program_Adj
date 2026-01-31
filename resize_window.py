import sys
import os
import ctypes
import threading
import queue
import time
import tkinter as tk
from tkinter import ttk, messagebox

import pygetwindow as gw
import pyautogui
import win32gui
import win32con
import win32ui
from PIL import Image, ImageTk

def resource_path(relative_path):
    """ Get absolute path to resource, works for dev and for PyInstaller """
    try:
        # PyInstaller creates a temp folder and stores path in _MEIPASS
        base_path = sys._MEIPASS
    except Exception:
        base_path = os.path.abspath(".")

    return os.path.join(base_path, relative_path)

# ---------------- Permission ----------------
def ensure_admin():
    """Ensure the application runs with Administrator privileges."""
    try:
        is_admin = ctypes.windll.shell32.IsUserAnAdmin()
    except:
        is_admin = False

    if not is_admin:
        # Re-run the program with admin rights
        params = " ".join(f'"{arg}"' for arg in sys.argv[1:])
        ctypes.windll.shell32.ShellExecuteW(
            None, "runas", sys.executable, f'"{sys.argv[0]}" {params}', None, 1
        )
        sys.exit()

# ---------------- Main Application Class ----------------
class WindowResizerApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Window Resizer - Real-time & Custom")
        self.root.iconbitmap("resize.ico") # Ensure this file exists or comment out

        # Center the window
        self.center_app(700, 600)

        # Variables
        self.search_var = tk.StringVar()
        self.search_var.trace("w", lambda *args: self.request_ui_update())
        
        self.width_var = tk.StringVar()
        self.height_var = tk.StringVar()
        self.status_var = tk.StringVar(value="Current window size: -")

        # Data & Threading
        self.running = True
        self.window_data_queue = queue.Queue()
        self.cached_icons = {}  # Store PIL Images (Thread-safe)
        self.tk_icons = {}      # Store ImageTk (Main thread only)
        self.known_hwnds = set() # To track which windows we know about

        # Build UI
        self.build_ui()

        # Start Background Thread
        self.thread = threading.Thread(target=self.monitor_windows_loop, daemon=True)
        self.thread.start()

        # Start UI Update Loop
        self.process_queue_loop()

    def center_app(self, width, height):
        screen_w, screen_h = pyautogui.size()
        x = (screen_w - width) // 2
        y = (screen_h - height) // 2
        self.root.geometry(f"{width}x{height}+{x}+{y}")

    def build_ui(self):
        # --- Search Bar ---
        search_frame = tk.Frame(self.root)
        search_frame.pack(fill=tk.X, padx=10, pady=5)
        tk.Label(search_frame, text="Search Window:").pack(side=tk.LEFT)
        tk.Entry(search_frame, textvariable=self.search_var).pack(side=tk.LEFT, fill=tk.X, expand=True, padx=5)

        # --- Treeview (Window List) ---
        tree_frame = tk.Frame(self.root)
        tree_frame.pack(padx=10, pady=5, fill=tk.BOTH, expand=True)

        self.tree = ttk.Treeview(tree_frame, show="tree", selectmode="browse", height=15)
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        
        scrollbar = tk.Scrollbar(tree_frame, orient="vertical", command=self.tree.yview)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.tree.config(yscrollcommand=scrollbar.set)
        
        self.tree.bind("<<TreeviewSelect>>", self.on_window_select)

        # --- Control Panel ---
        ctrl_frame = tk.LabelFrame(self.root, text="Resize Controls", padx=10, pady=10)
        ctrl_frame.pack(fill=tk.X, padx=10, pady=10)

        # Presets
        resolutions = [
            "640x480", "800x600", "1024x768", "1280x720", 
            "1366x768", "1600x900", "1920x1080", "2560x1080", 
            "3440x1440", "3840x2160"
        ]
        
        tk.Label(ctrl_frame, text="Presets:").grid(row=0, column=0, sticky="w")
        self.preset_combo = ttk.Combobox(ctrl_frame, values=resolutions, state="readonly")
        self.preset_combo.current(6) # Default 1920x1080
        self.preset_combo.grid(row=0, column=1, padx=5, pady=5)
        self.preset_combo.bind("<<ComboboxSelected>>", self.apply_preset)

        # Custom Size
        tk.Label(ctrl_frame, text="Custom Size:").grid(row=1, column=0, sticky="w")
        size_frame = tk.Frame(ctrl_frame)
        size_frame.grid(row=1, column=1, sticky="w")
        
        tk.Entry(size_frame, textvariable=self.width_var, width=8).pack(side=tk.LEFT)
        tk.Label(size_frame, text="x").pack(side=tk.LEFT)
        tk.Entry(size_frame, textvariable=self.height_var, width=8).pack(side=tk.LEFT)

        # Resize Button
        resize_btn = tk.Button(ctrl_frame, text="Resize Selected Window", bg="#dddddd", command=self.resize_window)
        resize_btn.grid(row=0, column=2, rowspan=2, padx=20, sticky="ns")

        # Initialize entries with default preset
        self.apply_preset()

        # Status Label
        self.status_lbl = tk.Label(self.root, textvariable=self.status_var, fg="blue")
        self.status_lbl.pack(pady=5)

    # ---------------- Threading Logic ----------------
    def get_window_icon_pil(self, hwnd, size=16):
        """Extracts window icon as a PIL Image (Background Thread Safe)."""
        try:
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
            
            # Cleanup GDI objects to prevent leaks
            win32gui.DeleteObject(hbmp.GetHandle())
            hdc_mem.DeleteDC()
            hdc.DeleteDC()
            
            return image
        except:
            return None

    def monitor_windows_loop(self):
        """Background thread to scan windows constantly."""
        while self.running:
            windows_snapshot = []
            all_titles = gw.getAllTitles()
            
            seen_hwnds = set()

            for title in all_titles:
                clean_title = title.strip()
                if not clean_title:
                    continue

                try:
                    # Get handle (using pygetwindow for convenience, could use win32gui)
                    w = gw.getWindowsWithTitle(title)[0]
                    hwnd = w._hWnd
                    
                    if hwnd in seen_hwnds: continue # Skip duplicates
                    seen_hwnds.add(hwnd)

                    # --- Icon Caching Strategy ---
                    # Only extract icon if we haven't seen this HWND before
                    if hwnd not in self.cached_icons:
                        pil_img = self.get_window_icon_pil(hwnd)
                        self.cached_icons[hwnd] = pil_img
                    
                    windows_snapshot.append({
                        "id": str(hwnd),
                        "title": clean_title,
                        "hwnd": hwnd
                    })
                except Exception:
                    continue
            
            # Send data to Main Thread
            self.window_data_queue.put(windows_snapshot)
            time.sleep(1.0) # Refresh rate (1 second)

    # ---------------- UI Update Logic (Main Thread) ----------------
    def process_queue_loop(self):
        """Check for updates from the background thread."""
        try:
            # Drain the queue, only keeping the latest snapshot to avoid lag
            latest_data = None
            while not self.window_data_queue.empty():
                latest_data = self.window_data_queue.get_nowait()
            
            if latest_data is not None:
                self.update_treeview(latest_data)
        
        except queue.Empty:
            pass
        finally:
            self.root.after(500, self.process_queue_loop) # Check again in 500ms

    def request_ui_update(self):
        """Force a UI refresh immediately (used by Search bar)."""
        # We can't force the thread, but we can wait for the next loop.
        # Ideally, we would cache the last snapshot and re-filter it here.
        pass 

    def update_treeview(self, window_list):
        """Diff update: Only add/remove items that changed."""
        search_query = self.search_var.get().lower()
        
        # 1. Identify valid IDs based on search
        valid_ids = set()
        
        for win in window_list:
            if search_query and search_query not in win['title'].lower():
                continue # Skip if doesn't match search
            
            valid_ids.add(win['id'])
            
            # Prepare Icon for Tkinter (must be done in Main Thread)
            hwnd = win['hwnd']
            if win['id'] not in self.tk_icons:
                pil_img = self.cached_icons.get(hwnd)
                if pil_img:
                    self.tk_icons[win['id']] = ImageTk.PhotoImage(pil_img)
                else:
                    self.tk_icons[win['id']] = None # No icon placeholder

            # Insert or Update
            if not self.tree.exists(win['id']):
                # Insert
                img = self.tk_icons.get(win['id'])
                if img:
                    self.tree.insert("", "end", iid=win['id'], text=win['title'], image=img)
                else:
                    self.tree.insert("", "end", iid=win['id'], text=win['title'])
            else:
                # Optional: Update title if it changed
                curr_text = self.tree.item(win['id'], "text")
                if curr_text != win['title']:
                    self.tree.item(win['id'], text=win['title'])

        # 2. Cleanup: Remove items in Treeview that are no longer valid (closed or filtered out)
        current_nodes = self.tree.get_children()
        for node in current_nodes:
            if node not in valid_ids:
                self.tree.delete(node)
                # Optional: Clear from tk_icons cache to save memory if window closed permanently
                # But careful with filter, we might need it back. 

    # ---------------- Actions ----------------
    def apply_preset(self, event=None):
        """Fill entry boxes when combo selection changes."""
        val = self.preset_combo.get()
        if val:
            # Extract resolution e.g. "1920x1080"
            res_text = val.split()[0]
            w, h = res_text.split('x')
            self.width_var.set(w)
            self.height_var.set(h)

    def on_window_select(self, event):
        """Update status label when a window is selected."""
        selected_items = self.tree.selection()
        if not selected_items:
            return
            
        win_id = selected_items[0]
        # win_id is the HWND string
        try:
            # We can't use gw.getWindowsWithTitle easily with ID. 
            # We construct a wrapper using the HWND.
            # However, pygetwindow doesn't support get-by-id easily.
            # We iterate titles again or use ctypes/win32gui.
            
            rect = win32gui.GetWindowRect(int(win_id))
            w = rect[2] - rect[0]
            h = rect[3] - rect[1]
            self.status_var.set(f"Current window size: {w}x{h}")
        except Exception:
            self.status_var.set("Current window size: Error")

    def resize_window(self):
        selected_items = self.tree.selection()
        if not selected_items:
            messagebox.showwarning("No selection", "Please select a window first")
            return

        win_id = selected_items[0] # This is the HWND as string

        try:
            target_w = int(self.width_var.get())
            target_h = int(self.height_var.get())
        except ValueError:
            messagebox.showerror("Error", "Invalid Width or Height")
            return

        try:
            # PyGetWindow logic using HWND
            # Since PyGetWindow relies on titles, we use win32gui to be precise with HWND
            hwnd = int(win_id)
            
            # Restore if minimized
            if win32gui.IsIconic(hwnd):
                win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)

            screen_w, screen_h = pyautogui.size()
            x = (screen_w - target_w) // 2
            y = (screen_h - target_h) // 2

            # MoveWindow(hwnd, x, y, width, height, repaint)
            win32gui.MoveWindow(hwnd, x, y, target_w, target_h, True)
            
            self.status_var.set(f"Current window size: {target_w}x{target_h}")
            messagebox.showinfo("Success", f"Window resized to {target_w}x{target_h}")

        except Exception as e:
            messagebox.showerror("Error", f"Cannot resize window\n\nReason: {e}")

    def on_close(self):
        self.running = False
        self.root.destroy()

# ---------------- Entry Point ----------------
if __name__ == "__main__":
    ensure_admin()
    root = tk.Tk()
    app = WindowResizerApp(root)
    root.protocol("WM_DELETE_WINDOW", app.on_close)
    root.mainloop()