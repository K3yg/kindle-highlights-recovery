"""Interface strings in English and Portuguese, plus saved user settings.

Use ``t("key", **fmt)`` for the current language. The language starts as the
one saved in the settings file, else the system's, else English.
"""
from __future__ import annotations

import json
import locale
import os
import sys
from pathlib import Path

LANGUAGES = {"en": "English", "pt": "Português"}

STRINGS: dict[str, dict[str, str]] = {
    "en": {
        # window
        "app_title": "Kindle Highlights Recovery",
        "language": "Language",
        "search": "Search books…",
        "col_title": "Book",
        "col_hl": "Highlights",
        "col_status": "Status",
        "select_all": "Select all",
        "select_none": "Clear",
        "export_1": "Export 1 book",
        "export_n": "Export {n} books",
        "export_none": "Export",
        "refresh": "↻ Read again",
        "save_to": "Saving to:",
        "change": "Change…",
        "open_folder": "Open folder",
        "details_show": "Show details ▾",
        "details_hide": "Hide details ▴",
        "src_usb": "Kindle (USB)",
        "src_app": "Kindle app",
        "src_files": "Folder…",
        "help": "Help",
        "hint": "Tick the books you want and click Export, or double-click a book to export just that one.",
        # states
        "waiting": "Plug in your Kindle with a USB cable and unlock it. It's detected automatically.",
        "no_device_support": "Reading the Kindle directly needs libmtp (see README). Install it and "
                             "reopen the app, or copy the files off the Kindle and choose Folder….",
        "app_reading": "Reading highlights from the Kindle app…",
        "app_ready": "{h} books with highlights in the Kindle app, {n} of them downloaded.",
        "app_missing": "The Kindle app for Windows isn't installed. Get it from the Microsoft Store, "
                       "sign in and download your books. See Help.",
        "app_no_db": "The Kindle app has no highlights yet. Sync your Kindle over Wi-Fi, "
                     "then open the app and let it sync.",
        "titles": "Reading book titles ({i} of {n})…",
        "files_waiting": "Choose a folder with files copied from the Kindle.",
        "reading_db": "Reading highlights from the Kindle…",
        "listing": "Looking at the books on the Kindle…",
        "identifying": "Identifying books ({i} of {n})… only slow the first time.",
        "ready": "{n} books on the Kindle, {h} with highlights.",
        "ready_files": "{h} books with highlights in the chosen folder.",
        "exporting": "Exporting {title}…",
        "done": "Done: {ok} of {n} exported.",
        "not_found": "Kindle not found: {err}",
        "error_msg": "Error: {err}",
        # row status
        "st_none": "no highlights",
        "st_drm": "purchased (DRM) 🔒",
        "st_ok": "✓ exported",
        "st_error": "error",
        "st_empty": "no text matched",
        "st_missing": "book file missing",
        "st_working": "exporting…",
        "st_checking": "checking…",
        "st_not_on_kindle": "not on the Kindle",
        "st_not_downloaded": "not downloaded in the app",
        # dialogs & log
        "pick_folder": "Choose the folder with the files copied from the Kindle",
        "pick_db": "Choose the annotation database (ksdk_annotation_v1.db)",
        "no_db_in_folder": "No annotation database (ksdk_annotation_v1.db) in that folder. Choose it now?",
        "nothing_selected": "Tick at least one book first.",
        "log_from_clippings": "Started from the Kindle's own My Clippings.txt.",
        "log_copying": "copying {name} from the Kindle…",
        "log_ok": "✓ {q} highlights · {c} new in My Clippings.txt",
        "log_skipped": "{n} highlight(s) matched no text and were skipped.",
        "log_drm": "This book was bought from the Kindle Store and is DRM-protected; its text can't be decoded.",
        "log_summary": "{ok} of {n} exported → {out}",
    },
    "pt": {
        "app_title": "Recuperar Grifos do Kindle",
        "language": "Idioma",
        "search": "Buscar livros…",
        "col_title": "Livro",
        "col_hl": "Grifos",
        "col_status": "Situação",
        "select_all": "Marcar todos",
        "select_none": "Limpar",
        "export_1": "Exportar 1 livro",
        "export_n": "Exportar {n} livros",
        "export_none": "Exportar",
        "refresh": "↻ Ler de novo",
        "save_to": "Salvando em:",
        "change": "Alterar…",
        "open_folder": "Abrir pasta",
        "details_show": "Mostrar detalhes ▾",
        "details_hide": "Ocultar detalhes ▴",
        "src_usb": "Kindle (USB)",
        "src_app": "App Kindle",
        "src_files": "Pasta…",
        "help": "Ajuda",
        "hint": "Marque os livros e clique em Exportar, ou dê dois cliques num livro para exportar só ele.",
        "waiting": "Conecte o Kindle no cabo USB e desbloqueie a tela. Ele é detectado sozinho.",
        "no_device_support": "Ler o Kindle direto precisa da libmtp (veja o README). Instale e abra "
                             "o app de novo, ou copie os arquivos do Kindle e escolha Pasta….",
        "app_reading": "Lendo os grifos do app Kindle…",
        "app_ready": "{h} livros com grifos no app Kindle, {n} deles baixados.",
        "app_missing": "O app Kindle para Windows não está instalado. Baixe na Microsoft Store, "
                       "entre na sua conta e baixe os livros. Veja a Ajuda.",
        "app_no_db": "O app Kindle ainda não tem grifos. Sincronize o Kindle pelo Wi-Fi, "
                     "depois abra o app e deixe ele sincronizar.",
        "titles": "Lendo os títulos ({i} de {n})…",
        "files_waiting": "Escolha uma pasta com arquivos copiados do Kindle.",
        "reading_db": "Lendo os grifos do Kindle…",
        "listing": "Vendo os livros do Kindle…",
        "identifying": "Identificando livros ({i} de {n})… só demora na primeira vez.",
        "ready": "{n} livros no Kindle, {h} com grifos.",
        "ready_files": "{h} livros com grifos na pasta escolhida.",
        "exporting": "Exportando {title}…",
        "done": "Pronto: {ok} de {n} exportados.",
        "not_found": "Kindle não encontrado: {err}",
        "error_msg": "Erro: {err}",
        "st_none": "sem grifos",
        "st_drm": "comprado (DRM) 🔒",
        "st_ok": "✓ exportado",
        "st_error": "erro",
        "st_empty": "texto não encontrado",
        "st_missing": "arquivo do livro ausente",
        "st_working": "exportando…",
        "st_checking": "verificando…",
        "st_not_on_kindle": "não está no Kindle",
        "st_not_downloaded": "não baixado no app",
        "pick_folder": "Escolha a pasta com os arquivos copiados do Kindle",
        "pick_db": "Escolha o banco de anotações (ksdk_annotation_v1.db)",
        "no_db_in_folder": "Não achei o banco de anotações (ksdk_annotation_v1.db) nessa pasta. Escolher agora?",
        "nothing_selected": "Marque pelo menos um livro antes.",
        "log_from_clippings": "Comecei a partir do My Clippings.txt do próprio Kindle.",
        "log_copying": "copiando {name} do Kindle…",
        "log_ok": "✓ {q} grifos · {c} novos no My Clippings.txt",
        "log_skipped": "{n} grifo(s) não bateram com o texto e foram pulados.",
        "log_drm": "Este livro foi comprado na loja Kindle e tem DRM; o texto não pode ser lido.",
        "log_summary": "{ok} de {n} exportados → {out}",
    },
}

# The Help window: (heading, paragraph) pairs.
HELP: dict[str, list[tuple[str, str]]] = {
    "en": [
        ("How it works",
         "Since a firmware update in mid-2026 (around 5.19), Kindles no longer add new highlights to My Clippings.txt, "
         "but they still save them in a database. This app reads that database, finds each "
         "highlight's text in the book and rebuilds your highlights."),
        ("Kindle (USB)",
         "Plug the Kindle in with a cable and unlock it. It's found by itself. The app reads "
         "system\\ksdk\\.annotations\\…\\ksdk_annotation_v1.db and the books in documents. "
         "If your Kindle doesn't show a system folder, use the Kindle app instead."),
        ("Kindle app (no cable)",
         "1. On the Kindle, turn on Wi-Fi and sync (Settings → Sync Your Kindle).\n"
         "2. Install the Kindle app for Windows from the Microsoft Store and sign in with the "
         "same Amazon account.\n"
         "3. Download the books you highlighted in the app.\n"
         "4. Choose Kindle app here. The highlights and books are read from "
         "%LocalAppData%\\Packages\\AMZNKindle.AmazonKindleReadingApp_…\\LocalState, "
         "with nothing to copy by hand."),
        ("Folder",
         "Files you copied off the Kindle yourself: the ksdk_annotation_v1.db database and "
         "the books. Works on any system."),
        ("Where it saves",
         "In the folder under Saving to: an HTML page, a Markdown file and a JSON file per "
         "book, an index page, and an up-to-date My Clippings.txt. Nothing is sent anywhere."),
        ("Books bought from the Kindle Store",
         "They're DRM-protected, so their text can't be read and they're skipped. Sideloaded "
         "books and documents sent to your Kindle work."),
    ],
    "pt": [
        ("Como funciona",
         "Desde uma atualização de firmware em meados de 2026 (por volta da 5.19), o Kindle não coloca mais os grifos novos no My Clippings.txt, "
         "mas continua salvando num banco de dados. Este app lê esse banco, acha o texto de "
         "cada grifo no livro e monta seus grifos de novo."),
        ("Kindle (USB)",
         "Conecte o Kindle no cabo e desbloqueie a tela. Ele é encontrado sozinho. O app lê "
         "system\\ksdk\\.annotations\\…\\ksdk_annotation_v1.db e os livros em documents. "
         "Se o seu Kindle não mostra a pasta system, use o app Kindle."),
        ("App Kindle (sem cabo)",
         "1. No Kindle, ligue o Wi-Fi e sincronize (Configurações → Sincronizar o Kindle).\n"
         "2. Instale o app Kindle para Windows pela Microsoft Store e entre com a mesma conta "
         "da Amazon.\n"
         "3. Baixe no app os livros que você grifou.\n"
         "4. Escolha App Kindle aqui. Os grifos e os livros são lidos de "
         "%LocalAppData%\\Packages\\AMZNKindle.AmazonKindleReadingApp_…\\LocalState, "
         "sem copiar nada à mão."),
        ("Pasta",
         "Arquivos que você mesmo copiou do Kindle: o banco ksdk_annotation_v1.db e os "
         "livros. Funciona em qualquer sistema."),
        ("Onde salva",
         "Na pasta em Salvando em: uma página HTML, um Markdown e um JSON por livro, uma "
         "página de índice e um My Clippings.txt atualizado. Nada é enviado pra lugar nenhum."),
        ("Livros comprados na loja Kindle",
         "Eles têm DRM, então o texto não pode ser lido e eles são pulados. Livros "
         "carregados por você e documentos enviados pro Kindle funcionam."),
    ],
}

# Strings used inside the exported HTML pages and Markdown.
PAGE: dict[str, dict[str, str]] = {
    "en": {
        "html_lang": "en", "kicker": "Highlights", "title_suffix": "highlights",
        "search": "Search highlights…", "copy_all": "Copy all",
        "copy_all_tip": "Copy every visible highlight, text only", "copy": "Copy",
        "copied": "Copied ✓", "sort_tip": "Toggle reading order / date order",
        "theme_tip": "Toggle dark mode", "reading_order": "Reading order",
        "date_order": "Date order", "no_match": "No highlights match.",
        "footer": "Recovered from a Kindle with kindle-highlights-recovery",
        "of": "of", "one": "highlight", "many": "highlights", "untitled": "Untitled",
        "index_title": "Kindle highlights", "book": "book", "books": "books",
        "note": "Note", "page_abbr": "p.",
    },
    "pt": {
        "html_lang": "pt-BR", "kicker": "Grifos", "title_suffix": "grifos",
        "search": "Buscar nos grifos…", "copy_all": "Copiar tudo",
        "copy_all_tip": "Copiar todos os grifos visíveis, só o texto", "copy": "Copiar",
        "copied": "Copiado ✓", "sort_tip": "Alternar ordem de leitura / por data",
        "theme_tip": "Alternar modo escuro", "reading_order": "Ordem de leitura",
        "date_order": "Ordem por data", "no_match": "Nenhum grifo encontrado.",
        "footer": "Recuperado de um Kindle com kindle-highlights-recovery",
        "of": "de", "one": "grifo", "many": "grifos", "untitled": "Sem título",
        "index_title": "Grifos do Kindle", "book": "livro", "books": "livros",
        "note": "Nota", "page_abbr": "p.",
    },
}


def settings_path() -> Path:
    if sys.platform == "win32" and os.environ.get("APPDATA"):
        base = Path(os.environ["APPDATA"])
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return base / "kindle-highlights-recovery" / "settings.json"


def load_settings() -> dict:
    try:
        data = json.loads(settings_path().read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_settings(**values) -> None:
    data = load_settings()
    data.update(values)
    path = settings_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError:
        pass                                   # settings are a convenience only


def system_language() -> str:
    names = []
    for var in ("LC_ALL", "LC_MESSAGES", "LANG"):
        if os.environ.get(var):
            names.append(os.environ[var])
    try:
        names.append(locale.getlocale()[0] or "")
    except ValueError:
        pass
    if sys.platform == "win32":
        try:
            import ctypes
            lcid = ctypes.windll.kernel32.GetUserDefaultUILanguage()
            if lcid & 0xFF == 0x16:            # LANG_PORTUGUESE
                return "pt"
        except (AttributeError, OSError):
            pass
    for n in names:
        if n.lower().startswith(("pt", "portuguese")):
            return "pt"
    return "en"


def normalize(lang: str | None) -> str:
    lang = (lang or "").lower()[:2]
    return lang if lang in LANGUAGES else "en"


_current = normalize(load_settings().get("lang") or system_language())


def get() -> str:
    return _current


def set_language(lang: str, persist: bool = True) -> None:
    global _current
    _current = normalize(lang)
    if persist:
        save_settings(lang=_current)


def t(key: str, **fmt) -> str:
    text = STRINGS[_current].get(key) or STRINGS["en"][key]
    return text.format(**fmt) if fmt else text


def page_strings(lang: str | None = None) -> dict[str, str]:
    return PAGE[normalize(lang or _current)]


def help_sections() -> list[tuple[str, str]]:
    return HELP[_current]
