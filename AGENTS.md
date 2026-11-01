# Regole di lavoro

- Il progetto è nella fase di preparazione workspace. Non avviare inferenza,
  download dei pesi, build Docker o job ML finché l'utente non avvia quella fase.
- GPU occupata e RAM limitata: verifiche di default con `make check`; niente
  parallelismo di test, import Torch/Transformers o esecuzione di setup upstream.
- Non committare ordini reali, tassonomie aziendali, segreti, database o pesi.
  Usare `data/`, `models/`, `artifacts/` e fixture sintetiche versionate.
- L4 è il testo originale della riga ordine. Le normalizzazioni vanno in campi separati.
- L1 è una baseline aziendale versionata; modifiche solo come proposte distinte.
- L2/L3 sono da generare sul corpus e revisionare, non da hardcodare come verità.
- Non equiparare similarità coseno, probabilità di cluster e accuratezza di classificazione.
- `references/GemmaDesk` è upstream fissato: non modificarlo; conservare la licenza.
- Non introdurre dipendenze pesanti nel percorso CLI/test/API di base.
- Gli script devono funzionare da qualsiasi directory usando percorsi relativi al file.
