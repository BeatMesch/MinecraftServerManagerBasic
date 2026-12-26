<h1 align="center">Minecraft Server Manager BASIC</h1>

<p align="center">
  <b>Darmowy, lekki menedżer serwera Minecraft w Pythonie — wersja podstawowa (Lite).</b><br>
  Kreator instalacji, konsola, panel modów i pluginów, szybkie polecenia<br>
  i adres dla znajomych przez tunel bore — bez przekierowania portów.
</p>

<p align="center">
  <a href="https://github.com/BeatMesch/MinecraftServerManagerBasic/releases/download/v1.0/app_lite.py"><b>⬇️ Pobierz Minecraft Server Manager BASIC (wersja 1.0)</b></a>
  ·
  <a href="https://github.com/BeatMesch/MinecraftServerManagerBasic/releases">Wszystkie wydania</a>
</p>

<p align="center">
  <img src="screenshots/screenshot-home.png" alt="Zakładka Serwer w Minecraft Server Manager BASIC" width="800">
</p>

---

## ✨ Co potrafi

**🧙 Kreator instalacji**
Przy pierwszym uruchomieniu kreator prowadzi krok po kroku w 5 etapach: powitanie, folder serwera, typ i wersja Minecrafta, ustawienia (nazwa serwera, liczba graczy, RAM 1–5 GB, tryb gry, trudność, online-mode, EULA) i instalacja. Obsługiwane typy: **Vanilla, Paper, Spigot / Bukkit, Purpur, Fabric, Quilt, Forge i NeoForge** — pliki pobierają się automatycznie z oficjalnych źródeł (Mojang, Fabric, Paper i inne), a Spigot buduje się lokalnie przez BuildTools. Jeśli nie masz Javy w wymaganej wersji, program pobierze ją sam (Eclipse Temurin, bez instalatora i bez praw administratora).

**🖥 Serwer**
Przyciski **Start / Stop**, przydział **RAM 1–5 GB**, status i czas działania, konsola z logami na żywo (kolorowane: informacje, ostrzeżenia, błędy, komendy) oraz pole do wpisywania komend z historią (strzałki góra/dół).

**🌍 Adres dla znajomych — tunel bore**
Serwer jest dostępny z internetu wyłącznie przez tunel [bore](https://github.com/ekzhang/bore) (publiczny przekaźnik bore.pub) — **bez konta, bez przeglądarki i bez przekierowania portów na routerze**. Narzędzie bore pobiera się automatycznie przy pierwszym starcie, a gotowy adres dla znajomych pojawia się w aplikacji i da się go skopiować jednym kliknięciem.

**🧩 Mody / Pluginy**
Panel dodatków dopasowany do typu serwera: lista plików `.jar` z folderu `mods` albo `plugins`, dodawanie z dysku, włączanie i wyłączanie (plik `.jar.disabled`), usuwanie oraz otwieranie folderu. Zmiany obowiązują po restarcie serwera.

**⚡ Szybkie polecenia**
Podstawowe komendy jednym kliknięciem: dzień, noc, pogoda (słońce/deszcz), zapis świata i lista graczy.

**🆕 Nowy serwer i 🔄 zmiana wersji**
Przycisk „Nowy serwer…” tworzy zupełnie nowy serwer (stary jest usuwany dopiero po udanej instalacji nowego), a „Zmień wersję…” pozwala zmienić typ i wersję Minecrafta z zachowaniem świata.

<p align="center">
  <img src="screenshots/screenshot-wizard.png" alt="Kreator instalacji serwera" width="800">
</p>

<p align="center">
  <img src="screenshots/screenshot-plugins.png" alt="Zakładka Pluginy" width="800">
</p>

<p align="center">
  <img src="screenshots/screenshot-quick.png" alt="Zakładka Szybkie polecenia" width="800">
</p>

---

## 📥 Instalacja

Wymagania: **Windows** oraz **Python 3.10+** (z tkinterem — na Windows jest w standardowej instalacji z [python.org](https://www.python.org/downloads/)). Java i narzędzie bore pobiorą się automatycznie, jeśli będą potrzebne.

1. Pobierz `app_lite.py` ze [strony wydań](https://github.com/BeatMesch/MinecraftServerManagerBasic/releases).
2. Uruchom:

```bash
python app_lite.py
```

Aplikacja używa tylko biblioteki standardowej Pythona — nie trzeba nic doinstalowywać.

Konfiguracja zapisuje się w folderze `%APPDATA%\MinecraftServerManagerLite` (tam też trafiają pobrana Java i bore), a pliki serwera domyślnie w folderze `MinecraftServer` w katalogu domowym użytkownika (folder wybierasz w kreatorze). Przy pierwszym uruchomieniu program potrafi przejąć aktywny serwer ze zwykłej lub Ultra wersji menedżera, jeśli taką masz.

> To wersja podstawowa (Basic/Lite): jeden serwer, trzy zakładki i tunel bore. Jeśli potrzebujesz wielu serwerów, graczy, backupów, automatyzacji i wyszukiwarki Modrinth, zobacz [Minecraft Server Manager ULTRA](https://github.com/BeatMesch/MinecraftServerManagerUltra).

---

## 🛠️ Uruchomienie ze źródeł

```bash
git clone https://github.com/BeatMesch/MinecraftServerManagerBasic.git
cd MinecraftServerManagerBasic
python app_lite.py
```

Cała aplikacja to jeden plik `app_lite.py` (ok. 2 800 linii) — łatwo go przejrzeć, zmienić i udostępnić dalej.

---

## 🧱 Technologie

- [Python](https://www.python.org) + Tkinter — interfejs (tylko biblioteka standardowa)
- [bore](https://github.com/ekzhang/bore) / bore.pub — tunel TCP z adresem dla znajomych, bez konta i bez otwierania portów
- [Mojang Piston Meta](https://piston-meta.mojang.com), [Fabric Meta](https://meta.fabricmc.net), Paper, Purpur, Quilt, Forge i NeoForge — wersje i pliki serwera
- [Eclipse Temurin](https://adoptium.net) — Java pobierana automatycznie, gdy brakuje jej w systemie

---

## ⚖️ Zastrzeżenia

Minecraft Server Manager BASIC nie jest produktem Mojanga ani Microsoftu i nie jest z nimi powiązany. Minecraft jest znakiem towarowym Mojang AB. Program pobiera pliki serwera z oficjalnych źródeł i pomaga je uruchamiać — korzystanie z serwera podlega zasadom EULA Minecrafta. Adres przez tunel bore.pub jest publiczny: podawaj go tylko osobom, które chcesz wpuścić na serwer.

## 📄 Licencja

[MIT](LICENSE)
