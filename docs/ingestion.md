# Processo di ingestion

## Obiettivo e confini

L'ingestion trasforma file supportati in righe ordine tracciabili. Non genera
embedding, non approva categorie e non crea automaticamente un nuovo catalogo
navigabile. Queste sono fasi successive e distinte.

| Ingresso | Percorso | Persistenza della fonte |
| --- | --- | --- |
| CSV canonico | CLI `import-csv` o API `/imports/csv` | Righe e `source_ref`; il CSV originale non viene archiviato come file |
| Pacchetto XLSX/TXT riconosciuto | CLI `import-sources` | Byte originali, celle, fogli, mapping, righe e report |
| PDF, DOCX, immagini, XLSX generico | Non implementato | Serve conversione esplicita o un nuovo adattatore |

Installare l'extra `ingestion` non aggiunge automaticamente estrattori: le librerie
opzionali previste in `pyproject.toml` non sono collegate a una pipeline PDF/DOCX.

## Sequenza

```mermaid
sequenceDiagram
    actor Operator as Operatore
    participant CLI as CLI o API
    participant Adapter as Adattatore
    participant DB as SQLite
    Operator->>CLI: Seleziona file e database
    CLI->>Adapter: Legge e valida struttura
    opt CSV canonico
        Adapter->>Adapter: Valida tutte le righe prima dell'import
    end
    Adapter->>DB: Apre transazione di import
    alt CSV canonico
        Adapter->>DB: Confronta identita e inserisce righe nuove
    else Pacchetto XLSX e TXT
        Adapter->>DB: Conserva sorgenti, celle, baseline e mapping
        Adapter->>Adapter: Valida le righe mentre legge i workbook
        Adapter->>DB: Inserisce righe e report
    end
    alt Errore o conflitto
        Adapter->>DB: Rollback del contenuto importato
        CLI-->>Operator: Errore esplicito
    else Import valido
        Adapter->>DB: Commit
        CLI-->>Operator: Conteggi e risultato
    end
    Note over CLI,DB: Schema inizializzato o migrato separatamente prima dell'import
    Note over Operator,DB: Indicizzazione e pubblicazione del catalogo sono operazioni successive
```

## CSV canonico

`ingestion.py` usa il parser CSV standard con UTF-8, BOM opzionale e virgola come
separatore. Le intestazioni obbligatorie sono `order_id`, `line_id`, `description`
e `source_ref`; sono ammesse solo `supplier`, `amount` e `currency` come aggiuntive.
Il [contratto dati](data-contract.md) descrive tipi e valori vuoti.

Le identità ordine/riga sono stringhe: non convertirle in numeri né eliminare
zeri iniziali. Gli spazi esterni di identificativi, fornitore e fonte vengono
rimossi; `description` viene conservata esattamente. Ogni riga deve avere descrizione
e fonte non vuote. Importi finiti sono letti con `Decimal`; valuta omessa o vuota
nel CSV assume EUR. Non usare questo default quando la valuta non è conosciuta:
risolvere il mapping prima dell'import o predisporre un adattatore esplicito.

Doppie identità nello stesso CSV sono rifiutate anche se identiche. Rispetto al
database, stessa identità e stessi valori sono idempotenti; stessa identità con
contenuto diverso annulla l'intero import. Righe con descrizioni uguali e identità
diverse rimangono distinte.

```bash
.venv/bin/python -m spend_rag.cli validate-csv fixtures/orders.synthetic.csv
.venv/bin/python -m spend_rag.cli import-csv fixtures/orders.synthetic.csv \
  --db data/demo/orders.sqlite3
```

Il CSV non contiene un campo L1: `import-csv` non crea il mapping `source_orders`.
Il testo integrale del CSV va conservato separatamente quando serve un backup della fonte.

## Pacchetto XLSX e testo

L'adattatore richiede quattro ruoli: workbook ordini, catalogo fornitore, riepilogo
fornitore e testo baseline. I ruoli XLSX sono identificati dalle intestazioni
esatte definite in `source_bundle.HEADERS`, non dal nome del file. Sono richiesti
un foglio per workbook e un file per ruolo. I file temporanei `~$` sono ignorati;
tra i file letti, strutture sconosciute o ruoli duplicati bloccano l'import.

1. Calcolo SHA256 dei file e riconoscimento delle intestazioni.
2. Estrazione delle intestazioni numerate consecutive dal TXT come baseline L1.
3. Calcolo dell'identità del pacchetto da ruoli e hash, indipendente dai nomi file.
4. Apertura della transazione e confronto con import già presenti.
5. Conservazione dei byte sorgenti e delle celle OOXML, incluse intestazioni,
   formule, tipo e valore memorizzato. Le formule non vengono eseguite.
6. Trasformazione delle sole righe del workbook ordini in `OrderLine`.
7. Registrazione del mapping L1, della provenienza e delle anomalie; commit unico.

La lettura delle righe OOXML avviene in streaming; i byte completi dei file sono
comunque letti per hash e archiviazione. Non è una pipeline a memoria costante
rispetto alla dimensione dei file.

### Mapping del workbook ordini

| Colonna | Uso |
| --- | --- |
| A | Etichetta L1, confrontata con la baseline TXT |
| B, C, D | Proposte pregresse L2/L3/L4, conservate senza approvazione |
| E, F | Fornitore e identificativo ordine ODA |
| I | Descrizione estesa originale, preferita come L4 |
| H | Fallback a descrizione breve se I è vuota |
| G, M | Descrizione composita e profilo fornitore: conservati, esclusi dal testo embedding |
| J, K, L | Contesto originale contabile, centro di costo e categoria, conservato |
| N, O, P | Tre importi originali distinti, conservati senza aggregazione canonica |

`line_id` deriva da hash file, foglio e numero riga. `source_ref` usa
`source://HASH/FOGLIO#row=N`. Questi sono identificativi locali, non posizioni ERP.
Una formula nel campo L4 selezionato o in A/E/F invalida l'import. I listini non
producono altre righe acquisto. Le quantità e la valuta non sono dedotte: per
questo adattatore importo e valuta canonici restano sconosciuti.

```bash
.venv/bin/python -m spend_rag.cli import-sources official_sources
.venv/bin/python -m spend_rag.cli source-report
.venv/bin/python -m spend_rag.cli provenance ORDINE ID_RIGA
```

Reimportare lo stesso pacchetto è idempotente. Un pacchetto diverso viene rifiutato
se il database contiene già sorgenti: per una nuova revisione utilizzare un database
separato e confrontare i risultati. Non modificare gli hash per aggirare il controllo.

## Controlli di accettazione e fasi successive

Verificare conteggio righe, fonti, fallback H/I, duplicati preservati, ODA condivisi
tra fornitori e differenze tra descrizioni proposte e originali. Un report di
anomalie non equivale a una correzione automatica dei dati.

Dopo l'import: scegliere la baseline, indicizzare il task `document` per la ricerca,
preparare `clustering` se serve la scoperta, produrre/revisionare un run e costruire
il catalogo. Gli snapshot precedenti non includono le nuove righe. Vedere
[aggiunta di contenuti](adding-content.md) per le procedure incrementali e
[metodo tassonomie](taxonomy-method.md) per i due percorsi di classificazione.
