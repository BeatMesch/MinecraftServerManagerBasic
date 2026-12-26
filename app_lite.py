"""Minecraft Server — wersja podstawowa: serwer uruchamiany wyłącznie przez tunel bore,
panel modów, nowy serwer, zmiana wersji, szybkie polecenia i przydział RAM 1–5 GB."""
import hashlib
import json
import os
import queue
import re
import shutil
import socket
import struct
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
import zipfile
import tkinter as tk
from tkinter import ttk, messagebox, filedialog

# ───────────────────────── Konfiguracja ─────────────────────────
APP_NAME = "MinecraftServerManagerLite"
APP_DIR = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), APP_NAME)
CONFIG_FILE = os.path.join(APP_DIR, "config.json")
DEFAULT_SERVER_DIR = os.path.join(os.path.expanduser("~"), "MinecraftServer")
UA = "MinecraftServerManager/1.0"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

CONFIG = {}
SERVER_DIR = PROPS_FILE = MODS_DIR = JAR_FILE = BACKUP_DIR = ""
SERVER_KEYS = ("server_dir", "jar_name", "launch_args", "server_type", "mc_version", "java_path", "ram", "setup_done")


def migrate_legacy_config():
    """Pierwsze uruchomienie: przejmuje aktywny serwer ze zwykłej wersji programu (jeśli istnieje)."""
    if os.path.exists(CONFIG_FILE):
        return
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    for name in ("MinecraftServerManager", "MinecraftServerManagerUltra"):
        legacy = os.path.join(base, name, "config.json")
        try:
            with open(legacy, "r", encoding="utf-8") as f:
                old = json.load(f)
        except Exception:
            continue
        src = next((p for p in old.get("servers", []) if p.get("id") == old.get("active_server")), None) or old
        if not src.get("server_dir"):
            continue
        new = {k: src[k] for k in SERVER_KEYS if k in src}
        new["ram"] = min(5, max(1, int(new.get("ram") or 2)))
        new["setup_done"] = True
        try:
            os.makedirs(APP_DIR, exist_ok=True)
            with open(CONFIG_FILE, "w", encoding="utf-8") as f:
                json.dump(new, f, indent=2, ensure_ascii=False)
        except OSError:
            pass
        return


def load_config():
    migrate_legacy_config()
    CONFIG.clear()
    try:
        with open(CONFIG_FILE, "r", encoding="utf-8") as f:
            CONFIG.update(json.load(f))
    except Exception:
        pass


def save_config():
    try:
        os.makedirs(APP_DIR, exist_ok=True)
        with open(CONFIG_FILE, "w", encoding="utf-8") as f:
            json.dump(CONFIG, f, indent=2, ensure_ascii=False)
    except OSError:
        pass


def apply_paths():
    global SERVER_DIR, PROPS_FILE, MODS_DIR, JAR_FILE, BACKUP_DIR
    SERVER_DIR = CONFIG.get("server_dir") or DEFAULT_SERVER_DIR
    PROPS_FILE = os.path.join(SERVER_DIR, "server.properties")
    MODS_DIR = os.path.join(SERVER_DIR, content_dirname())
    JAR_FILE = os.path.join(SERVER_DIR, CONFIG.get("jar_name", "server.jar"))
    BACKUP_DIR = os.path.join(SERVER_DIR, "backups")


def java_exe():
    p = CONFIG.get("java_path")
    return p if p and os.path.exists(p) else "java"


def setup_style(root):
    style = ttk.Style()
    style.theme_use("clam")
    style.configure("Vertical.TScrollbar", background="#26314d", troughcolor=CONSOLE_BG,
                    bordercolor=CONSOLE_BG, arrowcolor=MUTED, lightcolor="#26314d",
                    darkcolor="#26314d", gripcount=0, relief="flat")
    style.map("Vertical.TScrollbar", background=[("active", "#34426a")])

    style.configure("Dark.Treeview", background=INPUT, fieldbackground=INPUT, foreground=TEXT,
                    rowheight=32, borderwidth=0, font=(FONT, 10))
    style.configure("Dark.Treeview.Heading", background=CARD, foreground=MUTED, relief="flat",
                    font=(FONT, 9, "bold"), padding=(8, 8))
    style.map("Dark.Treeview", background=[("selected", "#27346a")], foreground=[("selected", "white")])
    style.map("Dark.Treeview.Heading", background=[("active", CARD_HOVER)])
    style.layout("Dark.Treeview", [("Treeview.treearea", {"sticky": "nswe"})])

    style.configure("Dark.TCombobox", fieldbackground=INPUT, background=BTN_GREY, foreground=TEXT,
                    arrowcolor=TEXT, bordercolor=BORDER, lightcolor=INPUT, darkcolor=INPUT,
                    selectbackground=INPUT, selectforeground=TEXT, padding=6)
    style.map("Dark.TCombobox", fieldbackground=[("readonly", INPUT)], foreground=[("readonly", TEXT)],
              selectbackground=[("readonly", INPUT)], selectforeground=[("readonly", TEXT)])
    style.configure("Wiz.Horizontal.TProgressbar", troughcolor=INPUT, background=ACCENT_2,
                    bordercolor=BORDER, lightcolor=ACCENT_2, darkcolor=ACCENT_2)
    root.option_add("*TCombobox*Listbox.background", INPUT)
    root.option_add("*TCombobox*Listbox.foreground", TEXT)
    root.option_add("*TCombobox*Listbox.selectBackground", ACCENT)
    root.option_add("*TCombobox*Listbox.selectForeground", "white")
    root.option_add("*TCombobox*Listbox.font", (FONT, 10))


def switch_row(parent, text, desc="", initial=False, on_change=None):
    row = tk.Frame(parent, bg=CARD)
    sw = ToggleSwitch(row, parent_bg=CARD, off_color="#3a4666")
    sw.set(initial)

    def toggle():
        sw.set(not sw.value)
        if on_change:
            on_change(sw.value)

    sw.command = toggle
    sw.pack(side="left")
    tx = tk.Frame(row, bg=CARD)
    tx.pack(side="left", padx=14)
    tk.Label(tx, text=text, font=(FONT, 10, "bold"), bg=CARD, fg=TEXT).pack(anchor="w")
    if desc:
        tk.Label(tx, text=desc, font=(FONT, 9), bg=CARD, fg=MUTED, wraplength=480, justify="left").pack(anchor="w")
    return row, sw




MOJANG_MANIFEST = "https://piston-meta.mojang.com/mc/game/version_manifest_v2.json"


FABRIC_META = "https://meta.fabricmc.net/v2/versions"


SERVER_TYPES = {
    "vanilla": {"title": "Vanilla", "icon": "🟩", "kind": "none", "loaders": [],
                "label": "Vanilla (bez modów i pluginów)",
                "desc": "Czysta gra. Najprostszy i najstabilniejszy.", "note": ""},
    "paper": {"title": "Paper", "icon": "📄", "kind": "plugins", "loaders": ["paper", "spigot", "bukkit"],
              "label": "Paper (pluginy Bukkit/Spigot)",
              "desc": "Szybki serwer na pluginy Bukkit i Spigot. Najpopularniejszy wybór.",
              "note": "Paper obsługuje pluginy Bukkit i Spigot."},
    "spigot": {"title": "Spigot / Bukkit", "icon": "🔧", "kind": "plugins", "loaders": ["spigot", "bukkit"],
               "label": "Spigot / Bukkit (pluginy)",
               "desc": "Klasyczny serwer pluginów Bukkit. Budowany lokalnie.",
               "note": "Spigot jest budowany lokalnie narzędziem BuildTools — instalacja potrwa od kilku do "
                       "kilkunastu minut."},
    "purpur": {"title": "Purpur", "icon": "🟪", "kind": "plugins",
               "loaders": ["purpur", "paper", "spigot", "bukkit"],
               "label": "Purpur (pluginy Bukkit/Spigot/Paper)",
               "desc": "Fork Papera z dodatkowymi opcjami rozgrywki.",
               "note": "Purpur obsługuje pluginy Bukkit, Spigot i Paper."},
    "fabric": {"title": "Fabric", "icon": "🧩", "kind": "mods", "loaders": ["fabric"],
               "label": "Fabric (mody)", "desc": "Lekki loader modów (Sodium, Lithium…).",
               "note": "Gracze muszą mieć Fabric Loader i te same mody co serwer."},
    "quilt": {"title": "Quilt", "icon": "🧶", "kind": "mods", "loaders": ["quilt", "fabric"],
              "label": "Quilt (mody Quilt i Fabric)", "desc": "Loader zgodny z większością modów Fabric.",
              "note": "Quilt uruchamia mody Quilt oraz większość modów Fabric."},
    "forge": {"title": "Forge", "icon": "⚒", "kind": "mods", "loaders": ["forge"],
              "label": "Forge (mody)", "desc": "Klasyczny loader dużych modów i modpacków.",
              "note": "Forge jest dostępny od wersji 1.13. Instalacja trwa kilka minut."},
    "neoforge": {"title": "NeoForge", "icon": "🦊", "kind": "mods", "loaders": ["neoforge"],
                 "label": "NeoForge (mody)", "desc": "Nowoczesny następca Forge dla nowszych wersji.",
                 "note": "Instalacja trwa kilka minut. Gracze potrzebują NeoForge w tej samej wersji."},
}


TYPE_ORDER = ["vanilla", "paper", "spigot", "purpur", "fabric", "quilt", "forge", "neoforge"]


def server_type():
    t = CONFIG.get("server_type") or "vanilla"
    return t if t in SERVER_TYPES else "vanilla"


def type_info(typ=None):
    return SERVER_TYPES[typ if typ in SERVER_TYPES else server_type()]


def content_kind(typ=None):
    return type_info(typ)["kind"]


def content_dirname(typ=None):
    return "plugins" if content_kind(typ) == "plugins" else "mods"


def content_title(typ=None):
    return "Pluginy" if content_kind(typ) == "plugins" else "Mody"


def props_decode(s):
    return re.sub(r"\\u([0-9a-fA-F]{4})", lambda m: chr(int(m.group(1), 16)), s)


def props_encode(s):
    return "".join(c if ord(c) < 128 else "\\u%04x" % ord(c) for c in s)


def http_json(url, timeout=20):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def download_file(url, dest, progress=None):
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    part = dest + ".part"
    with urllib.request.urlopen(req, timeout=30) as r, open(part, "wb") as f:
        total = int(r.headers.get("Content-Length") or 0)
        done = 0
        while True:
            chunk = r.read(1 << 16)
            if not chunk:
                break
            f.write(chunk)
            done += len(chunk)
            if progress:
                progress(done, total)
    os.replace(part, dest)


def find_system_java():
    exe = shutil.which("java")
    if not exe:
        return None
    try:
        out = subprocess.run([exe, "-version"], capture_output=True, text=True, timeout=15,
                             creationflags=NO_WINDOW)
        text = (out.stderr or "") + (out.stdout or "")
        m = re.search(r'version "(\d+)(?:\.(\d+))?', text)
        major = int(m.group(1))
        if major == 1 and m.group(2):
            major = int(m.group(2))
        return exe, major
    except Exception:
        return None


def find_java_exe(base):
    for folder, _, files in os.walk(base):
        if "java.exe" in files and os.path.basename(folder) == "bin":
            return os.path.join(folder, "java.exe")
    return None


def ensure_java(required, progress, log):
    """Zwraca ścieżkę do Javy w wymaganej wersji (systemowej albo pobranej automatycznie)."""
    sysj = find_system_java()
    if sysj and (sysj[1] == required or (required >= 17 and sysj[1] >= required)):
        log(f"Znaleziono Javę {sysj[1]} w systemie — użyję jej.")
        return sysj[0]

    jdir = os.path.join(APP_DIR, "java", str(required))
    exe = find_java_exe(jdir) if os.path.isdir(jdir) else None
    if exe:
        log(f"Używam wcześniej pobranej Javy {required}.")
        return exe

    if not sys.platform.startswith("win"):
        raise RuntimeError(f"Zainstaluj Javę {required} (np. z adoptium.net) i uruchom kreator ponownie.")

    log(f"Pobieram Javę {required} (Eclipse Temurin) — to jednorazowe, bez instalatora…")
    zpath = os.path.join(APP_DIR, "java", f"jre{required}.zip")
    base = f"https://api.adoptium.net/v3/binary/latest/{required}/ga/windows/x64/%s/hotspot/normal/eclipse"
    try:
        download_file(base % "jre", zpath, progress)
    except urllib.error.HTTPError:
        download_file(base % "jdk", zpath, progress)
    log("Rozpakowuję Javę…")
    with zipfile.ZipFile(zpath) as z:
        z.extractall(jdir)
    try:
        os.remove(zpath)
    except OSError:
        pass
    exe = find_java_exe(jdir)
    if not exe:
        raise RuntimeError("Nie udało się przygotować Javy (brak java.exe po rozpakowaniu).")
    return exe


BUILDTOOLS_URL = "https://hub.spigotmc.org/jenkins/job/BuildTools/lastSuccessfulBuild/artifact/target/BuildTools.jar"


PAPER_API = "https://fill.papermc.io/v3"


PURPUR_API = "https://api.purpurmc.org/v2/purpur"


QUILT_META = "https://meta.quiltmc.org/v3/versions"


QUILT_MAVEN = "https://maven.quiltmc.org/repository/release/org/quiltmc/quilt-installer"


FORGE_PROMOS = "https://files.minecraftforge.net/net/minecraftforge/forge/promotions_slim.json"


FORGE_MAVEN = "https://maven.minecraftforge.net/net/minecraftforge/forge"


NEOFORGE_MAVEN = "https://maven.neoforged.net/releases/net/neoforged/neoforge"


NEOFORGE_VERSIONS = "https://maven.neoforged.net/api/maven/versions/releases/net/neoforged/neoforge"


def http_text(url, timeout=20):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


def build_version_labels(items, snaps, current=None):
    """items: [(id, stabilna)] od najnowszej. Zwraca [(etykieta, id)]."""
    first_stable = next((v for v, st in items if st), None)
    out = []
    for vid, stable in items:
        if not stable and not snaps:
            continue
        label = (vid + ("   ★ najnowsza" if vid == first_stable else "") + ("" if stable else "   (snapshot)")
                 + ("   ✔ obecna" if vid == current else ""))
        out.append((label, vid))
    return out


def fetch_version_lists():
    """Spis wersji Minecrafta (Mojang) — baza dla wszystkich typów serwera."""
    manifest = http_json(MOJANG_MANIFEST)
    allv = manifest["versions"]
    cutoff = next((v["releaseTime"] for v in allv if v["id"] == "1.2.5"), "2012-03-29T00:00:00+00:00")
    vanilla = [v for v in allv if v["type"] in ("release", "snapshot") and v["releaseTime"] >= cutoff]
    return {"latest": manifest["latest"], "vanilla": vanilla,
            "order": {v["id"]: i for i, v in enumerate(allv)},
            "rtime": {v["id"]: v["releaseTime"] for v in allv}}


def _sort_mc(versions, data):
    order = data["order"]
    return sorted(set(versions), key=lambda v: order.get(v, 10 ** 6))


def neoforge_mc_version(nf):
    """21.1.172 -> 1.21.1,  21.0.5 -> 1.21,  20.4.x -> 1.20.4 (nowy schemat 26.x -> 26.x)."""
    m = re.match(r"(\d+)\.(\d+)", nf)
    if not m:
        return None
    a, b = int(m.group(1)), int(m.group(2))
    if a >= 26:
        return f"{a}.{b}"
    return f"1.{a}" if b == 0 else f"1.{a}.{b}"


def _vt(s):
    return tuple(int(x) for x in re.findall(r"\d+", s.split("-")[0]))


def neoforge_pick(mc, versions):
    cands = [v for v in versions if neoforge_mc_version(v) == mc]
    pool = [v for v in cands if "-" not in v] or cands
    return max(pool, key=_vt) if pool else None


def fetch_type_versions(typ, data):
    """Zwraca [(wersja, stabilna)] od najnowszej dla wybranego typu serwera."""
    rel = {v["id"] for v in data["vanilla"] if v["type"] == "release"}
    rtime = data["rtime"]
    if typ == "vanilla":
        return [(v["id"], v["type"] == "release") for v in data["vanilla"]]
    if typ == "spigot":
        cut = rtime.get("1.8", "2014-09-02T00:00:00+00:00")
        return [(v["id"], True) for v in data["vanilla"] if v["type"] == "release" and v["releaseTime"] >= cut]
    if typ in ("fabric", "quilt"):
        try:
            raw = http_json(f"{FABRIC_META}/game" if typ == "fabric" else f"{QUILT_META}/game")
            return [(g["version"], bool(g.get("stable"))) for g in raw]
        except Exception:
            if typ == "fabric":
                raise
            cut = rtime.get("1.14", "2019-04-23T00:00:00+00:00")
            return [(v["id"], True) for v in data["vanilla"] if v["type"] == "release" and v["releaseTime"] >= cut]
    if typ == "paper":
        d = http_json(f"{PAPER_API}/projects/paper")
        vs = d.get("versions", {})
        flat = [v for g in vs.values() for v in g] if isinstance(vs, dict) else list(vs)
        return [(v, v in rel) for v in _sort_mc(flat, data)]
    if typ == "purpur":
        vs = http_json(PURPUR_API).get("versions", [])
        return [(v, v in rel) for v in _sort_mc(vs, data)]
    if typ == "forge":
        promos = http_json(FORGE_PROMOS, timeout=30).get("promos", {})
        cut = rtime.get("1.13", "2018-07-18T00:00:00+00:00")
        mcs = [v for v in {k.rsplit("-", 1)[0] for k in promos} if rtime.get(v, "") >= cut]
        return [(v, v in rel) for v in _sort_mc(mcs, data)]
    if typ == "neoforge":
        vs = http_json(NEOFORGE_VERSIONS, timeout=30).get("versions", [])
        mcs = [v for v in ({neoforge_mc_version(x) for x in vs} - {None}) if v in data["order"]]
        return [(v, v in rel) for v in _sort_mc(mcs, data)]
    return []


def _check_hash(path, expected, algo):
    if not expected:
        return
    h = hashlib.new(algo)
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    if h.hexdigest().lower() != expected.lower():
        os.remove(path)
        raise RuntimeError("Pobrany plik jest uszkodzony (zła suma kontrolna). Spróbuj ponownie.")


def _run_logged(cmd, cwd, log, report=None, est_lines=300):
    proc = subprocess.Popen(cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                            errors="replace", bufsize=1, creationflags=NO_WINDOW)
    n, tail = 0, []
    for line in proc.stdout:
        line = line.rstrip()
        if not line:
            continue
        n += 1
        tail = (tail + [line])[-12:]
        log(line[:220])
        if report:
            report(n / (n + est_lines))
    rc = proc.wait()
    if rc != 0:
        raise RuntimeError("Instalator zakończył się błędem (kod %s):\n%s" % (rc, "\n".join(tail[-6:])))


def _inst_vanilla(ctx):
    folder, version, info, dl, log = ctx["folder"], ctx["version"], ctx["info"], ctx["dl"], ctx["log"]
    srv = info.get("downloads", {}).get("server") if info else None
    if not srv:
        raise RuntimeError("Ta wersja Minecrafta nie ma oficjalnego pliku serwera. Wybierz inną wersję.")
    log("Pobieram oficjalny serwer Minecraft od Mojang…")
    path = os.path.join(folder, "server.jar")
    download_file(srv["url"], path, dl(0.5, 0.95, "Pobieranie serwera"))
    _check_hash(path, srv.get("sha1"), "sha1")
    return "server.jar", None


def _inst_fabric(ctx):
    folder, version, dl, log = ctx["folder"], ctx["version"], ctx["dl"], ctx["log"]
    loaders = http_json(f"{FABRIC_META}/loader")
    loader = next((l["version"] for l in loaders if l.get("stable")), loaders[0]["version"])
    installers = http_json(f"{FABRIC_META}/installer")
    inst = next((i["version"] for i in installers if i.get("stable")), installers[0]["version"])
    url = f"{FABRIC_META}/loader/{urllib.parse.quote(version)}/{loader}/{inst}/server/jar"
    log(f"Pobieram launcher Fabric (loader {loader})…")
    download_file(url, os.path.join(folder, "fabric-server.jar"), dl(0.5, 0.95, "Pobieranie Fabric"))
    return "fabric-server.jar", None


def _inst_paper(ctx):
    folder, version, dl, log = ctx["folder"], ctx["version"], ctx["dl"], ctx["log"]
    builds = http_json(f"{PAPER_API}/projects/paper/versions/{urllib.parse.quote(version)}/builds")
    if not builds:
        raise RuntimeError(f"Paper nie ma jeszcze wydania dla Minecrafta {version}. Wybierz inną wersję.")
    b = next((x for x in builds if str(x.get("channel", "")).upper() == "STABLE"), builds[0])
    dls = b.get("downloads", {})
    d = dls.get("server:default") or (next(iter(dls.values())) if dls else None)
    if not d or not d.get("url"):
        raise RuntimeError("Nie znaleziono pliku do pobrania dla tego wydania Papera.")
    log(f"Pobieram Paper (build {b.get('id', '?')}, {str(b.get('channel', '')).lower()})…")
    path = os.path.join(folder, "paper-server.jar")
    download_file(d["url"], path, dl(0.5, 0.95, "Pobieranie Papera"))
    _check_hash(path, (d.get("checksums") or {}).get("sha256"), "sha256")
    return "paper-server.jar", None


def _inst_purpur(ctx):
    folder, version, dl, log = ctx["folder"], ctx["version"], ctx["dl"], ctx["log"]
    v = urllib.parse.quote(version)
    http_json(f"{PURPUR_API}/{v}")  # sprawdza, czy wersja istnieje
    log("Pobieram najnowszy build Purpur…")
    download_file(f"{PURPUR_API}/{v}/latest/download", os.path.join(folder, "purpur-server.jar"),
                  dl(0.5, 0.95, "Pobieranie Purpur"))
    return "purpur-server.jar", None


def _inst_spigot(ctx):
    folder, version, java, dl, report, log = (ctx["folder"], ctx["version"], ctx["java"], ctx["dl"],
                                              ctx["report"], ctx["log"])
    bt_dir = os.path.join(APP_DIR, "buildtools")
    os.makedirs(bt_dir, exist_ok=True)
    bt = os.path.join(bt_dir, "BuildTools.jar")
    log("Pobieram BuildTools (narzędzie do budowy Spigota)…")
    download_file(BUILDTOOLS_URL, bt, dl(0.45, 0.5, "Pobieranie BuildTools"))
    log("Buduję Spigot lokalnie — to potrwa od kilku do kilkunastu minut. Nie zamykaj programu.")
    _run_logged([java, "-jar", "BuildTools.jar", "--rev", version, "--output-dir", folder], bt_dir, log,
                lambda f: report(0.5 + 0.45 * f, "Budowanie Spigota (BuildTools)… to potrwa kilka minut"),
                est_lines=900)
    built = os.path.join(folder, f"spigot-{version}.jar")
    if not os.path.exists(built):
        found = [f for f in os.listdir(folder) if f.lower().startswith("spigot-") and f.lower().endswith(".jar")]
        if not found:
            raise RuntimeError("BuildTools zakończył pracę, ale nie utworzył pliku spigot-*.jar.")
        built = os.path.join(folder, found[0])
    target = os.path.join(folder, "spigot-server.jar")
    if os.path.exists(target):
        os.remove(target)
    os.replace(built, target)
    return "spigot-server.jar", None


def _inst_quilt(ctx):
    folder, version, java, dl, report, log = (ctx["folder"], ctx["version"], ctx["java"], ctx["dl"],
                                              ctx["report"], ctx["log"])
    meta = http_text(f"{QUILT_MAVEN}/maven-metadata.xml")
    m = re.search(r"<release>([^<]+)</release>", meta) or re.search(r"<latest>([^<]+)</latest>", meta)
    if not m:
        raise RuntimeError("Nie udało się ustalić wersji instalatora Quilt.")
    iv = m.group(1)
    inst = os.path.join(folder, "quilt-installer.jar")
    log(f"Pobieram instalator Quilt {iv}…")
    download_file(f"{QUILT_MAVEN}/{iv}/quilt-installer-{iv}.jar", inst, dl(0.45, 0.5, "Pobieranie instalatora Quilt"))
    log("Instaluję serwer Quilt (pobiera też pliki Minecrafta)…")
    _run_logged([java, "-jar", "quilt-installer.jar", "install", "server", version, "--download-server",
                 "--install-dir=" + folder], folder, log,
                lambda f: report(0.5 + 0.45 * f, "Instalacja Quilt…"), est_lines=120)
    try:
        os.remove(inst)
    except OSError:
        pass
    if not os.path.exists(os.path.join(folder, "quilt-server-launch.jar")):
        raise RuntimeError("Instalator Quilt nie utworzył pliku quilt-server-launch.jar.")
    return "quilt-server-launch.jar", None


def _find_args_file(folder, vendor):
    base = os.path.join(folder, "libraries", *vendor.split("/"))
    name = "win_args.txt" if sys.platform.startswith("win") else "unix_args.txt"
    if os.path.isdir(base):
        for ver in sorted(os.listdir(base), reverse=True):
            p = os.path.join(base, ver, name)
            if os.path.exists(p):
                return p
    return None


def _finish_forge_like(folder, vendor, log):
    args = _find_args_file(folder, vendor)
    if args:
        rel = os.path.relpath(args, folder).replace("\\", "/")
        launch = (["@user_jvm_args.txt"] if os.path.exists(os.path.join(folder, "user_jvm_args.txt")) else []) + ["@" + rel]
        return rel, launch
    jars = [f for f in os.listdir(folder) if f.lower().startswith("forge-") and f.lower().endswith(".jar")
            and "installer" not in f.lower()]
    if jars:
        return jars[0], None
    raise RuntimeError("Instalator zakończył pracę, ale nie utworzył plików startowych serwera.")


def _inst_forge(ctx):
    folder, version, java, dl, report, log = (ctx["folder"], ctx["version"], ctx["java"], ctx["dl"],
                                              ctx["report"], ctx["log"])
    promos = http_json(FORGE_PROMOS, timeout=30).get("promos", {})
    fv = promos.get(f"{version}-recommended") or promos.get(f"{version}-latest")
    if not fv:
        raise RuntimeError(f"Forge nie ma jeszcze wydania dla Minecrafta {version}. Wybierz inną wersję.")
    full = f"{version}-{fv}"
    inst = os.path.join(folder, "forge-installer.jar")
    log(f"Pobieram instalator Forge {full}…")
    download_file(f"{FORGE_MAVEN}/{full}/forge-{full}-installer.jar", inst, dl(0.45, 0.5, "Pobieranie instalatora Forge"))
    log("Instaluję serwer Forge (pobiera Minecrafta i biblioteki — kilka minut)…")
    _run_logged([java, "-jar", "forge-installer.jar", "--installServer"], folder, log,
                lambda f: report(0.5 + 0.45 * f, "Instalacja Forge…"), est_lines=400)
    for junk in ("forge-installer.jar", "forge-installer.jar.log"):
        try:
            os.remove(os.path.join(folder, junk))
        except OSError:
            pass
    return _finish_forge_like(folder, "net/minecraftforge/forge", log)


def _inst_neoforge(ctx):
    folder, version, java, dl, report, log = (ctx["folder"], ctx["version"], ctx["java"], ctx["dl"],
                                              ctx["report"], ctx["log"])
    vs = http_json(NEOFORGE_VERSIONS, timeout=30).get("versions", [])
    nv = neoforge_pick(version, vs)
    if not nv:
        raise RuntimeError(f"NeoForge nie ma jeszcze wydania dla Minecrafta {version}. Wybierz inną wersję.")
    inst = os.path.join(folder, "neoforge-installer.jar")
    log(f"Pobieram instalator NeoForge {nv}…")
    download_file(f"{NEOFORGE_MAVEN}/{nv}/neoforge-{nv}-installer.jar", inst,
                  dl(0.45, 0.5, "Pobieranie instalatora NeoForge"))
    log("Instaluję serwer NeoForge (pobiera Minecrafta i biblioteki — kilka minut)…")
    _run_logged([java, "-jar", "neoforge-installer.jar", "--installServer"], folder, log,
                lambda f: report(0.5 + 0.45 * f, "Instalacja NeoForge…"), est_lines=400)
    for junk in ("neoforge-installer.jar", "neoforge-installer.jar.log"):
        try:
            os.remove(os.path.join(folder, junk))
        except OSError:
            pass
    return _finish_forge_like(folder, "net/neoforged/neoforge", log)


INSTALLERS = {"vanilla": _inst_vanilla, "fabric": _inst_fabric, "paper": _inst_paper, "purpur": _inst_purpur,
              "spigot": _inst_spigot, "quilt": _inst_quilt, "forge": _inst_forge, "neoforge": _inst_neoforge}


def install_server(cfg, report, log):
    """Instalacja w wątku tła. cfg: folder, type, version, motd, max_players, gamemode,
    difficulty, online_mode, ram. report(frac, tekst), log(tekst). Zwraca słownik do CONFIG."""
    folder, typ, version = cfg["folder"], cfg["type"], cfg["version"]
    tinfo = SERVER_TYPES[typ]
    os.makedirs(folder, exist_ok=True)
    os.makedirs(os.path.join(folder, "backups"), exist_ok=True)
    if tinfo["kind"] != "none":
        os.makedirs(os.path.join(folder, content_dirname(typ)), exist_ok=True)

    def dl(lo, hi, what):
        def cb(done, total):
            frac = (done / total) if total else 0.0
            txt = (f"{what}: {done / 1048576:.1f} / {total / 1048576:.1f} MB" if total
                   else f"{what}: {done / 1048576:.1f} MB")
            report(lo + (hi - lo) * frac, txt)
        return cb

    log(f"Wybrana wersja: Minecraft {version} ({tinfo['title']})")
    report(0.02, "Pobieranie informacji o wersji…")
    manifest = http_json(MOJANG_MANIFEST)
    entry = next((v for v in manifest["versions"] if v["id"] == version), None)
    info = http_json(entry["url"]) if entry else {}
    required = int(info.get("javaVersion", {}).get("majorVersion", 8)) if info else 8
    if typ in ("fabric", "quilt"):
        required = max(required, 17)
    log(f"Ta wersja wymaga Javy {required}.")

    report(0.05, f"Przygotowywanie Javy {required}…")
    java = ensure_java(required, dl(0.05, 0.45, f"Pobieranie Javy {required}"), log)

    ctx = {"folder": folder, "version": version, "info": info, "java": java, "dl": dl,
           "report": report, "log": log}
    jar_name, launch = INSTALLERS[typ](ctx)

    report(0.96, "Instaluję miniupnpc (otwieranie portów)…")
    try:
        ensure_miniupnpc(log)
    except Exception as e:
        log(f"Nie udało się zainstalować miniupnpc: {e}")

    report(0.97, "Zapisywanie ustawień serwera…")
    with open(os.path.join(folder, "eula.txt"), "w", encoding="utf-8") as f:
        f.write("# Zaakceptowano w kreatorze (https://aka.ms/MinecraftEULA)\neula=true\n")
    props = {
        "motd": props_encode(cfg["motd"].replace("\n", " ")),
        "max-players": str(cfg["max_players"]),
        "gamemode": cfg["gamemode"],
        "difficulty": cfg["difficulty"],
        "online-mode": "true" if cfg["online_mode"] else "false",
        "server-port": "25565",
        "white-list": "false",
        "enable-command-block": "false",
    }
    with open(os.path.join(folder, "server.properties"), "w", encoding="utf-8") as f:
        f.write("#Minecraft server properties\n" + "\n".join(f"{k}={v}" for k, v in props.items()) + "\n")

    report(1.0, "Gotowe!")
    log("Instalacja zakończona.")
    return {"server_dir": folder, "jar_name": jar_name, "launch_args": launch, "server_type": typ,
            "mc_version": version, "java_path": java, "ram": cfg["ram"], "setup_done": True}


def folder_size(path):
    total = 0
    for d, _, files in os.walk(path):
        for f in files:
            try:
                total += os.path.getsize(os.path.join(d, f))
            except OSError:
                pass
    return total


def read_properties_file(path):
    props = {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    props[k.strip()] = v.strip()
    except OSError:
        pass
    return props


def version_key(v):
    m = re.fullmatch(r"(\d+)\.(\d+)(?:\.(\d+))?", v or "")
    return tuple(int(x or 0) for x in m.groups()) if m else None


def detect_mc_version(server_dir):
    """Odczytuje wersję Minecrafta z logu serwera (dla serwerów zainstalowanych wcześniej)."""
    try:
        with open(os.path.join(server_dir, "logs", "latest.log"), encoding="utf-8", errors="replace") as f:
            for _ in range(400):
                line = f.readline()
                if not line:
                    break
                m = (re.search(r"Starting minecraft server version (\S+)", line)
                     or re.search(r"Loading Minecraft (\S+) with Fabric Loader", line))
                if m:
                    return m.group(1)
    except OSError:
        pass
    return None


def rmtree_retry(path, tries=3):
    import stat

    def onerr(func, p, exc):
        try:
            os.chmod(p, stat.S_IWRITE)
            func(p)
        except Exception:
            pass

    for _ in range(tries):
        if not os.path.exists(path):
            return True
        shutil.rmtree(path, onerror=onerr)
        if not os.path.exists(path):
            return True
        time.sleep(1)
    return not os.path.exists(path)


def zip_folder(src, zip_path, base, progress=None):
    files = [os.path.join(d, f) for d, _, fs in os.walk(src) for f in fs if f != "session.lock"]
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
        for i, full in enumerate(files):
            try:
                z.write(full, os.path.relpath(full, base))
            except OSError:
                continue
            if progress and i % 25 == 0:
                progress(i / max(1, len(files)))
    if progress:
        progress(1.0)


def switch_server_version(cfg, report, log):
    """Zmiana wersji w wątku tła: buduje NOWY serwer obok starego, przenosi świat/ustawienia,
    a po sukcesie usuwa stary. cfg: type, version, keep_world, ram. Zwraca słownik do CONFIG."""
    old = os.path.normpath(CONFIG.get("server_dir") or DEFAULT_SERVER_DIR)
    if not os.path.isdir(old):
        raise RuntimeError(f"Nie znaleziono folderu serwera: {old}")
    new = old + "__nowy"
    ts = time.strftime("%Y%m%d_%H%M%S")
    props = read_properties_file(os.path.join(old, "server.properties"))
    world = props.get("level-name", "world")
    world_dir = os.path.join(old, world)

    if cfg["keep_world"] and os.path.isdir(world_dir):
        report(0.02, "Tworzenie kopii zapasowej świata…")
        os.makedirs(os.path.join(old, "backups"), exist_ok=True)
        bpath = os.path.join(old, "backups", f"{world}_przed_zmiana_wersji_{ts}.zip")
        zip_folder(world_dir, bpath, old, lambda f: report(0.02 + 0.08 * f, "Tworzenie kopii zapasowej świata…"))
        log(f"Zapisano kopię zapasową świata: {os.path.basename(bpath)}")

    if os.path.exists(new):
        rmtree_retry(new)
    max_players = props.get("max-players", "10")
    inst_cfg = {
        "folder": new, "type": cfg["type"], "version": cfg["version"],
        "motd": props_decode(props.get("motd", "Mój serwer Minecraft")),
        "max_players": int(max_players) if max_players.isdigit() else 10,
        "gamemode": props.get("gamemode", "survival"),
        "difficulty": props.get("difficulty", "normal"),
        "online_mode": props.get("online-mode", "true") == "true",
        "ram": cfg["ram"],
    }
    try:
        res = install_server(inst_cfg, lambda f, m: report(0.10 + 0.70 * f, m), log)
    except Exception:
        rmtree_retry(new)
        raise

    report(0.82, "Przenoszenie świata i ustawień…")

    def move(name, dst_name=None):
        src = os.path.join(old, name)
        if not os.path.exists(src):
            return False
        dst = os.path.join(new, dst_name or name)
        if os.path.isdir(dst):
            rmtree_retry(dst)
        elif os.path.exists(dst):
            os.remove(dst)
        shutil.move(src, dst)
        return True

    content_src = content_dst = None
    try:
        for name in ("server.properties", "ops.json", "whitelist.json", "banned-players.json",
                     "banned-ips.json", "usercache.json", "backups"):
            move(name)
        if cfg["keep_world"] and move(world):
            log(f"Przeniesiono świat „{world}”.")
        if cfg["keep_world"]:
            for extra in ("world_nether", "world_the_end"):
                if move(extra):
                    log(f"Przeniesiono folder „{extra}”.")
        old_dir_name = os.path.basename(MODS_DIR)
        old_content = os.path.join(old, old_dir_name)
        new_kind = SERVER_TYPES.get(cfg["type"], {}).get("kind")
        if os.path.isdir(old_content) and any(f.lower().endswith((".jar", ".jar.disabled"))
                                              for f in os.listdir(old_content)):
            if content_kind() == "plugins" and new_kind == "plugins":
                move(old_dir_name, "plugins")
                log("Pluginy zostały przeniesione do nowego serwera.")
                content_src = content_dst = os.path.join(new, "plugins")
            else:
                move(old_dir_name, f"{old_dir_name}_poprzednie")
                log(f"Stare dodatki przeniesiono do folderu „{old_dir_name}_poprzednie” "
                    "(nowy rodzaj serwera ich nie wczyta).")
                if new_kind in ("mods", "plugins"):
                    content_src = os.path.join(new, f"{old_dir_name}_poprzednie")
                    content_dst = os.path.join(new, content_dirname(cfg["type"]))
    except Exception as e:
        raise RuntimeError(f"Nie udało się przenieść plików ze starego serwera ({e}). "
                           f"Stary serwer pozostał w: {old}, a nowy w: {new}.")

    report(0.92, "Usuwanie starego serwera…")
    final_dir = old
    if rmtree_retry(old):
        try:
            os.rename(new, old)
        except OSError:
            final_dir = new
            log(f"Nie udało się zmienić nazwy folderu — nowy serwer jest w: {new}")
    else:
        stale = f"{old}__stary_{ts}"
        try:
            os.rename(old, stale)
            os.rename(new, old)
            log(f"Nie udało się całkowicie usunąć starego serwera (pliki w użyciu). Usuń ręcznie folder: {stale}")
        except OSError:
            final_dir = new
            log(f"Stary serwer nie został w pełni usunięty. Nowy serwer jest w: {new}")

    res["server_dir"] = final_dir
    report(1.0, "Gotowe!")
    return res


def _safe_to_wipe(path):
    """Czy folder wygląda na serwer Minecraft i da się go bezpiecznie usunąć w całości."""
    p = os.path.normpath(path or "")
    if not p or not os.path.isdir(p):
        return False
    parts = [x for x in re.split(r"[\\/]+", p) if x and not x.endswith(":")]
    if len(parts) < 2 or p.lower() == os.path.normpath(os.path.expanduser("~")).lower():
        return False
    try:
        names = {n.lower() for n in os.listdir(p)}
    except OSError:
        return False
    return bool({"server.properties", "eula.txt", "world", "mods", "plugins"} & names
                or any(n.endswith(".jar") for n in names))


def create_new_server(cfg, old_dir, report, log):
    """Tworzy zupełnie nowy serwer, a po UDANEJ instalacji całkowicie usuwa stary."""
    final = os.path.normpath(cfg["folder"])
    old = os.path.normpath(old_dir) if old_dir else None
    ts = time.strftime("%Y%m%d_%H%M%S")
    tmp = final + "__nowy"
    if os.path.exists(tmp):
        rmtree_retry(tmp)
    try:
        res = install_server(dict(cfg, folder=tmp), lambda f, m: report(0.9 * f, m), log)
    except Exception:
        rmtree_retry(tmp)  # stary serwer zostaje nietknięty
        raise

    report(0.92, "Usuwanie starego serwera…")
    final_dir = final
    if old and os.path.isdir(old):
        if not _safe_to_wipe(old):
            log(f"Uwaga: folder „{old}” nie wygląda na serwer Minecraft — nie usuwam go automatycznie.")
        elif rmtree_retry(old):
            log("Stary serwer został całkowicie usunięty.")
        else:
            stale = f"{old}__stary_{ts}"
            try:
                os.rename(old, stale)
                log(f"Nie udało się usunąć wszystkiego (pliki w użyciu). Usuń ręcznie folder: {stale}")
            except OSError:
                final_dir = tmp
                log(f"Stary serwer nie został w pełni usunięty. Nowy serwer jest w: {tmp}")
    if final_dir == final:
        try:
            if os.path.isdir(final) and not os.listdir(final):
                os.rmdir(final)
            os.rename(tmp, final)
        except OSError:
            final_dir = tmp
            log(f"Nowy serwer został w folderze: {tmp}")
    res["server_dir"] = final_dir
    report(1.0, "Gotowe!")
    return res


class WipeConfirmDialog:
    """Potwierdzenie na środku aplikacji: nowy serwer + całkowite usunięcie starego (wymaga wpisania słowa)."""

    def __init__(self, app, on_confirm):
        self.app, self.on_confirm = app, on_confirm
        self.back = tk.Frame(app.root, bg="#04060d")
        self.back.place(x=0, y=0, relwidth=1, relheight=1)
        self.back.lift()
        card = tk.Frame(self.back, bg=CARD, highlightthickness=2, highlightbackground=RED)
        card.place(relx=0.5, rely=0.5, anchor="center", width=740)
        inner = tk.Frame(card, bg=CARD)
        inner.pack(fill="both", expand=True, padx=28, pady=24)
        tk.Label(inner, text="🗑  Utworzyć nowy serwer i całkowicie usunąć obecny?", font=(FONT, 15, "bold"),
                 bg=CARD, fg=TEXT, wraplength=680, justify="left").pack(anchor="w")
        tk.Label(inner, text=f"Folder obecnego serwera:\n{SERVER_DIR}", font=("Consolas", 10), bg=CARD, fg=AMBER,
                 justify="left", wraplength=680).pack(anchor="w", pady=(10, 2))
        self.size_lbl = tk.Label(inner, text="Liczę rozmiar do usunięcia…", font=(FONT, 9), bg=CARD, fg=MUTED)
        self.size_lbl.pack(anchor="w")
        tk.Label(inner, text="Zostaną bezpowrotnie usunięte: świat gry, mody i pluginy, konfiguracje, whitelista, "
                             "OP, bany oraz backupy znajdujące się w folderze serwera.\n\n"
                             "Nowy serwer powstaje najpierw — stary jest usuwany dopiero po udanej instalacji, więc "
                             "przy błędzie nic nie stracisz. Kopie backupów w „dodatkowym folderze” poza serwerem "
                             "nie są ruszane.", font=(FONT, 10), bg=CARD, fg=TEXT, wraplength=680,
                 justify="left").pack(anchor="w", pady=(12, 14))
        tk.Label(inner, text="Aby potwierdzić, wpisz słowo  USUŃ:", font=(FONT, 10, "bold"), bg=CARD,
                 fg="#f87171").pack(anchor="w")
        self.var = tk.StringVar(value="")
        w, e = make_entry(inner, 18)
        e.config(textvariable=self.var)
        w.pack(anchor="w", pady=(6, 0))
        row = tk.Frame(inner, bg=CARD)
        row.pack(fill="x", pady=(18, 0))
        self.btn_go = RoundedButton(row, "🗑  Utwórz nowy serwer i usuń stary", self.go, bg=RED, width=340, height=46,
                                    parent_bg=CARD, disabled=True)
        self.btn_go.pack(side="left")
        RoundedButton(row, "Anuluj", self.close, bg=BTN_GREY, width=130, height=46,
                      parent_bg=CARD).pack(side="left", padx=12)
        self.var.trace_add("write", lambda *a: self.btn_go.set_enabled(self.var.get().strip().lower() in ("usuń", "usun")))

        def work():
            size = folder_size(SERVER_DIR) if os.path.isdir(SERVER_DIR) else 0
            app.msg_queue.put(("call", lambda: self._set_size(size)))

        threading.Thread(target=work, daemon=True).start()

    def _set_size(self, size):
        try:
            self.size_lbl.config(text=f"Do usunięcia: {fmt_size(size)}")
        except tk.TclError:
            pass

    def go(self):
        if self.var.get().strip().lower() not in ("usuń", "usun"):
            return
        self.close()
        self.on_confirm()

    def close(self):
        try:
            self.back.destroy()
        except tk.TclError:
            pass


ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b\][^\x07]*\x07")


BORE_RELEASES = "https://api.github.com/repos/ekzhang/bore/releases/latest"


BORE_LISTEN_RE = re.compile(r"listening at ([\w\.\-]+:\d{2,5})")


def bore_default_exe():
    return os.path.join(APP_DIR, "bore", "bore.exe" if sys.platform.startswith("win") else "bore")


def bore_exe_path():
    p = CONFIG.get("bore_exe")
    if p and os.path.exists(p):
        return p
    if os.path.exists(bore_default_exe()):
        return bore_default_exe()
    return shutil.which("bore")


def bore_pick_asset(assets):
    cands = [a for a in assets if re.search(r"windows.*\.zip$", (a.get("name") or "").lower())]
    for a in cands:
        if re.search(r"x86_64|amd64", a["name"].lower()):
            return a
    return cands[0] if cands else None


def bore_install(progress=None):
    """Pobiera bore (mały, darmowy tunel TCP bez konta). Zwraca ścieżkę bore.exe."""
    if not sys.platform.startswith("win"):
        raise RuntimeError("Automatyczna instalacja działa w Windows. Zainstaluj bore (github.com/ekzhang/bore) "
                           "i wskaż plik przyciskiem „Wskaż plik…”.")
    urls = []
    try:
        asset = bore_pick_asset(http_json(BORE_RELEASES, timeout=20).get("assets", []))
        if asset:
            urls.append(asset["browser_download_url"])
    except Exception:
        pass
    urls += [f"https://github.com/ekzhang/bore/releases/download/v{v}/bore-v{v}-x86_64-pc-windows-msvc.zip"
             for v in ("0.5.3", "0.5.2", "0.5.1")]
    tmp = os.path.join(APP_DIR, "bore", "bore.zip")
    last = None
    for url in urls:
        try:
            download_file(url, tmp, progress)
            break
        except Exception as e:
            last = e
    else:
        raise RuntimeError(f"Nie udało się pobrać bore: {last}")
    dest = bore_default_exe()
    with zipfile.ZipFile(tmp) as z:
        member = next((n for n in z.namelist() if n.lower().endswith("bore.exe")), None)
        if not member:
            raise RuntimeError("W pobranym archiwum nie ma pliku bore.exe.")
        with z.open(member) as src_f, open(dest, "wb") as out:
            shutil.copyfileobj(src_f, out)
    try:
        os.remove(tmp)
    except OSError:
        pass
    CONFIG["bore_exe"] = dest
    save_config()
    return dest


class BoreAgent:
    """Tunel TCP przez publiczny przekaźnik bore.pub: bez konta i bez przeglądarki, adres pojawia się sam."""

    def __init__(self):
        self.proc = None
        self.address = None
        self.lines = []

    def running(self):
        return self.proc is not None and self.proc.poll() is None

    def start(self, port):
        if self.running():
            return
        exe = bore_exe_path()
        if not exe:
            raise RuntimeError("bore nie jest zainstalowany.")
        self.address, self.lines = None, []
        self.proc = subprocess.Popen([exe, "local", str(port), "--to", "bore.pub"], cwd=os.path.dirname(exe),
                                     stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                     text=True, errors="replace", bufsize=1, creationflags=NO_WINDOW)
        threading.Thread(target=self._reader, args=(self.proc,), daemon=True).start()

    def _reader(self, proc):
        for raw in proc.stdout:
            line = ANSI_RE.sub("", raw).strip()
            if not line:
                continue
            self.lines.append(line)
            del self.lines[:-100]
            m = BORE_LISTEN_RE.search(line)
            if m and proc is self.proc:
                self.address = m.group(1)
        proc.wait()
        if proc is self.proc:
            self.address = None

    def stop(self):
        p, self.proc = self.proc, None
        self.address = None
        if p is not None and p.poll() is None:
            try:
                p.terminate()
                p.wait(timeout=3)
            except Exception:
                try:
                    p.kill()
                except Exception:
                    pass


BG = "#0b1020"


SIDEBAR = "#0f1629"


CARD = "#151d33"


CARD_HOVER = "#1b2542"


BORDER = "#222d4a"


INPUT = "#0d1428"


TEXT = "#e2e8f0"


MUTED = "#8b97b3"


ACCENT = "#6366f1"


ACCENT_2 = "#38bdf8"


GREEN = "#22c55e"


RED = "#ef4444"


AMBER = "#f59e0b"


VIOLET = "#8b5cf6"


CONSOLE_BG = "#070b17"


BTN_GREY = "#26314d"


FONT = "Segoe UI"


STATUS = {
    "offline": ("●  OFFLINE", "#3b1219", "#f87171"),
    "starting": ("●  STARTOWANIE", "#33260a", "#fbbf24"),
    "online": ("●  ONLINE", "#0f2e1d", "#4ade80"),
    "stopping": ("●  ZATRZYMYWANIE", "#33260a", "#fbbf24"),
}


def mix(color, other="#ffffff", amount=0.15):
    c1 = [int(color[i:i + 2], 16) for i in (1, 3, 5)]
    c2 = [int(other[i:i + 2], 16) for i in (1, 3, 5)]
    res = [int(a + (b - a) * amount) for a, b in zip(c1, c2)]
    return "#%02x%02x%02x" % tuple(res)


def round_rect(canvas, x1, y1, x2, y2, r, **kw):
    pts = [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r, x2, y2,
           x2 - r, y2, x1 + r, y2, x1, y2, x1, y2 - r, x1, y1 + r, x1, y1]
    return canvas.create_polygon(pts, smooth=True, **kw)


def fmt_size(n):
    if n >= 1024 ** 3:
        return f"{n / 1024 ** 3:.2f} GB"
    if n >= 1024 ** 2:
        return f"{n / 1024 ** 2:.1f} MB"
    return f"{n / 1024:.0f} KB"


def make_entry(parent, width=24):
    wrap = tk.Frame(parent, bg=INPUT, highlightthickness=1, highlightbackground=BORDER,
                    highlightcolor=ACCENT_2)
    entry = tk.Entry(wrap, width=width, font=(FONT, 10), bg=INPUT, fg=TEXT,
                     insertbackground="white", relief="flat", bd=0)
    entry.pack(fill="x", padx=10, pady=8)
    return wrap, entry


class RoundedButton(tk.Canvas):
    """Zaokrąglony przycisk z efektem hover."""

    def __init__(self, parent, text, command=None, bg=ACCENT, fg="white",
                 width=140, height=38, radius=10, font=(FONT, 10, "bold"),
                 parent_bg=None, disabled=False):
        parent_bg = parent_bg or parent.cget("bg")
        super().__init__(parent, width=width, height=height, bg=parent_bg,
                         highlightthickness=0, bd=0)
        self.command = command
        self.base = bg
        self.fg = fg
        self.w, self.h, self.r = width, height, radius
        self.enabled = not disabled
        self.shape = round_rect(self, 1, 1, width - 1, height - 1, radius, fill=bg, outline="")
        self.label = self.create_text(width / 2, height / 2, text=text, fill=fg, font=font)
        self.bind("<Enter>", lambda e: self._paint(mix(self.base, "#ffffff", 0.15)))
        self.bind("<Leave>", lambda e: self._paint(self.base))
        self.bind("<ButtonPress-1>", lambda e: self._paint(mix(self.base, "#000000", 0.2)))
        self.bind("<ButtonRelease-1>", self._release)
        self._apply_state()

    def _paint(self, color):
        if self.enabled:
            self.itemconfig(self.shape, fill=color)

    def _release(self, event):
        if not self.enabled:
            return
        inside = 0 <= event.x <= self.w and 0 <= event.y <= self.h
        self._paint(mix(self.base, "#ffffff", 0.15) if inside else self.base)
        if inside and self.command:
            self.command()

    def _apply_state(self):
        if self.enabled:
            self.itemconfig(self.shape, fill=self.base)
            self.itemconfig(self.label, fill=self.fg)
            self.config(cursor="hand2")
        else:
            self.itemconfig(self.shape, fill="#1d2640")
            self.itemconfig(self.label, fill="#5b6785")
            self.config(cursor="arrow")

    def set_enabled(self, flag):
        self.enabled = flag
        self._apply_state()

    def set_text(self, text):
        self.itemconfig(self.label, text=text)


class ToggleSwitch(tk.Canvas):
    """Przełącznik w stylu iOS."""

    def __init__(self, parent, command=None, parent_bg=None, off_color="#f97316"):
        parent_bg = parent_bg or parent.cget("bg")
        super().__init__(parent, width=60, height=30, bg=parent_bg, highlightthickness=0, bd=0, cursor="hand2")
        self.command = command
        self.off_color = off_color
        self.value = False
        self.enabled = True
        self.bind("<Button-1>", self._click)
        self.draw()

    def draw(self):
        self.delete("all")
        if not self.enabled:
            track = "#1d2640"
        else:
            track = GREEN if self.value else self.off_color
        round_rect(self, 2, 3, 58, 27, 12, fill=track, outline="")
        x = 40 if self.value else 20
        self.create_oval(x - 10, 5, x + 10, 25, fill="white", outline="")

    def _click(self, _):
        if self.enabled and self.command:
            self.command()

    def set(self, value, enabled=True):
        self.value = bool(value)
        self.enabled = enabled
        self.draw()


class Stepper(tk.Frame):
    """Kontrolka  −  wartość  +  podpięta pod StringVar/IntVar."""

    def __init__(self, parent, var, lo, hi, step=1, suffix="", parent_bg=CARD):
        super().__init__(parent, bg=parent_bg)
        self.var, self.lo, self.hi, self.step = var, lo, hi, step
        RoundedButton(self, "−", lambda: self.bump(-1), bg=BTN_GREY, width=32, height=32, radius=8,
                      font=(FONT, 12, "bold"), parent_bg=parent_bg).pack(side="left")
        tk.Label(self, textvariable=var, bg=INPUT, fg=TEXT, width=5,
                 font=("Consolas", 11, "bold"), pady=5).pack(side="left", padx=4)
        RoundedButton(self, "+", lambda: self.bump(1), bg=BTN_GREY, width=32, height=32, radius=8,
                      font=(FONT, 12, "bold"), parent_bg=parent_bg).pack(side="left")
        if suffix:
            tk.Label(self, text=suffix, bg=parent_bg, fg=MUTED, font=(FONT, 9, "bold")).pack(side="left", padx=(8, 0))

    def bump(self, direction):
        try:
            val = int(self.var.get())
        except ValueError:
            val = self.lo
        self.var.set(str(max(self.lo, min(self.hi, val + direction * self.step))))


class Card(tk.Frame):
    def __init__(self, parent, **kw):
        super().__init__(parent, bg=CARD, highlightthickness=1,
                         highlightbackground=BORDER, highlightcolor=BORDER, **kw)


class ScrollFrame(tk.Frame):
    """Przewijana ramka (kółko myszy działa tylko nad aktywną stroną)."""

    def __init__(self, parent, bg=BG):
        super().__init__(parent, bg=bg)
        self.canvas = tk.Canvas(self, bg=bg, highlightthickness=0, bd=0)
        sb = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.inner = tk.Frame(self.canvas, bg=bg)
        self.win = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.inner.bind("<Configure>", lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(self.win, width=e.width))
        self.canvas.bind_all("<MouseWheel>", self._on_wheel, add="+")

    def _on_wheel(self, e):
        try:
            w = self.winfo_containing(e.x_root, e.y_root)
        except (tk.TclError, KeyError):
            return
        while w is not None:
            if w is self:
                if self.inner.winfo_reqheight() > self.canvas.winfo_height():
                    self.canvas.yview_scroll(int(-e.delta / 120), "units")
                return
            w = w.master


class SetupWizard:
    STEPS = ["Witaj", "Folder serwera", "Wersja Minecrafta", "Ustawienia", "Instalacja"]

    def __init__(self, root, on_done, new_server=False, old_dir=None, on_cancel=None, add_mode=False):
        self.root = root
        self.on_done = on_done
        self.new_server = new_server
        self.add_mode = add_mode
        self.has_cancel = new_server or add_mode
        self.old_dir = old_dir
        self.on_cancel = on_cancel
        self.q = queue.Queue()
        self.alive = True
        self.step = 0
        self.installing = False
        self.versions = None
        self.versions_loading = False
        self.versions_error = None
        self.version_map = {}
        self.type_versions = {}
        self._fetching = set()
        self.type_cards = {}
        self.online_mode = True
        self.eula = False
        self.snap_switch = None
        self.cmb_version = None
        self.version_status = None

        self.rec_ram = 2

        self.v_folder = tk.StringVar(value=CONFIG.get("server_dir") or DEFAULT_SERVER_DIR)
        self.v_type = tk.StringVar(value="vanilla")
        self.v_version = tk.StringVar()
        self.v_motd = tk.StringVar(value="Mój serwer Minecraft")
        self.v_max = tk.StringVar(value="10")
        self.v_gm = tk.StringVar(value="survival")
        self.v_diff = tk.StringVar(value="normal")
        self.v_ram = tk.StringVar(value="2")

        setup_style(self.root)
        ttk.Style().configure("Wiz.Horizontal.TProgressbar", troughcolor=INPUT, background=ACCENT_2,
                              bordercolor=BORDER, lightcolor=ACCENT_2, darkcolor=ACCENT_2)
        self.build_frame()
        self.show_step(0)
        self.root.after(100, self.poll)

    # ── szkielet okna ──
    def build_frame(self):
        sidebar = tk.Frame(self.root, bg=SIDEBAR, width=250)
        sidebar.pack(side="left", fill="y")
        sidebar.pack_propagate(False)
        logo = tk.Frame(sidebar, bg=SIDEBAR)
        logo.pack(fill="x", padx=20, pady=(26, 22))
        tk.Label(logo, text="⚡", font=(FONT, 22), bg=SIDEBAR, fg=ACCENT_2).pack(side="left")
        names = tk.Frame(logo, bg=SIDEBAR)
        names.pack(side="left", padx=10)
        tk.Label(names, text="Minecraft", font=(FONT, 13, "bold"), bg=SIDEBAR, fg=TEXT).pack(anchor="w")
        tk.Label(names, text="Kreator serwera", font=(FONT, 9), bg=SIDEBAR, fg=MUTED).pack(anchor="w")
        tk.Frame(sidebar, bg=BORDER, height=1).pack(fill="x", padx=20, pady=(0, 14))

        self.step_labels = []
        for i, name in enumerate(self.STEPS):
            lbl = tk.Label(sidebar, text=f"  {i + 1}   {name}", font=(FONT, 10, "bold"), bg=SIDEBAR,
                           fg=MUTED, anchor="w", padx=14, pady=11)
            lbl.pack(fill="x", padx=12, pady=1)
            self.step_labels.append(lbl)

        right = tk.Frame(self.root, bg=BG)
        right.pack(side="left", fill="both", expand=True)
        self.title_lbl = tk.Label(right, text="", font=(FONT, 20, "bold"), bg=BG, fg=TEXT)
        self.title_lbl.pack(anchor="w", padx=36, pady=(30, 2))
        self.sub_lbl = tk.Label(right, text="", font=(FONT, 10), bg=BG, fg=MUTED)
        self.sub_lbl.pack(anchor="w", padx=36)
        self.body = tk.Frame(right, bg=BG)
        self.body.pack(fill="both", expand=True, padx=36, pady=16)
        nav = tk.Frame(right, bg=BG)
        nav.pack(fill="x", padx=36, pady=(0, 28))
        self.btn_back = RoundedButton(nav, "←  Wstecz", self.go_back, bg=BTN_GREY, width=130, height=42, parent_bg=BG)
        self.btn_back.pack(side="left")
        if self.has_cancel:
            self.btn_cancel = RoundedButton(nav, "✖  Anuluj", self.cancel, bg="#7f1d1d", width=110, height=42,
                                            parent_bg=BG)
            self.btn_cancel.pack(side="left", padx=(10, 0))
        self.btn_next = RoundedButton(nav, "Dalej  →", self.go_next, bg=ACCENT, width=190, height=42, parent_bg=BG)
        self.btn_next.pack(side="right")

    def show_step(self, i):
        self.step = i
        for j, lbl in enumerate(self.step_labels):
            name = self.STEPS[j]
            if j < i:
                lbl.config(text=f"  ✔   {name}", fg="#4ade80", bg=SIDEBAR)
            elif j == i:
                lbl.config(text=f"  {j + 1}   {name}", fg="white", bg="#1a2347")
            else:
                lbl.config(text=f"  {j + 1}   {name}", fg=MUTED, bg=SIDEBAR)
        for w in self.body.winfo_children():
            w.destroy()
        self.snap_switch = None
        self.cmb_version = None
        self.version_status = None

        titles = [
            ("Witaj w kreatorze serwera!", "Przeprowadzę Cię przez całą instalację krok po kroku."),
            ("Gdzie zainstalować serwer?", "Wybierz folder, w którym znajdą się pliki serwera i świat gry."),
            ("Jaką wersję Minecrafta chcesz?", "Możesz wybrać dowolną wersję dostępną w Minecrafcie."),
            ("Ustawienia serwera", "Wszystko da się później zmienić w zakładce „Edytor Properties”."),
            ("Instalacja", "Pobieram i przygotowuję wszystko, czego potrzebujesz…"),
        ]
        if self.add_mode:
            titles[0] = ("Dodaj serwer", "Stworzę kolejny, osobny serwer. Pozostałe serwery zostają bez zmian.")
        if self.new_server:
            titles[0] = ("Nowy serwer", "Stworzę zupełnie nowy serwer. Obecny zostanie całkowicie usunięty po udanej "
                                        "instalacji.")
        self.title_lbl.config(text=titles[i][0])
        self.sub_lbl.config(text=titles[i][1])
        [self.page_welcome, self.page_folder, self.page_version, self.page_settings, self.page_install][i]()

        self.btn_back.set_enabled(0 < i < 4)
        self.btn_next.command = self.go_next
        self.btn_next.set_text("Zainstaluj  ➤" if i == 3 else "Dalej  →")
        self.btn_next.set_enabled(i < 4)
        if i == 4:
            self.btn_back.set_enabled(False)
            self.btn_next.set_text("Instalowanie…")

    # ── strony ──
    def page_welcome(self):
        card = Card(self.body)
        card.pack(fill="x")
        inner = tk.Frame(card, bg=CARD)
        inner.pack(fill="x", padx=26, pady=24)
        if self.new_server:
            tk.Label(inner, text="⚠  Obecny serwer (świat, mody, pluginy, backupy, ustawienia) zostanie bezpowrotnie "
                                 "usunięty — dopiero po udanym utworzeniu nowego.", font=(FONT, 10, "bold"),
                     bg=CARD, fg="#f87171", wraplength=640, justify="left").pack(anchor="w", pady=(0, 12))
        if self.add_mode:
            tk.Label(inner, text="ℹ  Dodajesz kolejny serwer. Obecne serwery zostają nietknięte — każdy ma własny folder, "
                                 "świat, mody i ustawienia. Naraz działa tylko jeden.", font=(FONT, 10, "bold"),
                     bg=CARD, fg=ACCENT_2, wraplength=640, justify="left").pack(anchor="w", pady=(0, 12))
        tk.Label(inner, text="Nowy serwer 🆕" if self.new_server else "Cześć! 👋", font=(FONT, 14, "bold"),
                 bg=CARD, fg=TEXT).pack(anchor="w")
        tk.Label(inner, text="Ten kreator zrobi za Ciebie wszystko, co potrzebne do postawienia własnego "
                             "serwera Minecraft:", font=(FONT, 10), bg=CARD, fg=MUTED, wraplength=640,
                 justify="left").pack(anchor="w", pady=(4, 14))
        for icon, text in [
            ("☕", "Sprawdzę Javę — jeśli jej nie masz, pobiorę ją automatycznie (bez instalatora i bez praw administratora)."),
            ("⛏", "Pobiorę oficjalny serwer w wersji Minecrafta, którą wybierzesz."),
            ("⚙", "Ustawię nazwę serwera, tryb gry, liczbę graczy i resztę."),
            ("🌍", "Pokażę Ci Twój adres, który podasz znajomym, i pomogę otworzyć port."),
        ]:
            row = tk.Frame(inner, bg=CARD)
            row.pack(fill="x", pady=5)
            tk.Label(row, text=icon, font=("Segoe UI Emoji", 16), bg=CARD, fg=ACCENT_2, width=3).pack(side="left")
            tk.Label(row, text=text, font=(FONT, 10), bg=CARD, fg=TEXT, wraplength=600,
                     justify="left").pack(side="left")
        tk.Label(inner, text="Potrzebujesz tylko połączenia z internetem. Całość zajmie kilka minut.",
                 font=(FONT, 10, "bold"), bg=CARD, fg="#4ade80").pack(anchor="w", pady=(16, 0))

    def page_folder(self):
        card = Card(self.body)
        card.pack(fill="x")
        inner = tk.Frame(card, bg=CARD)
        inner.pack(fill="x", padx=26, pady=24)
        tk.Label(inner, text="Folder serwera", font=(FONT, 11, "bold"), bg=CARD, fg=TEXT).pack(anchor="w")
        tk.Label(inner, text="Domyślnie zalecamy folder w Twoim katalogu użytkownika. Potrzeba około 1 GB "
                             "wolnego miejsca (świat gry rośnie z czasem).",
                 font=(FONT, 9), bg=CARD, fg=MUTED, wraplength=640, justify="left").pack(anchor="w", pady=(2, 12))
        row = tk.Frame(inner, bg=CARD)
        row.pack(fill="x")
        w, e = make_entry(row, 50)
        e.config(textvariable=self.v_folder)
        w.pack(side="left", fill="x", expand=True)
        RoundedButton(row, "📂  Wybierz…", self.browse_folder, bg=VIOLET, width=130, height=38,
                      parent_bg=CARD).pack(side="left", padx=(10, 0))

    def browse_folder(self):
        path = filedialog.askdirectory(title="Wybierz folder serwera", initialdir=os.path.expanduser("~"))
        if path:
            self.v_folder.set(os.path.normpath(os.path.join(path, "MinecraftServer"))
                              if os.listdir(path) else os.path.normpath(path))

    def page_version(self):
        row = tk.Frame(self.body, bg=BG)
        row.pack(fill="x")
        for c in range(4):
            row.grid_columnconfigure(c, weight=1, uniform="t")
        for r in range(2):
            row.grid_rowconfigure(r, weight=1, uniform="r")
        self.type_cards = {}
        for i, key in enumerate(TYPE_ORDER):
            info = SERVER_TYPES[key]
            card = tk.Frame(row, bg=CARD, highlightthickness=2, highlightbackground=BORDER, cursor="hand2")
            card.grid(row=i // 4, column=i % 4, sticky="nsew", padx=4, pady=4)
            icon_l = tk.Label(card, text=info["icon"], font=("Segoe UI Emoji", 16), bg=CARD, cursor="hand2")
            icon_l.pack(anchor="w", padx=12, pady=(8, 0))
            t_l = tk.Label(card, text=info["title"], font=(FONT, 10, "bold"), bg=CARD, fg=TEXT, cursor="hand2")
            t_l.pack(anchor="w", padx=12)
            d_l = tk.Label(card, text=info["desc"], font=(FONT, 8), bg=CARD, fg=MUTED, wraplength=150,
                           justify="left", anchor="nw", cursor="hand2")
            d_l.pack(anchor="w", padx=12, pady=(0, 8))
            self.type_cards[key] = (card, (icon_l, t_l, d_l))
            for w in (card, icon_l, t_l, d_l):
                w.bind("<Button-1>", lambda e, k=key: self.pick_type(k))
        self.refresh_type_cards()

        vcard = Card(self.body)
        vcard.pack(fill="x", pady=(10, 0))
        vi = tk.Frame(vcard, bg=CARD)
        vi.pack(fill="x", padx=22, pady=14)
        tk.Label(vi, text="Wersja Minecrafta", font=(FONT, 10, "bold"), bg=CARD, fg=TEXT).pack(anchor="w")
        self.cmb_version = ttk.Combobox(vi, textvariable=self.v_version, state="readonly",
                                        style="Dark.TCombobox", font=(FONT, 11), width=44)
        self.cmb_version.pack(anchor="w", pady=(6, 8), fill="x")
        srow, self.snap_switch = switch_row(vi, "Pokaż wersje testowe (snapshoty)", "", False, lambda v: self.refresh_version_list())
        srow.pack(anchor="w")
        self.version_status = tk.Label(vi, text="", font=(FONT, 9), bg=CARD, fg=MUTED, wraplength=660,
                                       justify="left")
        self.version_status.pack(anchor="w", pady=(8, 0))

        if self.versions is None:
            self.load_versions()
        else:
            self.refresh_version_list()

    def pick_type(self, key):
        self.v_type.set(key)
        self.refresh_type_cards()
        self.refresh_version_list()

    def refresh_type_cards(self):
        for key, (card, widgets) in self.type_cards.items():
            selected = self.v_type.get() == key
            bg = CARD_HOVER if selected else CARD
            card.config(bg=bg, highlightbackground=ACCENT_2 if selected else BORDER)
            for w in widgets:
                w.config(bg=bg)

    def load_versions(self):
        if self.versions_loading:
            return
        self.versions_loading = True
        self.versions_error = None
        if self.version_status:
            self.version_status.config(text="⏳ Pobieranie listy wersji z serwerów Mojang…", fg=AMBER)

        def work():
            try:
                self.q.put(("versions", fetch_version_lists()))
            except Exception as e:
                self.q.put(("versions_err", str(e)))

        threading.Thread(target=work, daemon=True).start()

    def fetch_type(self, typ):
        if typ in self._fetching:
            return
        self._fetching.add(typ)

        def work():
            try:
                self.q.put(("type_versions", (typ, fetch_type_versions(typ, self.versions))))
            except Exception as e:
                self.q.put(("type_err", (typ, str(e))))

        threading.Thread(target=work, daemon=True).start()

    def refresh_version_list(self):
        if self.cmb_version is None or not self.versions:
            return
        typ = self.v_type.get()
        items = self.type_versions.get(typ)
        if items is None:
            self.cmb_version["values"] = []
            self.v_version.set("")
            if self.version_status:
                self.version_status.config(text=f"⏳ Pobieranie listy wersji ({SERVER_TYPES[typ]['title']})…", fg=AMBER)
            self.fetch_type(typ)
            return
        snaps = self.snap_switch.value if self.snap_switch else False
        labels = build_version_labels(items, snaps)
        previous = self.version_map.get(self.v_version.get())
        self.version_map = {lab: vid for lab, vid in labels}
        values = [lab for lab, _ in labels]
        self.cmb_version["values"] = values
        if not values:
            self.v_version.set("")
            if self.version_status:
                self.version_status.config(text="Brak dostępnych wersji tego typu. Wybierz inny typ serwera.", fg=RED)
            return
        self.v_version.set(next((lab for lab, vid in labels if vid == previous), values[0]))
        if self.version_status:
            note = SERVER_TYPES[typ]["note"]
            self.version_status.config(
                text=f"Dostępnych wersji: {len(values)}. Wersja gry w launcherze musi być taka sama jak wersja "
                     f"serwera." + (f"\n{note}" if note else ""), fg=MUTED)

    def page_settings(self):
        card = Card(self.body)
        card.pack(fill="x")
        inner = tk.Frame(card, bg=CARD)
        inner.pack(fill="x", padx=24, pady=18)
        inner.grid_columnconfigure(0, weight=1, uniform="s")
        inner.grid_columnconfigure(1, weight=1, uniform="s")

        def block(r, c, label, span=1):
            blk = tk.Frame(inner, bg=CARD)
            blk.grid(row=r, column=c, columnspan=span, sticky="ew", padx=8, pady=7)
            tk.Label(blk, text=label, font=(FONT, 9), bg=CARD, fg=MUTED).pack(anchor="w")
            return blk

        b = block(0, 0, "Nazwa serwera (widoczna na liście w grze)", 2)
        w, e = make_entry(b, 40)
        e.config(textvariable=self.v_motd)
        w.pack(fill="x", pady=(3, 0))

        b = block(1, 0, "Maksymalna liczba graczy")
        Stepper(b, self.v_max, 1, 200, 1, "", CARD).pack(anchor="w", pady=(3, 0))
        b = block(1, 1, "Pamięć RAM dla serwera")
        Stepper(b, self.v_ram, 1, 5, 1, "GB", CARD).pack(anchor="w", pady=(3, 0))
        tk.Label(b, text="Do wyboru: 1–5 GB (zalecane: 2 GB)",
                 font=(FONT, 8), bg=CARD, fg=MUTED).pack(anchor="w", pady=(4, 0))

        b = block(2, 0, "Tryb gry")
        ttk.Combobox(b, textvariable=self.v_gm, values=["survival", "creative", "adventure", "spectator"],
                     state="readonly", style="Dark.TCombobox", font=(FONT, 10)).pack(fill="x", pady=(3, 0))
        b = block(2, 1, "Poziom trudności")
        ttk.Combobox(b, textvariable=self.v_diff, values=["peaceful", "easy", "normal", "hard"],
                     state="readonly", style="Dark.TCombobox", font=(FONT, 10)).pack(fill="x", pady=(3, 0))

        r1 = tk.Frame(inner, bg=CARD)
        r1.grid(row=3, column=0, columnspan=2, sticky="w", padx=8, pady=(12, 4))
        row, _ = switch_row(r1, "Tylko konta premium (online-mode)",
            "Włączone = wejdą tylko osoby z kupionym Minecraftem (zalecane, bezpieczniejsze).",
            self.online_mode, lambda v: setattr(self, "online_mode", v))
        row.pack(anchor="w")

        r2 = tk.Frame(inner, bg=CARD)
        r2.grid(row=4, column=0, columnspan=2, sticky="w", padx=8, pady=(8, 0))
        row, _ = switch_row(r2, "Akceptuję Umowę licencyjną Minecrafta (EULA)",
            "Wymagane przez Mojang, aby uruchomić serwer.", self.eula,
            lambda v: setattr(self, "eula", v))
        row.pack(side="left")
        RoundedButton(r2, "Przeczytaj EULA", lambda: webbrowser.open("https://aka.ms/MinecraftEULA"),
                      bg=BTN_GREY, width=140, height=34, parent_bg=CARD).pack(side="left", padx=18)

    def page_install(self):
        card = Card(self.body)
        card.pack(fill="both", expand=True)
        inner = tk.Frame(card, bg=CARD)
        inner.pack(fill="both", expand=True, padx=24, pady=20)
        self.status_lbl = tk.Label(inner, text="Start…", font=(FONT, 11, "bold"), bg=CARD, fg=TEXT)
        self.status_lbl.pack(anchor="w")
        self.progress = ttk.Progressbar(inner, style="Wiz.Horizontal.TProgressbar", maximum=100, length=400)
        self.progress.pack(fill="x", pady=(10, 14))
        box = tk.Frame(inner, bg=CONSOLE_BG, highlightthickness=1, highlightbackground=BORDER)
        box.pack(fill="both", expand=True)
        self.install_log = tk.Text(box, bg=CONSOLE_BG, fg="#94a3b8", font=("Consolas", 9), relief="flat", bd=0,
                                   padx=12, pady=8, wrap="word", state="disabled", height=8)
        self.install_log.pack(fill="both", expand=True)
        self.start_install()

    def install_log_add(self, text):
        try:
            self.install_log.config(state="normal")
            self.install_log.insert(tk.END, text + "\n")
            self.install_log.see(tk.END)
            self.install_log.config(state="disabled")
        except tk.TclError:
            pass

    # ── nawigacja i walidacja ──
    def cancel(self):
        if self.installing:
            return
        self.alive = False
        if self.on_cancel:
            self.on_cancel()

    def go_back(self):
        if not self.installing and self.step > 0:
            self.show_step(self.step - 1)

    def go_next(self):
        if self.step == 1:
            folder = self.v_folder.get().strip()
            if not folder:
                messagebox.showerror("Błąd", "Podaj folder serwera.")
                return
            try:
                os.makedirs(folder, exist_ok=True)
            except OSError as e:
                messagebox.showerror("Błąd", f"Nie mogę utworzyć folderu:\n{e}")
                return
            if self.new_server and self.old_dir:
                old_n, new_n = os.path.normpath(self.old_dir), os.path.normpath(folder)
                try:
                    inside_old = os.path.commonpath([os.path.abspath(old_n), os.path.abspath(new_n)]) == os.path.abspath(old_n)
                except ValueError:
                    inside_old = False
                if inside_old and old_n.lower() != new_n.lower():
                    messagebox.showerror("Zły folder", "Nowy serwer nie może być wewnątrz folderu obecnego serwera "
                                                      "(zostałby usunięty razem z nim).")
                    return
                if os.listdir(folder) and old_n.lower() != new_n.lower():
                    messagebox.showerror("Folder zajęty", "Wybierz pusty folder albo ten sam, w którym jest obecny "
                                                         "serwer (zostanie zastąpiony).")
                    return
            if os.listdir(folder) and not os.path.exists(os.path.join(folder, "server.properties")):
                if not messagebox.askyesno("Folder nie jest pusty",
                                           "Wybrany folder zawiera już jakieś pliki. Zainstalować serwer mimo to?"):
                    return
        elif self.step == 2:
            if not self.version_map.get(self.v_version.get()):
                messagebox.showinfo("Wersja", "Poczekaj na listę wersji i wybierz jedną z nich.")
                return
        elif self.step == 3:
            if not self.eula:
                messagebox.showinfo("EULA", "Aby kontynuować, zaakceptuj umowę licencyjną Minecrafta (EULA).")
                return
            if not self.v_motd.get().strip():
                self.v_motd.set("Mój serwer Minecraft")
        self.show_step(self.step + 1)

    # ── instalacja ──
    def start_install(self):
        self.installing = True
        self.btn_back.set_enabled(False)
        if self.has_cancel:
            self.btn_cancel.set_enabled(False)
        self.btn_next.set_enabled(False)
        self.btn_next.set_text("Instalowanie…")
        self.progress["value"] = 0
        cfg = {
            "folder": self.v_folder.get().strip(),
            "type": self.v_type.get(),
            "version": self.version_map[self.v_version.get()],
            "motd": self.v_motd.get().strip(),
            "max_players": max(1, int(self.v_max.get() or 10)),
            "gamemode": self.v_gm.get(),
            "difficulty": self.v_diff.get(),
            "online_mode": self.online_mode,
            "ram": min(5, max(1, int(self.v_ram.get() or 2))),
        }

        def work():
            try:
                prog = lambda f, m: self.q.put(("progress", (f, m)))
                logf = lambda t: self.q.put(("log", t))
                result = (create_new_server(cfg, self.old_dir, prog, logf) if self.new_server
                          else install_server(cfg, prog, logf))
                self.q.put(("done", result))
            except Exception as e:
                self.q.put(("fail", str(e)))

        threading.Thread(target=work, daemon=True).start()

    def poll(self):
        if not self.alive:
            return
        try:
            while True:
                kind, payload = self.q.get_nowait()
                try:
                    self.handle(kind, payload)
                except tk.TclError:
                    pass
        except queue.Empty:
            pass
        self.root.after(100, self.poll)

    def handle(self, kind, payload):
        if kind == "versions":
            self.versions, self.versions_loading = payload, False
            if self.step == 2:
                self.refresh_version_list()
        elif kind == "type_versions":
            typ, items = payload
            self._fetching.discard(typ)
            self.type_versions[typ] = items
            if self.step == 2 and typ == self.v_type.get():
                self.refresh_version_list()
        elif kind == "type_err":
            typ, err = payload
            self._fetching.discard(typ)
            if self.step == 2 and self.version_status and typ == self.v_type.get():
                self.version_status.config(text=f"✖ Nie udało się pobrać wersji ({err}). Wybierz inny typ "
                                                "serwera albo sprawdź internet.", fg=RED)
        elif kind == "versions_err":
            self.versions_loading = False
            if self.step == 2 and self.version_status:
                self.version_status.config(
                    text=f"✖ Nie udało się pobrać listy wersji ({payload}). Sprawdź internet i kliknij „Dalej”, "
                         "aby spróbować ponownie.", fg=RED)
                self.versions = None
                self.btn_next.command = self.retry_versions
        elif kind == "progress":
            frac, msg = payload
            self.progress["value"] = frac * 100
            self.status_lbl.config(text=msg)
        elif kind == "log":
            self.install_log_add(payload)
        elif kind == "done":
            CONFIG.update(payload)
            if self.new_server:
                CONFIG.pop("peak_players", None)
            save_config()
            apply_paths()
            self.installing = False
            self.progress["value"] = 100
            self.status_lbl.config(text=("✔ Nowy serwer gotowy — stary został usunięty!" if self.new_server else "✔ Serwer zainstalowany i gotowy do uruchomienia!"), fg="#4ade80")
            self.install_log_add(f"Folder serwera: {payload['server_dir']}")
            self.btn_next.set_text("Zakończ i uruchom menedżer  ✔")
            self.btn_next.command = self.finish
            self.btn_next.set_enabled(True)
        elif kind == "fail":
            self.installing = False
            self.status_lbl.config(text="✖ Instalacja nie powiodła się" + (" — stary serwer został nietknięty" if self.new_server else ""), fg=RED)
            if self.has_cancel:
                self.btn_cancel.set_enabled(True)
            self.install_log_add(f"BŁĄD: {payload}")
            self.btn_back.set_enabled(True)
            self.btn_next.set_text("Spróbuj ponownie  ↻")
            self.btn_next.command = lambda: self.show_step(4)
            self.btn_next.set_enabled(True)

    def retry_versions(self):
        self.btn_next.command = self.go_next
        self.load_versions()

    def finish(self):
        self.alive = False
        self.on_done()


class VersionChanger:
    def __init__(self, app):
        self.app = app
        self.q = queue.Queue()
        self.alive = True
        self.busy = False
        self.versions = None
        self.version_map = {}
        self.type_versions = {}
        self._fetching = set()
        self.snap = None
        self.keep_world = True
        self.update_content = True
        self.v_type = tk.StringVar(value=CONFIG.get("server_type", "vanilla"))
        self.v_version = tk.StringVar()

        win = self.win = tk.Toplevel(app.root)
        win.title("Zmień wersję serwera")
        win.configure(bg=BG)
        win.resizable(False, False)
        win.transient(app.root)
        w, h = 820, 860
        app.root.update_idletasks()
        x = app.root.winfo_x() + max(0, (app.root.winfo_width() - w) // 2)
        y = app.root.winfo_y() + max(0, (app.root.winfo_height() - h) // 2)
        win.geometry(f"{w}x{h}+{x}+{y}")
        win.protocol("WM_DELETE_WINDOW", self.close)

        tk.Label(win, text="🔄  Zmień wersję serwera", font=(FONT, 18, "bold"), bg=BG, fg=TEXT).pack(
            anchor="w", padx=32, pady=(24, 2))
        cur_type = type_info()["title"]
        tk.Label(win, text=f"Obecnie zainstalowane: {cur_type}  •  Minecraft {CONFIG.get('mc_version') or 'nieznana'}",
                 font=(FONT, 10), bg=BG, fg=MUTED).pack(anchor="w", padx=32)

        # typ serwera
        c1 = Card(win)
        c1.pack(fill="x", padx=32, pady=(16, 0))
        i1 = tk.Frame(c1, bg=CARD)
        i1.pack(fill="x", padx=20, pady=16)
        tk.Label(i1, text="Typ serwera", font=(FONT, 10, "bold"), bg=CARD, fg=TEXT).pack(anchor="w")
        grid = tk.Frame(i1, bg=CARD)
        grid.pack(anchor="w", pady=(8, 0))
        self.btn_type = {}
        for i, key in enumerate(TYPE_ORDER):
            info = SERVER_TYPES[key]
            b = RoundedButton(grid, f"{info['icon']}  {info['title']}", lambda k=key: self.pick_type(k),
                              bg=BTN_GREY, width=172, height=38, parent_bg=CARD, font=(FONT, 9, "bold"))
            b.grid(row=i // 4, column=i % 4, padx=(0, 8), pady=(0, 8))
            self.btn_type[key] = b
        self.type_note = tk.Label(i1, text="", font=(FONT, 9), bg=CARD, fg=MUTED, wraplength=720, justify="left")
        self.type_note.pack(anchor="w")

        # wersja
        c2 = Card(win)
        c2.pack(fill="x", padx=32, pady=(12, 0))
        i2 = tk.Frame(c2, bg=CARD)
        i2.pack(fill="x", padx=20, pady=16)
        tk.Label(i2, text="Nowa wersja Minecrafta", font=(FONT, 10, "bold"), bg=CARD, fg=TEXT).pack(anchor="w")
        self.cmb = ttk.Combobox(i2, textvariable=self.v_version, state="readonly", style="Dark.TCombobox",
                                font=(FONT, 11), width=46)
        self.cmb.pack(anchor="w", pady=(6, 10), fill="x")
        srow, self.snap = app.switch_row(i2, "Pokaż wersje testowe (snapshoty)", "", False,
                                         lambda v: self.refresh_list())
        srow.pack(anchor="w")
        self.ver_status = tk.Label(i2, text="⏳ Pobieranie listy wersji…", font=(FONT, 9), bg=CARD, fg=AMBER,
                                   wraplength=700, justify="left")
        self.ver_status.pack(anchor="w", pady=(10, 0))

        # opcje
        c3 = Card(win)
        c3.pack(fill="x", padx=32, pady=(12, 0))
        i3 = tk.Frame(c3, bg=CARD)
        i3.pack(fill="x", padx=20, pady=16)
        r3, _ = app.switch_row(i3, "Zachowaj mój świat (zalecane)",
                               "Świat, ustawienia, listy graczy (whitelist/OP/bany) i backupy zostaną przeniesione "
                               "do nowego serwera. Przed zmianą powstanie kopia zapasowa świata.",
                               True, lambda v: setattr(self, "keep_world", v))
        r3.pack(anchor="w")
        tk.Label(i3, text="Po utworzeniu nowego serwera stary zostanie automatycznie usunięty. Stare mody trafią do folderu „…_poprzednie” (nowy serwer ich nie wczyta); pluginy zostają.",
                 font=(FONT, 9), bg=CARD, fg=MUTED, wraplength=700, justify="left").pack(anchor="w", pady=(12, 0))

        # postęp
        self.status_lbl = tk.Label(win, text="", font=(FONT, 10, "bold"), bg=BG, fg=MUTED, wraplength=720,
                                   justify="left")
        self.status_lbl.pack(anchor="w", padx=32, pady=(16, 4))
        self.progress = ttk.Progressbar(win, style="Wiz.Horizontal.TProgressbar", maximum=100)
        self.progress.pack(fill="x", padx=32)

        foot = tk.Frame(win, bg=BG)
        foot.pack(fill="x", padx=32, pady=(18, 0))
        self.btn_cancel = RoundedButton(foot, "Anuluj", self.close, bg=BTN_GREY, width=120, height=42, parent_bg=BG)
        self.btn_cancel.pack(side="left")
        self.btn_go = RoundedButton(foot, "Zmień wersję  ➤", self.start, bg=ACCENT, width=220, height=42,
                                    parent_bg=BG)
        self.btn_go.pack(side="right")

        self.pick_type(self.v_type.get(), refresh=False)
        threading.Thread(target=self._load, daemon=True).start()
        win.after(100, self.poll)
        try:
            win.wait_visibility()
            win.grab_set()
        except tk.TclError:
            pass
        win.focus_set()

    def _load(self):
        try:
            self.q.put(("versions", fetch_version_lists()))
        except Exception as e:
            self.q.put(("versions_err", str(e)))

    def _fetch_type(self, typ):
        if typ in self._fetching:
            return
        self._fetching.add(typ)

        def work():
            try:
                self.q.put(("type_versions", (typ, fetch_type_versions(typ, self.versions))))
            except Exception as e:
                self.q.put(("type_err", (typ, str(e))))

        threading.Thread(target=work, daemon=True).start()

    def pick_type(self, key, refresh=True):
        self.v_type.set(key)
        for k, b in self.btn_type.items():
            b.base = ACCENT if k == key else BTN_GREY
            b._apply_state()
        self.type_note.config(text=SERVER_TYPES[key]["note"])
        if refresh:
            self.refresh_list()

    def refresh_list(self):
        if not self.versions:
            return
        typ = self.v_type.get()
        items = self.type_versions.get(typ)
        if items is None:
            self.cmb["values"] = []
            self.v_version.set("")
            self.ver_status.config(text=f"⏳ Pobieranie listy wersji ({SERVER_TYPES[typ]['title']})…", fg=AMBER)
            self._fetch_type(typ)
            return
        labels = build_version_labels(items, self.snap.value if self.snap else False, CONFIG.get("mc_version"))
        previous = self.version_map.get(self.v_version.get())
        self.version_map = {lab: vid for lab, vid in labels}
        values = [lab for lab, _ in labels]
        self.cmb["values"] = values
        if not values:
            self.v_version.set("")
            self.ver_status.config(text="Brak dostępnych wersji tego typu. Wybierz inny typ serwera.", fg=RED)
            return
        self.v_version.set(next((lab for lab, vid in labels if vid == previous), values[0]))
        self.ver_status.config(text=f"Dostępnych wersji: {len(values)}.", fg=MUTED)

    def poll(self):
        if not self.alive:
            return
        try:
            while True:
                kind, payload = self.q.get_nowait()
                try:
                    self.handle(kind, payload)
                except tk.TclError:
                    pass
        except queue.Empty:
            pass
        self.win.after(100, self.poll)

    def handle(self, kind, payload):
        if kind == "versions":
            self.versions = payload
            self.refresh_list()
        elif kind == "type_versions":
            typ, items = payload
            self._fetching.discard(typ)
            self.type_versions[typ] = items
            if typ == self.v_type.get():
                self.refresh_list()
        elif kind == "type_err":
            typ, err = payload
            self._fetching.discard(typ)
            if typ == self.v_type.get():
                self.ver_status.config(text=f"✖ Nie udało się pobrać wersji ({err}). Wybierz inny typ serwera.", fg=RED)
        elif kind == "versions_err":
            self.ver_status.config(text=f"✖ Nie udało się pobrać listy wersji ({payload}). Sprawdź internet.", fg=RED)
        elif kind == "progress":
            frac, msg = payload
            self.progress["value"] = frac * 100
            self.status_lbl.config(text=msg, fg=TEXT)
        elif kind == "log":
            self.app.log(f"[Zmiana wersji] {payload}\n", "system")
        elif kind == "done":
            payload.pop("note", None)
            CONFIG.update(payload)
            save_config()
            apply_paths()
            self.busy = False
            self.progress["value"] = 100
            messagebox.showinfo("Gotowe",
                                f"Serwer został zmieniony na Minecraft {payload['mc_version']} "
                                f"({SERVER_TYPES.get(payload['server_type'], {}).get('title', '')}).\n"
                                "Stary serwer został usunięty. Możesz go teraz uruchomić.", parent=self.win)
            self.close()
            if self.app.reload_ui:
                self.app.reload_ui()
        elif kind == "fail":
            self.busy = False
            self.status_lbl.config(text="✖ Zmiana wersji nie powiodła się", fg=RED)
            self.btn_go.set_enabled(True)
            self.btn_cancel.set_enabled(True)
            messagebox.showerror("Błąd", f"Nie udało się zmienić wersji:\n{payload}", parent=self.win)

    def start(self):
        if self.busy:
            return
        if self.app.is_running():
            messagebox.showwarning("Uwaga", "Zatrzymaj serwer przed zmianą wersji.", parent=self.win)
            return
        vid = self.version_map.get(self.v_version.get())
        if not vid:
            messagebox.showinfo("Wersja", "Poczekaj na listę wersji i wybierz jedną z nich.", parent=self.win)
            return
        typ = self.v_type.get()
        cur = CONFIG.get("mc_version")
        if vid == cur and typ == CONFIG.get("server_type"):
            messagebox.showinfo("Ta sama wersja", "Ta wersja jest już zainstalowana.", parent=self.win)
            return
        msg = (f"Zmienić serwer na: {SERVER_TYPES[typ]['title']} {vid}?\n\n"
               "• Nowy serwer zostanie utworzony, a stary automatycznie usunięty.\n")
        if self.keep_world:
            msg += "• Świat, ustawienia i backupy zostaną przeniesione (z kopią zapasową świata przed zmianą)."
        else:
            msg += "• ŚWIAT ZOSTANIE USUNIĘTY razem ze starym serwerem — powstanie nowy, pusty świat."
        a, b = version_key(vid), version_key(cur)
        if self.keep_world and a and b and a < b:
            msg += ("\n\n⚠ Wybrana wersja jest STARSZA niż obecna. Świat zapisany w nowszej wersji może nie "
                    "otworzyć się w starszej. W razie problemów użyj kopii z folderu backups.")
        old_t = CONFIG.get("server_type", "vanilla")
        if typ != old_t:
            msg += (f"\n\n• Zmieniasz rodzaj serwera: {SERVER_TYPES[old_t]['title']} → {SERVER_TYPES[typ]['title']}. "
                    "Serwer sam dostosuje strukturę świata, a kopia zapasowa powstanie przed zmianą.")
            if not (content_kind() == "plugins" and SERVER_TYPES[typ]["kind"] == "plugins"):
                msg += ("\n• Dotychczasowe mody/pluginy trafią do folderu „…_poprzednie” — nowy rodzaj serwera "
                        "ich nie wczyta (nowe znajdziesz w wyszukiwarce modów).")
        if not messagebox.askyesno("Zmiana wersji", msg, parent=self.win, icon="warning"):
            return

        self.busy = True
        self.btn_go.set_enabled(False)
        self.btn_cancel.set_enabled(False)
        self.progress["value"] = 0
        self.status_lbl.config(text="Start…", fg=TEXT)
        cfg = {"type": typ, "version": vid, "keep_world": self.keep_world,
               "ram": self.app._int(self.app.ram_var, 4)}

        def work():
            try:
                res = switch_server_version(cfg, lambda f, m: self.q.put(("progress", (f, m))),
                                            lambda t: self.q.put(("log", t)))
                self.q.put(("done", res))
            except Exception as e:
                self.q.put(("fail", str(e)))

        threading.Thread(target=work, daemon=True).start()

    def close(self):
        if self.busy:
            messagebox.showinfo("Trwa zmiana wersji", "Poczekaj, aż zmiana wersji się zakończy.", parent=self.win)
            return
        self.alive = False
        try:
            self.win.grab_release()
        except tk.TclError:
            pass
        self.win.destroy()


# ───────────────────────── Aplikacja ─────────────────────────
BORE = BoreAgent()

QUICK = [
    ("☀️", "Dzień", "time set day", "#eab308"),
    ("🌙", "Noc", "time set night", "#6366f1"),
    ("🌤", "Pogoda: Słońce", "weather clear", "#38bdf8"),
    ("🌧", "Pogoda: Deszcz", "weather rain", "#0284c7"),
    ("💾", "Zapisz świat", "save-all", "#22c55e"),
    ("👥", "Lista graczy", "list", "#a855f7"),
]


class LiteManager:
    reload_ui = None
    new_server_ui = None

    def __init__(self, root):
        self.root = root
        self.alive = True
        self.root.title("Minecraft Server — tunel bore")
        self.root.configure(bg=BG)
        self.msg_queue = queue.Queue()
        self.process = None
        self.start_time = None
        self.server_ready = False
        self.stop_requested = False
        self.tunnel_error = None
        self.history, self.history_idx = [], 0
        self.nav_btns, self.pages = {}, {}
        try:
            ram = int(CONFIG.get("ram", 2) or 2)
        except (TypeError, ValueError):
            ram = 2
        self.ram_var = tk.StringVar(value=str(min(5, max(1, ram))))
        setup_style(root)
        self.build_layout()
        self.build_server_tab()
        self.build_mods_tab()
        self.build_quick_tab()
        self.show_page("server")
        self.refresh_mods()
        self.ram_var.trace_add("write", lambda *a: self.save_ram())
        self.pump_queue()
        self.tick()
        root.protocol("WM_DELETE_WINDOW", self.on_close)
        root.after(50, self.dark_titlebar)

    # ── pomocnicze ──
    @staticmethod
    def _int(var, default):
        try:
            return int(var.get())
        except (ValueError, tk.TclError):
            return default

    def switch_row(self, parent, text, desc="", initial=False, on_change=None):
        return switch_row(parent, text, desc, initial, on_change)

    def is_running(self):
        return self.process is not None and self.process.poll() is None

    def ram_gb(self):
        return min(5, max(1, self._int(self.ram_var, 2)))

    def save_ram(self):
        CONFIG["ram"] = self.ram_gb()
        save_config()

    def server_port(self):
        try:
            with open(PROPS_FILE, "r", encoding="utf-8", errors="replace") as f:
                for line in f:
                    k, _, v = line.strip().partition("=")
                    if k.strip() == "server-port" and v.strip().isdigit():
                        return int(v.strip())
        except OSError:
            pass
        return 25565

    def classify(self, text):
        low = text.lower()
        if "error" in low or "exception" in low or "fatal" in low or "\tat " in text:
            return "error"
        if "warn" in low:
            return "warn"
        if text.startswith("> "):
            return "cmd"
        if text.lstrip().startswith("==="):
            return "system"
        return "info"

    def log(self, text, tag=None):
        tag = tag or self.classify(text)
        self.log_area.config(state="normal")
        self.log_area.insert(tk.END, text, tag)
        if int(self.log_area.index("end-1c").split(".")[0]) > 3000:
            self.log_area.delete("1.0", "500.0")
        self.log_area.see(tk.END)
        self.log_area.config(state="disabled")

    def set_status(self, state):
        text, bg, fg = STATUS[state]
        self.status_badge.config(text=text, bg=bg, fg=fg)

    # ── układ ──
    def build_layout(self):
        header = tk.Frame(self.root, bg=BG)
        header.pack(fill="x", padx=26, pady=(20, 4))
        tk.Label(header, text="⚡  Minecraft Server", font=(FONT, 18, "bold"), bg=BG, fg=TEXT).pack(side="left")
        self.status_badge = tk.Label(header, text=STATUS["offline"][0], font=(FONT, 10, "bold"),
                                     bg=STATUS["offline"][1], fg=STATUS["offline"][2], padx=14, pady=6)
        self.status_badge.pack(side="right")
        RoundedButton(header, "🔄  Zmień wersję…", self.version_dialog, bg=ACCENT, width=170, height=38,
                      parent_bg=BG).pack(side="right", padx=(0, 12))
        RoundedButton(header, "🆕  Nowy serwer…", self.new_server_dialog, bg="#dc2626", width=170, height=38,
                      parent_bg=BG).pack(side="right", padx=(0, 10))
        tinfo = type_info()
        self.info_lbl = tk.Label(self.root, text=f"{tinfo['title']}  •  Minecraft {CONFIG.get('mc_version') or '?'}  •  {SERVER_DIR}",
                                 font=(FONT, 9), bg=BG, fg=MUTED, anchor="w")
        self.info_lbl.pack(fill="x", padx=28)
        nav = tk.Frame(self.root, bg=BG)
        nav.pack(fill="x", padx=26, pady=(12, 8))
        for key, label in (("server", "🖥  Serwer"), ("mods", f"🧩  {content_title()}"), ("quick", "⚡  Szybkie polecenia")):
            b = RoundedButton(nav, label, lambda k=key: self.show_page(k), bg=BTN_GREY, width=190, height=38,
                              parent_bg=BG, font=(FONT, 10, "bold"))
            b.pack(side="left", padx=(0, 8))
            self.nav_btns[key] = b
        self.content = tk.Frame(self.root, bg=BG)
        self.content.pack(fill="both", expand=True, padx=26, pady=(0, 22))
        self.content.grid_rowconfigure(0, weight=1)
        self.content.grid_columnconfigure(0, weight=1)
        self.tab_server = tk.Frame(self.content, bg=BG)
        self.tab_mods = tk.Frame(self.content, bg=BG)
        self.tab_quick = tk.Frame(self.content, bg=BG)
        self.pages = {"server": self.tab_server, "mods": self.tab_mods, "quick": self.tab_quick}
        for fr in self.pages.values():
            fr.grid(row=0, column=0, sticky="nsew")

    def show_page(self, key):
        self.pages[key].tkraise()
        for k, b in self.nav_btns.items():
            b.base = ACCENT if k == key else BTN_GREY
            b._apply_state()
        if key == "mods":
            self.refresh_mods()

    def build_server_tab(self):
        tab = self.tab_server
        ctrl = Card(tab)
        ctrl.pack(fill="x", pady=(0, 10))
        ci = tk.Frame(ctrl, bg=CARD)
        ci.pack(fill="x", padx=16, pady=12)
        self.btn_start = RoundedButton(ci, "▶  Start", self.start_server, bg=GREEN, width=120, parent_bg=CARD)
        self.btn_start.pack(side="left", padx=(0, 8))
        self.btn_stop = RoundedButton(ci, "■  Stop", self.stop_server, bg=RED, width=120, parent_bg=CARD, disabled=True)
        self.btn_stop.pack(side="left", padx=(0, 22))
        tk.Label(ci, text="RAM", bg=CARD, fg=MUTED, font=(FONT, 9, "bold")).pack(side="left", padx=(0, 8))
        Stepper(ci, self.ram_var, 1, 5, 1, "GB", CARD).pack(side="left")
        self.uptime_lbl = tk.Label(ci, text="", font=("Consolas", 10), bg=CARD, fg=MUTED)
        self.uptime_lbl.pack(side="right")

        addr = Card(tab)
        addr.pack(fill="x", pady=(0, 10))
        ai = tk.Frame(addr, bg=CARD)
        ai.pack(fill="x", padx=16, pady=12)
        tk.Label(ai, text="Adres dla znajomych (tunel bore)", font=(FONT, 9), bg=CARD, fg=MUTED).pack(anchor="w")
        row = tk.Frame(ai, bg=CARD)
        row.pack(fill="x", pady=(4, 0))
        self.addr_lbl = tk.Label(row, text="—", font=("Consolas", 14, "bold"), bg=INPUT, fg=ACCENT_2, padx=14, pady=7)
        self.addr_lbl.pack(side="left")
        self.btn_copy = RoundedButton(row, "📋  Kopiuj", self.copy_address, bg=ACCENT, width=120, height=38, parent_bg=CARD)
        self.btn_copy.pack(side="left", padx=10)
        self.tunnel_lbl = tk.Label(row, text="", font=(FONT, 9, "bold"), bg=CARD, fg=MUTED)
        self.tunnel_lbl.pack(side="left", padx=6)

        box = tk.Frame(tab, bg=CONSOLE_BG, highlightthickness=1, highlightbackground=BORDER)
        box.pack(fill="both", expand=True)
        scroll = ttk.Scrollbar(box, orient="vertical")
        self.log_area = tk.Text(box, bg=CONSOLE_BG, fg="#94a3b8", font=("Consolas", 10), insertbackground="white",
                                relief="flat", bd=0, padx=14, pady=10, wrap="word", state="disabled",
                                yscrollcommand=scroll.set, selectbackground="#2a3a66", spacing1=2)
        scroll.config(command=self.log_area.yview)
        scroll.pack(side="right", fill="y")
        self.log_area.pack(side="left", fill="both", expand=True)
        for tag, kw in (("info", {"foreground": "#94a3b8"}), ("warn", {"foreground": "#fbbf24"}),
                        ("error", {"foreground": "#f87171"}), ("cmd", {"foreground": "#a78bfa"}),
                        ("system", {"foreground": ACCENT_2}), ("ok", {"foreground": "#4ade80"})):
            self.log_area.tag_configure(tag, **kw)
        bar = tk.Frame(tab, bg=BG)
        bar.pack(fill="x", pady=(10, 0))
        wrap = tk.Frame(bar, bg=INPUT, highlightthickness=1, highlightbackground=BORDER, highlightcolor=ACCENT_2)
        wrap.pack(side="left", fill="x", expand=True, padx=(0, 10))
        tk.Label(wrap, text=" ›", bg=INPUT, fg=ACCENT_2, font=("Consolas", 14, "bold")).pack(side="left", padx=(8, 0))
        self.cmd_entry = tk.Entry(wrap, font=("Consolas", 11), bg=INPUT, fg=TEXT, insertbackground="white",
                                  relief="flat", bd=0)
        self.cmd_entry.pack(side="left", fill="x", expand=True, padx=8, pady=10)
        self.cmd_entry.bind("<Return>", lambda e: self.send_command())
        self.cmd_entry.bind("<Up>", self.history_up)
        self.cmd_entry.bind("<Down>", self.history_down)
        RoundedButton(bar, "Wyślij  ➤", self.send_command, bg=ACCENT, width=120, height=42, parent_bg=BG).pack(side="right")

    def build_quick_tab(self):
        tab = self.tab_quick
        tk.Label(tab, text="Podstawowe polecenia jednym kliknięciem (serwer musi działać):", font=(FONT, 11),
                 bg=BG, fg=MUTED).pack(anchor="w", pady=(0, 12))
        grid = tk.Frame(tab, bg=BG)
        grid.pack(fill="x")
        for c in range(3):
            grid.grid_columnconfigure(c, weight=1, uniform="c")
        for i, (icon, title, cmd, color) in enumerate(QUICK):
            self.make_card(grid, icon, title, cmd, color).grid(row=i // 3, column=i % 3, sticky="ew", padx=5, pady=5)

    def make_card(self, parent, icon, title, cmd, color):
        card = tk.Frame(parent, bg=CARD, highlightthickness=1, highlightbackground=BORDER, cursor="hand2")
        stripe = tk.Frame(card, bg=color, width=5)
        stripe.pack(side="left", fill="y")
        icon_l = tk.Label(card, text=icon, font=("Segoe UI Emoji", 18), bg=CARD, fg=color, padx=14, cursor="hand2")
        icon_l.pack(side="left", pady=14)
        txt = tk.Frame(card, bg=CARD, cursor="hand2")
        txt.pack(side="left", fill="x", expand=True)
        t1 = tk.Label(txt, text=title, font=(FONT, 11, "bold"), bg=CARD, fg=TEXT, anchor="w", cursor="hand2")
        t1.pack(anchor="w")
        t2 = tk.Label(txt, text=f"/{cmd}", font=("Consolas", 9), bg=CARD, fg=MUTED, anchor="w", cursor="hand2")
        t2.pack(anchor="w")
        widgets = (card, icon_l, txt, t1, t2)

        def enter(_):
            for w in widgets:
                w.config(bg=CARD_HOVER)
            card.config(highlightbackground=color)

        def leave(_):
            for w in widgets:
                w.config(bg=CARD)
            card.config(highlightbackground=BORDER)

        for w in widgets + (stripe,):
            w.bind("<Enter>", enter)
            w.bind("<Leave>", leave)
            w.bind("<Button-1>", lambda e, c=cmd: self.quick(c))
        return card

    # ── serwer ──
    def start_server(self):
        if self.is_running():
            return
        if not os.path.exists(JAR_FILE):
            messagebox.showerror("Błąd", f"Nie znaleziono pliku serwera:\n{JAR_FILE}")
            return
        ram = self.ram_gb()
        launch = CONFIG.get("launch_args")
        target = list(launch) if launch else ["-jar", JAR_FILE]
        cmd = [java_exe(), f"-Xmx{ram}G", f"-Xms{ram}G", *target, "nogui"]
        self.log(f"=== Uruchamianie serwera ({ram} GB RAM) ===\n", "system")
        try:
            self.process = subprocess.Popen(cmd, cwd=SERVER_DIR, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                            stderr=subprocess.STDOUT, text=True, bufsize=1, errors="replace",
                                            creationflags=NO_WINDOW)
        except FileNotFoundError:
            self.log("[Błąd] Nie znaleziono Javy (polecenie „java”).\n", "error")
            messagebox.showerror("Błąd", "Nie znaleziono Javy. Utwórz serwer ponownie przyciskiem „Nowy serwer” — "
                                         "program pobierze Javę sam.")
            return
        self.stop_requested = False
        self.server_ready = False
        self.start_time = time.time()
        self.btn_start.set_enabled(False)
        self.btn_stop.set_enabled(True)
        self.set_status("starting")
        proc = self.process
        threading.Thread(target=self.read_output, args=(proc,), daemon=True).start()
        self.start_tunnel()

    def start_tunnel(self):
        """Serwer jest dostępny dla znajomych wyłącznie przez tunel bore (instalowany automatycznie)."""
        port = self.server_port()
        self.tunnel_error = None

        def work():
            try:
                if not bore_exe_path():
                    self.msg_queue.put(("tagged", ("[bore] Pobieram narzędzie bore (jednorazowo)…\n", "system")))
                    bore_install()
                    self.msg_queue.put(("tagged", ("[bore] Zainstalowano.\n", "ok")))
                BORE.start(port)
                self.msg_queue.put(("tagged", (f"[bore] Łączę z bore.pub (port serwera {port})…\n", "system")))
            except Exception as e:
                self.tunnel_error = str(e)
                self.msg_queue.put(("tagged", (f"[bore] Błąd tunelu: {e}\n", "error")))

        threading.Thread(target=work, daemon=True).start()

    def read_output(self, proc):
        for line in iter(proc.stdout.readline, ""):
            self.msg_queue.put(("line", line))
        proc.wait()
        self.msg_queue.put(("exit", proc))

    def pump_queue(self):
        if not self.alive:
            return
        try:
            for _ in range(300):
                try:
                    kind, payload = self.msg_queue.get_nowait()
                except queue.Empty:
                    break
                if kind == "line":
                    self.log(payload)
                    if "Done (" in payload and "For help" in payload:
                        self.server_ready = True
                        self.set_status("online")
                elif kind == "tagged":
                    self.log(payload[0], payload[1])
                elif kind == "exit":
                    if payload is self.process:
                        self.on_server_exit()
        finally:
            self.root.after(50, self.pump_queue)

    def on_server_exit(self):
        self.log("\n=== Serwer został wyłączony ===\n", "system")
        BORE.stop()
        self.btn_start.set_enabled(True)
        self.btn_stop.set_enabled(False)
        self.set_status("offline")
        self.start_time = None
        self.server_ready = False
        self.uptime_lbl.config(text="")
        self.update_address()

    def stop_server(self):
        if self.is_running():
            self.stop_requested = True
            self.set_status("stopping")
            self.send_command_text("stop")

    def send_command(self):
        cmd = self.cmd_entry.get()
        if cmd:
            self.history.append(cmd)
            self.history_idx = len(self.history)
            self.send_command_text(cmd)
            self.cmd_entry.delete(0, tk.END)

    def send_command_text(self, cmd_text):
        if self.is_running():
            try:
                self.process.stdin.write(cmd_text + "\n")
                self.process.stdin.flush()
                self.log(f"> {cmd_text}\n", "cmd")
            except Exception as e:
                self.log(f"[Błąd wysyłania komendy]: {e}\n", "error")
        else:
            messagebox.showwarning("Uwaga", "Serwer nie jest uruchomiony!")

    def quick(self, cmd):
        self.send_command_text(cmd)

    def history_up(self, _):
        if self.history and self.history_idx > 0:
            self.history_idx -= 1
            self.cmd_entry.delete(0, tk.END)
            self.cmd_entry.insert(0, self.history[self.history_idx])
        return "break"

    def history_down(self, _):
        self.cmd_entry.delete(0, tk.END)
        if self.history_idx < len(self.history) - 1:
            self.history_idx += 1
            self.cmd_entry.insert(0, self.history[self.history_idx])
        else:
            self.history_idx = len(self.history)
        return "break"

    # ── adres z tunelu bore ──
    def update_address(self):
        if BORE.running() and BORE.address:
            self.addr_lbl.config(text=BORE.address)
            self.tunnel_lbl.config(text="● tunel działa", fg="#4ade80")
        elif BORE.running():
            self.addr_lbl.config(text="łączenie…")
            self.tunnel_lbl.config(text="⏳ łączę z bore.pub", fg=AMBER)
        else:
            self.addr_lbl.config(text="—")
            self.tunnel_lbl.config(text=("✖ błąd tunelu" if self.tunnel_error else ""), fg=RED)
        self.btn_copy.set_enabled(bool(BORE.address and BORE.running()))

    def copy_address(self):
        if BORE.address:
            self.root.clipboard_clear()
            self.root.clipboard_append(BORE.address)
            self.btn_copy.set_text("✔  Skopiowano")
            self.root.after(1500, lambda: self.btn_copy.set_text("📋  Kopiuj"))

    def tick(self):
        if not self.alive:
            return
        if self.start_time:
            s = int(time.time() - self.start_time)
            self.uptime_lbl.config(text=f"⏱ {s // 3600:02d}:{(s % 3600) // 60:02d}:{s % 60:02d}")
            if not self.server_ready and s > 120 and self.is_running():
                self.server_ready = True
                self.set_status("online")
        self.update_address()
        self.root.after(1000, self.tick)

    # ── nowy serwer i zmiana wersji ──
    def new_server_dialog(self):
        if self.is_running():
            messagebox.showwarning("Uwaga", "Zatrzymaj serwer przed utworzeniem nowego.")
            return
        if self.new_server_ui:
            WipeConfirmDialog(self, self.new_server_ui)

    def version_dialog(self):
        if self.is_running():
            messagebox.showwarning("Uwaga", "Zatrzymaj serwer przed zmianą wersji.")
            return
        VersionChanger(self)

    # ── zamykanie ──
    def on_close(self):
        if self.is_running():
            if not messagebox.askyesno("Zamknij program", "Serwer nadal działa. Zatrzymać go (z zapisem świata) "
                                                           "i zamknąć program?"):
                return
            self.stop_server()
            self._wait_close(0)
        else:
            self.shutdown()

    def _wait_close(self, tries):
        if not self.is_running() or tries > 100:
            self.shutdown()
        else:
            self.root.after(300, lambda: self._wait_close(tries + 1))

    def shutdown(self):
        self.alive = False
        BORE.stop()
        self.root.destroy()

    def dark_titlebar(self):
        """Ciemny pasek tytułu na Windows 10/11 (jeśli dostępne)."""
        try:
            import ctypes
            hwnd = ctypes.windll.user32.GetParent(self.root.winfo_id())
            value = ctypes.c_int(1)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(value), ctypes.sizeof(value))
        except Exception:
            pass

    def make_tree(self, parent, columns, selectmode="browse"):
        wrap = tk.Frame(parent, bg=INPUT, highlightthickness=1, highlightbackground=BORDER)
        sb = ttk.Scrollbar(wrap, orient="vertical")
        tree = ttk.Treeview(wrap, style="Dark.Treeview", columns=[c[0] for c in columns],
                            show="headings", selectmode=selectmode, yscrollcommand=sb.set)
        sb.config(command=tree.yview)
        for key, title, width, anchor in columns:
            tree.heading(key, text=title, anchor="w")
            tree.column(key, width=width, anchor=anchor, stretch=(key == columns[0][0]))
        sb.pack(side="right", fill="y")
        tree.pack(side="left", fill="both", expand=True)
        return wrap, tree

    def build_mods_tab(self):
        tab = self.tab_mods
        if content_kind() == "none":
            tk.Label(tab, text="ℹ  Ten serwer jest typu Vanilla — nie obsługuje modów ani pluginów. "
                               "Zmień typ serwera w zakładce 🔄 Wersja serwera (np. Paper, Fabric, Forge).",
                     font=(FONT, 9, "bold"), bg="#33260a", fg="#fbbf24", padx=14, pady=10,
                     wraplength=700, justify="left", anchor="w").pack(fill="x", pady=(0, 12))

        top = Card(tab)
        top.pack(fill="x", pady=(0, 12))
        ti = tk.Frame(top, bg=CARD)
        ti.pack(fill="x", padx=16, pady=14)
        RoundedButton(ti, "➕  Dodaj mod", self.add_mods, bg=GREEN, width=130, parent_bg=CARD).pack(side="left")
        RoundedButton(ti, "⏯  Włącz / Wyłącz", self.toggle_mods, bg=ACCENT, width=150,
                      parent_bg=CARD).pack(side="left", padx=8)
        RoundedButton(ti, "🗑  Usuń", self.delete_mods, bg=RED, width=100, parent_bg=CARD).pack(side="left")
        RoundedButton(ti, "📂  Folder Mods", self.open_mods, bg=VIOLET, width=130,
                      parent_bg=CARD).pack(side="left", padx=8)
        RoundedButton(ti, "↻", self.refresh_mods, bg=BTN_GREY, width=44, parent_bg=CARD).pack(side="right")
        self.mods_count_lbl = tk.Label(ti, text="", font=(FONT, 10), bg=CARD, fg=MUTED)
        self.mods_count_lbl.pack(side="right", padx=12)

        lst = Card(tab)
        lst.pack(fill="both", expand=True)
        li = tk.Frame(lst, bg=CARD)
        li.pack(fill="both", expand=True, padx=16, pady=14)
        wrap, self.mods_tree = self.make_tree(li, [
            ("name", "Mod", 420, "w"), ("status", "Status", 130, "w"), ("size", "Rozmiar", 100, "w")],
            selectmode="extended")
        wrap.pack(fill="both", expand=True)
        self.mods_tree.tag_configure("off", foreground=MUTED)
        tk.Label(li, text="Zmiany w modach obowiązują po restarcie serwera. Wyłączony mod = plik .jar.disabled.",
                 font=(FONT, 9), bg=CARD, fg=MUTED).pack(anchor="w", pady=(10, 0))

    def refresh_mods(self):
        for i in self.mods_tree.get_children():
            self.mods_tree.delete(i)
        count = active = 0
        if os.path.isdir(MODS_DIR):
            for fn in sorted(os.listdir(MODS_DIR), key=str.lower):
                low = fn.lower()
                if low.endswith(".jar") or low.endswith(".jar.disabled"):
                    disabled = low.endswith(".disabled")
                    name = fn[:-9] if disabled else fn
                    size = fmt_size(os.path.getsize(os.path.join(MODS_DIR, fn)))
                    self.mods_tree.insert("", "end", iid=fn, tags=("off",) if disabled else (),
                                          values=(name, "○ Wyłączony" if disabled else "● Włączony", size))
                    count += 1
                    active += 0 if disabled else 1
        self.mods_count_lbl.config(text=f"Mody: {count}   •   aktywne: {active}")

    def add_mods(self):
        files = filedialog.askopenfilenames(title="Wybierz mody", filetypes=[("Mody Fabric (.jar)", "*.jar")])
        if not files:
            return
        os.makedirs(MODS_DIR, exist_ok=True)
        for src in files:
            dst = os.path.join(MODS_DIR, os.path.basename(src))
            if os.path.exists(dst) and not messagebox.askyesno(
                    "Plik istnieje", f"{os.path.basename(src)} już istnieje. Nadpisać?"):
                continue
            try:
                shutil.copy2(src, dst)
            except OSError as e:
                messagebox.showerror("Błąd", str(e))
        self.refresh_mods()

    def toggle_mods(self):
        sel = self.mods_tree.selection()
        if not sel:
            messagebox.showinfo("Mody", "Zaznacz mod na liście.")
            return
        for fn in sel:
            path = os.path.join(MODS_DIR, fn)
            new = path[:-9] if fn.lower().endswith(".disabled") else path + ".disabled"
            try:
                os.rename(path, new)
            except OSError as e:
                messagebox.showerror("Błąd", f"Nie udało się zmienić {fn}:\n{e}")
        self.refresh_mods()

    def delete_mods(self):
        sel = self.mods_tree.selection()
        if not sel:
            messagebox.showinfo("Mody", "Zaznacz mod na liście.")
            return
        if messagebox.askyesno("Usuń mody", f"Na pewno usunąć zaznaczone mody ({len(sel)})?"):
            for fn in sel:
                try:
                    os.remove(os.path.join(MODS_DIR, fn))
                except OSError as e:
                    messagebox.showerror("Błąd", str(e))
            self.refresh_mods()

    def open_mods(self):
        if not os.path.exists(MODS_DIR):
            os.makedirs(MODS_DIR)
        os.startfile(MODS_DIR)


def main():
    load_config()
    apply_paths()
    root = tk.Tk()
    root.title("Minecraft Server — tunel bore")
    root.geometry("980x720")
    root.minsize(900, 640)
    root.configure(bg=BG)
    current = {"app": None}

    def start_manager():
        if current["app"] is not None:
            current["app"].alive = False
        for w in root.winfo_children():
            w.destroy()
        apply_paths()
        app = LiteManager(root)
        app.reload_ui = start_manager
        app.new_server_ui = start_new_server
        current["app"] = app

    def start_new_server():
        if current["app"] is not None:
            current["app"].alive = False
        old = CONFIG.get("server_dir") or ""
        for w in root.winfo_children():
            w.destroy()
        SetupWizard(root, on_done=start_manager, new_server=True, old_dir=old, on_cancel=start_manager)

    if CONFIG.get("setup_done") and os.path.exists(JAR_FILE):
        start_manager()
    else:
        if CONFIG.get("setup_done"):
            messagebox.showwarning("Brak plików serwera", "Nie znaleziono plików serwera (mogły zostać usunięte). "
                                                          "Uruchamiam kreator instalacji ponownie.")
            CONFIG["setup_done"] = False
        SetupWizard(root, on_done=start_manager)
    root.mainloop()


if __name__ == "__main__":
    main()
