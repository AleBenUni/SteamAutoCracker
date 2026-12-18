# SteamAutoCracker GUI v3.0.0

Strumento desktop Windows per automatizzare configurazione, backup/ripristino e gestione di emulatori Steam, unlocker DLC e rimozione SteamStub (tramite `Steamless`).

## Funzionalità principali
- **Interfaccia moderna (Dark / Light, IT / EN)**: controlli anti-aliased custom (`RoundedButton`, `RoundedEntry`, `RoundedPanel`, `ModernScrollbar`), icone High-DPI, tema scuro e lingua italiana predefiniti.
- **Libreria Steam locale**: rileva automaticamente i giochi installati leggendo il registro di Windows, `libraryfolders.vdf` e i manifest `appmanifest_*.acf`, con filtro live e navigazione da tastiera.
- **Ricerca live su Steam Store**: risolve AppID e nome tramite `storesearch` / `appdetails` e recupera i DLC con paginazione automatica.
- **Updater integrato (`Aggiorna API`)**: scarica e aggiorna direttamente da GitHub le release più recenti di:
  - **Goldberg (`gbe_fork`)** — archivio `.7z` (richiede 7-Zip installato)
  - **SmokeAPI** — unlocker DLC open-source
  - **Steamless CLI** — rimozione SteamStub DRM con pre-scan PE (`.bind`)
- **Backup e ripristino atomici**: usa `os.replace` per evitare perdite di file originali in caso di errore I/O; supporto `BakSuffix`, `GameEXE` e ripristino case-insensitive.
- **Modalità CLI headless**: eseguibile anche da terminale con `--dir`, `--appid`, `--crack`, `--restore`, `--no-steamless`.
- **Nessuna dipendenza da `pywin32`**: lettura della versione DLL tramite `ctypes` nativo (`version.dll`).

## Struttura del repository
Il repository contiene solo il codice sorgente e i **template di configurazione** di `sac_emu/`. I binari di terze parti (`.dll` / `.exe`) e l'eseguibile compilato sono esclusi tramite `.gitignore`.

```text
.
├── src/
│   ├── steamAutoCracker.py
│   ├── appIcon.ico
│   └── sacLib/
│       ├── emuUpdater.py
│       ├── fileVersion.py
│       ├── i18n.py
│       ├── steamHelpers.py
│       └── uiWidgets.py
├── sac_emu/                 # Solo template config (.ini/.json/.txt) nel repo
├── Steamless_CLI/           # Popolato tramite Updater o GitHub Release
├── build.ps1                # Script di build PyInstaller
├── requirements.txt
├── LICENSE
└── README.md
```

## Avvio rapido (Release pronta all'uso)
1. Scarica il pacchetto `.zip` completo dalla sezione **Releases** di GitHub.
2. Estrai tutto in una cartella a tua scelta.
3. Avvia `steamAutoCracker.exe`.

## Avvio da sorgente
Requisiti: Windows 64-bit, Python 3.10+ (con `tkinter`), opzionalmente [7-Zip](https://www.7-zip.org/) per aggiornare `gbe_fork`.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python src\steamAutoCracker.py
```

Al primo avvio da sorgente, apri **Aggiorna API → Aggiorna tutto** per scaricare `gbe_fork`, `SmokeAPI` e `Steamless CLI` nelle rispettive cartelle locali.
Per i profili opzionali (`game_ali213`, `dlc_creamapi`), inserisci manualmente le relative DLL in `sac_emu\<profilo>\files\`.

## Compilazione `.exe` (Windows)
```powershell
pip install pyinstaller
.\build.ps1
```

Lo script genera `steamAutoCracker.exe` nella root del progetto usando `--onefile --noconsole` e l'icona multi-risoluzione `src\appIcon.ico`.

## Uso da CLI
```powershell
steamAutoCracker.exe --dir "D:\Games\NomeGioco" --appid 123456 --crack game_goldberg
steamAutoCracker.exe --dir "D:\Games\NomeGioco" --restore
```

Opzioni disponibili:
- `--dir <path>`: cartella del gioco target
- `--appid <id>`: Steam AppID (opzionale con `--restore`)
- `--crack <profilo>`: `game_ali213`, `game_goldberg`, `dlc_creamapi`, `dlc_smokeapi`
- `--restore`: ripristina i backup nella cartella indicata
- `--no-steamless`: disabilita Steamless per questa esecuzione

## Licenza e crediti
- Distribuito sotto **BSD 3-Clause License** — vedi [LICENSE](LICENSE).
- Componenti esterni supportati tramite updater: `Detanup01/gbe_fork`, `acidicoala/SmokeAPI`, `atom0s/Steamless`.
