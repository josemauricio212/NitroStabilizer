"""Lightweight shared Nitro visual theme; only standard-library Tkinter."""
import tkinter as tk
from tkinter import ttk

BG = "#0B0B0D"
PANEL = "#1A1A1E"
TEXT = "#FFFFFF"
MUTED = "#9AA0A6"
RED = "#FF0033"
BORDER = "#35353D"
BUTTON = "#B90029"

def configure(root):
    root.configure(bg=BG)
    style = ttk.Style(root)
    style.theme_use("clam")
    style.configure(".", background=BG, foreground=TEXT, font=("Segoe UI", 10))
    style.configure("TFrame", background=BG)
    style.configure("TLabel", background=BG, foreground=TEXT)
    style.configure("Muted.TLabel", foreground=MUTED)
    style.configure("TLabelframe", background=BG, bordercolor=BORDER)
    style.configure("TLabelframe.Label", background=BG, foreground=MUTED)
    style.configure("TButton", background=PANEL, foreground=TEXT, bordercolor=BORDER,
                    lightcolor=PANEL, darkcolor=PANEL, padding=(10, 6))
    style.map("TButton", background=[("disabled",BG),("active","#303038")],
              foreground=[("disabled",MUTED)])
    style.configure("Accent.TButton", background=BUTTON, foreground=TEXT,
                    bordercolor=BUTTON, lightcolor=BUTTON, darkcolor=BUTTON)
    style.map("Accent.TButton", background=[("disabled",PANEL),("active","#D00030")],
              foreground=[("disabled",MUTED)])
    style.configure("TCheckbutton", background=BG, foreground=TEXT,
                    indicatorcolor=PANEL, focuscolor=RED)
    style.map("TCheckbutton", background=[("active",BG)],
              indicatorcolor=[("selected",BUTTON),("!selected",PANEL)])
    style.configure("Treeview", background=PANEL, fieldbackground=PANEL,
                    foreground=TEXT, bordercolor=BORDER, rowheight=26)
    style.configure("Treeview.Heading", background="#25252B", foreground=TEXT,
                    font=("Segoe UI",10,"bold"), relief="flat")
    style.map("Treeview", background=[("selected",BUTTON)],
              foreground=[("selected",TEXT)])
    style.map("Treeview.Heading", background=[("active","#303038")])
    # Draw a small independent mark: two diagonal bars and a pulse line.
    # No external image/font packages or Acer trademark assets.
    icon = tk.PhotoImage(master=root, width=32, height=32)
    icon.put(PANEL, to=(0,0,32,32))
    for y in range(7,25):
        x=5+(y-7)//2
        icon.put(TEXT,to=(x,y,x+4,y+1))
        x=17+(y-7)//2
        icon.put(RED,to=(x,y,x+4,y+1))
    icon.put(TEXT,to=(6,15,25,17))
    root.iconphoto(True,icon)
    root._nitro_brand_icon = icon
