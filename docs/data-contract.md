# Dati di ingresso e tassonomia

Il formato effettivo degli ordini e la proposta aziendale L1 non sono ancora
disponibili. La base usa un CSV canonico; estrattori PDF/DOCX/XLSX e OCR delle
scansioni saranno implementati dopo aver esaminato esempi anonimizzati.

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
L1 sarà importato con versione, ID stabili, etichette e definizioni, eventuali
codici legacy, esempi e confini delle categorie. L2 e L3 avranno ID indipendenti
dalle etichette, padre obbligatorio al livello precedente e provenienza del run.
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
