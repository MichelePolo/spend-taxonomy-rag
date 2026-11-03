# Fonti e versioni

Ricognizione iniziale: 1 novembre 2026. In quella fase furono consultate le fonti
e scaricato il codice, senza modelli o runtime compilati. Successivamente sono
stati eseguiti download verificato, build Docker e inferenza CPU reale. Per lo
stato attuale vedere [architettura](architecture.md) e [portabilità](portability.md).

| Riferimento | Versione / uso |
| --- | --- |
| [Video](https://www.youtube.com/watch?v=a3phbLhwR9s) | Alessio Garau, “EmbeddingGemma 2: ricerca immediata tra migliaia di documenti” |
| [GemmaDesk](https://github.com/GarauGarau/GemmaDesk) | Commit `a722aac95a4e429c2afa833202f2bfbb84fe09a6`, licenza AGPL-3.0 |
| [Bootstrap upstream](https://github.com/GarauGarau/GemmaDesk/blob/a722aac95a4e429c2afa833202f2bfbb84fe09a6/scripts/bootstrap.py) | Provenienza di revisioni e SHA256 dei pesi |
| [llama.cpp b11658](https://github.com/ggml-org/llama.cpp/tree/b11658) | Commit `3e4dfa8f39f904e681737d9f512a6e6338d848aa` |
| [API llama-server](https://github.com/ggml-org/llama.cpp/blob/b11658/tools/server/README.md) | Endpoint `/v1/embeddings`, pooling mean, embedding normalizzati |
| [EmbeddingGemma 2](https://huggingface.co/google/embeddinggemma-2) | Modello del video, distinto da EmbeddingGemma 300M |
| [GGUF](https://huggingface.co/ggml-org/embeddinggemma-2-GGUF/tree/bfcd298762cc34d0357ece5ebdd31791a3a374d8) | Q8_0 e proiettore opzionale, revision fissata |
| [Guida Google](https://ai.google.dev/gemma/docs/embeddinggemma/inference-embeddinggemma-with-sentence-transformers) | Prompt distinti, 768 dimensioni, MRL 128/256/512, rinormalizzazione |

## Cosa è stato identificato nel sorgente

Il README indica esplicitamente che il repository accompagna il video. Il
bootstrap fissa llama.cpp b11658 e i checksum dei modelli. `archivio_gemma/core.py`
usa SQLite/NumPy e i prompt di retrieval. Il worker `native/embed.cpp` usa mean
pooling e controlla l'output a 768 dimensioni. Il discovery dei topic usa i
componenti BERTopic, UMAP e HDBSCAN. L'applicazione originale è desktop Qt,
con backend CPU/Vulkan e funzionalità multimediali non necessarie per il primo
percorso testuale degli acquisti.

L'adattamento HTTP, il servizio FastAPI, il CSV canonico, i contratti L1-L4 e i
profili Docker sono decisioni di questo progetto. Non erano già un prodotto
acquisti pronto nel repository del video. Il catalogo L1 d'esempio è sintetico.

## Script e trascrizione

Il submodule contiene gli script originali dell'autore, conservati senza
modifiche. I sottotitoli automatici italiani sono stati scaricati con yt-dlp
`2026.10.26`, senza audio o video, e convertiti in testo con timestamp. Il testo
automatico può contenere errori, soprattutto sui nomi tecnici; non è un copione
verificato dall'autore. È locale sotto `references/video/`, con descrizione e
metadati del video. Lo script di recupero è versionato per riprodurre il download.

Il link al repository è stato verificato nella descrizione del video; non è
stato necessario dipendere dai commenti. Fonti e revisioni permettono di riprendere
lo sviluppo senza assumere che il ramo upstream resti invariato.

## Riferimenti per l'implementazione

- [Uso HDBSCAN](https://hdbscan.readthedocs.io/en/latest/basic_hdbscan.html): API di
  clustering e gestione delle etichette outlier `-1`.
- [UMAP per clustering](https://umap-learn.readthedocs.io/en/latest/clustering.html):
  riduzione prima del clustering e necessità di validare i gruppi ottenuti.
- [Porte Compose](https://docs.docker.com/reference/compose-file/services/#ports):
  distinzione tra porta pubblicata sull'host e porta nel container.
- [Tokenizer llama-server](https://github.com/ggml-org/llama.cpp/blob/b11658/tools/server/README.md):
  `/tokenize` e `add_special` per controllare il budget prima dell'embedding.
