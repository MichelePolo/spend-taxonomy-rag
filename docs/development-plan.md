# Piano di sviluppo e verifica

## Implementato

- Workspace Python, Docker/Compose, CI e fonti del video fissate.
- Gestione porte automatica, loopback e inferenza disabilitata di default.
- Import CSV con anteprima, idempotenza, conflitti atomici e conservazione L4.
- Import completo XLSX/testo con provenienza per cella, baseline e report anomalie.
- Lanciatore corpus con avanzamento, cache riutilizzabile ed export per run.
- Migrazione SQLite e baseline L1 versionate/immutabili.
- Cache vettoriale float32 con fingerprint, checkpoint e ricerca coseno con fonti.
- Scoperta gerarchica L2/L3 via UMAP/HDBSCAN e nomi estratti dal corpus.
- Gestione ambiguità, piccoli gruppi e outlier, senza approvazioni automatiche.
- Revisione con controllo di concorrenza, aggiunte manuali L2/L3 e audit.
- Export JSON/CSV, API e CLI, risposte estrattive con citazioni.
- UI di consultazione con selettori L1/L2/L3, prodotti, ricerca e dettagli.
- Snapshot versionati, ricerca FTS5 paginata, alias e riferimenti tecnici.
- Proposte concettuali da definizioni sul corpus e candidati semantici distinti.
- Documentazione di architettura C4, ingestion, utilizzo e portabilità.

Build Docker e inferenza con pesi reali verificati sono state eseguite. I test
automatici usano servizi controllati e fixture sintetiche, non dimostrano
accuratezza semantica. La CI non installa analytics né accede ai dati aziendali.

## Prossimi passi con dati e risorse disponibili

1. Completare le definizioni della baseline L1 ricevuta. Confermare il
   namespace di ID ordine (società/anno se necessario), formati e unità riga.
2. Estendere le misure già eseguite sul corpus completo e mantenere report locali
   di tempi, memoria, copertura e ripartenza. Confrontare il comportamento con GemmaDesk.
3. Revisionare UMAP/HDBSCAN sul corpus, confrontando stabilità, gruppi e outlier.
   Tarare soglie L1, margini e dimensioni minime dei gruppi su annotazioni reali.
4. Estendere l'estrazione ad altri layout XLSX, PDF/DOCX e OCR, con hash documenti,
   revisioni, evidenze pagina/riga e revisione degli errori di estrazione.
5. Aggiungere UI di caricamento/revisione, job persistenti e riprendibili, accesso
   aziendale autenticato e strumenti merge/split/rinomina dei gruppi.
6. Confrontare scoperta globale e gruppi entro L1 per proporre miglioramenti della
   baseline in un catalogo separato con mapping. Mai alterare L1 implicitamente.
7. Scegliere un LLM locale per sintesi RAG ed eventualmente etichette più leggibili;
   misurare risposte fondate, citazioni e astensione. Nessun modello scelto implicitamente.
8. Revisionare definizioni, alias e riferimenti del catalogo navigabile; misurare
   falsi positivi e copertura delle righe ancora da classificare. Pianificare retention
   degli snapshot, trasferimento delle revisioni tra run e prove di restore ripetibili.

## Accettazione della qualità

Costruire un campione annotato e stratificato per categoria, rarità, formato e
ambiguità; conservare una parte separata di verifica. Target e quantità devono
riflettere i dati reali, non percentuali inventate durante lo sviluppo.

Misurare copertura L1-L3, quota da revisionare, accordo con revisori, macro-F1 L1,
purezza/stabilità dei gruppi, errori gerarchici, retrieval Recall@k/MRR e fedeltà
delle citazioni. Separare categorie rare e frequenti. Coseno, probabilità di
appartenenza al cluster e silhouette non equivalgono ad accuratezza aziendale.
Controllare inoltre quadratura righe/importi per valuta tra import ed export.

## Verifiche leggere disponibili

`make check` esegue in sequenza i test e valida Compose base/overlay. Non carica
modelli, non avvia container e non installa analytics. Le prove API usano un client
in-process; i test porte aprono solo socket temporanei su loopback e li rilasciano.
`python3.12 scripts/serve.py --check` controlla la porta senza avviare l'API.
