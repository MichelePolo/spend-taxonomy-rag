# Workflow operativo del backend

Questa pagina è il riferimento dei comandi e degli endpoint. Per l'interfaccia
browser vedere [guida all'uso](user-guide.md); per i flussi di ingresso vedere
[ingestion](ingestion.md). [Metodo tassonomie](taxonomy-method.md) distingue
scoperta statistica, definizioni concettuali e revisione.

## Import e baseline (nessuna inferenza)

Da CLI usare `import-csv` e `import-taxonomy`, quindi `index-status`. Da API:

| Metodo / endpoint | Corpo / risultato |
| --- | --- |
| GET `/health` | Stato applicazione; non certifica la disponibilità del modello |
| GET `/capabilities` | Funzioni implementate e requisiti |
| POST `/imports/preview` | `{"csv":"order_id,line_id,description,source_ref\n..."}`; non salva |
| POST `/imports/csv` | Stesso corpo; import atomico e idempotente |
| GET `/orders?offset=0&limit=100` | Righe originali paginate |
| POST `/taxonomies` | `{"version":"company-v1","nodes":[...]}` |
| GET `/taxonomies` | Versioni baseline disponibili |
| GET `/taxonomies/{version}` | Categorie e definizioni L1 della versione |
| GET `/sources/reports` | Report di import, anomalie e politica dei campi |
| GET `/sources/provenance?order_id=...&line_id=...` | Celle originali e origine L4 |

Per il pacchetto Excel/testo usare `import-sources official_sources`: importa
tutte le righe e la baseline in un'unica transazione, senza inferenza. `source-report`
e `provenance ORDINE ID_RIGA` rendono gli stessi dettagli disponibili da CLI.

I nodi L1 accettano `id`, `level:1`, `label`, `description` e `parent_id:null`.
Le definizioni in `description` aiutano a distinguere categorie simili. Il medesimo
ID di versione con contenuto diverso produce un conflitto, non una sovrascrittura.
Una riga ordine con medesima identità ma contenuto differente richiede un futuro
flusso di revisione documentale; per ora l'import viene annullato integralmente.

## Indicizzazione e ricerca (inferenza esplicita)

| Metodo / endpoint | Funzione |
| --- | --- |
| GET `/index` | Conteggio righe indicizzate/mancanti e manifest embedding |
| POST `/index` | Calcola i vettori mancanti; ogni riga riuscita è persistita |
| POST `/search` | `{"query":"server","top_k":5,"min_score":0.7}` |
| POST `/answers` | Stesso corpo; estratti con citazioni `S1`, `S2`, … |

`ENABLE_INFERENCE=false` impedisce nuove chiamate al server. Le operazioni che
possono essere soddisfatte interamente dalla cache restano possibili. Se l'indice
è incompleto, la ricerca si ferma esplicitamente: non restituisce risultati di un
sottoinsieme senza avvisare. Le query hanno una cache distinta dai documenti.

La risposta estrattiva restituisce descrizioni originali e `source_ref`, non
ragionamento o riepiloghi numerici generati. Se manca evidenza sopra soglia,
`abstained=true`. Il coseno e la soglia non sono una probabilità né una misura
validata di accuratezza.

## Scoperta e revisione

`POST /runs` accetta, per esempio, il JSON in `config/discovery.example.json`.
La scoperta conserva il L1 mappato dalle sorgenti per la baseline selezionata.
Per righe prive di tale mapping classifica L1 confrontando testo e definizioni;
poi usa vettori clustering separati per L2 e L3. Gruppi inferiori a due volte
`min_cluster_size` restano parziali. Gli outlier non sono assegnati forzatamente.
Le etichette sono termini distintivi del gruppo, da riscrivere/revisionare.
`l2_min_cluster_size` permette gruppi L2 più ampi, mentre `min_cluster_size` regola
L3. Se il primo parametro è omesso, entrambi i livelli usano il secondo, per
compatibilità. La stessa granularità sui due livelli può creare molti gruppi L2
troppo piccoli per ulteriori suddivisioni: controllare copertura ed esempi del run.
`index --task clustering` prepara la cache del clustering separatamente dal
retrieval. `scripts/run_corpus.py` esegue import completo, entrambi i task embedding,
scoperta ed export, salvando l'avanzamento in `artifacts/corpus_run/status.json`.
Esporta anche un catalogo di revisione con conteggi ed esempi originali per gruppo.
Il lock del lanciatore impedisce due pipeline simultanee sulla stessa directory
dati; non avviare nel frattempo job manuali CLI/API sul medesimo database.

| Metodo / endpoint | Funzione |
| --- | --- |
| GET `/runs` | Elenco esecuzioni |
| GET `/runs/{id}` | Manifest, nodi e assegnazioni con revisione |
| POST `/runs/{id}/nodes` | Aggiunge un nodo L2/L3 con revisore e motivo |
| POST `/runs/{id}/reviews` | Aggiorna un'assegnazione con controllo di versione |
| GET `/runs/{id}/audit` | Storico aggiunte nodi e revisioni assegnazioni |
| GET `/runs/{id}/export?format=json` | Export completo; anche `format=csv` |

Aggiunta manuale di un nodo, utile per categorie rare:

```json
{
  "node": {"id":"manual-l2","level":2,"label":"Licenze sviluppo","parent_id":"SW"},
  "reviewer":"Michele",
  "reason":"Categoria verificata sul campione"
}
```

Revisione di un'assegnazione (inserire ID realmente esistenti nel run):

```json
{
  "order_id":"DEMO-001", "line_id":"1", "taxonomy_version":"company-v1",
  "l1_id":"SW", "l2_id":"manual-l2", "l3_id":"manual-l3",
  "status":"approved", "evidence":["demo://orders/001#line=1"],
  "reviewer":"Michele", "reason":"Verificato ordine originale", "expected_revision":0
}
```

L'approvazione richiede percorso completo, gerarchia valida e fonte effettiva della
riga. Se un altro revisore ha già modificato l'assegnazione, risponde `409` e va
ricaricata la revisione attuale. Il revisore è un campo dichiarato dal client:
l'autenticazione aziendale è futura, questo backend è destinato all'uso locale.

La CLI equivalente usa `add-node RUN_ID file.json`. Per `review RUN_ID file.json`,
il file contiene `assignment` con i campi del percorso/stato/evidenze e, al livello
esterno, `reviewer`, `reason`, `expected_revision`. `audit RUN_ID` legge lo storico.
L'export include le righe appartenenti al run, anche se successivamente sono stati
importati altri ordini. JSON è il formato di default; CSV mantiene il testo originale
senza interpretarlo né trasformarlo in formule o dati tipizzati da foglio elettronico.

I job sono sincroni. Nell'API un lock impedisce due job index/discover simultanei
nello stesso processo; usare il singolo worker predisposto. Non lanciare nello stesso
momento job CLI concorrenti. Una discovery fallita non pubblica un run parziale;
gli embedding completati restano in cache per il tentativo successivo.

## Catalogo navigabile e ricerca su tutti i livelli

`build-catalogue FILE.json` genera un run di proposte da definizioni locali e ne
materializza un catalogo immutabile. Non esegue inferenza e non modifica L1 o L4.
I termini e le definizioni vanno ricavati dall'analisi del corpus, con evidenze;
non rappresentano una tassonomia universale né categorie già approvate.

Struttura illustrativa del file (nomi e identificativi sintetici):

```json
{
  "baseline_version": "company-v1",
  "origin": "analisi_del_corpus_da_revisionare",
  "families": [{
    "id": "DEV", "parent_id": "SW", "label": "Sviluppo applicativo",
    "description": "Realizzazione di funzionalità software",
    "terms": ["sviluppo", "sviluppi", "development"],
    "aliases": ["sviluppo", "development"],
    "exclude": [],
    "children": [{
      "id": "DEV-WEB", "label": "Applicazioni web",
      "description": "Interventi su applicazioni e portali web",
      "terms": ["web", "portale"], "aliases": ["portali"]
    }]
  }],
  "entities": [{
    "id": "nebula", "label": "Nebula", "kind": "family",
    "aliases": [], "references": ["GetNebulaProfile"]
  }, {
    "id": "nebula4", "label": "Nebula 4D", "kind": "product",
    "aliases": ["Nebula4D"], "parent_id": "nebula"
  }]
}
```

Gli ID L1 e la versione devono esistere. Il generatore usa il mapping L1 delle
sorgenti: le righe CSV senza mapping restano non assegnate. Per utilizzare un run
esistente, anche dopo la revisione, passare `--run-id ID`; la baseline deve coincidere.
`terms` richiede almeno una corrispondenza esplicita, normalizzata con confini di
parola; `exclude` esclude il nodo. Un figlio richiede anche l'evidenza del padre.
L4 non viene riscritto. Più attività o specializzazioni producono percorsi alternativi,
visibili nei filtri; la scelta primaria resta vuota finché ambigua.

Le entità supportano `kind` product, platform, technology o family. Gli alias
condivisi da entità diverse e i cicli tra famiglie sono rifiutati. I riferimenti
tecnici in `references` collegano un identificativo contestuale al prodotto con
un'evidenza distinta; non diventano sinonimi inseriti in ogni riga del prodotto.
Una variante fa comparire la riga nella famiglia, ma il filtro della variante non
include automaticamente tutte le altre righe della famiglia.

| Metodo / endpoint | Funzione |
| --- | --- |
| GET `/` | Interfaccia locale, senza risorse di terze parti |
| GET `/catalogues` | Versioni, run di origine e conteggi |
| GET `/catalogues/{id}` | Nodi ed entità della versione |
| GET `/catalogues/{id}/search` | Ricerca testuale paginata e conteggi dei selettori |
| GET `/catalogues/{id}/possible` | Candidati semantici aggiuntivi da verificare |

`search` accetta `q`, `l1_id`, `l2_id`, `l3_id`, `entity_id`, `offset` e `limit`
(1–200). Il totale è indipendente dalla dimensione della pagina; per enumerare
le corrispondenze continuare con `offset` fino a `total`. Le parole della query,
salvo articoli/preposizioni comuni, sono combinate in AND su testo originale,
tassonomia, alias dei prodotti, fornitore e identificativi. La sintassi FTS fornita
in input non viene eseguita. Accenti, maiuscole e separatori vengono normalizzati;
le cifre si conservano. I suggerimenti di correzione richiedono una scelta dell'utente.

Il valore `__unassigned__` seleziona righe prive di collegamenti al livello,
nel ramo del padre selezionato. I conteggi di un selettore tengono conto di query,
prodotto e livelli superiori; ignorano la propria selezione e i discendenti.
I percorsi alternativi possono sovrapporsi: i conteggi non sono additivi.
Le ricerche non restituiscono duplicati della stessa identità ordine/riga, mentre
occorrenze originali distinte restano distinte anche se hanno testo identico.

`possible` richiede una query e usa gli stessi filtri, applicandoli **prima** del
ranking. Esclude le corrispondenze già restituibili da `search`, limita i candidati
con `limit` (1–100) e dichiara `exhaustive:false`. Il coseno non è una probabilità;
non garantisce il recupero di tutte le descrizioni ambigue. Le verifiche su menzioni
esplicite misurano la copertura di quelle menzioni, non l'accuratezza semantica.

SQLite migra additivamente allo schema 4, con FTS5 e tabelle di collegamento; non
serve un servizio vettoriale o graph esterno. I vettori restano nella cache SQLite
esistente. La build del catalogo è atomica e idempotente per contenuto e algoritmo.
Le versioni preservano nodi, descrizioni, evidenze e revisioni del run al momento
della build. Dopo una revisione, rigenerare con `--run-id`: la nuova versione non
riutilizza percorsi alternativi superati dalla revisione. Le versioni precedenti
restano consultabili. Nuovi ordini richiedono una nuova proposta/run e un catalogo
aggiornato; l'interfaccia non incorpora silenziosamente righe successive allo snapshot.

Definizioni aziendali, evidenze, snapshot e risultati delle verifiche sul corpus
restano in `data/` e `artifacts/`, esclusi da Git. Il ripristino di un backup schema 3
richiede anche una versione del codice compatibile; un'API precedente non legge
il database migrato.
