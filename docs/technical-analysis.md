# Analisi tecnica

## Stack e organizzazione

Python 3.12 è il runtime dichiarato. Il percorso base usa la libreria standard;
FastAPI/Uvicorn sono nell'extra `api`. NumPy, SciPy, scikit-learn, UMAP e HDBSCAN
sono nell'extra `analytics`, importato operativamente durante la scoperta.
`uv.lock` fissa la risoluzione delle dipendenze. Il frontend è HTML/CSS/JavaScript
senza build frontend, CDN o servizi esterni. Gli asset sono inclusi nel package.

L'inferenza è demandata a llama.cpp b11658 con EmbeddingGemma 2 GGUF Q8_0.
Il client Python usa HTTP; non carica Torch o Transformers. Revisioni e checksum
sono elencati nelle [fonti](sources.md) e nella configurazione del progetto.

## Mappa del codice

| Modulo | Responsabilità |
| --- | --- |
| `domain.py` | Contratti `OrderLine`, `TaxonomyNode`, `Assignment` e invarianti |
| `ingestion.py`, `storage.py` | Parsing CSV e persistenza atomica/idempotente |
| `xlsx.py`, `source_bundle.py` | Lettura OOXML, riconoscimento pacchetto, baseline e provenienza |
| `repository.py` | Connessioni SQLite, schema/migrazioni, run e audit |
| `embeddings.py` | Prompt, tokenizzazione, chiamate HTTP e validazione vettori |
| `vectors.py` | Fingerprint, cache float32, ricerca coseno ed estratti citati |
| `discovery.py` | Proposte L1 e clustering gerarchico L2/L3 |
| `catalogue.py` | Proposte per termini, registro entità, snapshot e ricerca FTS |
| `service.py` | Costruzione della cache, export e catalogo di revisione |
| `api.py`, `http_models.py` | Endpoint, richieste, errori e asset statici |
| `cli.py`, `settings.py` | Comandi e configurazione da ambiente |
| `static/` | Navigazione, ricerca, paginazione e dettagli nel browser |

I moduli sono sotto [`src/spend_rag`](../src/spend_rag/). Gli script in
[`scripts/`](../scripts/) gestiscono avvio locale, pipeline corpus e recupero
esplicito di modelli/trascrizione. I default di directory degli script sono relativi
al file; la CLI generica risolve `data/` rispetto alla directory di lavoro, salvo
`SPEND_DATA_DIR` o `--db` espliciti.

## Persistenza e modello logico

Schema attuale: **4**, registrato in `PRAGMA user_version`. Il DDL autorevole è
`repository.SCHEMA`; JSON e BLOB completano le colonne relazionali.

| Tabelle | Contenuto e identità |
| --- | --- |
| `order_lines` | PK `(order_id,line_id)`; L4, fonte, fornitore, importo testuale, valuta |
| `taxonomies` | Baseline immutabile per `version`, nodi in JSON |
| `source_files`, `source_rows` | Originali BLOB per SHA256 e celle per file/foglio/riga |
| `source_orders`, `source_imports` | Mapping/provenienza e report del pacchetto |
| `vector_cache` | Vettore BLOB per fingerprint, manifest e dimensioni |
| `runs`, `assignments` | Manifest/nodi del run e assegnazioni con revisione |
| `review_events`, `node_events` | Audit delle assegnazioni e aggiunte di nodi |
| `catalogues` | Definizioni, manifest e riferimento al run dello snapshot |
| `catalog_documents` | Payload materializzato, unicità catalogo/ordine/riga |
| `catalog_node_links` | Collegamenti primari/candidati, livello e padre |
| `catalog_entities`, `catalog_mentions` | Registro prodotti e menzioni con evidenza |
| `catalog_fts` | FTS5: originale normalizzato, tassonomia, entità, fornitore, identificativi |

Il `rowid` FTS corrisponde all'ID di `catalog_documents` per convenzione applicativa;
non è una chiave esterna SQLite. La build inserisce entrambi nella stessa transazione.
Non è previsto un comando di eliminazione/garbage collection dei cataloghi.
Gli snapshot duplicano parte dei payload e accrescono il database: va pianificata
la retention prima di automatizzare costruzioni frequenti.

```mermaid
flowchart LR
    Sources[source_files e source_rows] --> Mapping[source_orders]
    Mapping --> Orders[order_lines]
    Taxonomies[taxonomies] --> Runs[runs]
    Orders --> Assignments[assignments]
    Runs --> Assignments
    Assignments --> Audit[review_events]
    Runs --> Catalogues[catalogues]
    Catalogues --> Documents[catalog_documents]
    Documents --> Links[catalog_node_links]
    Documents --> Mentions[catalog_mentions]
    Entities[catalog_entities] -. ID logico .-> Mentions
    Documents -. stesso rowid .-> FTS[catalog_fts]
    Orders -. testo e fingerprint .-> Vectors[vector_cache]
```

Il diagramma illustra dipendenze logiche, non elenca tutti i vincoli SQL.
Per valuta ignota il dominio usa `None`; la compatibilità dello schema storico
usa stringa vuota in storage e conversione in lettura. Non cambiare tipi/importi
sulla base di formattazioni del foglio senza un mapping contabile esplicito.

## Embedding e ricerca semantica

I task hanno prefissi distinti:

| Task | Prefisso |
| --- | --- |
| `document` | `title: none \| text: ` |
| `query` | `task: search result \| query: ` |
| `clustering` | `task: clustering \| query: ` |
| `classification` | `task: classification \| query: ` |

`OrderLine.embedding_text` comprime gli spazi; L4 rimane invariato. Il client conta
con `/tokenize` anche prefisso e token speciali, rifiutando oltre 2000 token.
llama-server è configurato con contesto 8192 e batch/ubatch 2048: non interpretare
il contesto server come il limite accettato dal client. Non c'è troncamento automatico.

L'endpoint `/v1/embeddings` deve restituire 768 valori finiti. Il client ammette
riduzioni MRL a 128/256/512/768 dimensioni e rinormalizza. La cache normalizza e
salva float32 little-endian; in lettura verifica manifest, dimensioni e lunghezza
BLOB e normalizza nuovamente il vettore decodificato.

La chiave include modello, revisione dichiarata, dimensione, normalizzazione,
task, prefisso e hash del testo. Descrizioni uguali possono condividere un vettore,
ma non l'identità di riga. Ogni calcolo riuscito è persistito prima del successivo.
Cambiare fingerprint non cancella i vecchi vettori; li rende non riutilizzabili
per la nuova configurazione. Non è presente una verifica server del checksum dichiarato.

La ricerca coseno è esatta, con scansione dei documenti ammessi e conservazione
di pochi candidati migliori. Non usa ANN, un vector DB o un graph DB. Il costo
principale è proporzionale a righe ammesse per dimensione; le righe e i metadati
vengono caricati in memoria, mentre i vettori sono letti uno per volta. La memoria
non contiene tutta la matrice retrieval, ma non è costante rispetto alle righe.
Il clustering, invece, materializza i vettori dei gruppi e strutture analytics.

`/search` cerca nelle righe correnti; `/catalogues/{id}/possible` restringe prima
allo snapshot e ai filtri ed esclude i match testuali. Un vettore documentale mancante
nell'insieme da valutare interrompe la ricerca invece di restituire una copertura
parziale nascosta. Per le righe escluse dai filtri non viene richiesta copertura.

## FTS, faccette e snapshot

Il catalogo indicizza rappresentazioni normalizzate separatamente dall'originale.
La query rimuove alcune stopword italiane/inglesi e combina token letterali in AND.
Non ci sono stemming, espansione libera tramite LLM o interpretazione della sintassi
FTS inserita dall'utente. SQL usa parametri per i valori e l'espressione MATCH viene
costruita dai token normalizzati. Il ranking testuale attuale è l'ordine stabile
ordine/riga, non BM25 o una fusione degli score con la ricerca semantica.

Le faccette applicano query, prodotto e antenati, ignorando il proprio filtro e i
livelli inferiori. La mancanza di L3 è valutata nel ramo L2 selezionato. Nodi di rami
incompatibili sono rifiutati. Entità e percorsi alternativi usano tabelle di
collegamento; le righe risultanti restano uniche per identità nello snapshot.

L'identità di un catalogo dipende da contenuto del run, definizioni e versione
dell'algoritmo. La build è atomica e riusa snapshot identici. Una revisione genera
un nuovo contenuto, quindi uno snapshot distinto; un nuovo import non aggiorna
retroattivamente il vecchio catalogo. Il registro degli alias è esplicito, non
un entity resolver addestrato sull'intero corpus.

## Concorrenza, errori e recupero

Le connessioni SQLite abilitano foreign key e timeout di 10 secondi. Import,
revisione e build usano transazioni; il codice non configura una modalità WAL
specifica. Non esiste un lock globale tra processi applicativi.

L'API usa un worker e un lock non bloccante per serializzare index/discover nello
stesso processo. `run_corpus.py` usa `fcntl.flock` per escludere un secondo
lanciatore sulla stessa directory. Queste protezioni non coordinano tutti i
comandi CLI concorrenti: programmare i job di scrittura e scoperta separatamente.

Gli errori di validazione applicativa diventano HTTP 422, risorse mancanti 404,
conflitti 409, errori runtime/IO gestiti 503. Gli errori di validazione Pydantic
sono anch'essi 422. Le risposte IO non espongono messaggi filesystem dettagliati;
non esiste una gestione universale di tutti i possibili errori SQLite o di processo.

La pipeline salva avanzamento in `artifacts/corpus_run/status.json` e riusa cache
persistita dopo interruzioni. Il clustering non ha checkpoint intermedi: viene
rieseguito. `run_corpus.py` abilita esplicitamente l'inferenza nelle proprie Settings;
`ENABLE_INFERENCE=false` nell'ambiente non annulla questa scelta dello script.

## Sicurezza e confini operativi

Il deployment è locale, senza autenticazione o TLS applicativo. Loopback limita
l'esposizione, non autentica i processi della macchina. Non è un servizio aziendale
multiutente pronto per la pubblicazione in rete.

La UI inserisce dati con `textContent`; la pagina principale imposta CSP per script,
stili e risorse della stessa origine. Questo evita di interpretare descrizioni
come HTML, ma non costituisce una certificazione completa di sicurezza. API e CLI
possono modificare dati secondo i loro contratti; il revisore è un'identità dichiarata.

Docker separa pesi e dati dall'immagine, usa utente non root, filesystem root
read-only e limiti di risorse. Il database non è cifrato dall'applicazione: contiene
anche i byte dei file importati. Backup e trasferimenti richiedono le stesse tutele
dei sorgenti aziendali. Git e il contesto Docker escludono dati, modelli e artefatti.

## Verifiche e sviluppi tecnici

`make check` esegue test seriali e validazione Compose, senza pesi o analytics.
Le suite coprono import, cache, prompt, pipeline controllata, revisioni, API, porte,
fonti e cataloghi. Il target Docker `tests` non include l'extra API e salta quelle
prove; la CI installa API e verifica anche lint e formato Python. La CI non esegue
la pipeline ML reale né prova la qualità aziendale delle categorie.

L'interfaccia e le ricerche reali sono state provate separatamente, con report
locali. Rendering Mermaid e procedure documentate richiedono controlli dedicati:
la CI attuale non li esegue automaticamente. Prima di scalare occorre misurare
latenza, memoria, crescita DB e qualità annotata, quindi valutare job persistenti,
autenticazione, retention e indicizzazione vettoriale più efficiente.
