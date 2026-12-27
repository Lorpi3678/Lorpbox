"""Controlla i dizionari inglesi: frasi senza traduzione, parti variabili diverse, voci che non servono piu.

Uso: python test/test_lang.py [web|python]      esce con errore se manca qualcosa
"""
import ast
import glob
import html.parser
import json
import os
import re
import sys

APP = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app")
sys.path.insert(0, APP)
sys.stdout.reconfigure(encoding="utf-8")
import english
import lang

STR = r'"(?:[^"\\]|\\.)*"'
bad = 0


def tell(title, rows):
    global bad
    rows = list(dict.fromkeys(rows))
    if rows:
        bad += 1
        print(f"\n{title}: {len(rows)}")
        for r in rows:
            print("  ", r)


def parts(text):
    return sorted(set(re.findall(r"\{(\w+)", text)))


def read(*p):
    with open(os.path.join(APP, *p), encoding="utf-8") as f:
        return f.read()


class Page(html.parser.HTMLParser):
    """Gli stessi testi che say.js traduce in index.html."""
    def __init__(self):
        super().__init__()
        self.texts, self.skip = [], False

    def handle_starttag(self, tag, attrs):
        self.skip = tag in ("script", "style")
        a = dict(attrs)
        self.texts += [a[k] for k in ("title", "placeholder", "aria-label") if a.get(k)]
        if tag == "input" and "type" not in a and a.get("value"):
            self.texts.append(a["value"])

    def handle_data(self, data):
        if data.strip() and not self.skip:
            self.texts.append(data.strip())


def web():
    src = read("web", "english.js")
    pairs = [(json.loads(k), json.loads(v)) for k, v in re.findall(rf"^\s*({STR})\s*:\s*({STR}),?\s*$", src.split("const ENGLISH_GENRES")[0], re.M)]
    words, used = dict(pairs), set()
    tell("web: voci ripetute", [k for k, _ in pairs if sum(k == x for x, _ in pairs) > 1])
    page = Page()
    page.feed(read("web", "index.html"))
    # Sigle, numeri ed esempi uguali nelle due lingue si scrivono lo stesso nel dizionario, cosi si vede che sono stati guardati.
    fixed = {t for t in page.texts if re.search(r"[^\W\d_]{2}", t) and "%" not in t}
    calls = set()
    for f in glob.glob(os.path.join(APP, "web", "*.js")):
        js = read("web", os.path.basename(f))
        if os.path.basename(f) in ("english.js", "say.js"):
            continue
        calls |= {json.loads(k) for k in re.findall(rf"\b(?:say|tell)\(\s*({STR})", js)}
        calls |= {json.loads(k) for two in re.findall(rf"\bmany\([^\"]*?({STR})\s*,\s*({STR})", js) for k in two}
        used |= {json.loads(k) for k in re.findall(STR, js) if "\\u" not in k and "\\x" not in k and "\\d" not in k and _json(k)}
    tell("web: index.html senza traduzione", sorted(fixed - set(words)))
    tell("web: say()/many() senza traduzione", sorted(calls - set(words)))
    tell("web: parti variabili diverse", [k for k, v in words.items() if parts(k) != parts(v)])
    tell("web: voci che non servono piu", sorted(set(words) - used - set(page.texts)))


def _json(k):
    try:
        return json.loads(k) is not None
    except ValueError:
        return False


def shapes(node):
    """Le frasi che un'espressione puo dare; le parti variabili diventano 7."""
    if isinstance(node, ast.Constant):
        return [str(node.value)]
    if isinstance(node, ast.JoinedStr):
        out = [""]
        for v in node.values:
            out = [a + b for a in out for b in shapes(v)]
        return out
    if isinstance(node, ast.FormattedValue):
        return shapes(node.value) if isinstance(node.value, (ast.IfExp, ast.Constant)) else ["7"]
    if isinstance(node, ast.IfExp):
        return shapes(node.body) + shapes(node.orelse)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        return [a + b for a in shapes(node.left) for b in shapes(node.right)]
    if isinstance(node, ast.BoolOp):
        return [x for v in node.values for x in shapes(v)]
    return ["7"]


def python():
    def broken():
        raise OSError
    found = [lang.system(x) for x in (lambda: 0x410, lambda: 0x810, lambda: 0x409, lambda: 0x40C, lambda: 0, broken)]
    tell("python: lingua presa da Windows sbagliata", [] if found == ["it", "it", "en", "en", "it", "it"] else [found])
    lang.use("en")
    lang.missing = set()
    for f in sorted(glob.glob(os.path.join(APP, "*.py"))):
        name = os.path.basename(f)
        if name in ("lang.py", "english.py"):
            continue
        for n in ast.walk(ast.parse(read(name))):
            found = []
            if isinstance(n, ast.Raise) and isinstance(n.exc, ast.Call) and n.exc.args:
                found.append(n.exc.args[0])
            if isinstance(n, ast.Call):
                found += [k.value for k in n.keywords if k.arg in lang.SHOWN]
                if isinstance(n.func, ast.Attribute) and n.args:
                    owner = n.func.value
                    if n.func.attr == "append" and (getattr(owner, "attr", "") or getattr(owner, "id", "")) in lang.SHOWN:
                        found.append(n.args[0])
                    if n.func.attr == "say" and getattr(owner, "id", "") == "lang":
                        found.append(n.args[0])
            if isinstance(n, ast.Dict):
                found += [v for k, v in zip(n.keys, n.values) if isinstance(k, ast.Constant) and k.value in lang.SHOWN]
            if isinstance(n, ast.Assign):
                for t in n.targets:
                    key = getattr(t, "id", None) or (t.slice.value if isinstance(t, ast.Subscript) and isinstance(t.slice, ast.Constant) else None)
                    if key in lang.SHOWN or isinstance(key, str) and key.isupper() and name == "grab.py" and isinstance(n.value, ast.Constant) and " " in str(n.value.value):
                        found.append(n.value)
            for x in found:
                for text in shapes(x):
                    before = set(lang.missing)
                    lang.say(text)
                    for m in lang.missing - before:
                        lang.missing.discard(m)
                        lang.missing.add(f"{name}:{x.lineno}  {m}")
    tell("python: frasi senza traduzione (il 7 sta per una parte variabile)", sorted(lang.missing))
    tell("python: parti variabili diverse", [k for k, v in english.TEXTS.items() if parts(k) != parts(v)])


what = sys.argv[1] if len(sys.argv) > 1 else ""
if what != "python":
    web()
if what != "web":
    python()
print("\nMancano delle traduzioni." if bad else "Dizionari completi.")
sys.exit(1 if bad else 0)
