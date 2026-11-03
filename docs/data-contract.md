# Dati di ingresso e tassonomia

Sono supportati CSV canonico e pacchetto sorgenti composto da un workbook ordini,
due listini e un testo con baseline L1 e proposte pregresse. L'estrazione PDF/DOCX,
OCR e altri layout Excel richiedono adattatori ulteriori.

## Pacchetto XLSX e testo

`import-sources` identifica i file dalle intestazioni, senza dipendere dai nomi.
Richiede esattamente un file per ruolo e un foglio per workbook; non ignora fogli
o workbook sconosciuti. Legge OOXML in streaming, comprese shared strings, senza
eseguire formule, macro o collegamenti. Conserva una copia byte per byte dei file
nel database e celle originali con numero riga, foglio, tipo, formula e valore
memorizzato. Nessun contenuto aziendale è incluso nelle fixture di test.

Il foglio ordini produce una voce per riga sorgente. I due listini sono riferimenti,
non ulteriori acquisti. `order_id` conserva ODA; `line_id` deriva dall'hash della
tripla file/foglio/riga e non pretende di essere la posizione nativa di un ERP.
Questo evita fusioni quando lo stesso ODA ricorre su più righe o fornitori.
Duplicati esatti e possibili alias fornitore sono segnalati, mai eliminati o fusi.

L4 usa `Original Extended Description` (I), con fallback esplicito a
`Original Short Description` (H). Mantiene spazi e newline. La vecchia colonna D
è una proposta distinta; la colonna G composita e il profilo fornitore M non
entrano nel testo embedding. Eventuali formule in I/H selezionata o nei campi
identificativi bloccano l'import, senza utilizzare il risultato memorizzato.

Le intestazioni numerate del testo definiscono la baseline L1: etichette immutate,
ID locali derivati dall'etichetta e versione derivata dall'hash del testo. Non sono
codici ERP ufficiali. La colonna A viene mappata esattamente alla baseline;
la categoria originale L resta separata, anche quando contiene refusi.
L2/L3 già presenti nei file sono proposte non validate, conservate come riferimento.

Le tre colonne importo N/O/P restano distinte nelle celle originali. Il pacchetto
non dichiara valuta, quantità, prezzo unitario o unità contabile della riga:
`amount` e `currency` sono quindi `null`, senza somme o valuta implicita. SQLite
usa una stringa vuota interna per valuta sconosciuta nei database migrati.

L'import è una transazione completa: errori su qualsiasi riga annullano l'intero
pacchetto. Il medesimo contenuto è idempotente; file modificati richiedono un nuovo
database di revisione per evitare di contare due volte un archivio aggiornato.

## Una riga CSV per voce ordine

UTF-8, separatore virgola, intestazioni univoche. Campi con virgole o newline
racchiusi tra doppi apici. Importi con punto decimale, senza separatori delle
migliaia; importi negativi ammessi per storni. Non effettuare somme tra valute
diverse senza una politica di cambio esplicita.

| Campo | Obbligatorio | Significato |
| --- | --- | --- |
| order_id | sì | Identificativo ordine stabile, stringa |
| line_id | sì | Identificativo riga nell'ordine, stringa |
| description | sì | L4 originale, senza riscrittura |
| source_ref | sì | Riferimento documento e pagina/riga verificabile |
| supplier | no | Fornitore, utile al revisore ma non scorciatoia per categorizzare |
| amount | no | Decimal, non float; vuoto = sconosciuto |
| currency | no | Codice di tre lettere maiuscole, default EUR |

Il controllo della valuta è sintattico, non una validazione contro un registro
ISO. Gli identificativi mantengono gli zeri iniziali. Stessa descrizione su ordini
diversi rimane una riga distinta. File con colonne inattese o righe non valide
vengono rifiutati: il mapping verso lo schema deve essere esplicito.

## Gerarchia

`config/taxonomy.example.json` è un esempio sintetico, non una proposta aziendale.
L1 viene importato con versione, ID, etichette e definizioni. Il contratto attuale
non prevede campi strutturati per codici legacy, esempi e confini: questi possono
essere documentati nella descrizione o richiedono un'estensione esplicita.
L2 e L3 hanno ID distinti dalle etichette, padre obbligatorio al livello precedente
e provenienza del run; gli ID statistici dipendono dai membri del gruppo.
La gerarchia deve essere aciclica; il vincolo sui livelli impedisce cicli.

L4 è una riga ordine collegata al percorso, non un nodo di catalogo generato.
Conservare sempre `order_id`, `line_id`, descrizione originale e fonte. Una voce
che include più servizi resta ambigua finché non è revisionata; non dividere
importi o creare sottorighe artificiali senza evidenza.

Stati disponibili: `unassigned`, `proposed`, `approved`, `rejected`. Il contratto
`Assignment` verifica padre/figlio, percorso completo ed evidenza per l'approvazione.
Le revisioni sono persistite con revisore dichiarato, motivazione, stato precedente
e successivo. La revisione attesa impedisce aggiornamenti persi tra revisori.

## Export disponibile

JSON e CSV includono ID ordine/riga, L1/L2/L3 ID ed etichette, L4 originale, fonte,
importo e valuta, versione tassonomia, stato, evidenze, revisione e dati del revisore.
Nel manifest del run è disponibile una lista separata di righe ambigue per revisione
di L1. Proposte automatiche di merge/split L1 e mapping tra cataloghi restano future.

I dati reali vanno in `data/` e non nelle fixture. La riproducibilità su GitHub
si basa esclusivamente su esempi sintetici.

Per ordine delle operazioni e semantica delle transazioni vedere
[ingestion](ingestion.md). Per il registro prodotti, le alternative e la differenza
tra clustering e categorie navigabili vedere [metodo tassonomie](taxonomy-method.md).
