#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import os
import sys
import json
import shutil
import subprocess
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from datetime import datetime
from pathlib import Path
from PIL import Image, ImageTk
import threading
import io
import uuid
import requests
from ddgs import DDGS

# ========== ШЛЯХИ ==========
BASE_DIR = Path(__file__).parent.resolve()
DATA_FILE = BASE_DIR / 'data' / 'promotions.json'
IMAGES_DIR = BASE_DIR / 'images'
IMAGES_DIR.mkdir(exist_ok=True)
DATA_FILE.parent.mkdir(exist_ok=True)

CATEGORIES = [
    "Молочні продукти", "М'ясні вироби", "Риба та морепродукти", "Яйця",
    "Хліб та випічка", "Солодощі", "Фрукти та овочі", "Консервація",
    "Бакалія", "Горіхи та сухофрукти", "Соуси та приправи",
    "Безалкогольні напої", "Кава та чай", "Алкоголь", "Заморожені продукти",
    "Напівфабрикати", "Готові страви", "Соління та маринади", "Олія",
    "Дитяче харчування", "Здорове харчування", "Товари для тварин",
    "Побутова хімія", "Товари для дому", "Засоби гігієни",
    "Кава та чай (кав'ярня)"
]


# ========== РОБОТА З ДАНИМИ ==========
def load_data():
    if DATA_FILE.exists():
        try:
            with open(DATA_FILE, 'r', encoding='utf-8') as f:
                return json.load(f)
        except Exception as e:
            messagebox.showerror("Помилка", f"Не вдалося прочитати JSON:\n{e}")
    return {"month": "", "items": []}


def save_data(data):
    with open(DATA_FILE, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def process_image_bg(img):
    """Перетворює прозорий фон на білий і конвертує в RGB."""
    if img.mode in ('RGBA', 'LA', 'P'):
        if img.mode == 'P':
            img = img.convert('RGBA')
        bg = Image.new('RGB', img.size, (255, 255, 255))
        bg.paste(img, mask=img.split()[-1])
        return bg
    elif img.mode != 'RGB':
        return img.convert('RGB')
    return img


def compress_image(src_path, dest_path, max_width=600, quality=80):
    """Стискає картинку → JPG. Повертає розмір у КБ."""
    img = Image.open(src_path)
    img = process_image_bg(img)
        
    if img.width > max_width:
        ratio = max_width / img.width
        new_height = int(img.height * ratio)
        img = img.resize((max_width, new_height), Image.LANCZOS)
    img.save(dest_path, 'JPEG', quality=quality, optimize=True)
    return os.path.getsize(dest_path) / 1024


def get_next_id(items):
    return max([it.get('id', 0) for it in items], default=0) + 1


def renumber_items(items):
    for i, it in enumerate(items, 1):
        old_path = BASE_DIR / it['image'].lstrip('./')
        new_name = f"{i}.jpg"
        new_path = IMAGES_DIR / new_name
        if old_path.exists() and old_path.resolve() != new_path.resolve():
            try:
                if new_path.exists():
                    new_path.unlink()
                old_path.rename(new_path)
            except Exception:
                pass
        it['id'] = i
        it['image'] = f"./images/{new_name}"


# ============================================================
# ВІКНО ПОШУКУ КАРТИНОК В ІНТЕРНЕТІ
# ============================================================
class ImageSearchPopup(tk.Toplevel):
    def __init__(self, parent_app, initial_query=""):
        super().__init__(parent_app.root)
        self.parent_app = parent_app
        
        self.title("Пошук картинок (Розширений)")
        self.geometry("1050x750")
        self.configure(bg="#f0f0f0")
        
        self.bad_domains = [
            'epicentr', 'rozetka', 'prom.ua', 'olx', 'aliexpress', 
            'amazon', 'ebay', 'shafa', 'leroymerlin', 'foxtrot', 
            'comfy', 'ct.ua', 'moyo', 'modna-kasta', 'silpo', 'atb', 'novus'
        ]
        self.result_index = 0

        self._build_ui(initial_query)

    def _build_ui(self, initial_query):
        top_frame = tk.Frame(self, bg="#f0f0f0", pady=10, padx=10)
        top_frame.pack(fill=tk.X)

        tk.Label(top_frame, text="Запит (назва + виробник + вага):", font=("Arial", 12), bg="#f0f0f0").pack(side=tk.LEFT, padx=(0, 5))

        self.query_entry = tk.Entry(top_frame, font=("Arial", 12), width=45)
        self.query_entry.pack(side=tk.LEFT, padx=(0, 10))
        self.query_entry.insert(0, initial_query)
        self.query_entry.bind("<Return>", lambda e: self.start_search())

        self.search_btn = tk.Button(top_frame, text="🔍 Шукати", font=("Arial", 11, "bold"), bg="#ff0b0b", fg="white", command=self.start_search)
        self.search_btn.pack(side=tk.LEFT)

        filter_frame = tk.Frame(self, bg="#f0f0f0", pady=5, padx=10)
        filter_frame.pack(fill=tk.X)

        self.var_exact_match = tk.BooleanVar(value=False)
        tk.Checkbutton(filter_frame, text="Шукати точну фразу (лапки)", variable=self.var_exact_match, bg="#f0f0f0").pack(side=tk.LEFT, padx=10)

        self.var_strict_white = tk.BooleanVar(value=True)
        tk.Checkbutton(filter_frame, text="Тільки білий фон", variable=self.var_strict_white, bg="#f0f0f0").pack(side=tk.LEFT, padx=10)

        self.status_lbl = tk.Label(filter_frame, text="", bg="#f0f0f0", fg="#555")
        self.status_lbl.pack(side=tk.LEFT, padx=15)

        self.canvas = tk.Canvas(self, bg="#f0f0f0", highlightthickness=0)
        scrollbar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        
        self.scrollable_frame = tk.Frame(self.canvas, bg="#f0f0f0")
        
        self.scrollable_frame.bind(
            "<Configure>",
            lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all"))
        )
        
        self.canvas_window = self.canvas.create_window((0, 0), window=self.scrollable_frame, anchor="nw")
        self.canvas.configure(yscrollcommand=scrollbar.set)
        self.canvas.bind('<Configure>', lambda e: self.canvas.itemconfig(self.canvas_window, width=e.width))

        self.canvas.pack(side="left", fill="both", expand=True, padx=10, pady=5)
        scrollbar.pack(side="right", fill="y")
        
        self.bind_all("<MouseWheel>", lambda e: self.canvas.yview_scroll(int(-1 * (e.delta / 120)), "units"))
        
        if initial_query:
            self.start_search()

    def start_search(self):
        raw_query = self.query_entry.get().strip()
        if not raw_query: return

        for widget in self.scrollable_frame.winfo_children():
            widget.destroy()
            
        self.result_index = 0
        self.status_lbl.config(text="Шукаю... ⏳")
        self.search_btn.config(state=tk.DISABLED)
        
        check_white = self.var_strict_white.get()
        exact_match = self.var_exact_match.get()
        
        threading.Thread(target=self._search_thread, args=(raw_query, check_white, exact_match), daemon=True).start()

    def _search_thread(self, query, check_white, exact_match):
        search_query = f'"{query}"' if exact_match else query
        valid = 0
        
        try:
            with DDGS() as ddgs:
                results = list(ddgs.images(search_query, max_results=200))

            for res in results:
                if valid >= 50: 
                    break
                    
                url = res.get("image", "")
                if not url: continue
                if any(bad in url.lower() for bad in self.bad_domains): continue

                try:
                    resp = requests.get(url, timeout=5, headers={'User-Agent': 'Mozilla/5.0'})
                    if resp.status_code != 200: continue
                    
                    img = Image.open(io.BytesIO(resp.content))
                    img.load()

                    if img.width < 300 or img.height < 300: continue
                    
                    img_white_bg = process_image_bg(img)
                    
                    if check_white:
                        if not self._is_white_bg(img_white_bg):
                            continue
                    
                    valid += 1
                    self.after(0, lambda i=img_white_bg, u=url: self._add_result(i, u))
                except Exception:
                    pass
            
            self.after(0, lambda: self.status_lbl.config(text=f"Готово. Знайдено: {valid}"))
        except Exception as e:
            self.after(0, lambda: messagebox.showerror("Помилка", str(e), parent=self))
        finally:
            self.after(0, lambda: self.search_btn.config(state=tk.NORMAL))

    def _is_white_bg(self, img):
        w, h = img.size
        cw, ch = int(w * 0.1), int(h * 0.1)
        corners = [img.crop((0,0,cw,ch)), img.crop((w-cw,0,w,ch)), img.crop((0,h-ch,cw,h)), img.crop((w-cw,h-ch,w,h))]
        
        white = 0
        for c in corners:
            gray = c.convert('L')
            if sum(gray.getdata()) / len(gray.getdata()) > 215:
                white += 1
        return white >= 2

    def _add_result(self, pil_img, url):
        display = pil_img.copy()
        display.thumbnail((220, 220), Image.LANCZOS)
        tk_img = ImageTk.PhotoImage(display)

        frame = tk.Frame(self.scrollable_frame, bg="white", bd=1, relief=tk.SOLID)
        
        row = self.result_index // 3
        col = self.result_index % 3
        frame.grid(row=row, column=col, padx=10, pady=10, sticky="nsew")
        self.scrollable_frame.grid_columnconfigure(col, weight=1)

        lbl = tk.Label(frame, image=tk_img, bg="white")
        lbl.image = tk_img
        lbl.pack(pady=5)

        btn = tk.Button(frame, text="✅ Обрати", bg="#4CAF50", fg="white", font=("Arial", 10, "bold"),
                        command=lambda i=pil_img: self.select_image(i))
        btn.pack(fill=tk.X, padx=5, pady=(0, 5))
        
        self.result_index += 1

    def select_image(self, pil_img):
        temp_filename = f"_temp_{uuid.uuid4().hex[:8]}.jpg"
        temp_path = IMAGES_DIR / temp_filename

        try:
            pil_img.save(str(temp_path), 'JPEG', quality=95)
            
            self.parent_app.current_image_src = str(temp_path)
            self.parent_app.lbl_image.config(text="✅ Обрано з Інтернету (натисніть Зберегти)", foreground='#4CAF50')
            self.destroy()
            
        except Exception as e:
            messagebox.showerror("Помилка збереження", f"Не вдалося зберегти картинку: {e}", parent=self)


# ========== ГОЛОВНА АДМІНКА ==========
class AdminApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Адмін-панель PromoSite")
        self.root.geometry("1100x700")
        self.root.minsize(900, 600)

        self.data = load_data()
        self.editing_id = None
        self.current_image_src = None
        self.search_query = tk.StringVar(value="")

        self._build_ui()
        self._refresh_table()

    def _build_ui(self):
        top = ttk.Frame(self.root, padding=10)
        top.pack(fill='x')

        ttk.Label(top, text="Місяць:").pack(side='left')
        self.month_var = tk.StringVar(value=self.data.get('month', ''))
        ttk.Entry(top, textvariable=self.month_var, width=25).pack(side='left', padx=5)

        ttk.Button(top, text="💾 Зберегти місяць", command=self.save_month).pack(side='left', padx=5)
        ttk.Button(top, text="🚀 Завантажити на сайт (git push)", command=self.push_to_site).pack(side='right')

        ttk.Separator(self.root, orient='horizontal').pack(fill='x')

        main = ttk.Frame(self.root, padding=10)
        main.pack(fill='both', expand=True)

        # === ЛІВА ===
        left = ttk.Frame(main)
        left.pack(side='left', fill='both', expand=True)

        ttk.Label(left, text="📋 Список товарів", font=('', 12, 'bold')).pack(anchor='w')

        search_frame = ttk.Frame(left)
        search_frame.pack(fill='x', pady=(6, 4))
        ttk.Label(search_frame, text="🔍 Пошук:").pack(side='left', padx=(0, 6))
        self.search_entry = ttk.Entry(search_frame, textvariable=self.search_query)
        self.search_entry.pack(side='left', fill='x', expand=True)
        self.search_entry.bind('<KeyRelease>', self._on_search_change)
        ttk.Button(search_frame, text="×", width=3, command=self._clear_search).pack(side='left', padx=(4, 0))

        self.lbl_search_info = ttk.Label(left, text="", foreground='#777')
        self.lbl_search_info.pack(anchor='w', pady=(0, 4))

        cols = ('id', 'name', 'category', 'price', 'visible', 'stock')
        self.tree = ttk.Treeview(left, columns=cols, show='headings', height=25)
        for col, text in zip(cols, ['№', 'Назва', 'Категорія', 'Ціна', 'Показ', 'Наявн.']):
            self.tree.heading(col, text=text)
        
        self.tree.column('id', width=40, anchor='center')
        self.tree.column('name', width=200)
        self.tree.column('category', width=140)
        self.tree.column('price', width=80, anchor='e')
        self.tree.column('visible', width=55, anchor='center')
        self.tree.column('stock', width=60, anchor='center')

        self.tree.pack(fill='both', expand=True, pady=5)
        self.tree.bind('<<TreeviewSelect>>', self.on_select)

        btns = ttk.Frame(left)
        btns.pack(fill='x', pady=5)
        ttk.Button(btns, text="➕ Новий товар", command=self.new_item).pack(side='left', padx=2)
        ttk.Button(btns, text="✏️ Редагувати", command=self.edit_selected).pack(side='left', padx=2)
        # НОВА КНОПКА КОПІЮВАННЯ
        ttk.Button(btns, text="📋 Копіювати", command=self.duplicate_selected).pack(side='left', padx=2)
        ttk.Button(btns, text="🗑 Видалити", command=self.delete_selected).pack(side='left', padx=2)
        ttk.Button(btns, text="👁 Показати/Сховати", command=self.toggle_visibility).pack(side='left', padx=2)
        ttk.Button(btns, text="📦 В наявності/Немає", command=self.toggle_stock).pack(side='left', padx=2)

        # === МАСОВІ ДІЇ ===
        btns2 = ttk.LabelFrame(left, text="Масова дія (для всіх товарів)", padding=6)
        btns2.pack(fill='x', pady=(0, 5))

        ttk.Label(btns2, text="Показ на сайті:").pack(side='left', padx=(0, 6))
        ttk.Button(btns2, text="👁 Деактивувати всі",
                   command=self.deactivate_all_visible).pack(side='left', padx=2)
        ttk.Button(btns2, text="👁 Активувати всі",
                   command=self.activate_all_visible).pack(side='left', padx=2)

        ttk.Separator(btns2, orient='vertical').pack(side='left', fill='y', padx=10)

        ttk.Label(btns2, text="Наявність:").pack(side='left', padx=(0, 6))
        ttk.Button(btns2, text="📦 Всі: немає в наявності",
                   command=self.deactivate_all_stock).pack(side='left', padx=2)
        ttk.Button(btns2, text="📦 Всі: в наявності",
                   command=self.activate_all_stock).pack(side='left', padx=2)

        # === ПРАВА (ФОРМА) ===
        right = ttk.LabelFrame(main, text="Форма товару", padding=10)
        right.pack(side='right', fill='y', padx=(15, 0))
        right.configure(width=380)

        row = 0
        ttk.Label(right, text="Назва *").grid(row=row, column=0, sticky='w', pady=3); row+=1
        self.e_name = ttk.Entry(right, width=35)
        self.e_name.grid(row=row, column=0, pady=3, sticky='we'); row+=1

        ttk.Label(right, text="Виробник").grid(row=row, column=0, sticky='w', pady=3); row+=1
        self.e_manufacturer = ttk.Entry(right, width=35)
        self.e_manufacturer.grid(row=row, column=0, pady=3, sticky='we'); row+=1

        ttk.Label(right, text="Категорія *").grid(row=row, column=0, sticky='w', pady=3); row+=1
        self.cb_category = ttk.Combobox(right, values=CATEGORIES, width=33)
        self.cb_category.grid(row=row, column=0, pady=3, sticky='we'); row+=1

        ttk.Label(right, text="Ціна (грн) *").grid(row=row, column=0, sticky='w', pady=3); row+=1
        self.e_price = ttk.Entry(right, width=35)
        self.e_price.grid(row=row, column=0, pady=3, sticky='we')
        self.e_price.bind('<KeyRelease>', self._update_discount_preview); row+=1

        self.var_discount = tk.BooleanVar(value=False)
        ttk.Checkbutton(right, text="Є акційна ціна (стара ціна)", variable=self.var_discount, command=self._toggle_discount).grid(row=row, column=0, sticky='w', pady=3); row+=1

        self.lbl_old_price = ttk.Label(right, text="Стара ціна (грн)")
        self.lbl_old_price.grid(row=row, column=0, sticky='w', pady=3); row+=1
        self.e_old_price = ttk.Entry(right, width=35, state='disabled')
        self.e_old_price.grid(row=row, column=0, pady=3, sticky='we')
        self.e_old_price.bind('<KeyRelease>', self._update_discount_preview); row+=1

        self.lbl_discount = ttk.Label(right, text="Знижка: —", foreground='#ff0b0b')
        self.lbl_discount.grid(row=row, column=0, sticky='w', pady=3); row+=1

        ttk.Label(right, text="Акція діє до (ДД.ММ.РРРР)").grid(row=row, column=0, sticky='w', pady=3); row+=1
        self.e_valid_until = ttk.Entry(right, width=35)
        self.e_valid_until.grid(row=row, column=0, pady=3, sticky='we'); row+=1

        ttk.Label(right, text="Картинка *").grid(row=row, column=0, sticky='w', pady=3); row+=1
        img_frame = ttk.Frame(right)
        img_frame.grid(row=row, column=0, pady=3, sticky='we')
        
        self.btn_image = ttk.Button(img_frame, text="📷 Вибрати фото", command=self.choose_image)
        self.btn_image.pack(side='left')
        
        self.btn_ai_image = ttk.Button(img_frame, text="🔍 Знайти в Інтернеті", command=self.search_image_online)
        self.btn_ai_image.pack(side='left', padx=5)
        
        row+=1
        self.lbl_image = ttk.Label(right, text="не вибрано", foreground='#777')
        self.lbl_image.grid(row=row, column=0, sticky='w', pady=(0, 5)); row+=1

        self.var_is_action = tk.BooleanVar(value=False)
        ttk.Checkbutton(right, text="Акція", variable=self.var_is_action).grid(row=row, column=0, sticky='w', pady=3); row+=1

        self.var_is_month = tk.BooleanVar(value=False)
        ttk.Checkbutton(right, text="Акція місяця (зверху списку)", variable=self.var_is_month).grid(row=row, column=0, sticky='w', pady=3); row+=1

        self.var_visible = tk.BooleanVar(value=True)
        ttk.Checkbutton(right, text="✅ Показувати на сайті", variable=self.var_visible).grid(row=row, column=0, sticky='w', pady=3); row+=1

        self.var_out_of_stock = tk.BooleanVar(value=False)
        ttk.Checkbutton(right, text="❌ Немає в наявності", variable=self.var_out_of_stock).grid(row=row, column=0, sticky='w', pady=3); row+=1

        self.var_best_price = tk.BooleanVar(value=False)
        ttk.Checkbutton(right, text="⭐ Найспрайс (найкраща ціна)", variable=self.var_best_price).grid(row=row, column=0, sticky='w', pady=3); row+=1

        form_btns = ttk.Frame(right)
        form_btns.grid(row=row, column=0, pady=15, sticky='we')
        self.btn_save = ttk.Button(form_btns, text="💾 Зберегти товар", command=self.save_item)
        self.btn_save.pack(side='left', padx=2)
        ttk.Button(form_btns, text="🔄 Очистити", command=self.clear_form).pack(side='left', padx=2)

        self.search_entry.bind('<Escape>', lambda e: self._clear_search())
        self.root.bind('<Control-f>', lambda e: self.search_entry.focus_set())

    def choose_image(self):
        path = filedialog.askopenfilename(
            title="Виберіть картинку",
            filetypes=[("Зображення", "*.jpg *.jpeg *.png *.webp *.bmp")]
        )
        if path:
            self.current_image_src = path
            self.lbl_image.config(text=Path(path).name, foreground='#555')

    def search_image_online(self):
        product_name = self.e_name.get().strip()
        ImageSearchPopup(self, initial_query=product_name)
        
    def _on_search_change(self, event=None): self._refresh_table()
    def _clear_search(self):
        self.search_query.set("")
        self.search_entry.focus_set()
        self._refresh_table()

    def _filter_items(self, items):
        query = self.search_query.get().strip().lower()
        if not query: return items
        result = []
        for it in items:
            name = (it.get('name') or '').lower()
            category = (it.get('category') or '').lower()
            manufacturer = (it.get('manufacturer') or '').lower()
            if (query in name) or (query in category) or (query in manufacturer):
                result.append(it)
        return result

    def _refresh_table(self):
        for row in self.tree.get_children():
            self.tree.delete(row)

        filtered = self._filter_items(self.data['items'])
        for it in filtered:
            visible = '✅' if it.get('visible', True) else '❌'
            stock = '❌' if it.get('outOfStock', False) else '✅'
            self.tree.insert('', 'end', iid=str(it['id']),
                             values=(it['id'], it['name'], it.get('category', ''),
                                     f"{it['price']} ₴", visible, stock))

        total = len(self.data['items'])
        shown = len(filtered)
        query = self.search_query.get().strip()

        if query:
            self.lbl_search_info.config(text=f"🔍 Знайдено: {shown} із {total}", foreground='#ff0b0b' if shown == 0 else '#555')
        else:
            self.lbl_search_info.config(text=f"Всього товарів: {total}", foreground='#777')

    def on_select(self, event):
        if self.tree.selection(): self.edit_selected()

    def clear_form(self):
        self.editing_id = None
        self.current_image_src = None
        self.e_name.delete(0, 'end')
        self.e_manufacturer.delete(0, 'end')
        self.cb_category.set('')
        self.e_price.delete(0, 'end')
        self.e_old_price.delete(0, 'end')
        self.e_valid_until.delete(0, 'end')
        self.var_discount.set(False)
        self.var_is_action.set(False)
        self.var_is_month.set(False)
        self.var_visible.set(True)
        self.var_out_of_stock.set(False)  
        self.var_best_price.set(False)
        self._toggle_discount()
        self.lbl_image.config(text="не вибрано", foreground='#777')
        self.btn_save.config(text="💾 Зберегти товар")

    def new_item(self): self.clear_form()

    def edit_selected(self):
        sel = self.tree.selection()
        if not sel: return
        item_id = int(sel[0])
        item = next((it for it in self.data['items'] if it['id'] == item_id), None)
        if not item: return

        self.editing_id = item_id
        self.current_image_src = None

        self.e_name.delete(0, 'end'); self.e_name.insert(0, item.get('name', ''))
        self.e_manufacturer.delete(0, 'end'); self.e_manufacturer.insert(0, item.get('manufacturer', ''))
        self.cb_category.set(item.get('category', ''))
        self.e_price.delete(0, 'end'); self.e_price.insert(0, str(item.get('price', '')))

        old_price = item.get('oldPrice')
        self.var_discount.set(bool(old_price))
        self.e_old_price.delete(0, 'end')
        if old_price: self.e_old_price.insert(0, str(old_price))
        self._toggle_discount()
        self._update_discount_preview()

        self.e_valid_until.delete(0, 'end'); self.e_valid_until.insert(0, item.get('validUntil', ''))

        self.var_is_action.set(item.get('isAction', False))
        self.var_is_month.set(item.get('isMonthAction', False))
        self.var_visible.set(item.get('visible', True))
        self.var_out_of_stock.set(item.get('outOfStock', False))
        self.var_best_price.set(item.get('bestPrice', False))

        img_file = Path(item['image']).name
        exists = (IMAGES_DIR / img_file).exists()
        self.lbl_image.config(text=f"{img_file}" + ("" if exists else " (файл відсутній)"),
                              foreground='#555' if exists else '#ff0b0b')
        self.btn_save.config(text="💾 Оновити товар")

    # ---------- НОВА ФУНКЦІЯ КОПІЮВАННЯ ----------
    def duplicate_selected(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo("Інфо", "Виберіть товар для копіювання")
            return

        item_id = int(sel[0])
        item = next((it for it in self.data['items'] if it['id'] == item_id), None)
        if not item:
            return

        # Очищаємо форму (щоб editing_id став None)
        self.clear_form()

        # Заповнюємо поля
        self.e_name.delete(0, 'end'); self.e_name.insert(0, item.get('name', ''))
        self.e_manufacturer.delete(0, 'end'); self.e_manufacturer.insert(0, item.get('manufacturer', ''))
        self.cb_category.set(item.get('category', ''))
        
        self.e_price.delete(0, 'end'); self.e_price.insert(0, str(item.get('price', '')))

        old_price = item.get('oldPrice')
        self.var_discount.set(bool(old_price))
        self.e_old_price.delete(0, 'end')
        if old_price: self.e_old_price.insert(0, str(old_price))
        self._toggle_discount()
        self._update_discount_preview()

        self.e_valid_until.delete(0, 'end'); self.e_valid_until.insert(0, item.get('validUntil', ''))

        self.var_is_action.set(item.get('isAction', False))
        self.var_is_month.set(item.get('isMonthAction', False))
        self.var_visible.set(item.get('visible', True))
        self.var_out_of_stock.set(item.get('outOfStock', False))
        self.var_best_price.set(item.get('bestPrice', False))

        # ВАЖЛИВО: картинку НЕ копіюємо
        self.current_image_src = None
        self.lbl_image.config(text="❗ Виберіть нове фото для копії", foreground='#ff0b0b')
        
        # Змінюємо текст кнопки
        self.btn_save.config(text="💾 Зберегти копію")
        self.e_name.focus_set()

    def _toggle_discount(self):
        if self.var_discount.get():
            self.e_old_price.config(state='normal')
            self.lbl_old_price.config(foreground='#000')
        else:
            self.e_old_price.config(state='disabled')
            self.lbl_old_price.config(foreground='#888')
            self.e_old_price.delete(0, 'end')
        self._update_discount_preview()

    def _update_discount_preview(self, event=None):
        try: price = float(self.e_price.get().replace(',', '.'))
        except ValueError: price = 0
        try: old = float(self.e_old_price.get().replace(',', '.'))
        except ValueError: old = 0
        if old > price > 0:
            percent = round((1 - price / old) * 100)
            self.lbl_discount.config(text=f"Знижка: -{percent}%")
        else:
            self.lbl_discount.config(text="Знижка: —")

    def save_item(self):
        name = self.e_name.get().strip()
        if not name: return messagebox.showerror("Помилка", "Введіть назву товару")

        try:
            price = float(self.e_price.get().replace(',', '.'))
            if price <= 0: raise ValueError
        except ValueError: return messagebox.showerror("Помилка", "Введіть коректну ціну")

        has_discount = self.var_discount.get()
        old_price, badge = None, None
        if has_discount:
            try:
                old_price = float(self.e_old_price.get().replace(',', '.'))
                if old_price <= price: raise ValueError
                badge = f"-{round((1 - price / old_price) * 100)}%"
            except ValueError: return messagebox.showerror("Помилка", "Стара ціна має бути більшою за нову")

        if self.editing_id is None:
            new_id = get_next_id(self.data['items'])
            file_name = f"{new_id}.jpg"
            if not self.current_image_src: return messagebox.showerror("Помилка", "Виберіть картинку для нового товару")
        else:
            item = next((it for it in self.data['items'] if it['id'] == self.editing_id), None)
            if not item: return
            new_id = self.editing_id
            file_name = Path(item['image']).name
            if self.current_image_src: file_name = f"{new_id}.jpg"

        if self.current_image_src:
            try: compress_image(self.current_image_src, IMAGES_DIR / file_name)
            except Exception as e: return messagebox.showerror("Помилка картинки", str(e))
            
            if "_temp_" in str(self.current_image_src):
                try:
                    os.remove(self.current_image_src)
                except:
                    pass

        item_data = {
            "id": new_id, "name": name, "manufacturer": self.e_manufacturer.get().strip(),
            "category": self.cb_category.get().strip(), "price": price,
            "oldPrice": old_price, "badge": badge, "image": f"./images/{file_name}",
            "link": "#", "validUntil": self.e_valid_until.get().strip(),
            "isAction": self.var_is_action.get(), "isMonthAction": self.var_is_month.get(),
            "visible": self.var_visible.get(), "outOfStock": self.var_out_of_stock.get(),
            "bestPrice": self.var_best_price.get()
        }

        if self.editing_id is None:
            self.data['items'].append(item_data)
        else:
            for i, it in enumerate(self.data['items']):
                if it['id'] == self.editing_id:
                    self.data['items'][i] = item_data
                    break

        save_data(self.data)
        self._refresh_table()
        self.clear_form()
        messagebox.showinfo("Готово", f"Товар '{name}' збережено ✅")

    def delete_selected(self):
        sel = self.tree.selection()
        if not sel: return
        item_id = int(sel[0])
        item = next((it for it in self.data['items'] if it['id'] == item_id), None)
        if not item or not messagebox.askyesno("Підтвердження", f"Видалити '{item['name']}'?"): return
        img = BASE_DIR / item['image'].lstrip('./')
        if img.exists(): img.unlink()
        self.data['items'].remove(item)
        renumber_items(self.data['items'])
        save_data(self.data)
        self._refresh_table()
        self.clear_form()

    def toggle_visibility(self):
        sel = self.tree.selection()
        if not sel: return
        item_id = int(sel[0])
        for it in self.data['items']:
            if it['id'] == item_id:
                it['visible'] = not it.get('visible', True)
                break
        save_data(self.data); self._refresh_table(); self.tree.selection_set(str(item_id))

    def toggle_stock(self):
        sel = self.tree.selection()
        if not sel: return
        item_id = int(sel[0])
        for it in self.data['items']:
            if it['id'] == item_id:
                it['outOfStock'] = not it.get('outOfStock', False)
                break
        save_data(self.data); self._refresh_table(); self.tree.selection_set(str(item_id))

    # ---------- МАСОВІ ДІЇ ----------
    def deactivate_all_visible(self):
        if not self.data['items']:
            return messagebox.showinfo("Інфо", "Список товарів порожній")
        if not messagebox.askyesno(
            "Підтвердження",
            "Деактивувати показ на сайті для ВСІХ товарів?\n"
            "Вони всі будуть приховані з сайту."
        ):
            return
        for it in self.data['items']:
            it['visible'] = False
        save_data(self.data)
        self._refresh_table()
        messagebox.showinfo("Готово", "Усі товари приховано з сайту ✅")

    def activate_all_visible(self):
        if not self.data['items']:
            return messagebox.showinfo("Інфо", "Список товарів порожній")
        if not messagebox.askyesno(
            "Підтвердження",
            "Активувати показ на сайті для ВСІХ товарів?\n"
            "Вони всі будуть показані на сайті."
        ):
            return
        for it in self.data['items']:
            it['visible'] = True
        save_data(self.data)
        self._refresh_table()
        messagebox.showinfo("Готово", "Усі товари показано на сайті ✅")

    def deactivate_all_stock(self):
        if not self.data['items']:
            return messagebox.showinfo("Інфо", "Список товарів порожній")
        if not messagebox.askyesno(
            "Підтвердження",
            "Позначити ВСІ товари як «Немає в наявності»?\n"
            "На сайті буде позначка про відсутність."
        ):
            return
        for it in self.data['items']:
            it['outOfStock'] = True
        save_data(self.data)
        self._refresh_table()
        messagebox.showinfo("Готово", "Усі товари позначено як відсутні ✅")

    def activate_all_stock(self):
        if not self.data['items']:
            return messagebox.showinfo("Інфо", "Список товарів порожній")
        if not messagebox.askyesno(
            "Підтвердження",
            "Позначити ВСІ товари як «В наявності»?"
        ):
            return
        for it in self.data['items']:
            it['outOfStock'] = False
        save_data(self.data)
        self._refresh_table()
        messagebox.showinfo("Готово", "Усі товари в наявності ✅")

    def save_month(self):
        self.data['month'] = self.month_var.get().strip()
        save_data(self.data)
        messagebox.showinfo("Готово", "Місяць збережено ✅")

    def push_to_site(self):
        if not messagebox.askyesno("Підтвердження", "Завантажити зміни на GitHub?"): return
        try:
            save_data(self.data)
            subprocess.run(['git', 'add', '.'], cwd=BASE_DIR, check=True)
            msg = f"Оновлено акції {datetime.now().strftime('%Y-%m-%d %H:%M')}"
            subprocess.run(['git', 'commit', '-m', msg], cwd=BASE_DIR, check=True, capture_output=True)
            subprocess.run(['git', 'push'], cwd=BASE_DIR, check=True)
            messagebox.showinfo("Готово", "✅ Завантажено на сайт!")
        except subprocess.CalledProcessError as e:
            messagebox.showerror("Git помилка", e.stderr.decode() if e.stderr else str(e))


if __name__ == '__main__':
    root = tk.Tk()
    app = AdminApp(root)
    root.mainloop()