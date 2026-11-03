# Come sono state ricavate le tassonomie

## I quattro livelli e la loro provenienza

| Livello | Origine | Significato operativo |
| --- | --- | --- |
| L1 | Baseline aziendale importata e versionata | Spend category; non generata dal clustering |
| L2 | Proposta sul corpus | Famiglia di attività o raggruppamento statistico, secondo il tipo di run |
| L3 | Proposta entro L2 | Specializzazione o sottogruppo da revisionare |
| L4 | Descrizione originale della riga ordine | Evidenza sorgente, mai un nome generato |

I nomi di prodotti e tecnologie costituiscono un registro separato dalla gerarchia
L1–L3: uno stesso prodotto può comparire in sviluppo, migrazione o assistenza.
Una menzione non identifica necessariamente una licenza acquistata.

## Percorso seguito nel progetto

La prima elaborazione ha importato il corpus completo e la baseline del TXT,
conservando le proposte pregresse come riferimenti non validati. Sono stati
calcolati embedding locali e run gerarchici UMAP/HDBSCAN. Conteggi, etichette
estrattive ed esempi sono stati esportati per analizzare i gruppi.

L'analisi ha rilevato che le etichette statistiche possono mescolare attività,
prodotti, clienti e identificativi di progetto: non diventano automaticamente
etichette utili per combo box. Inoltre la copertura delle categorie L1 nel corpus
non coincide necessariamente con l'intera baseline aziendale.

Per il catalogo navigabile è stato quindi costruito un secondo tipo di proposta:
definizioni di attività e specializzazioni redatte durante l'analisi del corpus,
con termini espliciti, alias ed evidenze. Le definizioni sono file locali sotto
`data/catalogue/`, non categorie aziendali incorporate nel codice.

**Le categorie navigabili non sono l'output diretto di un LLM né una semplice
rinomina automatica dei cluster.** La loro definizione è una curatela assistita
dall'analisi; l'applicazione delle regole alle righe è deterministica. Non è stato
eseguito un fine-tuning del modello. I due tipi di run rimangono distinguibili
tramite algoritmo, identificativo, manifest e dati di origine.

```mermaid
flowchart TD
    S[Corpus originale e baseline] --> I[Import con provenienza]
    I --> E[Embedding con task separati]
    E --> C[Scoperta UMAP e HDBSCAN]
    C --> A[Analisi di gruppi, termini ed esempi]
    I --> A
    A --> D[Definizioni locali di attivita e registro prodotti]
    D --> P[Proposte tramite termini espliciti]
    C --> R[Run statistico revisionabile]
    P --> Q[Run concettuale revisionabile]
    R --> V[Revisione con fonte e motivazione]
    Q --> V
    Q --> B[Build dello snapshot navigabile]
    V --> B
    B --> F[Filtri, FTS e candidati semantici]
```

## L1: baseline e assegnazione sono due oggetti distinti

La baseline è una lista immutabile di nodi L1 per versione. Dal TXT, le intestazioni
numerate definiscono le etichette; l'hash del testo identifica la versione e l'hash
dell'etichetta genera un ID locale. Non vengono inventati codici ERP.

Per il pacchetto sorgente, la colonna A fornisce il mapping della riga alla baseline.
Il motore di scoperta lo preserva e registra l'origine, senza attribuire uno score
fittizio. Per righe senza mapping, `discover` confronta embedding `classification`
della descrizione e delle definizioni L1: richiede coseno minimo e margine tra le
prime due alternative. I default 0,7 e 0,03 sono parametri iniziali non calibrati.

Il generatore concettuale `build-catalogue` senza `--run-id` usa solo il mapping L1
sorgente: non sostituisce la classificazione semantica dei CSV. Una revisione può
scegliere un percorso valido nella stessa versione; non modifica la baseline.
Nuove categorie L1 richiedono una proposta/versione distinta e un nuovo run.

## Scoperta statistica L2/L3

`discovery.py` opera prima entro ogni L1 assegnato e poi entro ogni L2 ottenuto:

1. Legge i vettori con task `clustering`.
2. Riduce con UMAP: metrica coseno, fino a 5 dimensioni e 10 vicini, `min_dist=0`,
   inizializzazione casuale, seed configurabile e un solo job.
3. Applica HDBSCAN nello spazio ridotto con metrica euclidea.
4. Lascia parziali i gruppi con meno del doppio della dimensione minima; gli
   outlier `-1` non ricevono un nodo forzato.
5. Crea ID dai membri e dal padre e nomi estrattivi dai tre termini più distintivi.
   La pesatura combina frequenza locale e rarità nel corpus; il tokenizer delle
   etichette considera parole alfabetiche di almeno tre caratteri.

Il lanciatore `run_corpus.py` usa minimi iniziali 150 per L2 e 15 per L3.
La CLI `discover` usa invece 5 come minimo generale, con L2 opzionalmente separato:
non confondere questi default. Seed, parametri, versioni analytics, prompt,
fingerprint embedding e hash del corpus sono salvati nel manifest.

Gli ID dei gruppi dipendono dai membri: modificare il corpus può modificarli.
Il seed migliora la riproducibilità, ma non garantisce risultati identici su
piattaforme e versioni numeriche diverse. Non sono calcolate probabilità aziendali
di correttezza o accuratezze di classificazione dai cluster.

## Proposta concettuale per la navigazione

Il file di definizione contiene `baseline_version`, `origin`, `families` ed
`entities`. Lo schema illustrativo è nel [workflow](workflow.md#catalogo-navigabile-e-ricerca-su-tutti-i-livelli).

Per ogni nodo L2/L3 sono richiesti etichetta, definizione e termini di evidenza.
Il motore normalizza maiuscole, accenti e separatori, mantenendo le cifre. Cerca
termini con confini di parola; basta un termine positivo, mentre `exclude` esclude
il nodo. L3 richiede anche l'evidenza di L2. Gli alias arricchiscono la ricerca
FTS; non sono automaticamente termini che assegnano la categoria.

Una sola famiglia candidata permette un L2 primario. Un solo figlio in quella
famiglia permette L3 primario. Più candidati conservano tutti i percorsi alternativi
con i termini che li sostengono, senza una scelta primaria arbitraria. Le righe
senza evidenza rimangono da classificare. Nessun percorso è approvato automaticamente.

Il manifest `corpus-concept-proposal-v1` registra origine, hash delle definizioni,
hash delle identità e descrizioni del corpus e riepilogo delle assegnazioni.
La generazione riusa il run deterministico già esistente per lo stesso manifest;
non azzera le revisioni intervenute su quel run.

## Registro prodotti ed evidenze

Le entità hanno ID, etichetta, tipo e alias. Una variante può avere una famiglia
padre: cercare la famiglia include le varianti, cercare una variante non include
indistintamente le altre. Alias condivisi tra entità diverse e cicli sono rifiutati.

`references` consente riferimenti contestuali, per esempio un nome di metodo
software che incorpora un prodotto. L'evidenza indica `technical_reference`,
distinta da `literal_mention` e dall'appartenenza alla famiglia di una variante.
I riferimenti tecnici non sono espansi come sinonimi su tutte le righe del prodotto.
Errori ortografici possono produrre suggerimenti da selezionare, non correzioni tacite.

## Revisione, pubblicazione e verificabilità

I run sono revisionabili; i cataloghi sono snapshot immutabili. L'approvazione
richiede percorso L1–L3 completo, fonte effettiva, revisore dichiarato, motivazione
e revisione attesa. La concorrenza ottimistica rifiuta revisioni obsolete.
Dopo una revisione, `build-catalogue FILE --run-id RUN_ID` produce una nuova
versione quando il contenuto è cambiato; non riattiva le alternative superate
nelle righe revisionate. La UI deve essere ricaricata per usare l'ultima versione.

Le definizioni impiegate, inclusi i nodi, sono conservate nello snapshot.
I report operativi restano locali in `artifacts/corpus_run/` e
`artifacts/catalogue_audit/`; non si pubblicano ordini o tassonomie aziendali in Git.
Il normale export del run espone il percorso primario; per alternative ed evidenze
consultare il run JSON e l'API del catalogo, non soltanto il CSV esportato.

La verifica della copertura delle menzioni esplicite non dimostra il recupero di
tutte le descrizioni ambigue. La qualità richiede un insieme annotato, confronto
con revisori e misure separate per classificazione, clustering e retrieval.
