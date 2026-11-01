# Spend Taxonomy RAG

Workspace per un prodotto locale che organizzi circa **1.000 ordini di acquisto**
in una tassonomia a quattro livelli, con ricerca semantica e RAG sulle fonti.

**Stato: preparazione dello sviluppo.** Import CSV e contratti di base funzionano;
generazione tassonomica, estrazione documentale, indice semantico, revisione ed
esperienza utente sono ancora da implementare. Nessun risultato AI viene simulato.

| Livello | Significato | Regola |
| --- | --- | --- |
| L1 | Spend category aziendale | Importare e versionare la proposta; miglioramenti separati |
| L2 | Famiglia generata dal corpus | Proposta con esempi rappresentativi, da revisionare |
| L3 | Sottofamiglia generata | Figlia di L2, con criteri di inclusione/esclusione |
| L4 | Descrizione originale della riga ordine | Conservare testo, ordine, riga e fonte |

Un ordine può contenere righe appartenenti a categorie diverse. L'unità di lavoro è
la **riga d'ordine**, non necessariamente l'intero documento.

## Verifiche leggere, disponibili subito

Non richiedono installazione di dipendenze Python, pesi o avvio di container:

```bash
make check PYTHON=python3.12
make demo PYTHON=python3.12
make doctor PYTHON=python3.12
```

`make check` esegue i test standard-library e valida la sintassi Compose. Il test
API viene saltato se le dipendenze opzionali non sono installate; GitHub Actions
lo esegue con l'extra API, senza librerie ML o modelli.

## Sviluppo successivo, quando ci saranno risorse

```bash
# Ambiente API e strumenti di sviluppo; nessuna libreria ML
uv sync --frozen --extra api
uv run --frozen --extra api python -m unittest discover -s tests -v
uv run --frozen --extra api uvicorn spend_rag.api:app --host 127.0.0.1 --port 8000

# Import locale (dati reali esclusivamente sotto data/)
PYTHONPATH=src python3.12 -m spend_rag.cli import-csv fixtures/orders.synthetic.csv

# Dipendenze future per estrazione/clustering, senza pesi: NON necessarie oggi
uv sync --frozen --extra api --extra ingestion --extra analytics
```

Le dipendenze analytics includono NumPy, scikit-learn, UMAP e HDBSCAN. La UI Qt,
le funzioni video e il wrapper BERTopic di GemmaDesk restano nel riferimento
upstream: non sono necessari nel servizio base per gli ordini.

## Docker predisposto

Ogni servizio richiede un profilo esplicito; non ci sono servizi di default.

```bash
# In futuro: API senza inferenza, oppure test isolati
docker compose --profile dev up --build -d api
docker compose --profile test run --build --rm tests

# Piano del download: stampa URL e checksum, non scarica nulla
python3.12 scripts/fetch_models.py

# SOLO quando le risorse saranno disponibili: pesi e inferenza CPU
python3.12 scripts/fetch_models.py --download
docker compose --profile inference up --build -d embeddings
```

L'API espone per ora `/health`, `/capabilities` e `/docs` su `127.0.0.1:8000`.
llama-server sarà su `127.0.0.1:8081`, con due thread, un solo slot e GPU disabilitata.
Il limite di 2 GiB del container è un budget iniziale da misurare, non una stima
garantita. Build e inferenza reali devono ancora essere provate.

## Riferimenti del video scaricati

- [Video di Alessio Garau](https://www.youtube.com/watch?v=a3phbLhwR9s).
- [GemmaDesk](https://github.com/GarauGarau/GemmaDesk), disponibile in
  `references/GemmaDesk` come submodule fissato al commit originale, inclusi
  `scripts/setup.sh`, `scripts/bootstrap.py` e `scripts/documents.py`.
- Trascrizione automatica italiana con timestamp in
  `references/video/transcript.it.txt`, sottotitoli JSON e descrizione del video:
  salvati localmente, esclusi da Git. Non è il copione originale dell'autore.
- Per recuperarli in un nuovo checkout:

```bash
git submodule update --init --depth 1
python3.12 scripts/fetch_video_transcript.py
```

Non eseguire `references/GemmaDesk/scripts/setup.sh` ora: installa dipendenze,
scarica pesi/runtime e compila i programmi originali.

## Documentazione

- [Architettura e confini del prodotto](docs/architecture.md)
- [Contratto dati e tassonomia](docs/data-contract.md)
- [Piano di sviluppo e verifica](docs/development-plan.md)
- [Fonti, versioni e decisioni](docs/sources.md)

`data/`, `models/`, `artifacts/`, `.env` e trascrizione sono esclusi da Git e dal
contesto di build Docker. Le sole fixture versionate sono sintetiche. Il codice
upstream mantiene la propria licenza AGPL-3.0; il nuovo scaffold è separato e non
ha ancora una licenza di distribuzione assegnata.
