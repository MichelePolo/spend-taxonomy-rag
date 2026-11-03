# Spend Taxonomy RAG

Catalogo locale per esplorare righe di ordini di acquisto nella tassonomia
**L1 → L2 → L3 → L4**, con interfaccia web, ricerca testuale e semantica e fonti verificabili.

## Documentazione

L'[indice della documentazione](docs/README.md) raccoglie le guide del progetto:

- [Architettura e diagrammi C4 in Mermaid](docs/architecture.md), con viste di
  contesto, container, componenti, codice e deployment.
- [Ingestion](docs/ingestion.md) e [origine delle tassonomie](docs/taxonomy-method.md).
- [Guida all'uso](docs/user-guide.md) e [aggiunta di documenti e nuovi dati](docs/adding-content.md).
- [Portabilità, backup e ripristino](docs/portability.md).
- [Installazione completamente offline su Windows/WSL2](docs/offline-windows.md).
- [Analisi funzionale](docs/functional-analysis.md) e [analisi tecnica](docs/technical-analysis.md).

Le guide descrivono le funzionalità implementate e distinguono le estensioni future.

## Stato dell'implementazione

- Import CSV canonico, anteprima e deduplicazione per ID ordine/riga.
- Import completo del pacchetto XLSX/testo, copie originali nel database,
  provenienza per cella e report delle anomalie. I listini restano riferimenti.
- SQLite con migrazione dal primo scaffold, cataloghi L1 versionati e immutabili.
- Cache embedding float32 persistente, separata per modello/revisione/task/dimensione.
- Indicizzazione riprendibile e ricerca coseno esatta con riferimenti alle righe.
- Proposte L1 basate su similarità e margine; scoperta L2/L3 con UMAP/HDBSCAN,
  etichette estratte dai termini del corpus, gestione di piccoli gruppi/outlier.
- Revisione manuale, aggiunta L2/L3, storico delle modifiche e controllo dei conflitti.
- Export JSON/CSV che conserva L4 esattamente, inclusi spazi e newline.
- Interfaccia web a `/`: selettori L1/L2/L3 e prodotto, conteggi, paginazione,
  suggerimenti ortografici e dettagli con evidenze e descrizione originale.
- Cataloghi versionati con SQLite FTS5: ricerca in testo, etichette, definizioni,
  alias, fornitori e identificativi. Nessun limite top-k per le corrispondenze testuali.
- Prodotti, varianti e riferimenti tecnici distinti dalle attività di acquisto;
  candidati semantici separati e filtrati prima del ranking.
- Risposte **estrattive** con citazioni e astensione sotto soglia. Non è ancora
  configurato un LLM generativo per sintetizzare le risposte.

I test verificano il flusso con dati sintetici e servizi controllati. Il vincolo
iniziale sulle risorse è stato rimosso: import completo, build Docker e inferenza
CPU con il modello reale sono stati eseguiti. Non sono dichiarate metriche di
accuratezza sui dati aziendali. Estrazione PDF/DOCX e supporto a
layout Excel diversi dal pacchetto riconosciuto restano nel piano di sviluppo.

| Livello | Regola |
| --- | --- |
| L1 | Baseline aziendale versionata; nessuna modifica automatica |
| L2 | Famiglia proposta dai gruppi del corpus |
| L3 | Sottofamiglia proposta dentro L2 |
| L4 | Testo originale della singola riga d'ordine, con fonte |

## Catalogo navigabile

Le etichette grezze del clustering sono materiale di analisi. Per navigare il
catalogo si preparano definizioni L2/L3 e termini di evidenza ricavati dal corpus,
salvati come proposta locale, insieme a un registro di prodotti e alias. Il motore
non incorpora una tassonomia aziendale fissa e non approva automaticamente le righe.

```bash
# Dopo import e analisi del corpus; il file reale resta escluso da Git
.venv/bin/python -m spend_rag.cli build-catalogue data/catalogue/proposal.v1.json
.venv/bin/python -m spend_rag.cli catalogues
.venv/bin/python scripts/serve.py
```

Aprire l'URL stampato. La UI usa l'ultima versione del catalogo, anche nel container
Docker dell'API. La ricerca testuale e i selettori funzionano senza modelli; il
pulsante dei candidati semantici usa l'indice EmbeddingGemma già costruito.
Le righe ambigue possono appartenere a più percorsi proposti; quelle prive di
evidenza restano raggiungibili con **Da classificare**. La presenza di un prodotto
nel testo non attesta l'acquisto di una licenza. Per descrizioni prive di riferimenti
espliciti, i candidati semantici richiedono verifica e non garantiscono esaustività.

Il [workflow](docs/workflow.md#catalogo-navigabile-e-ricerca-su-tutti-i-livelli)
descrive definizioni, filtri, revisioni e rigenerazione delle versioni.

## Sviluppo e verifiche leggere

```bash
uv sync --frozen --extra api
make check
make demo
make doctor
```

L'ambiente API non installa NumPy, Torch, Transformers o modelli. `make check`
preferisce `.venv/bin/python` quando disponibile; altrimenti esegue i test standard
library e salta quelli API. La CI verifica anche API e lint, senza pesi o analytics.

```bash
# Funziona ora, senza inferenza: dati sintetici nel database locale ignorato da Git
uv run --frozen --extra api spend-rag import-csv fixtures/orders.synthetic.csv
uv run --frozen --extra api spend-rag import-taxonomy config/taxonomy.example.json
uv run --frozen --extra api spend-rag index-status
uv run --frozen --extra api spend-rag taxonomies
```

Il file L1 di esempio è sintetico. La baseline aziendale reale va sotto `data/`.
Tutti i comandi accettano `--db /percorso/ordini.sqlite3` dopo il sottocomando.

## Pacchetto sorgenti e corpus completo

```bash
uv run --frozen --extra api spend-rag import-sources official_sources
uv run --frozen --extra api spend-rag source-report
uv run --frozen --extra api spend-rag provenance ORDINE ID_RIGA
```

L'import riconosce i tre workbook dalle intestazioni e legge il testo con le
intestazioni L1 numerate. È atomico e idempotente. Conserva i file originali,
le celle (comprese formule e valori memorizzati) e tutte le occorrenze di acquisto.
La provenienza usa hash del file, foglio e numero riga, senza inventare posizioni
ordine native. Un pacchetto modificato richiede un nuovo database di revisione.

L4 proviene dalla descrizione estesa originale, oppure dalla breve se manca
l'estesa. Il vecchio L4 e le proposte L2/L3 restano consultabili nella provenienza.
Gli importi originali sono separati: importo canonico e valuta restano sconosciuti
finché non ne sono confermati i significati. L1 viene versionato dal testo;
non vengono creati codici aziendali fittizi. Dettagli nel [contratto dati](docs/data-contract.md).

Con endpoint locale pronto, questo comando esegue l'intero corpus, senza campionare:

```bash
uv sync --frozen --extra api --extra analytics
.venv/bin/python scripts/run_corpus.py --embedding-url http://127.0.0.1:PORTA_EMBEDDING
```

I percorsi di default dello script sono relativi al progetto, anche se avviato
da un'altra directory. `artifacts/corpus_run/status.json` indica l'avanzamento;
al termine una directory per run contiene tassonomia, manifest ed export JSON/CSV.
`review_catalogue.csv` raccoglie un gruppo per riga, conteggi ed esempi originali
con fonte. `review_summary.json` distingue percorsi completi, outlier e rami piccoli.
Gli embedding completati sono riutilizzati al riavvio. Il clustering propone
etichette estrattive da revisionare; non certifica equivalenza commerciale tra ordini.
Il lanciatore usa minimi distinti: 150 righe per L2 e 15 per L3, modificabili con
`--l2-min-cluster-size` e `--min-cluster-size`. Sono parametri iniziali per un corpus
ampio, non soglie di qualità validate; per corpus piccoli vanno ridotti esplicitamente.

## Porte e avvio API

Non arrestare altri servizi per liberare porte. Il servizio usa **loopback e una
porta assegnata automaticamente**. Lo script riserva il socket fino all'avvio,
senza intervallo tra controllo e utilizzo:

```bash
# Verifica soltanto: nessun server avviato
python3.12 scripts/serve.py --check

# Avvio dell'API leggera; stampa URL e porta effettivi
uv run --frozen --extra api python scripts/serve.py

# Porta fissa opzionale: se occupata, fallisce senza toccare altri processi
uv run --frozen --extra api python scripts/serve.py --port 18080
```

Lo script funziona anche da un'altra directory se invocato col percorso assoluto;
il suo database di default resta nella cartella `data/` del progetto. `.env` è
letto da Compose; per CLI e script locali usare variabili d'ambiente esportate.
L'API interattiva è disponibile a `/docs`, sull'URL stampato. Il dettaglio degli
endpoint e delle revisioni è in [workflow](docs/workflow.md).

## Docker

Nessun profilo parte implicitamente. Gli embedding sono accessibili soltanto
sulla rete Docker; `8080` nel container non occupa la porta `8080` dell'host.

```bash
# API senza inferenza, con porta host automatica
 docker compose --profile dev up --build -d api
 docker compose port api 8000

# Test offline nel container, senza rete esterna
 docker compose --profile test run --build --rm tests

# Piano download: non scarica
python3.12 scripts/fetch_models.py

# Download esplicito e avvio con inferenza reale
python3.12 scripts/fetch_models.py --download
ENABLE_INFERENCE=true INSTALL_ANALYTICS=true API_MEMORY_LIMIT=2g \
  docker compose --profile dev --profile inference up --build -d
```

Il budget di 2 GiB per API analytics e per embedding è un limite configurabile.
`INSTALL_ANALYTICS=true` è un argomento di build; cambiarlo richiede ricostruzione.
Il servizio llama.cpp usa CPU con due thread di default, senza accesso alla GPU.
`EMBEDDING_THREADS`, `EMBEDDING_CPUS` ed `EMBEDDING_MEMORY_LIMIT` regolano le risorse.
`API_PORT`
può fissare una porta host; se occupata Docker rifiuta l'avvio.

Per un client CLI sull'host, esporre gli embedding solo mediante overlay esplicito:

```bash
docker compose -f compose.yaml -f compose.host-embeddings.yaml \
  --profile inference up --build -d embeddings
docker compose -f compose.yaml -f compose.host-embeddings.yaml port embeddings 8080
# Impostare EMBEDDING_BASE_URL=http://127.0.0.1:PORTA_STAMPATA e ENABLE_INFERENCE=true
```

Per condividere con l'API Docker il database importato sull'host, applicare anche
`compose.local-data.yaml`; altrimenti l'API usa un volume Docker separato:

```bash
LOCAL_UID=$(id -u) LOCAL_GID=$(id -g) API_MEMORY_LIMIT=2g ENABLE_INFERENCE=true \
  docker compose -f compose.yaml -f compose.local-data.yaml --profile dev up -d api
docker compose -f compose.yaml -f compose.local-data.yaml port api 8000
```

Il bind mount usa l'utente proprietario di `data/`, senza cambiare i permessi dei
file. I dati aziendali restano esclusi sia da Git sia dalle immagini Docker.

La pipeline completa può essere eseguita anche nel container, con immagine API
costruita usando `INSTALL_ANALYTICS=true` e servizio `embeddings` pronto:

```bash
mkdir -p artifacts
LOCAL_UID=$(id -u) LOCAL_GID=$(id -g) API_MEMORY_LIMIT=4g \
  docker compose -f compose.yaml -f compose.local-data.yaml --profile dev run --rm \
  -v "$PWD/official_sources:/app/official_sources:ro" \
  -v "$PWD/artifacts:/app/artifacts" api \
  python scripts/run_corpus.py --embedding-url http://embeddings:8080
```

Il job salva gli stessi artefatti dell'esecuzione host. Non lanciare entrambe le
modalità contemporaneamente sullo stesso archivio.

Il solo `ENABLE_INFERENCE=true` non scarica modelli e non avvia server. Serve un
endpoint llama.cpp già pronto. I testi oltre 2000 token, prefisso incluso, sono
rifiutati tramite `/tokenize` senza troncamenti; il chunking documentale è futuro.

## Flusso con inferenza disponibile

```bash
# CLI: richiede ambiente/endpoint configurati come sopra
uv run --frozen --extra api spend-rag index
uv run --frozen --extra api spend-rag search 'licenze sviluppo software'
uv run --frozen --extra api spend-rag answer 'Quali ordini riguardano i server?'

# Discovery richiede l'extra analytics
uv sync --frozen --extra api --extra analytics
uv run --frozen --extra api --extra analytics spend-rag discover synthetic-v0
# Il comando restituisce un run ID; seguirà revisione umana, non auto-approvazione
uv run --frozen --extra api --extra analytics spend-rag export RUN_ID --output data/export.json
```

Quando si usa `uv run`, conservare gli extra necessari: omettere `--extra analytics`
può rimuovere tali dipendenze dall'ambiente sincronizzato.

## Riferimenti scaricati

[GemmaDesk](https://github.com/GarauGarau/GemmaDesk), citato nella descrizione del
[video di Alessio Garau](https://www.youtube.com/watch?v=a3phbLhwR9s), è disponibile
in `references/GemmaDesk` come submodule fissato. Include script e codice originali.
La trascrizione automatica italiana con timestamp è locale in
`references/video/transcript.it.txt`, esclusa da Git insieme ai sottotitoli JSON.

```bash
git submodule update --init --depth 1
python3.12 scripts/fetch_video_transcript.py
```

Non eseguire il setup upstream finché non si vogliono scaricare i pesi e compilare.
Il codice upstream mantiene AGPL-3.0; il codice nuovo è separato e non ha ancora una
licenza di distribuzione assegnata. Dati reali, pesi, database e segreti sono esclusi
da Git e dal contesto Docker.

Ulteriori dettagli: [architettura](docs/architecture.md), [contratto dati](docs/data-contract.md),
[piano di verifica](docs/development-plan.md), [fonti](docs/sources.md).
