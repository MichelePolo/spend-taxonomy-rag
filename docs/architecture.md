# Architettura del software e diagrammi C4

## Confine del sistema

Spend Taxonomy RAG è un'applicazione locale composta da un frontend statico, un
backend Python, un archivio SQLite e un servizio separato di embedding. CLI e API
condividono i moduli applicativi; la CLI può essere eseguita anche senza API.
Non sono presenti un database vettoriale esterno, un graph database, una coda job
persistente o un LLM per generare risposte discorsive.

Il riferimento [GemmaDesk](sources.md) è un submodule fissato e non modificato.
Il nostro runtime adatta lo stack testuale: EmbeddingGemma 2 tramite llama.cpp,
clustering UMAP/HDBSCAN, persistenza SQLite e interfaccia browser al posto del desktop Qt.
Le funzionalità multimediali upstream non sono integrate.

## C4 livello 1 — Contesto

Il confine comprende il software locale e l'inferenza. L'ERP è rappresentato come
origine esterna dei file: non esiste un connettore ERP diretto.

```mermaid
C4Context
    title Contesto - Spend Taxonomy RAG
    Person(analyst, "Analista acquisti", "Esplora categorie e cerca righe ordine")
    Person(reviewer, "Revisore", "Verifica evidenze e approva percorsi")
    Person(operator, "Operatore tecnico", "Importa dati e gestisce versioni e backup")
    System(spend, "Spend Taxonomy RAG", "Catalogo locale L1-L4 con ricerca ed evidenze")
    System_Ext(source, "Sistemi aziendali", "Esportazioni ordini e baseline; nessuna API integrata")
    Rel(analyst, spend, "Consulta e cerca", "Browser locale")
    Rel(reviewer, spend, "Consulta evidenze e revisiona", "Browser, CLI o API")
    Rel(operator, spend, "Importa e amministra", "CLI e Docker Compose")
    Rel(source, spend, "Esporta file", "CSV, XLSX e TXT")
    UpdateRelStyle(analyst, spend, $offsetX="-100")
    UpdateRelStyle(reviewer, spend, $offsetY="-30")
    UpdateRelStyle(operator, spend, $offsetY="30", $offsetX="80")
    UpdateRelStyle(source, spend, $offsetY="-65", $offsetX="-20")
    UpdateLayoutConfig($c4ShapeInRow="3", $c4BoundaryInRow="1")
```

## C4 livello 2 — Container logici

Nel modello C4 un *container* è un'unità eseguibile o un archivio, non necessariamente
un container Docker. Il frontend gira nel browser ma viene distribuito dall'API;
SQLite è un file. I servizi Docker effettivi sono descritti nel deployment.

```mermaid
C4Container
    title Container logici - Catalogo locale
    Person(user, "Analista e revisore", "Consulta i dati")
    Person(ops, "Operatore tecnico", "Gestisce il corpus")
    System_Boundary(product, "Spend Taxonomy RAG") {
        Container(ui, "Interfaccia catalogo", "HTML, CSS, JavaScript", "Filtri, ricerca, pagine e dettagli; nessun framework")
        Container(api, "API applicativa", "Python, FastAPI, Uvicorn", "Serve UI e operazioni; singolo worker")
        Container(cli, "CLI e lanciatore corpus", "Python", "Import, indicizzazione, scoperta, revisione e build catalogo")
        ContainerDb(db, "Archivio locale", "SQLite e FTS5", "Righe, sorgenti, vettori, run, cataloghi e audit")
        Container(embed, "Servizio embedding", "llama.cpp ed EmbeddingGemma 2 GGUF", "Inferenza CPU esplicita; nessun dato persistente")
    }
    Rel(user, ui, "Usa", "Browser")
    Rel(ui, api, "Interroga", "HTTP JSON")
    Rel(ops, cli, "Esegue", "Shell")
    Rel(api, db, "Legge e scrive", "sqlite3")
    Rel(cli, db, "Legge e scrive", "sqlite3")
    Rel(api, embed, "Richiede vettori", "HTTP")
    Rel(cli, embed, "Richiede vettori", "HTTP")
    UpdateRelStyle(user, ui, $offsetX="-60")
    UpdateRelStyle(ops, cli, $offsetY="-40")
    UpdateRelStyle(ui, api, $offsetY="-30")
    UpdateRelStyle(api, db, $offsetX="-80")
    UpdateRelStyle(cli, db, $offsetY="-10", $offsetX="100")
    UpdateRelStyle(api, embed, $offsetX="-20")
    UpdateRelStyle(cli, embed, $offsetX="75", $offsetY="-25")
    UpdateLayoutConfig($c4ShapeInRow="3", $c4BoundaryInRow="1")
```

L'API non è un proxy obbligatorio della CLI: entrambi accedono ai servizi e al
repository Python. Un import non avvia l'inferenza; la ricerca testuale non dipende
da llama-server. Solo le operazioni che richiedono vettori non in cache ne hanno bisogno.

## C4 livello 3 — Componenti del backend

I componenti sono moduli nello stesso processo Python, non microservizi. L'area
analytics viene importata solo durante la scoperta effettiva.

```mermaid
C4Component
    title Componenti - Relazioni applicative principali
    Container_Boundary(backend, "Backend Python condiviso") {
        Component(ingest, "Ingestion", "ingestion.py e source_bundle.py", "Adattatori CSV e XLSX; import atomico")
        Component(entry, "Ingressi e servizi", "api.py, cli.py, service.py", "Richieste, configurazione ed export")
        Component(discovery, "Scoperta", "discovery.py", "L1 proposto e gruppi L2-L3")
        Component(repo, "Dati e contratti", "repository.py e domain.py", "SQLite, invarianti, run e audit")
        Component(catalogue, "Catalogo", "catalogue.py", "Proposte per termini, snapshot e FTS")
        Component(vectors, "Vettori e adapter", "vectors.py e embeddings.py", "Cache, coseno e client HTTP")
    }
    Rel(entry, ingest, "Importa")
    Rel(entry, discovery, "Scopre")
    Rel(entry, catalogue, "Costruisce e cerca")
    Rel(ingest, repo, "Valida e persiste")
    Rel(discovery, vectors, "Richiede vettori")
    Rel(catalogue, repo, "Legge e salva")
    Rel(catalogue, vectors, "Cerca candidati")
    UpdateRelStyle(entry, ingest, $offsetY="-20")
    UpdateRelStyle(entry, discovery, $offsetY="-20")
    UpdateRelStyle(entry, catalogue, $offsetX="20")
    UpdateRelStyle(ingest, repo, $offsetX="-65")
    UpdateRelStyle(discovery, vectors, $offsetX="20")
    UpdateRelStyle(catalogue, repo, $offsetY="-20")
    UpdateRelStyle(catalogue, vectors, $offsetY="-20")
    UpdateLayoutConfig($c4ShapeInRow="3", $c4BoundaryInRow="1")
```

La vista raggruppa moduli affini e mostra le relazioni principali. Anche scoperta,
servizi e cache usano il repository; il client embedding chiama il container
llama-server e il repository accede a SQLite, come nella vista di livello 2.
`xlsx.py` e `storage.py` completano il componente ingestion.

Il diagramma raggruppa la persistenza: `catalogue.py`, `storage.py` e
`source_bundle.py` eseguono anche SQL tramite `repository.connect`. Non esiste un
ORM né una separazione rigida che impedisca SQL fuori dal repository.
`settings.py` configura percorsi e modello; `http_models.py` contiene i contratti API.

## C4 livello 4 — Contratti di codice principali

Il livello codice usa un `classDiagram` Mermaid per mostrare contratti reali,
non una sintassi `C4Code`. Sono omessi campi e metodi secondari.

```mermaid
classDiagram
    class OrderLine {
        +str order_id
        +str line_id
        +str description
        +str source_ref
        +embedding_text
    }
    class TaxonomyNode {
        +str id
        +int level
        +str label
        +str parent_id
    }
    class Assignment {
        +str taxonomy_version
        +str l1_id
        +str l2_id
        +str l3_id
        +str status
        +validate(nodes)
    }
    class Repository {
        +lines()
        +taxonomy(version)
        +save_run()
        +review()
        +audit(run_id)
    }
    class VectorCache {
        +get(text, task)
        +index(task)
        +search(query)
    }
    class Catalogue {
        +list()
        +info(catalogue_id)
        +search(catalogue_id, query)
        +possible(catalogue_id, query, cache)
    }
    class Encoder {
        <<interface>>
        +encode(texts, task)
    }
    class LlamaEmbeddings
    class DisabledEncoder
    Encoder <|.. LlamaEmbeddings
    Encoder <|.. DisabledEncoder
    VectorCache --> Encoder : usa
    VectorCache --> Repository : persiste cache
    Catalogue --> Repository : legge snapshot
    Catalogue --> VectorCache : candidati
    Repository ..> OrderLine : ricostruisce
    Repository ..> Assignment : revisiona
    Assignment ..> TaxonomyNode : valida percorso
```

## C4 deployment — Docker locale

Il diagramma mostra la configurazione base. L'overlay `compose.local-data.yaml`
sostituisce il volume dati con un bind mount `./data:/app/data`. L'overlay
`compose.host-embeddings.yaml` aggiunge una porta loopback automatica per la CLI host.

```mermaid
C4Deployment
    title Deployment - Host locale con Docker Compose
    Deployment_Node(host, "Macchina locale", "Linux o ambiente Docker compatibile") {
        Deployment_Node(client, "Sessione utente", "Host") {
            Container(browser, "Browser", "JavaScript", "Interfaccia catalogo")
            Container(command, "CLI opzionale", "Python 3.12", "Usa dati condivisi e overlay embedding")
        }
        Deployment_Node(docker, "Docker Compose", "Rete privata del progetto") {
            Container(api_app, "Servizio api", "Docker - profilo dev", "FastAPI e UI; porta interna 8000")
            Container(llama, "Servizio embeddings", "Docker - profilo inference", "llama.cpp CPU; porta interna 8080")
            ContainerDb(sqlite, "app-data", "Volume oppure bind mount", "orders.sqlite3")
            ContainerDb(weights, "models", "Bind mount in sola lettura", "Pesi GGUF")
        }
    }
    Rel(browser, api_app, "Accede", "127.0.0.1:porta automatica")
    Rel(api_app, sqlite, "Legge e scrive", "/app/data")
    Rel(api_app, llama, "Embedding", "HTTP interno :8080")
    Rel(llama, weights, "Legge", "/models")
    Rel(command, sqlite, "Solo con dati condivisi", "compose.local-data.yaml")
    Rel(command, llama, "Solo con overlay esplicito", "Loopback:porta automatica")
    UpdateRelStyle(browser, api_app, $offsetX="-80")
    UpdateRelStyle(api_app, sqlite, $offsetX="-80")
    UpdateRelStyle(api_app, llama, $offsetY="-75")
    UpdateRelStyle(llama, weights, $offsetX="20")
    UpdateRelStyle(command, sqlite, $offsetX="100", $offsetY="-80")
    UpdateRelStyle(command, llama, $offsetX="35", $offsetY="-30")
    UpdateLayoutConfig($c4ShapeInRow="2", $c4BoundaryInRow="1")
```

Il servizio `tests`, omesso dal runtime, usa il profilo `test`, rete disabilitata
ed esempi sintetici. I limiti RAM sono configurabili, non misure di consumo.
I container applicativi usano filesystem radice in sola lettura, `/tmp` temporanea,
utente non root e capability rimosse. Dati e pesi sono montati separatamente dalle immagini.

## Dipendenze e consistenza

La UI distribuita con l'API chiama la stessa origine. Il backend usa SQLite come
unico archivio persistente. Non ci sono cache distribuite da invalidare: nuovi
cataloghi sono snapshot versionati; la UI carica il più recente all'apertura.
Le revisioni del run non modificano uno snapshot già costruito.

I job sono sincroni. Il lock API coordina solo index/discover nel medesimo processo;
il lock del lanciatore corpus coordina solo lanciatori sulla stessa directory.
Non sostituiscono un coordinatore globale tra CLI e API. Per concorrenza, recupero
e vincoli di scala vedere [analisi tecnica](technical-analysis.md).

## Lettura e riproduzione dei diagrammi

I diagrammi seguono i livelli del [modello C4](https://c4model.com/diagrams).
La sintassi delle viste C4 è quella documentata da
[Mermaid](https://mermaid.js.org/syntax/c4.html); il rendering dipende dalla versione
supportata dal visualizzatore Markdown. Gli otto diagrammi della documentazione sono stati
renderizzati con Mermaid 12.2.0 durante la verifica. Il livello 4 usa il diagramma
classi. Per le sequenze operative vedere [ingestion](ingestion.md) e
[metodo tassonomie](taxonomy-method.md). Gli elementi rappresentano il codice attuale.
