# PROJECT CONVERGENCE — arhitectura comună NOVA × n8n

11 decembrie 2026. **Propunere pentru implementarea ulterioară; migrarea nu a început.** Continuă auditul SYNAPSE și păstrează contractul v1 deja întărit. Înlocuiește recomandarea anterioară de a păstra rutarea AI și politica de memorie în NOVA.

## Decizia recomandată

Un singur motor de raționament: **agentul nativ NOVA din n8n**. NOVA devine produsul mobil și workspace-ul personal. Executorul existent păstrează operațiile izolate, dovezile și protecțiile pe care n8n nu le oferă echivalent. Nu păstrăm două platforme AI complete și nu ascundem agentul OpenCode într-un tool „rezolvă cererea”.

Această țintă este viabilă ca direcție, dar **nu este încă demonstrată cap-coadă în instalația actuală**. Aprobările din NOVA, contextul de securitate pe fiecare tool, limitele de cost pe cerere și fixarea tuturor dependențelor trebuie probate înainte de orice mutare a producției.

```mermaid
flowchart LR
  U[Owner] --> N[NOVA: Chat · Projects · Services · Activity]
  U --> B[n8n Assistant și Agent Builder]
  N --> F[Backend NOVA: identitate, admitere, proiecții]
  B --> C[n8n: definiții, politici, servicii aprobate]
  F --> W[n8n: workflow asincron canonic]
  C --> W
  W --> A[Agent NOVA nativ: o singură buclă AI]
  A --> T[Tools native și workflow-uri limitate]
  T --> R[Executor: workspace, comenzi, Git, verificări, preview]
  R --> E[Dovezi, evenimente, artefacte]
  E --> W
  E --> F
  W --> F
```

Backend-ul NOVA nu decide modelul, următorul agent sau corecția. Validează identitatea, păstrează admiterea durabilă și proiectează rezultatele n8n pentru interfață. Executorul nu interpretează prompturi ca autorizații.

## Dovezi din sistemul real

| Observație verificată | Consecință |
|---|---|
| Imagine oficială n8n **3.5.6**, module native Agents, Skills, Knowledge, Sessions și evaluări | Folosim funcțiile instalate, distincte de vechiul nod LangChain AI Agent |
| Două workflow-uri SYNAPSE publicate; `SynapseAgent._phase` ajunge la `AgentManager._one_run` și OpenCode | Pilotul controlează fazele, dar nu este încă agent NOVA nativ |
| Niciun agent NOVA publicat; zero execuții native de agent, skills, colecții Knowledge și evaluări la inventarul inițial | Nicio afirmație de paritate nativă sau de migrare deja realizată |
| API public: listare agenți, versiuni, execuții și discovery răspund 200; Data Tables răspunde 200, fără tabele existente | Baza de management și un registru mic sunt disponibile |
| `/promotions/settings` răspunde 403 pentru `feat:promotions` | Nu bazăm planul pe Promotions Enterprise |
| Codul evaluărilor native de agent verifică un feature flag per utilizator | Disponibilitatea efectivă trebuie verificată; prezența tabelelor nu este suficientă |
| Daytona și Browser Use configurate; SearXNG intern existent | Reutilizabile după health check; auditul nu a pornit sandbox-uri sau inferențe |
| NOVA instalat la `8896ca1591b7f12dfc6fd720732d20ff45fe2209`; 68 înregistrări Knowledge | Păstrăm datele și avantajele executorului, nu reconstruim totul |
| `/projects` grupează task-uri după repository prin `Timeline.projects()` | Projects nu este încă un workspace persistent general, independent de repository |
| UI React 18.3.1 + Carbon; navigația principală actuală este Service Desk / Chat / 3D Studio, cu multe panouri administrative | Sunt necesare schimbări reale de structură și navigație, nu doar ascunderea Settings |
| VPS: 2 CPU, 7,7 GiB RAM, circa 4,6 GiB disponibili și 15 GiB disc liber la inventar | Pilot secvențial și reutilizare; fără broker, bază vectorială sau inferență locală nouă |

Inventarul este o observație la un moment dat. Un draft editat ulterior de owner nu trebuie suprascris pentru a-l face să coincidă cu auditul. Documentația publicată separat include numai rezultate agregate și contracte fără secrete, nu baze de date, conversații sau dump-uri de credentials.

## Proprietatea finală: un singur loc de editare

| Domeniu | Autoritatea țintă | NOVA / executor după migrare |
|---|---|---|
| Identitatea agentului, instrucțiuni, personalizare și definiția tools | Agent Builder n8n | Referință și afișare read-only |
| Model, ordinea rutelor, fallback eligibil, alegerea profilului | Configurație/politică n8n | Proxy-ul rămas aplică planul primit; fără ranking sau fallback independent |
| Skills și referințe comportamentale | Skills n8n | Binarele executabile rămân în worker; fără al doilea editor de instrucțiuni |
| Memorie de sesiune, memorie semantică și politica de retrieval/învățare | n8n | NOVA păstrează proiecția conversației și faptele proiectului, nu un al doilea motor de memorie AI |
| Knowledge: selecție, scope, retenție semantică și reguli de utilizare | n8n | Store-ul vechi poate fi temporar o sursă pasivă versionată, fără învățare sau retrieval autonom în NOVA |
| Pași, corecții, continuări și criterii comportamentale | Workflow-uri/politici n8n | Runner-ul execută o comandă limitată și raportează fapte; nu pornește singur o corecție |
| Servicii, programări, descrieri, input-uri și aprobarea publicării | n8n | Catalog read-only și formulare generice în NOVA |
| Evaluări, corpus, praguri de acceptare și release comportamental | n8n; dovezi în CI existent unde este necesar | NOVA arată rezultatul și linkul tehnic |
| Credentials AI și integrări, unde transportul nativ permite | Credentials n8n | Valori niciodată în browser, prompturi sau Git; migrări controlate fără dublă editare |
| Chat, proiecte, fișiere, activitate, artefacte și UX pentru aprobări | NOVA | Autoritate pentru datele workspace-ului și intenția utilizatorului |
| Login, autorizare per utilizator/proiect și acces la artefacte | NOVA + verificare obligatorie la executor | Login-ul și formularele înghețate rămân nemodificate |
| Bugetul solicitat, consimțământul și permisiunile unei cereri | Utilizatorul prin NOVA; politici efective în n8n | Snapshot validat la admitere; limitele nu pot fi extinse de textul agentului |
| Plafoane financiare globale și de infrastructură | Configurație de securitate administrată, aplicată mecanic | Un singur set de plafoane; contabilizarea măsoară consumul, nu selectează modele |
| Izolare OS, filesystem, egress, durată, procese, cgroups | Executor / infrastructura existentă | Protecții ferme, fără socket Docker sau acces host pentru Assistant |
| Rezultatul unui test, fingerprint, build și integritatea artefactelor | Executorul care a efectuat operația | n8n decide următorul pas pe aceste dovezi; un răspuns „done” nu produce verdict de verificare |

Politicile n8n pot fi modificate numai în limitele permise de securitate. A muta administrarea în n8n nu înseamnă a da unui agent acces root. Setările personale de cont, aspect și notificări rămân în NOVA.

Pentru fiecare setare mutată: migrare cu proveniență → verificarea valorii → editor n8n canonic → afișare NOVA read-only → refuz backend al scrierii, cu eroare structurată `managed_by_n8n`. Ascunderea butonului nu este suficientă. Nu există sincronizare bidirecțională sau strategie „ultima scriere câștigă”. Git poate păstra exporturi sigilate și teste, fără a deveni un editor concurent. Skills sincronizate din Git ar avea Git ca autoritate; pentru ținta cerută alegem authoring în n8n și export de backup, nu Git Sync implicit.

## Ce păstrăm, delegăm, înlocuim sau eliminăm

| Componentă actuală | Acțiune | Limită concretă |
|---|---|---|
| `synapse_contract.py`, admitere tranzacțională, fencing și jurnal idempotent | **Păstrăm** | Contract v1 compatibil; noul engine primește extensii/versionare separată |
| Workflow-urile SYNAPSE și logica lor IF / Wait / HTTP | **Reutilizăm și evoluăm pe copii experimentale** | Nu schimbăm workflow-urile publicate în acest task |
| `agent.py`: `_drive`, continuări, `_corrections`, selecție de faze | **Delegăm în n8n**, apoi retragem pentru cereri noi | Numai o buclă de lifecycle; nu păstrăm `AgentManager` ca orchestrator invizibil |
| OpenCode, prompt assembly și hooks dependente de motor | **Înlocuim în calea nativă**, păstrăm temporar pentru task-uri vechi/rollback | Nu apelăm `/start`, `/message` sau vechiul `/execute` ca tool care rezolvă integral cererea |
| `policy.py`, clasificare, ranking și fallback AI din `router.py` | **Delegăm în n8n** | Orice gateway păstrat are funcție de transport, autorizare și metering; fără decizii AI ascunse |
| Gate-uri QA, ledger de verificări, fingerprints și invalidarea dovezilor | **Păstrăm mecanica**, mutăm politica în n8n | Obligațiile de securitate nu sunt dezactivate de prompturi |
| ASCENSION: cache de verificări, deduplicare și dovezi legate de sursă | **Păstrăm avantajele** | Hook-urile OpenCode necesită adaptare unică; nu pretindem că n8n compaction este deja echivalentă |
| ASCENSION: compaction și construcție de context | **Înlocuim cu o singură implementare nativă validată** | Păstrează deciziile blocate, feedbackul și constrângerile după compaction |
| Visual Inspector / Critic | **Expunem ca tool limitat**, cu model și declanșare n8n | Nu este un al doilea agent general; apelurile și deduplicarea sunt măsurate |
| Knowledge FTS5 și cele 68 de înregistrări | **Migrăm controlul; păstrăm datele/proveniența** | Import nativ dacă fidel; altfel adapter pasiv temporar. Fără două sisteme care învață independent |
| Context Bridge MCP existent, opt tools read-only | **Reutilizăm după test de compatibilitate și scope** | Transportul propriu nu garantează compatibilitatea; tokenurile actuale nu demonstrează izolare per task |
| Workspace, Git, checkpoints, build/test/browser, previews și artefacte | **Păstrăm ca executor** | API granular, capabilități per task, path guards și procese limitate |
| Unity/Xbox/3D Studio și integrarea cu hostul autorizat | **Păstrăm contextual**, fără extinderea drepturilor | Acțiuni fixe și autorizate; nu transformăm relay-ul într-un shell general |
| Worker-ul mare pentru orice conversație sau automatizare simplă | **Eliminăm din aceste trasee** | Serviciile fără execuție folosesc direct n8n. Reducerea imaginii se face după măsurarea dependențelor |
| UI, auth, conversații, attachments, timeline și livrare | **Păstrăm și simplificăm** | Backend NOVA subțire, fără AI în fiecare proiecție sau actualizare UI |
| Modele, Routes, Tools, AI Memory și administrare de agenți în NOVA | **Înlocuim editorii cu n8n** | Read-only și backend blocat după transferul domeniului; istoricul rămâne accesibil |
| Set JSON din `SynapseConfiguration01` ca al doilea editor de agent | **Retragem sau derivăm pentru compatibilitate** | Agent Builder devine definiția canonică, nu încă o copie a promptului |

Runtime-ul actual nu are încă un API general complet de read/edit/command pentru un alt motor: multe operații sunt pregătite în jurul pornirii OpenCode. Va fi necesară o adaptare de cod în executorul existent. Nu este suficientă conectarea unui nod SSH și nu propun un serviciu de execuție nou.

## Servicii descoperite dinamic

Am verificat `GET /api/v1/discover?resource=workflow&include=schemas` și varianta pentru `agent`: 200. Acestea descriu **capabilitățile API**, nu serviciile aprobate pentru utilizator. API-ul de workflow are și `/run`, dar schema instalată este pentru reluarea/manual testing cu `runData` și `destinationNode`, nu o intrare generică în producție. Nu îl folosim pentru lansarea serviciilor publicate. [Discovery](https://docs.n8n.io/connect/n8n-api/instance-operations/discover/), [Workflow API](https://docs.n8n.io/connect/n8n-api/build-and-run/workflows/).

MCP nativ oferă căutare, detalii și execuție asincronă cu ID. Căutarea include toate workflow-urile accesibile utilizatorului, indiferent de `Available in MCP`; `triggerInfo` este text, nu schema universală a unui produs. Prin urmare folosim un **registru de servicii aprobate în n8n Data Tables**, nu expunerea tuturor workflow-urilor sau un simplu tag drept control de acces. MCP execution nu suportă HITL ori formulare în mai mulți pași. [Referința MCP](https://docs.n8n.io/connect/connect-to-n8n-mcp-server/mcp-server-tools-reference/).

Registrul conține numai ce lipsește din graful nativ: `service_id`, `enabled`, release aprobat, workflow/trigger publicat, contractul input/output, reguli de acces și prezentare. Numele/descrierea și input-urile tipizate se derivă din workflow acolo unde există; schema declarată de serviciu rămâne canonică dacă triggerul nu oferă una. Fără copii ale prompturilor, modelelor sau logicii workflow-ului. [Data Tables](https://docs.n8n.io/build/work-with-data/data-tables/), [input-uri native de sub-workflow](https://docs.n8n.io/integrations/builtin/core-nodes/n8n-nodes-base.executeworkflowtrigger/).

Fluxul propus:

1. Owner construiește serviciul nativ și îl publică; probează schema și efectele într-un workspace de test.
2. Owner aprobă descriptorul/release-ul în n8n. Publicat nu înseamnă automat aprobat pentru NOVA.
3. Backend NOVA citește registrul, verifică existența și versiunea publicată și servește un catalog filtrat după utilizator. Cache inițial propus: 30 secunde; la lansare se revalidează aprobarea și release-ul. Revocarea nu așteaptă cache-ul pentru admiterea nouă.
4. NOVA afișează cardul și un formular generic. Schema v1 admite text, numere, booleans, enum și referințe autorizate la fișiere/proiecte; fără cod UI arbitrar livrat de workflow.
5. Backend-ul trimite numai `service_id`, release, input-uri validate și contextul autorizat. Niciun URL de webhook ales liber de client și nicio cheie n8n în browser.
6. Workflow-ul canonic n8n face dispatch determinist spre serviciul aprobat și raportează evenimente/rezultate standard. Nu adăugăm un agent AI care să ruteze fiecare click.

Prima alegere pentru UI este reutilizarea componentelor Carbon și a unui renderer JSON Schema matur compatibil cu React-ul existent. RJSF este un candidat, nu o dependență deja adoptată: documentația curentă v7 beta cere React 19.2+, deci trebuie selectată și verificată o versiune stabilă compatibilă, fără upgrade React doar pentru formulare. Form Trigger nativ rămâne util pentru servicii cu UX propriu; autentificarea n8n nu devine automat autentificare NOVA. [RJSF](https://rjsf-team.github.io/react-jsonschema-form/docs/), [Form Trigger](https://docs.n8n.io/integrations/builtin/core-nodes/n8n-nodes-base.formtrigger/).

**Limita promisiunii:** un serviciu care respectă contractul apare fără rebuild/restart NOVA. Un workflow arbitrar nu poate produce automat orice interfață nouă; un tip interactiv nou poate necesita un renderer nou. Serviciile incompatibile sunt marcate ca atare, nu prezentate ca funcționale.

Registrul Data Tables nu este jurnalul tranzacțional al execuției și nici secret store. Reutilizăm SQLite/admiterea SYNAPSE pentru rezervări atomice și idempotency; acestea sunt mecanisme, nu o a doua autoritate asupra serviciilor.

## Aceeași definiție de agent, fără promisiuni false de paritate

Agentul NOVA se definește o singură dată în Agent Builder: instrucțiuni, model, tools și skills. Workflow-ul canonic îl invocă prin **Message an Agent**, fără agent inline duplicat. Preview și NOVA folosesc aceeași definiție candidat la evaluare, apoi același release publicat pentru producție. Testul integral în n8n este workflow-ul canonic cu aceleași input-uri și capabilități ca NOVA.

Preview nu execută automat admiterea, aprobările și finalizarea workflow-ului exterior. În plus, Message an Agent folosește draftul în execuții manuale/chat și versiunea publicată în producție. Compararea unui draft cu producția veche nu dovedește paritatea. Trebuie fixate versiunea nodului și shape-ul output-ului: versiunile vechi folosesc `response`, cele noi `text`; opțiunile de sesiune diferă. [Message an Agent](https://docs.n8n.io/integrations/builtin/core-nodes/n8n-nodes-base.messageanagent/).

Același model nu garantează răspunsuri identice literal. Cerința verificabilă este aceeași definiție efectivă, politică, context autorizat, tools, memorie și comportament conform criteriilor. Nu adăugăm prompturi ascunse în NOVA pentru a repara diferențele.

## Limite native și condiții care pot opri migrarea

| Limită constatată | Decizia de implementare |
|---|---|
| Agents și Knowledge self-hosted sunt în Preview | Fixăm 3.5.6 și probăm feature-urile; upgrade separat, fără presupuneri despre stabilitate. [Agents](https://docs.n8n.io/build/build-and-manage-agents/) |
| Agent Builder nu are un selector documentat pentru rularea OpenCode ca motor | Schimbare reală de engine; reutilizăm executorul prin tools granulare |
| Public `/agents/:id/run` refuză tools cu aprobare, folosește ultima publicare și anulează la deconectare în codul instalat | Nu legăm browserul la acest POST lung. Probăm intrare Webhook asincronă + agent nativ, cu o cale suportată pentru aprobări. [Agent API](https://docs.n8n.io/connect/n8n-api/build-and-run/agents/) |
| MCP `execute_workflow` nu suportă HITL | Potrivit pentru servicii headless eligibile; pentru aprobări folosim workflow/Wait și relay autorizat, numai după proba de compatibilitate |
| Agent Builder are aprobări proprii; transportul extern complet pentru NOVA nu este încă demonstrat | Nu dezactivăm `requireApproval` ca ocolire. Dacă un workflow-tool poate aștepta aprobarea NOVA prin mecanism nativ, aceeași definiție se testează și în Builder; altfel blocăm cutover-ul |
| Modelul agentului este o proprietate a definiției; schema nu demonstrează rutare/fallback arbitrar per task | Începem cu un profil explicit. Politica de rutare aparține n8n, dar compatibilitatea nativă se demonstrează. Variantele se generează din aceeași definiție numai dacă sunt necesare, fără editare independentă sau sub-agents artificiali |
| URL custom există în mapping-ul de credentials, dar contextul securizat/bugetul pe task nu este demonstrat | Test obligatoriu al propagării contextului și metering-ului tuturor apelurilor. Nu punem tokenuri în prompt și nu păstrăm routerul NOVA ca al doilea selector |
| Publicarea unui agent nu dovedește fixarea întregului graf de workflow-tools/skills | Manifest de dependențe + pinning nativ verificat; unde lipsește, artefacte de release generate și imuabile. Nicio apelare accidentală a „latest” în task-uri vechi |
| Promotions indisponibil pe licența actuală; evaluări de agent cu flag | Export/publicare/istoric native + CI existent și manifest mic; evaluări deterministe normale dacă UI de evals nu este disponibil. Fără platformă de deployment nouă sau achiziție implicită |
| Community nu oferă team projects; folders nu izolează datele sau credentials | Staging separat pentru tool-uri mutabile, cu SQLite/encryption key/credentials proprii. Nu clonăm baza de producție. [Projects](https://docs.n8n.io/administer/manage-users-and-access/organize-work-in-projects/) |

REST-ul intern al editorului este probă despre capabilități, nu un contract public stabil pentru NOVA. Nu construim dependența de producție pe endpointuri private fără o justificare și compatibilitate explicită. Nu propun un fork n8n. n8n este fair-code; principiul open-source-first nu schimbă licența lui.

## Memorie, ASCENSION și costuri

Sesiunile n8n devin memoria conversațională canonică. NOVA păstrează textul pentru afișare, legăturile cu proiectul și dovezile, fără să resumarizeze sau învețe independent. Proiectul are identitate și viață proprie: poate conține mai multe sesiuni și mai multe release-uri. Istoricul OpenCode rămâne accesibil; nu este convertit în mod fictiv într-o sesiune nativă continuabilă.

Knowledge se mută cu ID sursă, versiune, proveniență, scope și semantica deciziilor blocate. Dacă Knowledge nativ nu le poate păstra fidel, agentul n8n folosește temporar un tool read-only peste store-ul existent; politica și decizia de retrieval rămân exclusiv în n8n. Aceasta este o etapă de migrare cu criteriu de închidere, nu un al doilea sistem de memorie.

ASCENSION se separă în mecanică reutilizabilă și logică de motor. Fingerprints, cache și test ledger rămân; compaction/context management se înlocuiesc o singură dată cu calea nativă, demonstrând păstrarea constrângerilor. Context Bridge nu este reinjectat integral în fiecare prompt: păstrăm optimizările de încărcare la cerere.

Nu pornim implicit memorie episodică sau sub-agents. Contabilizarea trebuie să includă generare de titluri, observer/reflection, embeddings, Visual Inspector și retry, nu doar modelul principal. Bugetele native identificate în schema agentului nu sunt, singure, dovada unui plafon strict concurent pe cerere. Gateway-ul de securitate poate păstra rezervarea și oprirea fermă pe un plan emis de n8n; nu decide singur cum să-l modifice.

## NOVA mobil: patru destinații

| Destinație | Experiența principală | Reutilizare |
|---|---|---|
| **Chat** | Composer principal, proiect/serviciu selectat, răspuns live, status scurt, aprobări și rezultate în conversație | ChatView, attachments și fluxul de evenimente existent |
| **Projects** | Proiecte persistente, fișiere, repository opțional, conversații, artefacte, preview și versiuni | Timeline / Service Desk / checkpoints; schemă aditivă pentru identitate de proiect independentă de repo |
| **Services** | Catalog aprobat, căutare, formular generat, opțiuni uzuale și lansare; administrare prin link în n8n | Renderer generic și descriptorul n8n; fără view nou per workflow |
| **Activity** | Execuții, progres, cost, aprobări în așteptare, anulare, retry autorizat și istoric | Task events/live provider; detalii tehnice prin link n8n |

Tab bar fix cu patru destinații, safe areas iPhone, composer accesibil cu tastatura deschisă, stare și aprobare vizibile fără navigare în panouri tehnice. Desktop păstrează aceeași structură cu layout mai larg. Premium înseamnă ierarhie, lizibilitate și feedback rapid, nu un nou framework de UI.

3D Studio, Xbox și Live Director devin instrumente contextuale ale proiectelor compatibile; LiveView rămâne imersiv. Modelele, tools, prompts, AI memory, rutarea și serviciile nu mai au editori NOVA. Costurile și chitanțele rămân vizibile; politica și integrarea furnizorilor se administrează în n8n. Administrarea OS/deploy rămâne în mecanismele securizate existente, nu într-un tool root al Assistant-ului.

Păstrăm autentificarea înghețată, temele și preferințele personale. Vechile linkuri de task/proiect funcționează prin redirect sau vedere compatibilă; istoricul nu dispare. Preview-urile de cod neîncrezut păstrează izolarea de origine/CSP și nu primesc cookie-ul NOVA. Metadatele unui serviciu sunt date, nu HTML executabil.

## Contractul de execuție și release

Reutilizăm versiunea 1 pentru pilotul OpenCode și păstrăm compatibilitatea endpointurilor. Extinderea pentru noul engine este un contract separat, negociat: `engine`, `request_id`, `project_id`, `release_id`, `config_digest`, sesiune, input-uri, buget și capabilități autorizate. ID-urile de task/workspace se emit pe server; contextul nu este ales liber de model. Tokenurile scurte de execuție sunt transportate în headers/credentials, nu în mesaje.

La admitere se salvează atomic cheia idempotentă, payload digest, release și engine. Duplicatul identic returnează aceeași execuție; aceeași cheie cu alt payload este conflict. Un timeout de transport nu pornește automat un alt agent. Efectele externe necesită chei downstream sau reconciliere: nu promitem exactly-once pentru orice API.

n8n deține starea semantică `accepted / running / waiting_approval / verifying / succeeded / failed / cancelled`. Executorul deține starea procesului și verdictul verificărilor. NOVA afișează o proiecție cu cursor și deduplicare; nu are buclă proprie de corecție. `workflow success`, exit code 0 și „agent finished” nu înseamnă automat livrare verificată.

Anularea invalidează lease-ul, oprește execuția n8n și procesele runtime asociate, refuză tools ulterioare și nu permite un callback întârziat să finalizeze/livreze. Reluarea verifică ce efecte au avut deja loc. Aprobările sunt legate de actor, release, task și digest-ul operației, cu expirare și consum unic; aprobare veche după modificarea operației este invalidă.

Un release include versiunea contractului și n8n, agentul și versiunea lui, skills/workflow-tools/policy versions, schema de tools/servicii, modelul/rutele aprobate, compatibilitatea runtime și dovezile evaluării. Conține numai referințe de credentials. Editarea unei dependențe după evaluare invalidează release-ul candidat.

Publicarea B afectează numai admiterea nouă. Task-ul A și corecțiile lui rămân pe A. Dacă pinning-ul nativ nu este suficient, generăm artefacte native de release imuabile dintr-un singur draft canonic; nu duplicăm authoring-ul. Nu schimbăm un agent global înaintea fiecărei cereri. Migrarea nu trece până când dependențele și tools sunt stabile pe durata task-ului.

Rollback: revenire la release-ul n8n anterior pentru cererile noi, cu verificarea versiunilor; task-urile existente își păstrează snapshot-ul. Schimbările binare se inversează prin mecanismul de release NOVA existent. Nu restaurăm baze de date peste task-uri noi și nu pretindem că rollback-ul anulează efecte externe deja efectuate.

## Plan accelerat și reversibil

Un singur task ulterior poate implementa etapele de mai jos, cu oprire obligatorie la gate-uri. Nu avem nevoie de o nouă platformă, broker sau vector DB. Brief-ul executabil este în [CONVERGENCE-IMPLEMENTATION.md](CONVERGENCE-IMPLEMENTATION.md).

| Etapă | Livrabil | Gate înainte de continuare |
|---|---|---|
| 0. Conservare și baseline | Branch experimental, teste și contracte existente; refresh audit, backup și măsurători | Producție și task-uri păstrate; zero secrete în export |
| 1. Probă verticală | Un agent NOVA nativ, tools read/edit/check/preview și lifecycle asincron în staging | Fără OpenCode pe calea nouă; context securizat, buget, aprobări, stop și snapshot demonstrate |
| 2. Unificarea controlului | Skills/policy/Knowledge, service registry și contracte; evaluare deterministă | Un singur owner per domeniu; fără editor backend NOVA rămas activ pentru aceleași setări |
| 3. NOVA simplificat | Patru destinații, proiecte persistente și formulare de servicii | Serviciu nou aprobat apare fără rebuild; accesibilitate și fluxuri mobile complete |
| 4. Paritate și rollback | Corpus reprezentativ, benchmark, fault injection, repetiție de rollback | Paritate funcțională și de securitate; cost/latency măsurate; limitările vizibile |
| 5. Promovare ulterioară autorizată | Cohortă controlată de cereri noi, apoi tranziție | Nu este autorizată de acest document; doar după review al rezultatului concret |
| 6. Consolidare | Drain legacy, retragerea buclelor/editorilor și oprirea worker-ilor inutili | Task-uri vechi terminale, stabilitate și rollback păstrat; fără ștergere prematură de date |

Nu rulăm automat două agenții pe fiecare cerere de producție pentru a măsura paritatea. Fixtures și stubs întâi; teste reale pereche pe un corpus mic, cu plafon autorizat. Ținte propuse: zero efecte duplicate sau încălcări de acces, toate contractele deterministe trecute, fără scăderea ratei de verificare, cost și p95 inițial în limita +10% pe același model/workload. Acestea sunt criterii, nu rezultate deja obținute.

Staging-ul actual SYNAPSE atașează baza de producție și partajează setări/credentials/contabilizare: **nu este izolare completă**. Pentru noua probă mutabilă folosim date și credentials dedicate; n8n staging separat pe același VPS este o opțiune limitată de resurse, fără copierea datelor de producție. Un folder experimental în instanța owner nu este barieră de securitate. Când resursele sunt insuficiente, nu forțăm concurența și nu atingem serviciile existente.

## Starea implementării și pasul recomandat

**Implementat:** pilotul SYNAPSE și întărirea contractului v1, validare, snapshot-uri de limite, idempotency/fencing atomic, anulare și diagnostice; protecții read-only pentru unele setări în pilot. [Contractul exact](SYNAPSE-CONTRACT.md), [rezultatele existente](SYNAPSE-HARDENING-RESULTS.md).

**Neimplementat:** agent NOVA nativ publicat, tools granulare complete, ownership complet n8n, catalog dinamic, noua structură UI, paritate Agent Builder și promovarea producției. Testele existente de contract nu demonstrează aceste proprietăți.

Recomand să înceapă task-ul următor cu **proba verticală care poate infirma arhitectura**, apoi să continue imediat cu restul etapelor dacă trece. Dacă nu există o cale suportată pentru aprobări/context/buget sau fixarea versiunilor, se livrează blocker-ul reproductibil și un staging funcțional limitat; nu se declară convergență completă prin păstrarea a două creiere.

Acest task publică doar sursa experimentală, testele și documentația sanitizată pe GitHub. Nu activează agenți, nu modifică workflow-uri instalate, nu schimbă NOVA de producție și nu reia proiectul Godot.
