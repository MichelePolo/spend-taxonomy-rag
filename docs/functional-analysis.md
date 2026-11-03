# Analisi funzionale

## Finalità

Il prodotto rende esplorabile un insieme eterogeneo di righe acquisto. Consente
all'analista di partire da una categoria o da parole libere e ritrovare gli ordini
con evidenze verificabili, senza perdere le descrizioni originali.

La gerarchia L1–L3 descrive la classificazione della spesa; L4 è la descrizione
della riga. Prodotto, tecnologia e variante sono dimensioni trasversali. Il corpus
può coprire soltanto una parte delle categorie aziendali: l'appartenenza dell'azienda
ai settori IaaS, SaaS o sviluppo non prova che ogni settore sia rappresentato nei file.

## Attori e responsabilità

| Attore funzionale | Attività | Canale attuale |
| --- | --- | --- |
| Analista | Naviga, cerca, confronta e verifica fonti | UI e API |
| Revisore | Valida o corregge percorsi con motivazione | CLI/API; UI per consultazione |
| Operatore tecnico | Importa, indicizza, costruisce snapshot, gestisce backup | CLI, script, Docker |

Questi sono ruoli di lavoro, non ruoli autorizzativi implementati. Non esistono
login, RBAC o segregazione per utente. Il nome del revisore è dichiarato nella richiesta.

## Casi d'uso e comportamento osservabile

| Caso | Precondizione | Risultato | Limite |
| --- | --- | --- | --- |
| Importare ordini | Formato riconosciuto e identità valide | Righe persistite atomicamente | Non aggiorna righe con contenuto differente |
| Conservare la fonte | Pacchetto XLSX/TXT valido | Originali e celle consultabili | Il CSV originale non è archiviato come file |
| Scoprire categorie | Baseline, corpus, analytics e vettori disponibili | Run proposto L1–L3 | Nessuna approvazione automatica |
| Costruire categorie navigabili | Definizioni locali oppure run esistente | Snapshot versionato con FTS | Non applica nuove regole a un run passato con `--run-id` |
| Navigare con combo box | Catalogo costruito | Righe e conteggi coerenti con i filtri | Percorsi alternativi possono sovrapporsi |
| Cercare un prodotto | Testo, alias o riferimento riconosciuto | Tutte le corrispondenze testuali paginate | Non certifica identità commerciale o completezza semantica |
| Estendere la ricerca | Query, indice e inferenza/cache disponibili | Candidati aggiuntivi ordinati per coseno | Top-k limitato, non esaustivo |
| Revisionare un percorso | Run e revisione corrente | Assegnazione modificata e audit | Snapshot già costruiti restano invariati |
| Esportare | Run esistente | JSON/CSV dei percorsi primari e L4 | Non è un backup completo di fonti, cache e alternative |
| Consultare una risposta RAG | Retrieval disponibile | Estratti citati oppure astensione | Nessuna sintesi generativa |

## Regole di business

- La baseline L1 è immutabile per versione. Cambiamenti di struttura richiedono una
  nuova proposta/versione; assegnare una riga non significa modificare la baseline.
- L2/L3 devono avere un padre valido e provenienza del run. Una categoria rara o
  non evidente non viene inventata per raggiungere una copertura numerica.
- L4 mantiene il testo originale, compresi spazi e newline. Le trasformazioni per
  embedding e ricerca sono rappresentazioni separate.
- Stessa identità ordine/riga non può essere sovrascritta con contenuto differente.
  Testi identici su occorrenze diverse restano acquisti distinti.
- Una riga con più attività conserva l'ambiguità; non vengono creati importi
  frazionati o sottorighe prive di evidenza.
- Prodotti menzionati, famiglie e varianti non sono automaticamente articoli ERP
  o licenze acquistate. I riferimenti tecnici conservano una relazione distinta.
- I percorsi proposti e i candidati semantici sono revisionabili; non sono verità
  certificate né probabilità derivate dagli score.

## Stato delle assegnazioni e versioni

Sono disponibili `unassigned`, `proposed`, `approved`, `rejected`.
L'approvazione richiede L1/L2/L3 completi e la fonte della riga. Il sistema valida
il nuovo stato e la gerarchia ma non impone un workflow di transizioni a più fasi
né una doppia approvazione. Il controllo `expected_revision` previene la perdita
di modifiche tra revisori concorrenti.

Il run conserva assegnazioni revisionabili; il catalogo materializza uno stato
preciso. La UI sceglie il catalogo più recente quando si apre e mantiene quella
versione durante la consultazione. Per vedere una pubblicazione successiva occorre
ricaricarla. Non c'è un selettore di versioni nella UI: le versioni sono consultabili
via API/CLI. Le ricerche non filtrano automaticamente per stato; la UI evidenzia
approvazione o proposta, mentre gli stati completi sono nei contratti/API.

## Criteri di accettazione

Per ogni rilascio verificare almeno:

1. Quadratura tra righe importate e sorgenti, conservazione L4 e provenienza.
2. Idempotenza degli import e rollback in caso di conflitto tardivo.
3. Gerarchia valida, baseline invariata e nessuna approvazione implicita.
4. Recupero di tutte le menzioni esplicite del set di verifica su tutte le pagine,
   distinguendo alias, varianti e riferimenti contestuali.
5. Coerenza dei selettori e delle righe da classificare nel ramo scelto.
6. Candidati semantici filtrati prima del ranking e separati dai match testuali.
7. Revisioni concorrenti rifiutate, audit leggibile e snapshot storici preservati.
8. Ripristino di un backup verificato e ricerche di controllo sulla destinazione.

Gli attuali test sintetici verificano i contratti; le prove sul corpus sono report
locali. Per misurare qualità servono annotazioni aziendali indipendenti, stratificate
per categorie rare/frequenti e ambiguità. Misurare separatamente copertura,
precisione/recall di classificazione, stabilità dei cluster e retrieval Recall@k.
Non derivare accuratezza dal coseno o dal numero di righe assegnate.

## Funzioni escluse dal perimetro attuale

Non sono implementati connettori ERP, upload/revisione nella UI, estrazione generica
PDF/DOCX/OCR, gestione delle revisioni documentali, aggregazione spend tra unità o
valute ignote, autenticazione, job persistenti, sintesi LLM e assegnazione automatica
certificata. Il [piano di sviluppo](development-plan.md) mantiene separati questi
interventi dalla disponibilità operativa del catalogo.
