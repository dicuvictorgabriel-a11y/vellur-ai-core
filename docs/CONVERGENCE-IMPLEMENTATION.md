# CONVERGENCE — brief pentru un singur task de implementare

Stare: **specificație pentru task-ul următor, nu autorizare de migrare în producție**. Arhitectura canonică: [PROJECT-CONVERGENCE.md](PROJECT-CONVERGENCE.md). Bază: sursa și testele pilotului SYNAPSE, cu contract v1 compatibil.

## Obiectiv

Livrează experimental același agent nativ NOVA din n8n, accesibil prin NOVA și Agent Builder, fără buclă OpenCode pe noua cale. n8n deține configurația și deciziile; NOVA oferă Chat, Projects, Services, Activity; executorul păstrează numai operațiile și protecțiile necesare. Nu duplica prompturi, memorie, model routing sau corecții.

## Limite și puncte de pornire

- Lucrează în branch experimental; nu merge în `main`, nu publica release-uri instalabile și nu modifica serviciile/workflow-urile de producție fără autorizare ulterioară explicită.
- Păstrează toate schimbările și rezultatele SYNAPSE; nu rescrie contractul v1 pentru a elimina compatibilitatea.
- Login/auth și formularele înghețate rămân nemodificate. Niciun agent nu primește shell host, Docker socket sau credentials de producție.
- Verifică sursa instalată și documentația pentru versiunea efectivă. Auditul inițial este pentru n8n 3.5.6; funcțiile Preview sau cu feature flag nu se presupun disponibile.
- Nu folosi endpointuri REST private ale editorului ca fundament implicit și nu dezactiva aprobările ca ocolire a limitelor API.
- Reutilizează FastAPI/SQLite, admiterea și jurnalul SYNAPSE, worker-ul, Caddy, React/Carbon, fluxul de evenimente și CI existente. Fără broker, vector DB sau orchestrator AI propriu nou.
- Nu porni GPU-uri plătite sau teste reale fără plafon autorizat. Fixtures/stubs pentru majoritatea verificărilor; fără shadow inference permanent în producție.
- Mediul Godot separat este în afara scopului.

## Ordinea implementării

### A. Conservare și izolare

Verifică branch/head și diferențele față de revizia NOVA instalată. Inventariază task-uri active, imagini, limite, volume, proxy, versiuni n8n și flags. Salvează doar dovezi sanitizate în Git; backup-urile și cheile rămân private.

Pregătește staging cu date, encryption key și credentials dedicate. Pilotul vechi atașează producția: nu extinde această expunere la noile tools. Păstrează layout-ul Compose/proxy existent unde este sigur; nu instala infrastructură redundantă. Un singur run de agent experimental concurent inițial.

### B. Gate-ul decisiv: o probă verticală nativă

Construiește un agent candidat NOVA în Agent Builder, fără agent inline duplicat sau sub-agents inițiali. Un workflow nativ autentificat primește cererea asincron, o leagă de admiterea SYNAPSE și invocă agentul. Browserul poate dispărea fără să piardă task-ul; la reconnect se reia vizualizarea, nu inferența.

Expune în worker-ul existent operațiile minime task-scoped: workspace/context, read/edit, comandă de test cu limite, rezultat verificat, preview și anulare. Nu expune operația „rezolvă task-ul” care pornește OpenCode. Paths, symlinks, timeout, output size și procesele copil sunt validate; rețeaua și filesystem-ul rămân izolate.

Proba trebuie să demonstreze înaintea restului:

1. Același hash de definiție și aceleași tools din NOVA experimental și n8n; nicio pornire OpenCode.
2. Identitatea/task-ul/lease-ul ajung la fiecare tool prin context securizat, fără secret în prompt sau context ales de model.
3. Un buget mic este aplicat concurent înaintea apelurilor, inclusiv costuri auxiliare. Niciun ranking/fallback independent în NOVA.
4. O operație sensibilă așteaptă aprobarea din NOVA, reject/timeout/replay sunt corecte; același agent funcționează și în Builder prin mecanisme suportate.
5. Cancel oprește agentul și procesele sale; callbacks întârziate nu livrează.
6. Task A păstrează configurația A când B este publicat, inclusiv tool-workflows apelate ulterior.

Testează întâi Webhook/Message an Agent și aprobări workflow native. Public Agent `/run` și MCP workflow execution au limitările documentate în propunere. Dacă o cerință critică nu este suportată, oprește cutover-ul, livrează reproducerea și opțiunile. Nu ascunde blocajul cu două bucle AI.

### C. Contracte și proprietate

Păstrează v1 pentru task-urile existente. Adaugă o versiune negociată pentru engine-ul nativ și testează câmpurile stabile: identitate, request/task/project/release, config digest, policy limits, sesiune, fază, status, verdict, erori structurate, idempotency și capabilități. Folosește jurnalul SQLite existent; Data Tables nu oferă implicit tranzacția de admitere cerută.

n8n deține politica și lifecycle-ul semantic; NOVA păstrează receipts și proiecții, executorul starea procesului și dovezile. Backend NOVA nu mai decide `continue/correct/finalize` pentru engine-ul nativ. Numai mecanisme de retry transport limitat și reconciliere, fără retry orb al efectelor.

Mută instrucțiunile/skills/rutarea/retrieval/corrections în n8n. Pentru fiecare setare marchează owner-ul unic, migrează valoarea cu proveniență și blochează scrierea în API NOVA, inclusiv clienți vechi. Eroarea indică `managed_by_n8n` și destinația; nu returnează succes fără schimbare. Set JSON vechi devine derivat/read-only sau este retras pentru noul engine.

Memory: sesiuni native canonice; proiectele și artefactele NOVA rămân fapte. Migrează Knowledge numai fără pierderea scope-ului, versiunii și deciziilor blocate; adapter read-only temporar dacă e necesar. Oprește învățarea/retrieval autonom NOVA pe calea nativă. Verifică ASCENSION: cache, fingerprints, compaction, context și deduplicare Visual Inspector.

### D. Servicii native și NOVA mobil

Construiește registrul aprobat în n8n Data Tables și un contract mic de serviciu. Folosește metadata/schema native unde sunt suficiente; adaugă numai aprobarea și contractul UI lipsă. Descriptorul nu conține credential values sau cod executabil de frontend.

Backend-ul filtrează accesul, validează publicarea live și release-ul, cachează catalogul și revalidează la admitere. UI nu alege URL-uri sau workflow IDs arbitrare. MCP este opțional pentru execuții eligibile fără HITL; Webhook/sub-workflow rămâne calea pentru lifecycle-ul cu aprobări.

Refă navigația principală în Chat / Projects / Services / Activity. Reutilizează componentele existente, păstrează live previews și un composer bun pe telefon. Adaugă proiecte persistente în SQLite existent, independente de repository și sesiune, cu import aditiv al relațiilor istorice.

Services folosește un renderer matur și compatibil, schema versionată și fallback explicit pentru tipuri nesuportate. Probele de acceptare includ publicarea unui serviciu nou și apariția lui fără rebuild/restart NOVA. Unpublished/unapproved/revoked nu sunt executabile.

Mută administrația AI în n8n; păstrează preferințele personale și controlul cererii în NOVA. Transformă 3D/Game Studio/Xbox în instrumente contextuale. Redirect-uri pentru deep links vechi; fără ștergerea conversațiilor sau a istoricului. Păstrează izolarea preview-urilor și safe areas/tastatura iPhone.

### E. Developer loop, release și evaluare

n8n Assistant editează draftul canonic. Preview verifică agentul; workflow-ul canonic verifică întregul lifecycle. Nu confunda manual/draft cu published/production și nu lăsa pin data sau output de fixtures drept probă live.

Folosește evals native dacă sunt efectiv disponibile; altfel workflow normal + Data Table + metrici deterministe și CI existente. Nicio nouă platformă de evaluare. Manifestul sigilează agent/skills/workflow-tools/policy/schema/runtime și hash-ul corpusului. Publicarea unei singure entități nu promovează implicit toate dependențele.

Testează pinning nativ; dacă lipsește pentru o dependență, generează un artefact de release imuabil din aceeași sursă, cu detectarea drift-ului. Nu rescrie definiția globală înaintea fiecărei cereri. Activarea și rollback-ul verifică versiunea așteptată și se aplică numai admiterilor noi.

## Matrice obligatorie de verificare

| Grup | Probe |
|---|---|
| Contract și compatibilitate | v1 vechi, versiune nouă, missing/null/wrong types, digest, snapshot, limite zero/exhausted, erori fără secrete |
| Idempotency | replay identic, payload diferit, concurență, timeout ambiguu, atomic rollback, follow-up generation, downstream side effects |
| Lifecycle | initial/continue/correct/finalize, failure, over-budget, timeout, cancel înainte/în/t între faze, restart, evenimente duplicate/out-of-order |
| Approvals | actor/proiect greșit, expiry, replay, operație modificată după aprobare, reject, cancel în wait, nicio livrare prematură |
| Securitate | host/socket/secrets inaccesibile, task/proiect străin, path traversal/symlink, SSRF/egress, injection în Knowledge, HTML/URL malițios în descriptor |
| Agent parity | aceeași definiție/release/model/context/tools/skills în NOVA și n8n, follow-up și context lung; nicio buclă OpenCode ascunsă |
| ASCENSION și verificări | cache hit valid, source change invalidates, compaction păstrează constrângeri, Visual Inspector deduplicat, unavailable nu este pass |
| Catalog | serviciu nou fără rebuild, revoked/drift/offline, schemă incompatibilă, acces diferențiat, lipsa unui renderer prezentată corect |
| UX și istoric | patru destinații, proiect fără repo, migrare relații, deep links, artifacts/preview, mobile 320–430 px și landscape, tastatură/safe areas |
| Performanță | AI calls/tokeni/cost total inclusiv title/observer/critic, cache, p50/p95/TTFT/tool roundtrip, RSS/CPU/disc; nicio comparație pe modele diferite |
| Rollback | B→A fără restart pentru configurație, task vechi pe A, n8n indisponibil fără fallback AI ascuns, rollback frontend/runtime fără restaurare destructivă DB |

Rulează suita repo cerută de AGENTS.md și verificările frontend relevante. Separă pre-existing failures și skips de regresiile introduse; nu marca totul green prin eliminarea testelor. Testele precedente SYNAPSE nu sunt un benchmark al noului engine.

## Livrare și oprire înaintea producției

Livrează branch-ul experimental cu implementare, teste, workflow-uri/agent IDs și linkuri, ownership matrix finală, rezultate reale versus mocks, diferențe native rămase și instrucțiuni rollback. Demonstrează editare Assistant → evaluare → publicare experimentală B → cerere reală în NOVA experimental cu B, fără restart; task A păstrează A.

Migrarea de producție cere review al rezultatului exact și autorizare explicită ulterioară. Până atunci nu schimba pointerul de engine, workflow-urile publicate existente sau task-urile active. După o promovare autorizată, vechiul engine doar drenează task-urile vechi; nu devine fallback automat per-request. Consolidarea șterge cod nefolosit numai după dovada stabilității și păstrarea rollback-ului, nu datele utilizatorului.
