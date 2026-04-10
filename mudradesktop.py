import os
import sys
import subprocess
import platform
import shutil

# --- Dependency Auto-Installer ---
def check_and_install_deps():
    print("Checking dependencies...")
    
    # 1. Check and install Python packages
    try:
        import pytesseract
        from PIL import Image, ImageDraw
        from pynput.keyboard import Controller, Key
        import websockets
    except ImportError:
        print("Missing required Python packages. Installing...")
        try:
            subprocess.check_call([sys.executable, "-m", "pip", "install", "pytesseract", "pillow", "pynput", "websockets"])
            print("Python packages installed successfully.")
        except subprocess.CalledProcessError as e:
            print(f"Failed to install Python packages: {e}")
            sys.exit(1)

    # 2. Check and install Tesseract OCR (System level)
    # Check if tesseract is in PATH (or standard Windows location)
    tess_found = shutil.which("tesseract") is not None
    if platform.system() == "Windows" and os.path.exists(r"C:\Program Files\Tesseract-OCR\tesseract.exe"):
        tess_found = True

    if not tess_found:
        print("Tesseract OCR not found. Attempting automatic installation...")
        os_name = platform.system()
        try:
            if os_name == "Linux":
                print("Linux detected. Running apt-get (you may be prompted for your sudo password)...")
                subprocess.check_call(["sudo", "apt-get", "update"])
                subprocess.check_call(["sudo", "apt-get", "install", "-y", "tesseract-ocr"])
            
            elif os_name == "Darwin": # macOS
                print("macOS detected. Looking for Homebrew...")
                if shutil.which("brew"):
                    subprocess.check_call(["brew", "install", "tesseract"])
                else:
                    print("Homebrew not found! Please install Homebrew first, or manually install Tesseract.")
                    sys.exit(1)
            
            elif os_name == "Windows":
                print("Windows detected. Attempting installation via winget...")
                if shutil.which("winget"):
                    subprocess.check_call(["winget", "install", "-e", "--id", "UB-Mannheim.TesseractOCR"])
                    print("IMPORTANT: Tesseract installed. If OCR fails, restart your terminal to update the PATH.")
                else:
                    print("winget not found! Please manually download Tesseract from: https://github.com/UB-Mannheim/tesseract/wiki")
                    sys.exit(1)
            print("Tesseract OCR installed successfully!")
            
        except Exception as e:
            print(f"Failed to auto-install Tesseract: {e}")
            print("Please install Tesseract OCR manually for your system.")
            sys.exit(1)

# Run the dependency check BEFORE importing the main libraries
check_and_install_deps()

# --- Main Imports (Guaranteed to exist now) ---
import asyncio
import json
import threading
import tkinter as tk
import pytesseract
from PIL import Image, ImageDraw
from pynput.keyboard import Controller, Key
import websockets

# Explicitly configure Windows Tesseract path if it wasn't added to PATH instantly
if platform.system() == "Windows":
    win_tess_path = r"C:\Program Files\Tesseract-OCR\tesseract.exe"
    if os.path.exists(win_tess_path):
        pytesseract.pytesseract.tesseract_cmd = win_tess_path

# --- Configuration ---
WIDTH, HEIGHT = 800, 300
DRAW_WIDTH = 650
SENSITIVITY = 3.0

class MudraScratchpad:
    def __init__(self, root):
        self.root = root
        self.root.title("Mudra Desktop Scratchpad")
        self.root.geometry(f"{WIDTH}x{HEIGHT}")
        
        self.root.attributes("-topmost", True)
        self.root.configure(bg="#000000")

        self.canvas = tk.Canvas(root, width=WIDTH, height=HEIGHT, bg="#000000", highlightthickness=0)
        self.canvas.pack()

        # Draw UI Zones
        # Divider
        self.canvas.create_line(DRAW_WIDTH, 0, DRAW_WIDTH, HEIGHT, fill="#181e21", width=3)
        # Horizontal split for buttons
        self.canvas.create_line(DRAW_WIDTH, HEIGHT//2, WIDTH, HEIGHT//2, fill="#181e21", width=3)
        
        # Button Labels
        self.canvas.create_text(DRAW_WIDTH + 75, HEIGHT//4, text="SPACE\n(Tap)", fill="#94a3b8", font=("sans-serif", 12, "bold"), justify="center")
        self.canvas.create_text(DRAW_WIDTH + 75, HEIGHT*0.75, text="BKSP\n(Tap)", fill="#ef4444", font=("sans-serif", 12, "bold"), justify="center")

        # Internal state
        self.cursor_x = DRAW_WIDTH // 2
        self.cursor_y = HEIGHT // 2
        self.last_x = self.cursor_x
        self.last_y = self.cursor_y
        self.is_drawing = False
        self.current_pressure = 0.0

        # UI Elements
        self.cursor_ring = self.canvas.create_oval(0, 0, 0, 0, outline="#77EAE9", width=2)
        self.cursor_dot = self.canvas.create_oval(0, 0, 0, 0, fill="#77EAE9")
        
        self.default_status = "Tap (Left): Type | Twist: Clear | Dbl-Tap: Tab | Dbl-Twist: Alt+Tab"
        self.status_text = self.canvas.create_text(
            DRAW_WIDTH//2, 20, text=self.default_status, fill="#94a3b8", font=("sans-serif", 12)
        )

        # PIL Image for OCR
        self.image = Image.new("RGB", (WIDTH, HEIGHT), "white")
        self.draw = ImageDraw.Draw(self.image)

        # OS Keyboard Controller
        self.keyboard = Controller()

        self.update_cursor_visuals()

    def show_status(self, text, color="#94a3b8"):
        """Helper to flash status messages."""
        self.canvas.itemconfig(self.status_text, text=text, fill=color)
        if hasattr(self, '_status_timer'):
            self.root.after_cancel(self._status_timer)
        self._status_timer = self.root.after(2500, lambda: self.canvas.itemconfig(self.status_text, text=self.default_status, fill="#94a3b8"))

    def move_cursor(self, dx, dy):
        """Update cursor position from Mudra navigation deltas."""
        self.cursor_x += dx * SENSITIVITY
        self.cursor_y += dy * SENSITIVITY
        
        self.cursor_x = max(0, min(WIDTH, self.cursor_x))
        self.cursor_y = max(0, min(HEIGHT, self.cursor_y))
        
        self.update_cursor_visuals()

        # Only draw if we are in the drawing zone (left side)
        if self.is_drawing and self.cursor_x < DRAW_WIDTH and self.last_x < DRAW_WIDTH:
            width = int(4 + (self.current_pressure * 15))
            
            # Draw on Tkinter canvas
            self.canvas.create_line(self.last_x, self.last_y, self.cursor_x, self.cursor_y,
                                    fill="white", width=width, capstyle=tk.ROUND, smooth=True, tags="ink")
            
            # Draw on hidden PIL image
            self.draw.line([(self.last_x, self.last_y), (self.cursor_x, self.cursor_y)],
                           fill="black", width=width, joint="curve")
            
        self.last_x = self.cursor_x
        self.last_y = self.cursor_y

    def set_pressure(self, pressure):
        """Toggle drawing state based on Mudra finger pressure."""
        was_drawing = self.is_drawing
        self.current_pressure = pressure
        self.is_drawing = pressure > 0.1
        
        if not was_drawing and self.is_drawing:
            self.last_x = self.cursor_x
            self.last_y = self.cursor_y
            
        self.update_cursor_visuals()

    def trigger_gesture(self, gesture):
        """Handle discrete gestures with spatial awareness."""
        if gesture == "tap":
            if self.cursor_x >= DRAW_WIDTH:
                # We are in the button zone
                if self.cursor_y < HEIGHT // 2:
                    self.keyboard.tap(Key.space)
                    self.show_status("Action: Space", "#77EAE9")
                else:
                    self.keyboard.tap(Key.backspace)
                    self.show_status("Action: Backspace", "#ef4444")
            else:
                # We are in the drawing zone
                self.recognize_and_type()
                
        elif gesture == "twist":
            self.clear_board()
        elif gesture == "double_tap":
            self.keyboard.tap(Key.tab)
            self.show_status("Action: Tab pressed", "#2dd4bf")
        elif gesture == "double_twist":
            with self.keyboard.pressed(Key.alt):
                self.keyboard.tap(Key.tab)
            self.show_status("Action: Alt+Tab pressed", "#eab308")

    def update_cursor_visuals(self):
        """Redraw the Mudra tracking cursor."""
        r_ring = 12 + (self.current_pressure * 10)
        self.canvas.coords(self.cursor_ring, self.cursor_x - r_ring, self.cursor_y - r_ring, 
                           self.cursor_x + r_ring, self.cursor_y + r_ring)
        
        r_dot = 4
        self.canvas.coords(self.cursor_dot, self.cursor_x - r_dot, self.cursor_y - r_dot, 
                           self.cursor_x + r_dot, self.cursor_y + r_dot)
        
        # Change cursor color if hovering over buttons
        in_btn_zone = self.cursor_x >= DRAW_WIDTH
        color = "#2dd4bf" if in_btn_zone else ("#77EAE9" if self.is_drawing else "#94a3b8")
        
        self.canvas.itemconfig(self.cursor_ring, outline=color)
        self.canvas.itemconfig(self.cursor_dot, fill=color)

    def recognize_and_type(self):
        """Run OCR and inject text into the OS EXACTLY as written."""
        self.canvas.itemconfig(self.status_text, text="Analyzing handwriting...", fill="#eab308")
        self.root.update()

        try:
            text = pytesseract.image_to_string(self.image).strip()
            if text:
                self.show_status(f'Typed: "{text}"', "#22c55e")
                # Type exactly what was recognized
                self.keyboard.type(text)
                self.clear_board(reset_status=False)
            else:
                self.show_status("No text found.", "#ef4444")
        except Exception as e:
            print(e)
            self.show_status("OCR Error. Is Tesseract installed?", "#ef4444")

    def clear_board(self, reset_status=True):
        """Wipe the canvases clean."""
        self.canvas.delete("ink")
        self.image = Image.new("RGB", (WIDTH, HEIGHT), "white")
        self.draw = ImageDraw.Draw(self.image)
        if reset_status:
            self.show_status("Cleared.", "#94a3b8")

# --- Mudra WebSocket Thread ---
async def mudra_ws_client(scratchpad):
    uri = "ws://127.0.0.1:8766"
    try:
        async with websockets.connect(uri) as websocket:
            print("Connected to Mudra Companion")
            await websocket.send(json.dumps({"command": "subscribe", "signal": "navigation"}))
            await websocket.send(json.dumps({"command": "subscribe", "signal": "pressure"}))
            await websocket.send(json.dumps({"command": "subscribe", "signal": "gesture"}))

            async for message in websocket:
                msg = json.loads(message)
                
                if msg.get("type") == "navigation":
                    dx = msg["data"]["delta_x"]
                    dy = msg["data"]["delta_y"]
                    scratchpad.root.after(0, scratchpad.move_cursor, dx, dy)
                    
                elif msg.get("type") == "pressure":
                    p = msg["data"]["normalized"]
                    scratchpad.root.after(0, scratchpad.set_pressure, p)
                    
                elif msg.get("type") == "gesture":
                    g = msg["data"]["type"]
                    scratchpad.root.after(0, scratchpad.trigger_gesture, g)
                    
    except Exception as e:
        print(f"WebSocket error: {e}. Make sure Mudra Companion is running.")

def run_asyncio_thread(scratchpad):
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    loop.run_until_complete(mudra_ws_client(scratchpad))

if __name__ == "__main__":
    root = tk.Tk()
    app = MudraScratchpad(root)

    ws_thread = threading.Thread(target=run_asyncio_thread, args=(app,), daemon=True)
    ws_thread.start()

    root.mainloop()
