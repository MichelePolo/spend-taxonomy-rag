# Portabilità del progetto e del database

Per trasferire l'installazione completa su Windows/WSL2 senza Internet usare il
[pacchetto offline](offline-windows.md): immagini Docker esportate, backup coerente,
pesi verificati e script di avvio sono preparati da `scripts/prepare_offline.py`.

## Che cosa trasferire

| Elemento | Posizione | Serve per |
| --- | --- | --- |
| Codice e dipendenze dichiarate | Git, `uv.lock`, Dockerfile, Compose | Ricostruire la stessa versione applicativa |
| Database coerente | `data/orders.sqlite3` oppure volume `app-data` | Righe, baseline, sorgenti XLSX/TXT, vettori, run, audit e cataloghi |
| Proposte locali | `data/catalogue/*.json` | Modificare e ricostruire le definizioni tramite CLI |
| Pesi | `models/*.gguf` | Calcolare embedding mancanti e query nuove |
| Sorgenti originali esterne | `official_sources/` e altri ingressi | Reingestion e archivio dei CSV, non memorizzati come file nel DB |
| Report ed export | `artifacts/` | Evidenze operative e confronti, non necessari al runtime |
| Configurazione | `.env` locale o variabili d'ambiente | Percorsi, porte, risorse e fingerprint del modello |

Il database contiene una copia delle definizioni di ciascun catalogo: la ricerca
funziona anche senza il JSON esterno. La CLI di build richiede comunque un file di
definizione. I pesi non sono nel database né nell'immagine. Il clone Git da solo
non ricrea l'installazione con i dati aziendali.

Per il solo catalogo testuale bastano codice e database compatibili. Gli embedding
dei documenti possono essere già in cache, ma una nuova query semantica richiede
normalmente il modello. Il funzionamento completamente offline richiede aver
preparato immagini o dipendenze e pesi prima di scollegare la rete.

## Avvio riproducibile su una macchina nuova

Recuperare il repository e il commit associato al backup, inclusi i submodule.
Trasferire dati privati e pesi fuori da Git, con i permessi appropriati.
Ricreare `.env` da `.env.example` senza sovrascrivere configurazioni locali esistenti.

```bash
git clone --recurse-submodules git@github.com:MichelePolo/spend-taxonomy-rag.git
cd spend-taxonomy-rag
# Eventuale selezione del commit registrato insieme al backup:
git checkout COMMIT_DEL_BACKUP
git submodule update --init --recursive
```

Dopo il ripristino del database in `./data`, il catalogo testuale può partire con:

```bash
LOCAL_UID=$(id -u) LOCAL_GID=$(id -g) API_MEMORY_LIMIT=2g \
  docker compose -f compose.yaml -f compose.local-data.yaml \
  --profile dev up --build -d api
docker compose port api 8000
```

I comandi con `id` sono per Linux/WSL. Compose base usa un volume nominato; l'overlay
usa una directory host. Scegliere un solo archivio operativo e verificare il mount
con `docker compose ... config`. Non avviare una nuova copia con gli stessi nomi di
progetto sulla stessa macchina senza pianificare la separazione di container/volumi.

### Preparare e attivare gli embedding

```bash
# Stampa il piano; non scarica:
python3 scripts/fetch_models.py
# Download esplicito con verifica checksum:
python3 scripts/fetch_models.py --download

LOCAL_UID=$(id -u) LOCAL_GID=$(id -g) ENABLE_INFERENCE=true \
INSTALL_ANALYTICS=true API_MEMORY_LIMIT=2g \
  docker compose -f compose.yaml -f compose.local-data.yaml \
  --profile dev --profile inference up --build -d
```

`INSTALL_ANALYTICS=true` serve per la scoperta UMAP/HDBSCAN, non per FTS o coseno.
È un argomento di build: cambiarlo senza rebuild non installa le librerie.
L'avvio non garantisce che il modello sia già pronto: verificare gli healthcheck.

Per usare la CLI dall'host, aggiungere l'overlay esplicito:

```bash
docker compose -f compose.yaml -f compose.host-embeddings.yaml \
  --profile inference up -d embeddings
docker compose -f compose.yaml -f compose.host-embeddings.yaml port embeddings 8080
# Sostituire PORTA con quella stampata:
export EMBEDDING_BASE_URL=http://127.0.0.1:PORTA
export ENABLE_INFERENCE=true
```

L'API Docker usa `http://embeddings:8080` dalla rete privata. Nel Compose attuale
questo URL è impostato direttamente nel servizio; cambiare soltanto la variabile
host `EMBEDDING_BASE_URL` non cambia l'URL dell'API Docker. Per endpoint diversi
serve un override Compose. CLI e script non leggono automaticamente `.env`.

### Immagini già costruite, senza build sulla destinazione

Su una macchina dove entrambe le immagini sono già disponibili:

```bash
mkdir -p artifacts/transfer
docker image save spend-taxonomy-rag-api:latest spend-taxonomy-rag-embeddings:latest \
  | gzip > artifacts/transfer/images.tar.gz
```

Trasferire l'archivio, database e pesi. Caricare con
`docker image load -i artifacts/transfer/images.tar.gz`, quindi avviare con gli
stessi file Compose e `up -d --no-build`. I tag `latest` sono locali: registrare
anche commit e ID/digest delle immagini (`docker image inspect`). Le immagini
esportate devono essere compatibili con l'architettura CPU della destinazione.

## Backup coerente da directory host

Non copiare soltanto `orders.sqlite3` mentre applicazioni scrivono: una copia a
livello filesystem può non rappresentare uno stato coerente, specialmente con
journal/WAL. Usare l'[Online Backup API di SQLite](https://www.sqlite.org/backup.html),
accessibile con `sqlite3.Connection.backup`, oppure effettuare una copia a servizio
fermo dopo aver chiuso tutti i client del database.

Esempio Bash/Python per un nuovo backup, senza sovrascrivere un file esistente:

```bash
export SPEND_SOURCE_DB="$PWD/data/orders.sqlite3"
export SPEND_BACKUP_FILE="$PWD/artifacts/backups/orders-$(date -u +%Y%m%dT%H%M%SZ).sqlite3"
python3 - <<'PY'
import os
import sqlite3
from contextlib import closing
from pathlib import Path

source = Path(os.environ["SPEND_SOURCE_DB"]).resolve(strict=True)
target = Path(os.environ["SPEND_BACKUP_FILE"]).resolve()
target.parent.mkdir(parents=True, exist_ok=True)
with closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as src:
    target.touch(exist_ok=False)
    with closing(sqlite3.connect(target)) as dst:
        src.backup(dst)
        assert dst.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
        assert dst.execute("PRAGMA foreign_key_check").fetchall() == []
        print("schema", dst.execute("PRAGMA user_version").fetchone()[0])
        print("righe", dst.execute("SELECT COUNT(*) FROM order_lines").fetchone()[0])
print(target)
PY
sha256sum "$SPEND_BACKUP_FILE"
git rev-parse HEAD
```

La connessione sorgente è in sola lettura; il backup include tutte le tabelle,
compreso FTS, sorgenti e cache. I controlli di integrità fisica e dei riferimenti
sono distinti, come descritto nei [PRAGMA SQLite](https://www.sqlite.org/pragma.html#pragma_integrity_check).
Conservare checksum, commit, versione schema, configurazione embedding e conteggi
insieme al backup, fuori dal repository. Per una consegna coordinata di DB, JSON
esterni e report, sospendere i job di modifica durante la preparazione del pacchetto.

## Backup dal volume Docker

Se si usa il volume nominato anziché il bind mount, eseguire il backup dentro il
container e copiare il risultato. Il container deve essere attivo; `/tmp` è scrivibile.

```bash
export SPEND_BACKUP_NAME="orders-$(date -u +%Y%m%dT%H%M%SZ).sqlite3"
mkdir -p artifacts/backups
docker compose exec -T -e SPEND_BACKUP_NAME api python - <<'PY'
import os
import sqlite3
from contextlib import closing
from pathlib import Path

out = Path('/tmp') / os.environ['SPEND_BACKUP_NAME']
out.touch(exist_ok=False)
with closing(sqlite3.connect('file:/app/data/orders.sqlite3?mode=ro', uri=True)) as src:
    with closing(sqlite3.connect(out)) as dst:
        src.backup(dst)
        assert dst.execute('PRAGMA integrity_check').fetchall() == [('ok',)]
        assert dst.execute('PRAGMA foreign_key_check').fetchall() == []
PY
docker compose cp "api:/tmp/$SPEND_BACKUP_NAME" "artifacts/backups/$SPEND_BACKUP_NAME"
sha256sum "artifacts/backups/$SPEND_BACKUP_NAME"
```

Non eseguire `down -v` per migrare: eliminerebbe i volumi del progetto. La directory
`/tmp` del container è temporanea: copiare il backup fuori prima di ricrearlo.

## Ripristino e verifica

Il percorso consigliato per trasferire un volume a un'altra macchina è ripristinare
il backup in una nuova directory host e usare `compose.local-data.yaml`.

1. Verificare il checksum del file trasferito e la compatibilità del codice.
2. Preparare una destinazione nuova, evitando di sovrascrivere un archivio in uso.
3. Copiare il backup come `data/orders.sqlite3`; assegnare proprietà coerente con
   l'utente del container. Su un'installazione esistente interrompere prima i soli
   processi del progetto che accedono a quel database e conservare il precedente.
4. Controllare integrità, schema, righe e cataloghi con il runtime destinazione.
5. Avviare API con il mount scelto e confrontare le ricerche di controllo.

Verifica senza avviare API o modelli, su un file ripristinato:

```bash
export SPEND_RESTORED_DB="$PWD/data/orders.sqlite3"
python3 - <<'PY'
import os
import sqlite3
from contextlib import closing
from pathlib import Path

path = Path(os.environ['SPEND_RESTORED_DB']).resolve(strict=True)
with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)) as db:
    assert db.execute('PRAGMA integrity_check').fetchall() == [('ok',)]
    assert db.execute('PRAGMA foreign_key_check').fetchall() == []
    print('schema', db.execute('PRAGMA user_version').fetchone()[0])
    for table in ('order_lines', 'vector_cache', 'runs', 'catalogues'):
        print(table, db.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0])
    db.execute("SELECT rowid FROM catalog_fts WHERE catalog_fts MATCH ? LIMIT 1", ('test',)).fetchall()
PY
```

L'ultimo controllo richiede FTS5 e schema 4. Un archivio precedente può non avere
`catalogues`: eseguire la migrazione applicativa solo su una copia verificata.
Dopo l'avvio controllare `/health`, `/catalogues`, query note e `index-status`.
Confrontare i conteggi con il manifest di backup: integrità fisica non significa
completezza del corpus o correttezza delle categorie.

## Schema e compatibilità

`repository.connect` inizializza un database vuoto e migra additivamente le versioni
1–3 alla 4. La versione 4 include snapshot, collegamenti e FTS5. Versioni sconosciute
sono rifiutate. Non esiste una migrazione inversa: rollback significa ripristinare
insieme codice e backup compatibili. Non abbassare manualmente `user_version`.

I vettori sono float32 little-endian; metadati e fingerprint sono JSON. Un DB
trasferito conserva la cache, ma un cambiamento di modello, revisione, dimensione,
task, prefisso o testo crea chiavi differenti: non rinominare i manifest per
riutilizzare vettori incompatibili. Il fingerprint è dichiarato dalla configurazione;
il client non verifica crittograficamente il modello effettivamente caricato dal server.

## Limiti di portabilità e risorse

L'esecuzione reale è stata provata su Linux x86_64 con Docker e CPU. La build
llama.cpp disabilita `-march=native`, CUDA e Vulkan; non monta la GPU. Questo riduce
vincoli specifici della macchina ma non certifica ARM, macOS o Windows. Ricostruire
e verificare immagini e dipendenze native sulla piattaforma destinazione.
`run_corpus.py` usa `fcntl`, quindi richiede un ambiente POSIX; su Windows usare
WSL2 o il container. Non copiare `.venv` tra sistemi.

| Risorsa | Default Compose | Note |
| --- | --- | --- |
| API | 256 MiB, 1 CPU | Aumentare per corpus e job analytics, ad esempio `API_MEMORY_LIMIT=2g` |
| Embedding | 2 GiB, 2 CPU/thread | Configurabili; nessun uso GPU |
| Test Docker | 128 MiB, 1 CPU | Offline, senza librerie API nel target test |
| Porte host | Loopback, assegnazione automatica | Embedding pubblicato solo tramite overlay |

I limiti non sono requisiti minimi garantiti. Il database cresce con sorgenti,
cache e snapshot storici; non esiste una politica automatica di retention.
Mantenere SQLite su storage locale con locking affidabile: il progetto non è
validato come servizio multi-host con file SQLite condiviso su rete.
