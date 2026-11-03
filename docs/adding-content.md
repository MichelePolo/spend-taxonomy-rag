# Come aggiungere nuova documentazione e nuovi dati

L'aggiunta di documenti al corpus e l'aggiunta di documentazione al repository
seguono procedure diverse. Il software attuale indicizza righe ordine, non una
raccolta generica di documenti con chunking automatico.

## Nuovi ordini in CSV canonico

1. Conservare i sorgenti sotto `data/` o `official_sources/`, esclusi da Git.
2. Definire identità ordine/riga stabili e `source_ref` verificabile. Se gli ID non
   sono globali, stabilire un namespace esplicito prima della conversione.
3. Convertire nello [schema canonico](data-contract.md) senza sintetizzare L4.
4. Eseguire `validate-csv`, poi `import-csv` sul database voluto.
5. Indicizzare i nuovi testi. La cache riusa vettori identici per task e modello.
6. Produrre un nuovo run che includa le nuove righe, revisionarlo e costruire un
   nuovo catalogo. Ricaricare la UI.

```bash
.venv/bin/python -m spend_rag.cli validate-csv data/incoming/orders.csv
.venv/bin/python -m spend_rag.cli import-csv data/incoming/orders.csv
# Endpoint già pronto e configurato, inferenza esplicitamente abilitata:
ENABLE_INFERENCE=true .venv/bin/python -m spend_rag.cli index --task document
ENABLE_INFERENCE=true .venv/bin/python -m spend_rag.cli discover VERSIONE_L1 \
  --l2-min-cluster-size 150 --min-cluster-size 15
.venv/bin/python -m spend_rag.cli build-catalogue data/catalogue/proposal.v1.json \
  --run-id RUN_ID
```

Per la CLI host impostare anche `EMBEDDING_BASE_URL` all'URL loopback dell'overlay:
`http://embeddings:8080` funziona sulla rete Docker, non come default DNS dell'host.
I minimi del comando sono esempi per un corpus ampio, non parametri universali.
`discover` calcola anche gli embedding classification/clustering mancanti quando
servono; `index` nel comando prepara soltanto il retrieval documentale.

Le righe CSV non acquisiscono il mapping L1 del pacchetto esistente. Il generatore
concettuale senza `--run-id` le lascia non assegnate, anche se ha definizioni L2/L3.
Per usarle serve una scoperta con L1 proposto e relativa revisione, oppure un
adattatore che importi un mapping L1 esplicito. Un run statistico passato alla build
mantiene i propri nodi: non viene convertito implicitamente nelle categorie del file
concettuale. Gli alias di nodo si applicano solo agli ID corrispondenti.

## Nuova revisione del pacchetto XLSX/TXT

Il pacchetto corrente è trattato come un insieme versionato. Un file differente,
anche se chiamato allo stesso modo, cambia l'identità del pacchetto; l'import nel
database che contiene già le sorgenti viene rifiutato.

```bash
.venv/bin/python -m spend_rag.cli import-sources data/incoming/revision-bundle \
  --db data/revision/orders.sqlite3
.venv/bin/python -m spend_rag.cli source-report --db data/revision/orders.sqlite3
```

Confrontare righe, anomalie e baseline con la versione precedente. Eseguire i job
successivi sul database di revisione usando lo stesso `--db`, poi valutare il
passaggio del runtime alla nuova directory dati. Non esiste un merge automatico
tra pacchetti o una cancellazione incrementale dei vecchi acquisti. Il nuovo
archivio non eredita automaticamente la cache o le revisioni del precedente.

## Nuovi prodotti, alias o categorie

Modificare una copia versionata della proposta locale dopo aver verificato esempi
e fonti. Per un nuovo prodotto indicare ID, etichetta e tipo; aggiungere alias solo
quando sostengono l'associazione. Usare `references` per identificativi tecnici
contestuali, evitando di farli diventare sinonimi universali del prodotto.

Per L2/L3 documentare definizione, confini, termini positivi ed eventuali esclusioni.
Non utilizzare nomi cliente o fornitore come scorciatoia per la categoria. Verificare
sovrapposizioni, falsi positivi e righe rimaste senza evidenza.

```bash
.venv/bin/python -m spend_rag.cli build-catalogue data/catalogue/proposal.v2.json
```

Senza `--run-id` si genera una proposta nuova quando cambia il manifest: le revisioni
umane di altri run non vengono trasferite automaticamente. Per aggiornare soltanto
il registro prodotti di un run revisionato usare `--run-id RUN_ID`, mantenendo la
baseline coerente; nuove regole L2/L3 non vengono riapplicate a quel run dalla build.
Le revisioni manuali, l'audit e gli snapshot storici rimangono nel database.

## PDF, DOCX, scansioni e altri formati

Non è disponibile un comando `import-pdf`, un caricamento documenti nella UI o un
chunker generale. Una libreria installata non implica un percorso applicativo pronto.
Per estendere il software occorre:

1. Implementare un adattatore separato che estragga righe ordine, senza trasformare
   un generico paragrafo in un acquisto fittizio.
2. Definire ID documento/revisione, riga e provenienza pagina/tabella; conservare
   originale e testo estratto in campi distinti, compresa l'incertezza OCR.
3. Gestire quantità, importi, valuta, duplicati e revisioni prima della classificazione.
4. Applicare il contratto `OrderLine` e l'import atomico, oppure introdurre un
   contratto documentale distinto se il caso d'uso è RAG su documenti non d'acquisto.
5. Per testi oltre il budget, definire chunk con riferimenti e ricomposizione delle
   evidenze. La descrizione L4 originale non va sostituita con un riassunto.
6. Aggiungere fixture sintetiche e verifiche di tracciabilità, rollback e preservazione
   dei dati; aggiornare API, CLI, documentazione e migrazioni se necessarie.

Questo lavoro è un'estensione del prodotto, non una capacità già implementata.

## Documentazione tecnica del repository

I documenti tecnici sono Markdown sotto `docs/`; l'indice è [docs/README.md](README.md).
Per aggiungere o aggiornare un documento:

1. Scegliere un nome descrittivo e uno scopo distinto; collegarlo all'indice.
2. Usare collegamenti relativi a documenti e moduli reali.
3. Verificare comandi e default contro il codice; indicare i segnaposto e la directory
   di esecuzione. Distinguere procedure operative da funzionalità future.
4. Inserire diagrammi in blocchi `mermaid`. Per C4 usare context/container/component/
   deployment e, per il codice, un diagramma classi; mantenere confini e dipendenze reali.
5. Verificare rendering e collegamenti. Usare solo dati sintetici nelle procedure
   versionate; tenere prove, screenshot e report aziendali in `artifacts/`.
6. Aggiornare contratto dati e guida di migrazione insieme alle modifiche di schema.

Per cambiamenti solo documentali controllare link, sintassi Mermaid e comandi
illustrati. Quando cambia il software, eseguire anche `make check` e le verifiche
pertinenti. Non è necessario scaricare pesi o avviare job ML per modificare le guide.
