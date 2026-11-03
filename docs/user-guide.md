# Guida all'uso

## Aprire un'installazione già pronta

Per un'API Docker in esecuzione, individuare la porta corrente:

```bash
docker compose port api 8000
```

Aprire `http://127.0.0.1:PORTA` nel browser. La porta può cambiare alla ricreazione
del container; non è necessario liberare porte occupate da altri servizi.
`/docs` espone il riferimento interattivo dell'API. La UI mostra l'ultimo catalogo
costruito, non direttamente tutte le righe eventualmente importate dopo lo snapshot.

## Navigare con i selettori

1. Scegliere la spend category L1. Sono proposti i valori presenti nei risultati.
2. Restringere con una famiglia L2 e, se disponibile, una specializzazione L3.
3. Usare il filtro prodotto/tecnologia indipendentemente dal livello della tassonomia.
4. Selezionare **Da classificare** per vedere righe prive di collegamenti al livello
   scelto nel ramo selezionato.
5. Usare **Azzera** per rimuovere query e filtri.

I numeri accanto alle opzioni dipendono dalla ricerca e dai filtri superiori.
Cambiare L1 azzera L2/L3; cambiare L2 azzera L3. Una riga con più attività può
comparire in diversi rami proposti: i conteggi dei rami non si sommano.
Un percorso proposto non equivale a una classificazione approvata.

## Cercare liberamente

La casella cerca in L4 originale, etichette e definizioni L1–L3, alias dei prodotti,
fornitori e identificativi. Per esempio, in un corpus sintetico:

| Query | Interpretazione |
| --- | --- |
| `Nebula` | Menzioni, alias e riferimenti riconosciuti del prodotto/famiglia |
| `migrazione` | Testi e categorie proposte che contengono il concetto indicizzato |
| `sviluppo Nebula` | Intersezione delle parole nei campi indicizzati |
| `Nebula4D` | Alias della variante, se definito nel registro |

La ricerca ignora maiuscole e accenti, normalizza separatori e conserva le cifre.
Le parole significative sono in AND: frasi più lunghe possono ridurre i risultati.
Non è un interprete di richieste in linguaggio naturale né di operatori SQL/FTS.
Un suggerimento ortografico viene applicato solo cliccandolo.

Il totale indica tutte le righe corrispondenti nello snapshot. La UI ne visualizza
25 per pagina; **Successivi** continua l'elenco senza un tetto globale di 100.
L'ordinamento è per identità ordine/riga, non per probabilità di pertinenza.
I filtri restringono anche la ricerca testuale.

## Leggere un risultato

Ogni scheda espone ordine, riga sorgente quando disponibile, fornitore, testo,
prodotti e categorie proposte. **Apri dettaglio** mostra il testo integrale,
la provenienza, le definizioni e i termini che sostengono le associazioni.

La dicitura **riferimento tecnico** segnala un identificativo contestuale, non
un sinonimo commerciale certificato. Due schede con lo stesso testo possono essere
occorrenze sorgenti distinte: non vengono fuse automaticamente.

## Estendere con la ricerca semantica

Dopo aver inserito una query, **Cerca candidati semantici** recupera ulteriori
righe vicine nello spazio embedding. La UI chiede al massimo 10 candidati, escludendo
le corrispondenze già recuperabili dalla ricerca testuale e rispettando i filtri.

Il risultato non è esaustivo e va verificato sul dettaglio. Richiede vettori dei
documenti presenti e, per una query nuova, il servizio embedding abilitato.
La similarità coseno non è una probabilità. Il testo originale non viene riscritto.

La revisione delle classificazioni si esegue tramite CLI/API, non con un pulsante
di approvazione nella UI attuale. Consultare [workflow](workflow.md#scoperta-e-revisione).

## Preparare un nuovo workspace

Prerequisiti del percorso host: Git, Python 3.12, `uv` e Docker Compose per le
verifiche Compose e i servizi. Il percorso Docker non richiede Python installato
sull'host. I comandi seguenti sono per Linux/Bash; su Windows usare WSL2/Docker e
considerare i limiti del [documento di portabilità](portability.md).

```bash
git clone --recurse-submodules git@github.com:MichelePolo/spend-taxonomy-rag.git
cd spend-taxonomy-rag
uv sync --frozen --extra api
make check
```

Il clone richiede accesso al repository. L'ambiente base non installa analytics o
pesi. Per il clustering, installare esplicitamente anche `--extra analytics`.
Dopo aver scelto gli extra, usare `.venv/bin/python` o `uv run --no-sync` evita
che un successivo comando `uv` risincronizzi un ambiente con extra differenti.

### Provare solo l'import con dati sintetici

```bash
.venv/bin/python -m spend_rag.cli import-csv fixtures/orders.synthetic.csv \
  --db data/demo/orders.sqlite3
.venv/bin/python -m spend_rag.cli import-taxonomy config/taxonomy.example.json \
  --db data/demo/orders.sqlite3
.venv/bin/python -m spend_rag.cli index-status --db data/demo/orders.sqlite3
```

Questo verifica l'import, non crea ancora una tassonomia di righe o un catalogo.
Il CSV non porta mapping L1; per una classificazione usare `discover` con inferenza
o un run revisionato. Non mescolare queste fixture nel database aziendale.

### Preparare dati reali e catalogo

```bash
.venv/bin/python -m spend_rag.cli import-sources official_sources
.venv/bin/python -m spend_rag.cli source-report
# Dopo analisi del corpus e preparazione delle definizioni locali:
.venv/bin/python -m spend_rag.cli build-catalogue data/catalogue/proposal.v1.json
.venv/bin/python -m spend_rag.cli catalogues
.venv/bin/python scripts/serve.py
```

Il file di proposta è specifico del corpus e non viene incluso nel clone.
Il [metodo tassonomie](taxonomy-method.md) spiega come prepararlo e come usare
un run esistente con `--run-id`. Lo script stampa l'URL libero, riservando il socket
fino all'avvio. Di default usa la directory `data/` del progetto, anche se invocato
con percorso assoluto da un'altra directory. `SPEND_DATA_DIR` può sostituirla.

### Avviare il catalogo in Docker con i dati host

```bash
LOCAL_UID=$(id -u) LOCAL_GID=$(id -g) API_MEMORY_LIMIT=2g \
  docker compose -f compose.yaml -f compose.local-data.yaml \
  --profile dev up --build -d api
docker compose port api 8000
```

Il limite di 2 GiB è un budget configurabile, non un requisito minimo misurato.
Con il solo Compose base i dati sono invece nel volume `app-data`: un catalogo
vuoto può dipendere da un mount diverso. L'inferenza è disabilitata di default.
La guida [portabilità](portability.md) descrive pesi, attivazione e trasferimento.

## Risoluzione dei problemi

| Sintomo | Controllo e azione |
| --- | --- |
| Catalogo non disponibile | Elencare `catalogues`; verificare database/mount e completare `build-catalogue` |
| Righe nuove assenti | Il catalogo è uno snapshot: creare un nuovo run/proposta che le includa e ricostruire |
| Zero risultati | Rimuovere filtri, abbreviare query, scegliere suggerimenti o candidati semantici |
| Molte righe da classificare | Mancano evidenze o ci sono ambiguità; revisionare, non forzare il percorso |
| Embedding non in cache | Avviare il servizio e abilitare inferenza per il processo che esegue la query |
| Indice incompleto | Eseguire `index --task document` sul database e fingerprint corretti |
| Testo oltre budget | Il client rifiuta oltre 2000 token; predisporre un adattatore/chunking, non troncamento tacito |
| Conflitto import | Stessa identità con contenuto differente o pacchetto revisionato; usare un database di revisione |
| Revisione HTTP 409 | Rileggere la revisione corrente prima di inviare l'aggiornamento |
| Porta fissa occupata | Usare porta automatica; non fermare servizi estranei |
| Errore scrittura Docker | Controllare mount, proprietario e `LOCAL_UID`/`LOCAL_GID` |

`/health` segnala che l'API risponde; non certifica né qualità del catalogo né
raggiungibilità di llama-server. Per funzioni disponibili consultare `/capabilities`.
