"""Доска -> визуальный конспект. Настольное приложение (окно).

Только стандартная библиотека Python 3.8+ (tkinter входит в состав).
Запуск:  python doska_app.py
Настройки подключения: файл doska_config.json рядом с программой (см. doska_config.example.json).
"""

import base64, html, json, os, sys, threading, time, urllib.error, urllib.request, webbrowser
import tkinter as tk
from tkinter import filedialog, messagebox, scrolledtext

HERE = os.path.dirname(os.path.abspath(sys.argv[0]))
CFG = {}

PROMPT = """Ты разбираешь запись с рабочей доски. Записи доски передавай точно, ничего в них не выдумывай, язык сохрани.
Верни ТОЛЬКО JSON такого вида:
{"title": "...", "summary": "1-2 предложения",
 "branches": [{"heading": "...", "points": [{"text": "...", "conf": "high", "alt": "", "box": [0, 0, 0, 0]}]}],
 "tasks": [{"text": "...", "conf": "high", "alt": "", "box": [0, 0, 0, 0]}],
 "questions": ["..."]}
conf: high - прочитано чётко, mid - есть сомнения, lo - догадка. Для mid и lo в alt дай другое прочтение.
box: [x, y, w, h] - положение надписи на фото в долях 0..1 от левого верхнего угла (для текста без фото [0,0,0,0]).
3-7 веток."""

MODES = {
    "notes": """
РЕЖИМ «КОНСПЕКТ»: после разбора доски ДОПОЛНИ конспект тем, чего на доске нет, но что нужно для понимания темы.
Всё добавленное клади ТОЛЬКО в поле extra, не смешивай с записями доски:
"extra": [{"about": "точный текст пункта с доски, который это поясняет, или слово тема", "kind": "term", "text": "...", "conf": "high"}]
kind: term - пояснение термина, step - пропущенный шаг, example - пример, question - вопрос для самопроверки. 4-10 дополнений.
conf - насколько ты уверен в самом дополнении (lo - сомневаешься).""",
    "short": """
РЕЖИМ «СОКРАЩЕНИЕ»: сократи запись до самого главного: максимум 3 ветки по 2-3 пункта, суть одним предложением,
не больше 3 задач. Ничего от себя не добавляй, extra верни пустым списком.""",
}


def ask(prompt, image=None):
    """Один запрос к модели; возвращает разобранный JSON."""
    content = [{"type": "text", "text": prompt}]
    if image:
        ext = image.lower().rsplit(".", 1)[-1]
        media = {"png": "image/png", "webp": "image/webp", "gif": "image/gif"}.get(ext, "image/jpeg")
        with open(image, "rb") as f:
            data = base64.b64encode(f.read()).decode()
        content.insert(0, {"type": "image", "source": {"type": "base64", "media_type": media, "data": data}})
    body = json.dumps({"model": CFG["model"], "max_tokens": 4000,
                       "messages": [{"role": "user", "content": content}]}).encode()
    headers = {"content-type": "application/json"}
    headers.update(CFG.get("headers", {}))
    req = urllib.request.Request(CFG["url"], body, headers)
    reply = json.load(urllib.request.urlopen(req, timeout=180))
    text = reply["content"][0]["text"]
    return json.loads(text[text.find("{"): text.rfind("}") + 1])


def report(s):
    """Записывает doska_ID.html: конспект, метки уверенности, подсветка места на фото."""
    d, e = s["data"], html.escape

    def line(x, n=0):
        mark = '<input type="checkbox"> %d. ' % n if n else ""
        alt = "<em>возможно: %s</em>" % e(x["alt"]) if x.get("alt") and x["conf"] != "high" else ""
        return '<div class="p" data-b="%s"><i class="%s"></i><span>%s%s%s</span></div>' % (
            ",".join(map(str, x["box"])), x["conf"], mark, e(x["text"]), alt)

    out = ""
    boxes = {p["text"]: p["box"] for b in d["branches"] for p in b["points"]}
    boxes.update({t["text"]: t["box"] for t in d["tasks"]})
    for b in d["branches"]:
        out += '<div class="b"><h3>%s</h3>%s</div>' % (e(b["heading"]), "".join(line(p) for p in b["points"]))
    if d.get("extra"):
        kinds = {"term": "термин", "step": "шаг", "example": "пример", "question": "проверь себя"}
        rows = "".join('<div class="p" data-b="%s"><i class="%s"></i><span><b class="k">%s</b> %s%s</span></div>' % (
            ",".join(map(str, boxes.get(x.get("about"), [0, 0, 0, 0]))), x.get("conf", "mid"),
            kinds.get(x.get("kind"), x.get("kind", "")), e(x["text"]),
            "<em>к пункту: %s</em>" % e(x["about"]) if x.get("about") not in (None, "", "тема") else "")
            for x in d["extra"])
        out += ('<div class="b x"><h3>💡 Дополнено (этого нет на доске)</h3><p class="m">Добавлено моделью для понимания '
                'темы, может содержать ошибки: сверяйте с источниками.</p>%s</div>' % rows)
    if d["tasks"]:
        out += '<div class="b"><h3>✅ Задачи</h3>%s</div>' % "".join(line(t, i + 1) for i, t in enumerate(d["tasks"]))
    if d["questions"]:
        out += '<div class="b"><h3>❓ Вопросы</h3>%s</div>' % "".join("<div>• %s</div>" % e(q) for q in d["questions"])
    pic = ""
    if s["image"] and os.path.exists(s["image"]):
        with open(s["image"], "rb") as f:
            b64 = base64.b64encode(f.read()).decode()
        pic = ('<div class="pic"><div id="im"><img src="data:image;base64,%s"><div id="h"></div></div>'
               '<p>Нажмите на пункт: место на фото подсветится</p></div>' % b64)
    page = """<!DOCTYPE html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>%s</title>
<style>body{font:16px/1.5 system-ui,sans-serif;max-width:1100px;margin:auto;padding:16px;background:#faf8f4}
.hub{background:#2f5d50;color:#fff;border-radius:14px;padding:12px 16px;margin-bottom:12px}.hub h1{margin:0;font-size:1.3rem}
.b{background:#fff;border:1px solid #e4dfd4;border-radius:14px;padding:12px 14px;margin-bottom:12px}h3{margin:0 0 6px}.x{border-left:5px solid #7a5bc0;background:#f3eefb}.k{font-size:.75rem;text-transform:uppercase;color:#7a5bc0}.m{color:#6f6a60;font-size:.85rem;margin:0 0 6px}
.p{display:flex;gap:8px;padding:4px 6px;border-radius:8px;cursor:pointer}.p:hover{background:#fbefd9}em{display:block;font-size:.85rem;color:#c4506b}
i{flex:none;width:11px;height:11px;border-radius:50%%;margin-top:7px}.high{background:#2f7d5b}.mid{background:#c98a1b}.lo{background:#c4506b}
#im{position:relative}#im img{width:100%%;display:block;border-radius:10px}
#h{position:absolute;display:none;border:3px solid #c98a1b;background:rgba(201,138,27,.25)}
@media(min-width:800px){.cols{display:grid;grid-template-columns:5fr 6fr;gap:18px}.pic{position:sticky;top:8px;align-self:start}}</style>
<div class="hub"><h1>%s</h1><p>%s</p></div><div class="cols">%s<div>%s</div></div>
<script>var im=document.getElementById('im'),h=document.getElementById('h');
document.querySelectorAll('[data-b]').forEach(function(e){e.onclick=function(){var b=e.dataset.b.split(',').map(Number);
if(im&&b[2]>0){h.style.cssText='display:block;left:'+b[0]*100+'%%;top:'+b[1]*100+'%%;width:'+b[2]*100+'%%;height:'+b[3]*100+'%%';im.scrollIntoView({block:'center',behavior:'smooth'})}}})</script>"""
    path = os.path.join(HERE, "doska_%s.html" % s["id"])
    with open(path, "w", encoding="utf-8") as f:
        f.write(page % (e(d["title"]), e(d["title"]), e(d["summary"]), pic, out))
    return path


def analyze(photo_path, text, mode):
    """Полный цикл: запрос -> данные -> HTML-отчёт. Возвращает (данные, путь к отчёту)."""
    prompt = PROMPT + MODES[mode] + ("\n\nТекст записей:\n" + text if text else "")
    data = ask(prompt, photo_path or None)
    path = report({"id": str(int(time.time() * 1000)), "image": photo_path or "", "data": data})
    return data, path


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Доска → визуальный конспект")
        self.geometry("640x560")
        self.photo = ""
        self.mode = tk.StringVar(value="notes")
        pad = {"padx": 12, "pady": 6}

        top = tk.Frame(self); top.pack(fill="x", **pad)
        tk.Button(top, text="📷 Выбрать фото…", command=self.pick).pack(side="left")
        self.photo_lbl = tk.Label(top, text="фото не выбрано", anchor="w", fg="#6f6a60")
        self.photo_lbl.pack(side="left", padx=10)
        tk.Button(top, text="✕", command=self.clear_photo, width=2).pack(side="right")

        tk.Label(self, text="Или вставьте текст записей:", anchor="w").pack(fill="x", padx=12)
        self.text = scrolledtext.ScrolledText(self, height=10, wrap="word")
        self.text.pack(fill="both", expand=True, **pad)

        modes = tk.Frame(self); modes.pack(fill="x", **pad)
        tk.Radiobutton(modes, text="Конспект (записи + дополнения)", variable=self.mode, value="notes").pack(side="left")
        tk.Radiobutton(modes, text="Сокращение (только главное)", variable=self.mode, value="short").pack(side="left", padx=12)

        self.btn = tk.Button(self, text="Разобрать", command=self.run, bg="#2f5d50", fg="white", pady=6)
        self.btn.pack(fill="x", **pad)
        self.status = tk.Label(self, text="", anchor="w", fg="#6f6a60", wraplength=600, justify="left")
        self.status.pack(fill="x", padx=12, pady=(0, 10))

    def pick(self):
        p = filedialog.askopenfilename(filetypes=[("Изображения", "*.jpg *.jpeg *.png *.webp *.gif")])
        if p:
            self.photo = p
            self.photo_lbl.config(text=os.path.basename(p))

    def clear_photo(self):
        self.photo = ""
        self.photo_lbl.config(text="фото не выбрано")

    def run(self):
        text = self.text.get("1.0", "end").strip()
        if not self.photo and not text:
            return messagebox.showinfo("Доска", "Выберите фото или вставьте текст.")
        if not CFG:
            return messagebox.showerror("Доска", "Не найден doska_config.json рядом с программой.\n"
                                                 "Скопируйте doska_config.example.json и впишите ключ.")
        self.btn.config(state="disabled", text="Разбираю…")
        self.status.config(text="Запрос отправлен, это может занять до минуты…", fg="#6f6a60")
        threading.Thread(target=self.work, args=(self.photo, text, self.mode.get()), daemon=True).start()

    def work(self, photo, text, mode):
        try:
            data, path = analyze(photo, text, mode)
            self.after(0, self.done, "Готово: %s\n%s" % (data.get("title", ""), path), path)
        except urllib.error.HTTPError as err:
            self.after(0, self.fail, "Ошибка API %s: %s" % (err.code, err.read().decode()[:300]))
        except Exception as err:
            self.after(0, self.fail, "Ошибка: %s" % err)

    def done(self, msg, path):
        self.btn.config(state="normal", text="Разобрать")
        self.status.config(text=msg, fg="#2f7d5b")
        webbrowser.open("file://" + path.replace("\\", "/") if os.name == "nt" else "file://" + path)

    def fail(self, msg):
        self.btn.config(state="normal", text="Разобрать")
        self.status.config(text=msg, fg="#c4506b")


if __name__ == "__main__":
    cfg_path = os.path.join(HERE, "doska_config.json")
    if os.path.exists(cfg_path):
        with open(cfg_path, encoding="utf-8") as f:
            CFG.update(json.load(f))
    App().mainloop()
