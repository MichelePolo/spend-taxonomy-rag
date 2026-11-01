# Architettura prevista

Il progetto riprende i componenti del riferimento GemmaDesk: EmbeddingGemma 2 in
GGUF Q8_0, llama.cpp b11658, Python, SQLite, vettori NumPy, UMAP/HDBSCAN. Per Docker
si separa il servizio di embedding dal codice applicativo usando llama-server
HTTP anziché il worker C++ incorporato nell'app desktop. Questo adattamento è
predisposto e testato con risposte controllate; la compatibilità reale andrà
validata prima dell'ingestion aziendale.

```mermaid
flowchart TD
  A[PDF DOCX XLSX CSV] --> B[Estrazione e controllo righe]
  B --> C[SQLite: originale, fonte, hash, revisioni]
  C --> D[EmbeddingGemma 2 via llama.cpp]
  D --> E[Indice retrieval: prompt documento/query]
  D --> F[Vettori clustering e classificazione separati]
  G[L1 aziendale versionato] --> H[Proposte di assegnazione L1]
  F --> H
  H --> I[Scoperta gerarchica L2 e L3]
  I --> J[Etichette, evidenze, revisione umana]
  J --> K[Tassonomia approvata e export]
  E --> L[RAG con citazioni delle righe ordine]
```

Il diagramma rappresenta il prodotto da sviluppare, non funzionalità già tutte
operative. Oggi sono presenti import CSV/SQLite, validazioni, adattatore HTTP,
API di stato e configurazione Docker.

## Regole di progettazione

1. Originali immutabili: L4 conserva descrizione e riferimenti della singola riga.
   Normalizzazione e chunking producono campi derivati, non sostituiscono il testo.
2. Distinguere righe ripetute reali da duplicazioni di import. Il prototipo usa la
   chiave `(order_id, line_id)`; un cambiamento sullo stesso ID richiede una revisione
   esplicita, non un aggiornamento silenzioso.
3. L1 è una baseline esterna. Salvare proposte di merge/split/rinomina separatamente,
   includendo motivazione, copertura e confronto con la versione attuale.
4. L2/L3 derivano dai dati: raggruppamento dentro L1 e sottogruppi dentro L2,
   confrontato con scoperta globale per rilevare limiti della baseline. Non forzare
   cluster per categorie piccole, ambigue o prive di esempi sufficienti.
5. EmbeddingGemma produce vettori, non risposte testuali o nomi di categorie. Nomi
   iniziali possono derivare da termini distintivi ed esempi; un LLM locale opzionale
   per etichettatura e RAG verrà scelto e provato successivamente. Nessun fornitore
   cloud configurato implicitamente.
6. Ogni futura esecuzione salva versione tassonomia, checksum modello, task/prompt,
   dimensione, normalizzazione, parametri, seed, hash dati e stato di revisione.
   Cambiare una di queste chiavi invalida la cache corrispondente.
7. Separare embeddings retrieval, classification e clustering: non mescolare gli
   spazi creati con prompt diversi. Il client tronca MRL e rinormalizza.
8. Similarità e membership del cluster sono segnali, non probabilità di correttezza.
   Una soglia di approvazione richiede calibrazione su un campione annotato.

## Persistenza e risorse

SQLite è sufficiente come punto di partenza per circa mille ordini; il numero di
righe e chunk andrà misurato. Previsti vettori float32 NumPy su disco e ricerca
coseno esatta iniziale: nessun database vettoriale aggiuntivo obbligatorio.
La tabella iniziale `order_lines` è già implementata. Migrazioni per tassonomie,
assegnazioni, revisioni, audit, manifest dei vettori e job riprendibili sono attività
del prossimo sviluppo, non funzionalità già disponibili.

Docker: API leggera, test senza rete, inferenza CPU attivabile separatamente.
Non vengono montati dispositivi GPU. Un futuro profilo Vulkan/CUDA richiederà
verifica dell'hardware host e del runtime; non viene presentato come già validato.
La build CPU disabilita istruzioni native specifiche del computer di compilazione.
La portabilità su altre architetture va confermata con build e smoke test dedicati.

Il contesto del modello è 8192 token; il servizio iniziale limita batch/ubatch a
2048 per contenere il budget. Prima dei documenti lunghi serviranno tokenizer,
chunking consapevole delle righe e test di rifiuto dei testi troppo lunghi. La
pipeline non deve affidarsi a troncamenti silenziosi.
