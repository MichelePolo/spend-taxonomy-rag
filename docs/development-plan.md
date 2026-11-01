# Piano di sviluppo e test

## Preparazione completata

- Repository privato e workspace Python 3.12, dipendenze opzionali e lockfile.
- Riferimento GemmaDesk fissato, script originali e trascrizione locale del video.
- Dockerfile API/test, Dockerfile llama.cpp CPU e profili Compose disattivati.
- CSV sintetico, import atomico/idempotente SQLite, contratti L1-L4.
- Client embedding con test controllati, script pesi con checksum e download esplicito.
- CI leggera senza pesi, GPU, librerie analytics o dati reali.

## 1. Concordare dati e baseline

Ottenere esempi anonimizzati rappresentativi dei formati reali e il catalogo L1
proposto. Definire se ID ordine è globale o richiede società/anno nel namespace.
Accettazione: mapping documentato, fonti tracciabili, nessuna perdita di descrizioni,
importi e righe; fixture di casi ambigui, bilingui, storni e ordini multi-categoria.

## 2. Ingestion documentale

Implementare XLSX/CSV e poi PDF/DOCX, OCR soltanto dove necessario. Aggiungere
hash documenti, revisioni, estrazione per riga, checkpoint ed errori riprendibili.
Accettazione: secondo import senza duplicati; conflitti visibili; estrazione
verificata manualmente su campione; nessun invio a servizi esterni.

## 3. Validare l'inferenza reale

Quando GPU/RAM sono disponibili, scaricare il solo modello testuale con checksum,
costruire l'immagine e provare il server CPU. Controllare `/health`, dimensioni,
norme, prompt, tokenizzazione, testi lunghi, timeout e RSS/tempi su poche righe.
Confrontare il vettore/prossimi vicini con il riferimento GemmaDesk. Testare poi
il batch reale prima di definire i limiti definitivi. Attivare GPU solo dopo una
scelta esplicita di backend e budget.

## 4. Retrieval e scoperta tassonomica

Persistenza degli embeddings con manifest/versioni, cosine retrieval NumPy,
UMAP/HDBSCAN con seed riproducibile, handling di piccoli gruppi/outlier, proposta
gerarchica L2/L3 ed etichette con evidenze. Confrontare clustering dentro L1 con
clustering globale; creare proposte L1 separate. L'eventuale LLM per etichettare
e rispondere in RAG si sceglie in questa fase, senza confonderlo con EmbeddingGemma.

## 5. Revisione ed export

Interfaccia di upload, avanzamento e revisione; merge/split di cluster; approvazione
dei percorsi e audit; export L1-L4 e confronto versioni. RAG con citazioni precise,
astensione quando mancano evidenze e isolamento dei documenti come dati non fidati.

## Verifica della qualità

Costruire un campione annotato e stratificato per L1, rarità, formato e ambiguità;
tenere separata una parte di verifica. Quantità e target vanno concordati quando
si conoscono i dati, senza inventare ora percentuali di accuratezza.

Misurare copertura L1-L3, quota non assegnata/revisionata, accordo con revisori,
macro-F1 L1 dove ci sono etichette, purezza e stabilità dei gruppi L2/L3, errori
gerarchici, retrieval Recall@k/MRR e fedeltà delle citazioni. Spezzare i risultati
per categorie piccole e frequenti; non interpretare silhouette o coseno come
accuratezza aziendale. Verificare anche conteggi di righe e quadratura importi
per valuta tra import/export.

## Comandi sicuri oggi

`make check PYTHON=python3.12` usa fixture piccole e mock HTTP, senza inferenza.
`uv lock --check` verifica risoluzione dipendenze, non installa i pacchetti.
I test d'integrazione con modelli reali e le build Docker sono rimandati e non
fanno parte della CI automatica iniziale. Il limite di memoria Compose è un tetto
di esecuzione, non vale come benchmark né limita la compilazione Docker.
