# Fonti e versioni

Le revisioni dei pesi e del runtime sono fissate in `config/models.lock.json`
e nei Dockerfile. Sono stati eseguiti download verificato, build Docker e
inferenza CPU reale. Per lo stato attuale vedere [architettura](architecture.md)
e [portabilità](portability.md).

| Riferimento | Versione / uso |
| --- | --- |
| [llama.cpp b11658](https://github.com/ggml-org/llama.cpp/tree/b11658) | Commit `3e4dfa8f39f904e681737d9f512a6e6338d848aa` |
| [API llama-server](https://github.com/ggml-org/llama.cpp/blob/b11658/tools/server/README.md) | Endpoint `/v1/embeddings`, pooling mean, embedding normalizzati |
| [EmbeddingGemma 2](https://huggingface.co/google/embeddinggemma-2) | Modello di embedding, distinto da EmbeddingGemma 300M |
| [GGUF](https://huggingface.co/ggml-org/embeddinggemma-2-GGUF/tree/bfcd298762cc34d0357ece5ebdd31791a3a374d8) | Q8_0 e proiettore opzionale, revision fissata |
| [Guida Google](https://ai.google.dev/gemma/docs/embeddinggemma/inference-embeddinggemma-with-sentence-transformers) | Prompt distinti, 768 dimensioni, MRL 128/256/512, rinormalizzazione |

## Componenti del progetto

L'inferenza usa EmbeddingGemma 2 tramite l'API HTTP di llama.cpp. Il percorso
acquisti combina SQLite, clustering UMAP/HDBSCAN, servizio FastAPI, interfaccia
browser e profili Docker. Il formato CSV canonico e i contratti L1-L4 sono
specifici del progetto; il catalogo L1 d'esempio è sintetico.

## Riferimenti per l'implementazione

- [Uso HDBSCAN](https://hdbscan.readthedocs.io/en/latest/basic_hdbscan.html): API di
  clustering e gestione delle etichette outlier `-1`.
- [UMAP per clustering](https://umap-learn.readthedocs.io/en/latest/clustering.html):
  riduzione prima del clustering e necessità di validare i gruppi ottenuti.
- [Porte Compose](https://docs.docker.com/reference/compose-file/services/#ports):
  distinzione tra porta pubblicata sull'host e porta nel container.
- [Tokenizer llama-server](https://github.com/ggml-org/llama.cpp/blob/b11658/tools/server/README.md):
  `/tokenize` e `add_special` per controllare il budget prima dell'embedding.
