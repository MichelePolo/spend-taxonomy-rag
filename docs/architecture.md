# Architettura implementata e sviluppi successivi

Il progetto usa EmbeddingGemma 2 GGUF Q8_0 e llama.cpp b11658, con un adattatore
HTTP a llama-server. Il riferimento GemmaDesk rimane fissato e non modificato.
L'applicazione separa gestione dati, embedding esterni e clustering opzionale.

```mermaid
flowchart TD
  A[CSV canonico] --> B[Validazione e import atomico]
  B --> C[SQLite: righe originali]
  C --> D[Cache persistente float32 per task e modello]
  D <--> E[llama-server EmbeddingGemma 2]
  D --> F[Ricerca coseno esatta]
  F --> G[Estratti con citazioni]
  H[L1 aziendale immutabile] --> I[Proposte L1 per similarità e margine]
  D --> I
  I --> J[UMAP e HDBSCAN: L2 e L3]
  J --> K[Etichette estrattive e revisione umana]
  K --> L[SQLite: run, revisioni e audit]
  L --> M[Export JSON e CSV L1-L4]
```

CLI e API condividono gli stessi servizi, senza inferenza o download al bootstrap.
L'API è locale, a singolo worker; le operazioni index/discover sono sincrone e
serializzate tra loro. Non sono ancora presenti coda persistente dei job o UI.

## Dati e vettori

SQLite memorizza ordini, cataloghi, run, assegnazioni, eventi di revisione e cache
vettoriale. I vettori sono BLOB float32 little-endian normalizzati. Per tenere
leggero il percorso API, la prima ricerca coseno usa la libreria standard Python:
non serve un database vettoriale o a grafo. NumPy è importato soltanto nel percorso
analytics. Questa scelta attua il percorso inizialmente previsto con NumPy senza
renderlo una dipendenza obbligatoria del runtime base.

La chiave della cache include modello, revisione dichiarata/checksum, dimensione,
normalizzazione, task, prefisso e hash del testo. Retrieval-document, retrieval-query,
classification e clustering sono spazi distinti. Ogni vettore completato viene
salvato prima di elaborare il successivo, consentendo il recupero dopo interruzioni.
L'indice deriva dalla copertura delle righe correnti; una ricerca con copertura
incompleta viene rifiutata. Un run conserva l'insieme delle proprie righe anche
quando si importano altri ordini successivamente.

Il database v1 del primo scaffold viene migrato in modo additivo a v2, senza
modificare descrizioni o importi. Identità duplicata e contenuto differente
producono un conflitto atomico; le revisioni documentali sono un lavoro successivo.

## Tassonomia e audit

L1 viene importato con ID, etichetta e descrizione. La medesima versione è
immutabile; versioni nuove possono essere aggiunte senza cambiare le precedenti.
Il confronto usa prompt classification sia per ordini sia per definizioni L1.
Le soglie iniziali di coseno/margine sono configurabili e non calibrate.

Dentro ciascun L1 proposto, UMAP/HDBSCAN scoprono L2 e poi L3. Vengono conservati
seed, parametri, versioni delle librerie, prompt e hash del corpus nel manifest.
I gruppi troppo piccoli e gli outlier restano parziali e revisionabili. Le
etichette derivano da termini del corpus ponderati per frequenza locale e rarità
globale; non sono nomi canonici generati da un LLM. Nessun percorso viene approvato
automaticamente, anche se i segnali numerici sono alti.

Un revisore può aggiungere nodi L2/L3 e correggere/approvare un percorso. Ogni
operazione è registrata; l'approvazione richiede fonte della riga e percorso
completo. La revisione attesa impedisce aggiornamenti persi. Il revisore è un
nome dichiarato, non un'identità autenticata: l'accesso aziendale è futuro.

Il manifest segnala separatamente righe L1 ambigue e categorie alternative. Non
implementa ancora suggerimenti globali di merge/split L1 o un confronto tra
cataloghi. L4 resta il testo della riga, mai una riscrittura generativa.

## Limiti e prove reali ancora da svolgere

L'API e il client embedding sono verificati con test controllati. Le librerie
UMAP/HDBSCAN e il modello reale non sono stati avviati per rispettare i vincoli
hardware; non sono misurate qualità, latenza o RAM della pipeline reale.
La build Docker e la portabilità su altre architetture richiedono smoke test.

Il modello supporta un contesto più ampio, ma il servizio è configurato con
batch/ubatch 2048. Il client conta i token con `/tokenize`, prefisso e token speciali
inclusi, e rifiuta oltre 2000 token senza troncare. Documenti lunghi richiederanno
estrazione e chunking con riferimenti di pagina/riga.

Il servizio base usa solo CPU. La GPU non è montata e un eventuale profilo Vulkan
oppure CUDA deve ancora essere preparato e verificato. API su porta host automatica;
embedding accessibile solo sulla rete Docker salvo overlay esplicito. Il lanciatore
locale riserva un socket loopback; non termina processi che occupano una porta.

La risposta attuale è estrattiva, con contesto e citazioni. Un LLM locale per
risposte sintetizzate sarà una componente separata, con verifiche di fondamento
delle risposte e delle citazioni; non è implicito nell'uso di EmbeddingGemma.
