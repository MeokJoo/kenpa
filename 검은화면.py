# 모든 모니터를 검게 덮는 창 (매크로 화면 인식/클릭에는 영향 없음)
#  - 화면 캡처에서 빠지는 창이라 매크로는 게임 화면을 그대로 봄
#  - 마우스 클릭은 이 창을 통과해서 게임에 그대로 전달됨
#  - 끄기: F12
import ctypes, tkinter as tk
from pynput import keyboard

u = ctypes.windll.user32
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    pass
x, y = u.GetSystemMetrics(76), u.GetSystemMetrics(77)
w, h = u.GetSystemMetrics(78), u.GetSystemMetrics(79)

root = tk.Tk()
root.overrideredirect(True)
root.configure(bg="black")
root.geometry(f"{w}x{h}+{x}+{y}")
root.attributes("-topmost", True)
root.update()

hwnd = u.GetParent(root.winfo_id()) or root.winfo_id()
ex = u.GetWindowLongW(hwnd, -20)
u.SetWindowLongW(hwnd, -20, ex | 0x80000 | 0x20 | 0x80)   # 겹침 + 클릭 통과 + 작업표시줄 숨김
u.SetLayeredWindowAttributes(hwnd, 0, 255, 2)
u.SetWindowDisplayAffinity(hwnd, 0x11)                      # 화면 캡처에서 제외

def keep_top():
    root.attributes("-topmost", True)
    root.after(5000, keep_top)

keep_top()
keyboard.Listener(on_press=lambda k: root.after(0, root.destroy) if k == keyboard.Key.f12 else None).start()
root.mainloop()
