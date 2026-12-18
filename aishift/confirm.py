"""Small independent approval dialog. The caller only accepts explicit success."""
import json
import sys


def main():
    import tkinter as tk
    from tkinter.scrolledtext import ScrolledText
    destination, text, note = json.loads(sys.stdin.buffer.read())
    root = tk.Tk()
    root.title("AI Shift · 전송 승인")
    root.geometry("700x540")
    root.attributes("-topmost",True)
    root.after(90000,root.destroy)
    tk.Label(root,text=destination,wraplength=650,font=("",13,"bold")).pack(pady=10)
    tk.Label(root,text=note,wraplength=650,fg="#9c2828").pack(padx=20,pady=5)
    view = ScrolledText(root,wrap="word")
    view.insert("1.0",text)
    view.config(state="disabled")
    view.pack(fill="both",expand=True,padx=16,pady=8)
    accepted = False

    def allow():
        nonlocal accepted
        accepted = True
        root.destroy()

    tk.Button(root,text="취소",command=root.destroy,width=16).pack(side="left",padx=20,pady=12)
    tk.Button(root,text="이번 내용만 전송",command=allow,width=20).pack(side="right",padx=20,pady=12)
    root.bind("<Escape>",lambda e: root.destroy())
    root.mainloop()
    return 0 if accepted else 1


if __name__ == "__main__":
    sys.exit(main())
