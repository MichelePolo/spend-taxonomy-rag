# Installazione offline su Windows con Docker Desktop e WSL2

Il pacchetto trasferisce l'installazione esistente: codice e documentazione,
database SQLite con cataloghi, tassonomie, revisioni, sorgenti e indici,
proposte locali, pesi EmbeddingGemma, file originali, report e trascrizione del video.
Le immagini Docker includono API, interfaccia, llama.cpp CPU e librerie analytics
e ingestion. Non occorrono Python, Git, compilatori o download sulla destinazione.
L'inclusione delle librerie PDF/DOCX non aggiunge parser applicativi: i formati
supportati rimangono quelli della guida `docs/ingestion.md`.

Questo documento viene copiato come `LEGGIMI-OFFLINE.md` nella radice del pacchetto.
Nel repository, le altre guide si trovano in questa stessa directory `docs/`.

## Prerequisiti del PC aziendale

- Windows su CPU **Intel/AMD x86_64**, con virtualizzazione abilitata.
- Docker Desktop avviato in modalità **container Linux**, backend WSL2.
- Una distribuzione WSL2 (ad esempio Ubuntu), con integrazione Docker Desktop
  abilitata in Settings → Resources → WSL Integration. Nel suo terminale devono
  funzionare `docker info` e `docker compose version`.
- Come dimensionamento iniziale, riservare circa **6 GB disponibili in WSL2**
  e **10 GB di disco libero** per archivio, estrazione, immagini e dati.
  I due servizi hanno limiti predefiniti di 2 GB ciascuno; clustering estesi
  possono richiedere un limite API maggiore. Non serve una GPU.

Docker Desktop, WSL2 e la distribuzione Linux sono prerequisiti esterni al
pacchetto: devono essere predisposti dall'IT prima di lavorare senza Internet.
Le immagini incluse sono `linux/amd64`; questo pacchetto non è per Windows ARM.

## Trasferimento e prima installazione

Trasferire **entrambi** i file `.tar.gz` e `.tar.gz.sha256`. Il pacchetto contiene
dati aziendali reali: usare il canale di trasferimento aziendale, non caricarlo
nel repository GitHub. L'archivio non è cifrato.

Aprire il terminale della distribuzione **WSL2**. Impostare il percorso del file
copiato, poi verificare ed estrarre nella propria home Linux:

```bash
# Sostituire NOME e DATA con il percorso effettivo del file trasferito.
ARCHIVIO='/mnt/c/Users/NOME/Downloads/spend-rag-offline-DATA.tar.gz'
cd "$(dirname "$ARCHIVIO")"
sha256sum --check "$(basename "$ARCHIVIO").sha256"

# Usare una directory nuova, per non sovrascrivere installazioni precedenti.
DESTINAZIONE="$HOME/spend-rag-installazione"
mkdir "$DESTINAZIONE"
tar -xzf "$ARCHIVIO" -C "$DESTINAZIONE" --no-same-owner
cd "$DESTINAZIONE/$(basename "$ARCHIVIO" .tar.gz)"

bash offline.sh install
bash offline.sh start
```

`install` verifica i checksum e importa le immagini con `docker image load`.
`start` controlla identità delle immagini e presenza dei dati, avvia i servizi
senza build né pull, attende gli healthcheck e stampa l'URL da aprire nel browser
Windows. Il primo caricamento del modello può richiedere qualche minuto.

Conservare l'archivio originale come punto di ripristino. La verifica globale
`bash offline.sh verify` riguarda il pacchetto **appena estratto**: dopo import,
ricerche semantiche o revisioni il DB cambia legittimamente. Non rieseguire
`install` sulla copia operativa modificata; usare `start`.

L'API ascolta soltanto su `127.0.0.1`, su una porta assegnata da Docker senza
interferire con servizi esistenti. Gli embedding sono esposti solo nella rete
Docker interna, che non ha accesso a Internet. L'API ha inoltre una rete per
pubblicare la porta locale, con masquerading disabilitato. Tutti i pesi e le
dipendenze sono locali; non sono necessarie connessioni a servizi cloud.
Se l'IT ha abilitato l'inoltro localhost standard di WSL2, l'URL è raggiungibile
direttamente dal browser Windows.

## Uso quotidiano

Eseguire i comandi dalla directory del pacchetto, oppure specificare il percorso
completo di `offline.sh`: lo script funziona da qualsiasi directory.

```bash
bash offline.sh start    # avvio; mostra anche l'URL corrente
bash offline.sh url      # recupera l'URL, la porta può cambiare dopo un arresto
bash offline.sh status
bash offline.sh logs
bash offline.sh stop     # rimuove container e rete, conserva immagini e dati
```

Per una porta esplicita **già verificata libera**:

```bash
API_PORT=8766 bash offline.sh start
```

Il catalogo già presente è navigabile subito: non reimportare le sorgenti e non
rigenerare tassonomie per il semplice trasferimento. `manifest.json` registra
commit, schema, conteggi, modello e ID delle immagini della consegna.

```bash
bash offline.sh cli catalogues
bash offline.sh cli index-status
bash offline.sh cli search 'licenze software' --top-k 5
```

Le proposte L2/L3 mantengono il loro stato originale e richiedono revisione.
L4 rimane la descrizione originale. La ricerca semantica usa i pesi locali;
le risposte RAG restano estrattive, senza un LLM generativo aggiunto.

## Nuovi dati, export e pipeline

`incoming/` è disponibile come `/incoming` in sola lettura nei container;
`exports/` come `/exports` scrivibile. La directory del pacchetto è consultabile
in `/workspace` in sola lettura; il database operativo è in `/app/data`.

Per un CSV nel formato canonico, dopo averlo copiato in `incoming/`:

```bash
bash offline.sh cli validate-csv /incoming/nuovi-ordini.csv
bash offline.sh cli import-csv /incoming/nuovi-ordini.csv
bash offline.sh cli index
# Ricostruire poi un nuovo catalogo secondo la guida aggiunta contenuti.
```

Per eseguire esplicitamente la pipeline del pacchetto XLSX/TXT riconosciuto:

```bash
bash offline.sh exec python /app/scripts/run_corpus.py \
  --embedding-url http://embeddings:8080 \
  --sources /workspace/official_sources \
  --data-dir /app/data --output-dir /exports/corpus_run
```

La pipeline può richiedere più RAM: fermare solo questa installazione e avviarla
con un limite adeguato alle risorse disponibili, per esempio
`API_MEMORY_LIMIT=8g bash offline.sh start`. Non lanciare job concorrenti sullo
stesso DB. I job CLI e la pipeline non condividono il lock HTTP dell'API.
Il software usa mount di filesystem WSL2 per evitare il costo del filesystem
Windows, come suggerito nelle [best practice Docker per WSL2](https://docs.docker.com/desktop/features/wsl/best-practices/).

## Backup e rimozione

Per un backup completo semplice: terminare i job, eseguire `bash offline.sh stop`,
poi copiare la directory intera. Per backup a caldo usare la SQLite Backup API
descritta nella guida `docs/portability.md`; non copiare soltanto il file SQLite
mentre ci sono scritture.

Per rimuovere il runtime eseguire `stop`, poi eventualmente rimuovere **solo** i
due tag elencati in `IMAGES.txt` con `docker image rm`. I dati sono file locali:
non vengono eliminati da `stop`. Non usare comandi globali `docker system prune`.

## Preparazione di una nuova consegna sulla workstation sorgente

Questa sezione richiede Internet solo durante la build, se le dipendenze non sono
in cache. Il PC di destinazione non esegue questi passaggi.

```bash
docker build --target api --build-arg INSTALL_ANALYTICS=true \
  --build-arg INSTALL_INGESTION=true -t spend-taxonomy-rag-api:offline-VERSIONE .
docker build -f docker/Dockerfile.llama \
  -t spend-taxonomy-rag-embeddings:offline-VERSIONE .
python3 scripts/prepare_offline.py \
  --api-image spend-taxonomy-rag-api:offline-VERSIONE \
  --embedding-image spend-taxonomy-rag-embeddings:offline-VERSIONE
```

Prima della consegna sospendere i job e committare il codice. Il preparatore usa
la Backup API anche per i DB nei report, verifica integrità e riferimenti, controlla
il checksum dei pesi e l'architettura delle immagini. Esporta il codice tracciato
e il submodule upstream, conservando le licenze; esclude `.git`, `.venv`, `.env`
locali, cache Python e precedenti consegne. Produce `artifacts/offline/NOME/`,
`NOME.tar.gz` e `NOME.tar.gz.sha256`, senza avviare servizi.

L'archivio contiene immagini pronte per eseguire tutte le funzioni attuali e il
codice per lo sviluppo. Una **nuova build** con dipendenze diverse non è garantita
offline: bisogna prepararne una nuova consegna dalla workstation connessa.
Gli script forzano le opzioni documentate di [Compose up](https://docs.docker.com/reference/cli/docker/compose/up/)
`--no-build --pull never --wait`.
