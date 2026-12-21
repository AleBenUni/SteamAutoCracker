# SteamAutoCracker

Applicazione Windows per applicare e gestire emulatori Steam, sblocco DLC, rimozione SteamStub (`Steamless`) e backup/ripristino dei file di gioco.

## Funzionalità principali
- **Interfaccia Dark / Light e IT / EN** (`Dark` + `IT` predefiniti).
- **Libreria Steam locale**: rileva automaticamente i giochi installati sul PC.
- **Ricerca Steam Store live**: recupera automaticamente nome, AppID e lista completa dei DLC.
- **Tutto già incluso**: `ALI213`, `Goldberg (gbe_fork)`, `CreamAPI`, `SmokeAPI` e `Steamless CLI` sono pronti all'uso nel pacchetto.
- **Updater integrato (`Aggiorna API`)**: aggiornamento opzionale da GitHub per `Goldberg (gbe_fork)`, `SmokeAPI` e `Steamless CLI` senza dipendenze esterne.
- **Collegamenti automatici**: dopo la crack sanifica/crea automaticamente i collegamenti diretti `.lnk` nel Menu Start e sul Desktop (rimuovendo `steam://rungameid` e conservando l'icona Steam), configurabile in *Impostazioni*.
- **Backup e ripristino**: salvataggio automatico dei file originali prima di ogni modifica e ripristino rapido.
- **Modalità CLI**: utilizzabile anche da riga di comando.

## Avvio rapido (Release)
1. Scarica `SteamAutoCracker-windows-x64.zip` dalla sezione **Releases**.
2. Estrai tutto in una cartella a tua scelta.
3. Avvia `steamAutoCracker.exe`.

*(Per l'aggiornamento di `Goldberg` tramite **Aggiorna API**, se Windows Defender blocca l'estrazione aggiungi un'esclusione sulla cartella dell'app).*

## Avvio da sorgente
Requisiti: Windows 64-bit, Python 3.10+.

```powershell
pip install -r requirements.txt
python src\steamAutoCracker.py
```

## Compilazione locale (Windows)
```powershell
pip install -r requirements.txt pyinstaller
powershell -ExecutionPolicy Bypass -File .\build.ps1
```

Genera `steamAutoCracker.exe` nella root del progetto.

## Uso da CLI
```powershell
steamAutoCracker.exe --dir "D:\Games\NomeGioco" --appid 123456 --crack gameGoldberg
steamAutoCracker.exe --dir "D:\Games\NomeGioco" --restore
```

Opzioni:
- `--dir <path>`: cartella del gioco
- `--appid <id>`: Steam AppID (opzionale con `--restore`)
- `--crack <profilo>`: `gameAli213`, `gameGoldberg`, `dlcCreamApi`, `dlcSmokeApi`
- `--restore`: ripristina i backup nella cartella indicata
- `--no-steamless`: disabilita Steamless per questa esecuzione

## Struttura del repository
```text
.
├── src/
│   ├── steamAutoCracker.py
│   ├── appIcon.ico
│   └── sacLib/
├── sacEmu/
├── steamlessCli/
├── build.ps1
├── requirements.txt
├── CHANGELOG.md
├── LICENSE
├── NOTICE
└── README.md
```

## Licenza e crediti
- Autore: Alessandro Benigni ([AleBenUni](https://github.com/AleBenUni))
- Modifiche e nuovi componenti v3.0.0 distribuiti sotto **GNU GPLv3** ([LICENSE](LICENSE)); le parti ereditate dalla v2.2.1 restano sotto **BSD 3-Clause** ([NOTICE](NOTICE)).
- Componenti supportati dall'updater: `Detanup01/gbe_fork`, `acidicoala/SmokeAPI`, `atom0s/Steamless`.
