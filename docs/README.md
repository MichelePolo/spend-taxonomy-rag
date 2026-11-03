# Documentazione del progetto

Questa documentazione descrive il software implementato, non una piattaforma futura.
Il catalogo è un'applicazione locale per esplorare righe di acquisto, proporre una
tassonomia L1–L4 e recuperare evidenze testuali e semantiche. La qualità delle
classificazioni richiede revisione aziendale.

Riferimento del codice analizzato: commit `cf1239e`, schema SQLite 4. Le istruzioni
si riferiscono ai file versionati; porte, conteggi aziendali e ID di run vanno letti
dall'installazione corrente e non sono fissati in queste guide.

## Percorsi di lettura

| Esigenza | Documento |
| --- | --- |
| Comprendere finalità, casi d'uso e limiti | [Analisi funzionale](functional-analysis.md) |
| Comprendere componenti e confini del sistema | [Architettura e diagrammi C4](architecture.md) |
| Valutare persistenza, algoritmi e scelte implementative | [Analisi tecnica](technical-analysis.md) |
| Importare e controllare i dati | [Processo di ingestion](ingestion.md) |
| Capire come sono state ricavate le tassonomie | [Metodo e provenienza delle tassonomie](taxonomy-method.md) |
| Usare l'interfaccia e avviare il progetto | [Guida all'uso](user-guide.md) |
| Aggiungere ordini, documenti o documentazione tecnica | [Aggiunta di contenuti](adding-content.md) |
| Spostare, salvare e ripristinare il sistema | [Portabilità e database](portability.md) |
| Installare su Windows/WSL2 senza Internet | [Pacchetto offline](offline-windows.md) |
| Consultare campi e regole di validazione | [Contratto dati](data-contract.md) |
| Usare endpoint, CLI e revisione | [Workflow e riferimento API](workflow.md) |
| Verificare provenienza dello stack | [Fonti e versioni](sources.md) |
| Distinguere implementato e pianificato | [Piano di sviluppo](development-plan.md) |

## Convenzioni

- I comandi shell sono per Bash, dalla radice del repository, salvo indicazioni diverse.
- `VERSIONE_L1`, `RUN_ID`, `CATALOGUE_ID` e `PORTA` sono segnaposto da sostituire.
- Gli esempi di dati sono sintetici. Sorgenti, baseline, definizioni e report aziendali
  restano nelle directory locali ignorate da Git.
- CLI e API lavorano sul database selezionato, non automaticamente sul database
  del container: verificare `SPEND_DATA_DIR`, `--db` e i mount Compose.
- Una ricerca testuale completa enumera tutte le corrispondenze dell'indice;
  una ricerca semantica restituisce un numero limitato di candidati da verificare.
- I diagrammi Mermaid sono contenuti nei file Markdown e versionati insieme al codice.

## Manutenzione della documentazione

Per modifiche a schema, CLI, API, algoritmi o deployment aggiornare il documento
specifico e i collegamenti di questo indice. Conservare la separazione tra funzioni
operative e sviluppi previsti. La procedura è in
[Aggiunta di documentazione tecnica](adding-content.md#documentazione-tecnica-del-repository).
