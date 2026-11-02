# Spend Taxonomy RAG

Backend locale per classificare righe di ordini di acquisto in una tassonomia
**L1 → L2 → L3 → L4**, con ricerca semantica e fonti verificabili.

## Stato dell'implementazione

- Import CSV canonico, anteprima e deduplicazione per ID ordine/riga.
- SQLite con migrazione dal primo scaffold, cataloghi L1 versionati e immutabili.
- Cache embedding float32 persistente, separata per modello/revisione/task/dimensione.
- Indicizzazione riprendibile e ricerca coseno esatta con riferimenti alle righe.
- Proposte L1 basate su similarità e margine; scoperta L2/L3 con UMAP/HDBSCAN,
  etichette estratte dai termini del corpus, gestione di piccoli gruppi/outlier.
- Revisione manuale, aggiunta L2/L3, storico delle modifiche e controllo dei conflitti.
- Export JSON/CSV che conserva L4 esattamente, inclusi spazi e newline.
- Risposte **estrattive** con citazioni e astensione sotto soglia. Non è ancora
  configurato un LLM generativo per sintetizzare le risposte.

I test verificano il flusso con dati sintetici e servizi controllati. **Il modello
reale, il clustering sulle librerie analytics e le immagini Docker non sono stati
eseguiti su questa macchina**: GPU occupata e RAM limitata. Non sono dichiarate
metriche di accuratezza sui dati aziendali. UI di prodotto ed estrazione automatica
PDF/DOCX/XLSX restano nel piano di sviluppo.

| Livello | Regola |
| --- | --- |
| L1 | Baseline aziendale versionata; nessuna modifica automatica |
| L2 | Famiglia proposta dai gruppi del corpus |
| L3 | Sottofamiglia proposta dentro L2 |
| L4 | Testo originale della singola riga d'ordine, con fonte |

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

## Porte e avvio API

Non arrestare altri servizi per liberare porte. Il servizio usa **loopback e una
porta assegnata automaticamente**. Lo script riserva il socket fino all'avvio,
senza intervallo tra controllo e utilizzo:

```bash
# Verifica soltanto: nessun server avviato
python3.12 scripts/serve.py --check

# Avvio futuro dell'API leggera; stampa URL e porta effettivi
uv run --frozen --extra api python scripts/serve.py

# Porta fissa opzionale: se occupata, fallisce senza toccare altri processi
uv run --frozen --extra api python scripts/serve.py --port 18080
```

Lo script funziona anche da un'altra directory se invocato col percorso assoluto;
il suo database di default resta nella cartella `data/` del progetto. `.env` è
letto da Compose; per CLI e script locali usare variabili d'ambiente esportate.
L'API interattiva è disponibile a `/docs`, sull'URL stampato. Il dettaglio degli
endpoint e delle revisioni è in [workflow](docs/workflow.md).

## Docker, da avviare quando ci saranno risorse

Nessun profilo parte implicitamente. Gli embedding sono accessibili soltanto
sulla rete Docker; `8080` nel container non occupa la porta `8080` dell'host.

```bash
# API senza inferenza, con porta host automatica
# Non eseguito durante l'implementazione
 docker compose --profile dev up --build -d api
 docker compose port api 8000

# Test offline nel container, senza rete esterna
 docker compose --profile test run --build --rm tests

# Piano download: non scarica
python3.12 scripts/fetch_models.py

# Solo quando pronti per inferenza reale
python3.12 scripts/fetch_models.py --download
ENABLE_INFERENCE=true INSTALL_ANALYTICS=true API_MEMORY_LIMIT=2g \
  docker compose --profile dev --profile inference up --build -d
```

Il budget di 2 GiB per API analytics e per embedding è iniziale, non misurato.
`INSTALL_ANALYTICS=true` è un argomento di build; cambiarlo richiede ricostruzione.
Il servizio llama.cpp resta CPU con due thread, senza accesso alla GPU. `API_PORT`
può fissare una porta host; se occupata Docker rifiuta l'avvio.

Per un client CLI sull'host, esporre gli embedding solo mediante overlay esplicito:

```bash
docker compose -f compose.yaml -f compose.host-embeddings.yaml \
  --profile inference up --build -d embeddings
docker compose -f compose.yaml -f compose.host-embeddings.yaml port embeddings 8080
# Impostare EMBEDDING_BASE_URL=http://127.0.0.1:PORTA_STAMPATA e ENABLE_INFERENCE=true
```

Il solo `ENABLE_INFERENCE=true` non scarica modelli e non avvia server. Serve un
endpoint llama.cpp già pronto. I testi oltre 2000 token, prefisso incluso, sono
rifiutati tramite `/tokenize` senza troncamenti; il chunking documentale è futuro.

## Flusso con inferenza disponibile

```bash
# CLI: richiede ambiente/endpoint configurati come sopra
uv run --frozen --extra api spend-rag index
uv run --frozen --extra api spend-rag search 'licenze sviluppo software'
uv run --frozen --extra api spend-rag answer 'Quali ordini riguardano i server?'

# Discovery richiede l'extra analytics; non installarlo finché non servono le prove ML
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
