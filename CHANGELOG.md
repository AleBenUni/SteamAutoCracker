# Changelog

## [3.0.0] - 2026-12-18

### Novità principali
- Nuova UI verticale con tema **Scuro / Chiaro** e lingua **Italiano / Inglese** (`Dark` + `IT` predefiniti).
- Widget custom anti-aliased (`RoundedButton`, `RoundedEntry`, `RoundedPanel`, `ModernScrollbar`, icone radio/checkbox 4x) e icona app High-DPI.
- **Libreria Steam locale**: scansione in background da registro Windows, `libraryfolders.vdf` e `appmanifest_*.acf`, con filtro live e navigazione da tastiera.
- **Ricerca Steam Store live**: sostituito il vecchio endpoint `GetAppList/v2` con `storesearch` + paginazione completa dei DLC.
- **Pacchetto completo pronto all'uso**: `SteamAutoCracker-windows-x64.zip` include già `gameAli213`, `gameGoldberg`, `dlcCreamApi`, `dlcSmokeApi` e `steamlessCli`.
- **Updater integrato (`Aggiorna API`)**: aggiornamento opzionale da GitHub per `Goldberg (gbe_fork)` (estrazione `.7z` con `tar.exe` nativo Windows, zero dipendenze esterne), `SmokeAPI` e `Steamless CLI` (con protezione Zip Slip).
- **Modalità CLI headless**: `--dir`, `--appid`, `--crack`, `--restore`, `--no-steamless`.

### Sicurezza e stabilità
- Rimossa la dipendenza da `pywin32` (lettura versione DLL tramite `ctypes` nativo).
- Esecuzione sicura di `Steamless.CLI.exe` senza `shell=True` e senza spostamento dell'`.exe` fuori dalla cartella del gioco.
- Sostituzioni atomiche con `os.replace` per Steamless, re-crack e ripristino backup.
- Thread-safety UI con coda dedicata (`_UI_QUEUE`), `requests.Session` per-thread e percorsi ancorati ad `APP_DIR` / `RES_DIR`.
