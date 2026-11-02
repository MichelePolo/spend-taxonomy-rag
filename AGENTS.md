# Regole di lavoro

- L'utente ha liberato le risorse e autorizzato la prosecuzione: download dei pesi,
  build Docker e inferenza locale possono essere eseguiti esplicitamente.
- Verifiche di default con `make check`; test seriali, niente import Torch/Transformers
  o esecuzione di setup upstream. Controllare memoria e porte prima dei job reali.
- Non committare ordini reali, tassonomie aziendali, segreti, database o pesi.
  Usare `data/`, `models/`, `artifacts/` e fixture sintetiche versionate.
- L4 è il testo originale della riga ordine. Le normalizzazioni vanno in campi separati.
- L1 è una baseline aziendale versionata; modifiche solo come proposte distinte.
- L2/L3 sono da generare sul corpus e revisionare, non da hardcodare come verità.
- Non equiparare similarità coseno, probabilità di cluster e accuratezza di classificazione.
- `references/GemmaDesk` è upstream fissato: non modificarlo; conservare la licenza.
- Non introdurre dipendenze pesanti nel percorso CLI/test/API di base.
- Gli script devono funzionare da qualsiasi directory usando percorsi relativi al file.
- Non arrestare servizi esistenti per liberare porte. API su loopback e porta
  automatica di default; embedding esposto solo nella rete Docker, salvo overlay esplicito.
