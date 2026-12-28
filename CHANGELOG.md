# Changelog

## [3.1.0]

### Novità e miglioramenti
- **Notifica aggiornamenti app**: controllo silenzioso all'avvio tramite GitHub Releases, con pulsante discreto nella finestra principale per aprire la pagina della release disponibile.
- **Annullamento ricerca**: pulsante *Annulla* durante le ricerche sullo Steam Store per interrompere subito richieste lente o in retry.
- **Apertura rapida cartella**: il percorso della cartella selezionata è cliccabile per aprirlo direttamente in Esplora File.
- **Metadati Windows (`VSVersionInfo`)**: versione, nome prodotto, autore e licenza integrati in `steamAutoCracker.exe`, con versione centralizzata nel sorgente.
- **Licenza e pacchetto release**: passaggio a **GNU GPLv3** (`v3.0.0+`) con `NOTICE` incluso nell'archivio, nuovo formato `SteamAutoCracker.zip` e checksum **SHA-256** riportato direttamente nelle note della release.
- **Qualità e CI**: aggiunta suite di test `unittest` e workflow GitHub Actions dedicato per la verifica automatica su `main`.

## [3.0.0]

Prima release di **SteamAutoCracker**.

### Funzionalità principali
- Interfaccia con tema **Scuro / Chiaro** e lingua **Italiano / Inglese** (`Dark` + `IT` predefiniti).
- **Libreria Steam locale**: rilevamento automatico dei giochi installati sul PC.
- **Ricerca Steam Store live**: recupero automatico di nome, AppID e lista completa dei DLC.
- **Pacchetto pronto all'uso**: `SteamAutoCracker-windows-x64.zip` include già `ALI213`, `Goldberg (gbe_fork)`, `CreamAPI`, `SmokeAPI` e `Steamless CLI`.
- **Updater integrato (`Aggiorna API`)**: aggiornamento opzionale da GitHub per `Goldberg (gbe_fork)`, `SmokeAPI` e `Steamless CLI` senza dipendenze esterne.
- **Collegamenti automatici**: sanifica/crea automaticamente i collegamenti diretti `.lnk` nel Menu Start e sul Desktop dopo la crack (rimuovendo `steam://rungameid` e conservando l'icona Steam), configurabile in *Impostazioni*.
- **Backup e ripristino**: salvataggio e ripristino sicuro dei file originali.
- **Modalità CLI**: supporto da riga di comando (`--dir`, `--appid`, `--crack`, `--restore`, `--no-steamless`).

[3.1.0]: https://github.com/AleBenUni/SteamAutoCracker/compare/v3.0.0...v3.1.0
[3.0.0]: https://github.com/AleBenUni/SteamAutoCracker/releases/tag/v3.0.0
