# SteamAutoCracker

[![Release](https://img.shields.io/github/v/release/AleBenUni/SteamAutoCracker?label=Release&color=89b4fa)](https://github.com/AleBenUni/SteamAutoCracker/releases/latest)
[![Platform](https://img.shields.io/badge/Windows-10%20%2F%2011-cba6f7)](https://github.com/AleBenUni/SteamAutoCracker/releases/latest)
[![License](https://img.shields.io/github/license/AleBenUni/SteamAutoCracker?color=a6e3a1)](LICENSE)

Applicazione Windows per applicare e gestire emulatori Steam, sblocco DLC, rimozione SteamStub (`Steamless`) e backup/ripristino dei file di gioco.

![SteamAutoCracker](assets/screenshot.png)

## Funzionalità principali
- **Interfaccia Dark / Light e IT / EN** (`Dark` + `IT` predefiniti).
- **Libreria Steam locale**: rileva automaticamente i giochi installati sul PC.
- **Ricerca Steam Store live**: recupera nome, AppID e lista completa dei DLC, con possibilità di annullare la ricerca in corso.
- **Tutto già incluso**: `ALI213`, `Goldberg (gbe_fork)`, `CreamAPI`, `SmokeAPI` e `Steamless CLI` sono pronti all'uso nel pacchetto.
- **Updater integrato (`Aggiorna API`)**: aggiornamento opzionale da GitHub per `Goldberg (gbe_fork)`, `SmokeAPI` e `Steamless CLI` senza dipendenze esterne.
- **Notifica aggiornamenti app**: controllo silenzioso all'avvio tramite GitHub Releases con link diretto alla pagina della nuova versione.
- **Collegamenti automatici**: dopo la crack sanifica/crea automaticamente i collegamenti diretti `.lnk` nel Menu Start e sul Desktop (rimuovendo `steam://rungameid` e conservando l'icona Steam), configurabile in *Impostazioni*.
- **Backup e ripristino**: salvataggio automatico dei file originali prima di ogni modifica e ripristino rapido.
- **Modalità CLI**: utilizzabile anche da riga di comando.

## Avvio rapido
1. Scarica `SteamAutoCracker.zip` dalla sezione [Releases](https://github.com/AleBenUni/SteamAutoCracker/releases/latest).
2. Estrai tutto in una cartella a tua scelta.
3. Avvia `SteamAutoCracker.exe`.

*(Per l'aggiornamento di `Goldberg` tramite **Aggiorna API**, se Windows Defender blocca l'estrazione aggiungi un'esclusione sulla cartella dell'app).*

## Avvio da sorgente e test
Requisiti: Windows 10 / 11 (64-bit), Python 3.10+.

```powershell
python -m pip install -r requirements.txt
python src\steamAutoCracker.py
```

Per eseguire la suite di test:
```powershell
python -m unittest discover -s tests -p "test*.py" -v
```

## Compilazione locale
```powershell
python -m pip install -r requirements.txt pyinstaller
powershell -ExecutionPolicy Bypass -File .\build.ps1
```

Genera `SteamAutoCracker.exe` nella root del progetto.

## Uso da CLI
```powershell
SteamAutoCracker.exe --dir "D:\Games\NomeGioco" --appid 123456 --crack gameGoldberg
SteamAutoCracker.exe --dir "D:\Games\NomeGioco" --restore
```

Opzioni:
- `--dir <path>`: cartella del gioco
- `--appid <id>`: Steam AppID (opzionale con `--restore`)
- `--crack <profilo>`: `gameAli213`, `gameGoldberg`, `dlcCreamApi`, `dlcSmokeApi`
- `--restore`: ripristina i backup nella cartella indicata
- `--no-steamless`: disabilita Steamless per questa esecuzione

## Struttura della repository
```text
SteamAutoCracker/
├── .github/
│   └── workflows/               # Workflow CI e build/pubblicazione Release Windows
├── assets/
│   └── screenshot.png           # Screenshot dell'applicazione per il README
├── src/
│   ├── steamAutoCracker.py      # Applicazione principale (GUI e CLI)
│   ├── appIcon.ico              # Icona multi-risoluzione dell'app
│   ├── versionInfo.txt          # Metadati Windows (VSVersionInfo) per PyInstaller
│   └── sacLib/                  # Moduli interni (versione, updater, Steam, UI, i18n, collegamenti)
├── tests/
│   └── testCore.py              # Suite unittest (i18n, Steam helpers, fileVersion, appUpdater)
├── sacEmu/                      # Emulatori e configurazioni pronti all'uso
├── steamlessCli/                # Steamless CLI e plugin
├── build.ps1                    # Script di compilazione locale con PyInstaller
├── requirements.txt             # Dipendenze Python
├── CHANGELOG.md                 # Cronologia delle release
├── LICENSE                      # Licenza GNU GPLv3
├── NOTICE                       # Attribuzioni e licenza BSD 3-Clause originale
└── README.md                    # Documentazione del progetto
```

## Licenza e crediti
- Autore: Alessandro Benigni ([AleBenUni](https://github.com/AleBenUni))
- Modifiche e nuovi componenti introdotti dalla v3.0.0 in poi (`v3.0.0+`) distribuiti sotto **GNU GPLv3** ([LICENSE](LICENSE)); le parti ereditate dalla v2.2.1 restano sotto **BSD 3-Clause** ([NOTICE](NOTICE)).
- Componenti supportati dall'updater: `Detanup01/gbe_fork`, `acidicoala/SmokeAPI`, `atom0s/Steamless`.
