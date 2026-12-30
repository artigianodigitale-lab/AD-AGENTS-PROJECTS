# Approfondimenti — le regole che si leggono quando servono

Questo file e' la seconda meta' della costituzione (`.brain/COSTITUZIONE.md`). Le sezioni qui
dentro **sono regole**, non storia: valgono esattamente come quelle del nucleo. Stanno separate
perche' non servono prima di ogni risposta, e ogni sessione paga quello che legge.

Se un giorno una di queste serve a ogni risposta, va riportata nel nucleo — e il nucleo va
tenuto sotto il tetto delle istruzioni di sessione, altrimenti il sistema lo omette.

## Un cervello, molti arti
Il modello, fissato dal CEO il 2026-11-08, e non e' una metafora: e' la specifica.

> «AD-AGENTS-PROJECTS e' il cervello, il motore e la memoria. Ogni cartella del workspace
> e' un arto. Ogni arto deve potersi muovere senza dare fastidio a un altro.»
>
> E alla domanda se un arto possa dire a un altro cosa fare: «No. Resta il cervello che
> deve capire se cio' che e' accaduto a un braccio o a una gamba possa essere utile
> all'altro. Se lo e' lo memorizza e lo attua, se no non se ne preoccupa.»

**Cosa significa nel codice, oggi.**

| L'immagine | Il fatto |
|---|---|
| Il cervello | `AD-AGENTS-PROJECTS/` — contratti, approvazioni, decisioni, errori: **uno solo**, condiviso da tutti gli arti |
| L'arto | Un workspace DSH: una sessione aperta in una cartella |
| Non si pestano i piedi | Il cancello giudica i percorsi **relativi** dalla cartella della sessione, non dalla radice. Provato: `../1. Alfa/x.md` da una chat in `3. Gamma/` e' **negato** |
| Il cervello orchestra | Una chat aperta nella radice scrive in qualunque cartella prodotto, se un contract la copre |

**Il difetto che questo modello ha corretto.** Fino al 2026-11-08 il cancello risolveva i
percorsi relativi contro la radice del plugin. Una chat aperta in `3. Gamma/` che scriveva
`note.md` veniva validata come `AD-AGENTS-PROJECTS/note.md` — un file che non esiste — e il
cancello rispondeva «fuori dalle cartelle prodotto», mentre il file vero sarebbe stato
bloccato. **Diceva si' a un file che non c'era e taceva su quello che si stava scrivendo.**
Non era una scelta: era un'incoerenza. Il ramo `bash` leggeva gia' la cwd della sessione.

**Le regole che ne discendono.**

1. **I registri non si separano.** Una lezione trovata da un arto va al cervello, ed e'
   visibile a tutti. Un registro per arto dividerebbe la memoria, che e' la ragione per
   cui il cervello e' uno.
2. **Un arto non scrive nell'arto dell'altro.** Non per una regola in piu': perche' il
   percorso, risolto, cade in una cartella prodotto che nessun contract di quella sessione
   copre.
3. **Il confine e' dove e' aperta la sessione**, non chi la esegue.
4. **Fuori dalla radice niente cambia**: una `cwd` che non sta sotto la radice produce lo
   stesso esito di prima, e i percorsi assoluti restano del cervello.

**La memoria e' condivisa, e gli ID non si scontrano.** Piu' arti scrivono nello stesso
registro degli errori nello stesso istante: il numero si prenota creando il file che si
chiama col numero (`ERR-0096.yaml`), e `O_CREAT|O_EXCL` protegge la risorsa contesa. Dieci
processi paralleli ottengono dieci numeri distinti — provato in `tools/tests/test_id_atomici.py`.

## Dove sta cosa
Root: **la cartella che contiene `.brain/`** — ovunque sia. Tiene la macchina, non le
carte dei progetti: quelle vivono in `<progetto>/Analisi-Prompt-Report/`.
Cervello: `.brain/` — costituzione, skill e plugin di enforcement.

**Nessun percorso assoluto.** La cartella si sposta, e le regole viaggiano con lei:
tutti i programmi trovano la radice da dove si trovano loro (`Path(__file__).parents[1]`),
e il cancello la scopre dal proprio file (`RADICE_SCOPERTA`).

| Documento | Contenuto |
|---|---|
| `GOVERNANCE-AZIENDALE.md` | fonte normativa: livelli, confini, gate, formazione |
| `AGENTI-V2.md` | ruoli, attivazione, struttura |
| `AGENT-CARDS-V2.md` | 28 card tecniche |
| `AGENT-CARDS-BUSINESS.md` | orchestratore business + 15 specialisti |
| `TASK-CONTRACTS.md` | schema e regole del contract |
| `RUNTIME.md` | card + contract → istanza; permessi per intersezione |
| `QUALITY-GATES.md` | evidenze, catalogo dei 15 gate, owner, ACCEPT/REJECT |
| `SPECIALIZATION.md` | capacità ≠ autorizzazione |
| `COMMUNICATION.md` | schema del layer messaggi |
| `STRATEGIC-MEMORY.md` | retrieval selettivo di `strategic_memory/` |
| `MODEL-ROUTING.md` | fasce di costo e budget di contesto |
| `AGENT-PROMPT-TEMPLATE.md` | l'unico prompt operativo riusabile |
| `SECURITY.md` | modello di sicurezza: beni, minacce (OWASP 2026), controlli, **limiti**, risposta all'incidente |
| `CRAWLING.md` | policy di crawling: cosa si puo' scaricare, robots, paywall, dati personali, provenienza e cancellazione |
| `.brain/` | cervello: costituzione, skill, plugin di enforcement |
| `.brain/GLOSSARIO.md` | come si spiega il sistema al CEO, in parole semplici |
| `README.md` | **la faccia pubblica**: in italiano, la lingua del progetto |
| `AGGIORNAMENTO.md` | come il motore si aggiorna senza toccare i dati dell'utente |
| `COMMUNITY.md` | per chi e' il progetto, e come si partecipa |
| `CONTRIBUTING.md` | come si contribuisce senza rompere le regole |
| `FORMATO.md` | il formato di un contributo, e la lingua: italiano |
| `GLOSSARY.md` | le parole del sistema, in italiano semplice |
| `VERSION` | la versione del motore, per l'aggiornamento |
| `piani/` | proposte **della societa'**, in attesa del CEO (quelle di un progetto stanno nel progetto) |
| `orchestrazione/` | protocollo operativo dell'orchestratore e vista umana dello stato |
| `BLUEPRINT.md` | **il documento d'ingresso di un progetto**: cos'e' (a mano) e a che punto e' (generato) |
| `studio/` | materiale di studio **del sistema** (non di un progetto): si legge, non si esegue. Senza numero, perche' non e' un progetto |
| `<progetto>/governance/` | **il registro del progetto**: contratti e approvazioni, raggruppati per progetto; i file veri stanno qui, nella root ci sono i collegamenti |
| `orchestrazione/AVVIO-PROGETTO.md` | **il testo pronto** per un'AI che comincia un progetto: cosa toccare, cosa importare, cosa non fare |
| `contratti/<gruppo>/` | **registro delle autorizzazioni**, raggruppato per progetto (o `societa` per la societa'): i file vivono nel progetto, nella sua cartella `governance`, qui ci sono i collegamenti |
| `DECISIONI/` | Decision Record, immutabili |
| `approvazioni/<gruppo>/` | marcatori di approvazione del CEO, stesso raggruppamento: file nel progetto, collegamenti qui |
| `milestone/` | modelli di milestone e sprint |
| `drift/` | registro delle divergenze fra documenti e realta' |
| `errori/` | **il registro delle cicatrici**: cosa e' fallito, e cosa lo avrebbe preso |
| `evals/` | **le prove comportamentali**: la baseline che dice se l'agente e' peggiorato |
| `evidenze/<task_id>-<gate>.yaml` | prove dei gate **della societa'** (quelle di un progetto stanno nel progetto) |
| `REQUISITI/` | requisiti **della societa'** (quelli di un progetto stanno nel progetto) |
| `comunicazioni/<task_id>.md` | log **della societa'** (quelli di un progetto stanno nel progetto) |

Le card complete, le check-list dei gate e `strategic_memory/` **non** vanno caricate tutte:
si recuperano a chiamata, come impone `MODEL-ROUTING.md`.

## Limite dichiarato
L'enforcement di runtime è attivo: `.brain/plugin/enforce-contract` intercetta i tool di
scrittura prima del dispatch e blocca ciò che nessun contract copre.

### Montare il cancello: su richiesta del progetto

Il plugin **non si monta da solo**: lo monta il progetto che lo vuole, con un comando.

```sh
python3 tools/setup.py --check    # dice, senza scrivere niente, cosa manca
python3 tools/setup.py            # monta su TUTTI i profili DSH che esistono
python3 tools/setup.py --uninstall
```

Si monta su **tutti** i profili, non su uno. Il 2026-11-02 il plugin era nel profilo `web`, la
sessione girava in `desktop`, e ogni verifica diceva «installato» mentre il cancello era spento
proprio dove serviva: un controllo che guarda un posto solo è, quando il posto è sbagliato, la
stessa cosa di un controllo che non c'è. Il profilo vivo non è dichiarato in nessun file
leggibile, quindi non si indovina — si monta ovunque, che non costa niente e non sbaglia mai.

**Il montaggio vale per tutte le sessioni**, anche quelle fuori da AD Projects: cambia cosa
fanno *tutti* gli agenti su questa macchina, e ha effetto **al prossimo avvio di DSH**. Da qui
una conseguenza da sapere prima: una volta montato, anche le scritture di questa sessione che
nessun contract copre vengono **rifiutate**.

### I canali che possono bypassare DSH

Il censimento completo, con cosa fa ognuno, sta in `piani/2026-11-02-canali-bypass-dsh.md`.
Qui la regola, perché un canale non dichiarato è un canale che nessuno sa di avere:

| Canale | Scrive? | Passa dal cancello? |
|---|---|---|
| tool del modello (`write`, `edit`) | sì | **sì**, se il plugin è montato |
| shell (`bash`) | sì | **sì** per le mutazioni riconoscibili; `cd` e scritture dentro stringhe sono negati (`ERR-0085`) |
| MCP del motore (`ad_projects`) | quasi no | no: `ad_shell_apri` lancia `banco.py`, che scrive solo lo stato |
| subagenti | sì, coi loro tool | sì, ereditano il profilo |
| terminale dell'utente | sì | **no** — è l'utente |
| DSH stesso (aggiornamenti, profilo) | sì | **no** — è la macchina |
| `~/.dsh/AGENTS.md` (symlink a `.brain/`) | — | protetto **solo** col plugin montato: è il canale più pericoloso |

**I canali dell'utente e della macchina non sono controllati: è un confine dichiarato, non un
buco nascosto.** Il controllo riguarda ciò che *l'agente* può fare; oltre, sarebbe sorveglianza
senza scopo.

### Gli altri due limiti, dichiarati e non nascosti

- **I permessi per-card non sono imposti.** Il plugin verifica il `write_scope` del contract,
  non che la card nominata sia autorizzata a quel task: quello lo controlla
  `tools/validate_contract.py`, che va eseguito. Card e permessi restano convenzione
  vincolante più verifica indipendente.
- **L'analisi della shell resta un'euristica.** `cd` e le scritture dentro stringhe sono chiusi
  (`ERR-0085`), ma un comando che offusca il percorso in un modo che nessuno ha ancora
  immaginato può sfuggire. Il confine affidabile resta il `write_scope`.

Chi vuole garanzie più forti le aggiunge al plugin e ai validatori, non alla buona volontà.

