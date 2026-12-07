# VELLUR AI CORE

Platforma AI privată VELLUR, la **https://ai.vellurdigital.com/autopilot/**: chat cu istoric, agent de cod izolat,
rutare între modele, control al costurilor. Din 14.11.2026 e **API-first**: modelele open-weight vin prin API-uri
(OpenRouter, Groq, DeepSeek etc.), iar GPU-ul închiriat e opțional. Decizia, comparația și prețurile:
[`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md). GPU Autopilot: [`docs/AUTOPILOT.md`](docs/AUTOPILOT.md).

Pornire rapidă după instalare: login → **Models** → salvezi o cheie de furnizor → „Models” (lista live) → pui o țintă
`furnizor:model` la `vellur-coder` → **Chat**. Pentru agent: **Agent** (opțional un token GitHub limitat la
repo-urile alese). Agentul e o conversație: acțiuni live, capturi de ecran reale, raport final, continuare în aceeași
sesiune, **previzualizare live** a proiectului lângă conversație, publicare cu un click (fără pull request) și
versiuni salvate (checkpoints) — [`docs/AGENT.md`](docs/AGENT.md). VELLUR se poate dezvolta pe el însuși, cu
previzualizare izolată și instalare doar a versiunilor aprobate de tine și testate, cu revenire automată:
[`docs/SELF-DEVELOPMENT.md`](docs/SELF-DEVELOPMENT.md).

> Secțiunile de mai jos descriu instalarea și infrastructura de bază; părțile despre HyperAI ca furnizor principal
> sunt istorice.

## Stare (13.11.2026)

| | Ce |
|---|---|
| **Gata și verificat** (testat complet într-un mediu de test, cu un Caddy real și un site existent simulat) | gateway LiteLLM izolat; chei client revocabile; HTTPS prin Caddy-ul existent cu backup, validare și restaurare automată; pagina de stare; rollback care readuce Caddyfile-ul identic; backup/restore; tunel SSH către GPU cu reconectare automată; streaming și cereri cu tools prin tot lanțul (cu un server de test care răspunde fix „[protocol stub: no model]”, nu un model) |
| **Pregătit, netestat pe serverul real** | instalarea pe VPS-ul `ro-prod-01` (sesiunea nu are acces SSH la el); OpenCode cu endpoint-ul real; Open WebUI ca imagine oficială (aplicația în sine a fost testată: login, înregistrare blocată, persistență) |
| **Așteaptă GPU** | orice inferență reală; alegerea build-ului exact al modelului; performanța și calitatea |
| **Blocat de conturi/permisiuni** | înregistrarea DNS `ai` în Cloudflare; contul HyperAI (cost: aprobarea ta) |

## Servicii, porturi, resurse (măsurate în test)

| Serviciu | Container | Port | RAM (limită) | Măsurat |
|---|---|---|---|---|
| Gateway LiteLLM `v1.108.7-lts` | `vellur-ai-gateway` | 127.0.0.1:3311 | 1 GB | ~550 MB în repaus, ~610 MB după cereri, ~0,2 % CPU, pornește în ~25 s (imagine 1,8 GB pe disc) |
| Tunel GPU (doar cu GPU pornit) | `vellur-ai-gpu-tunnel` | niciunul (doar rețeaua internă) | 48 MB | ~2,5 MB |
| Open WebUI `v0.13.3` (opțional, oprit implicit) | `vellur-ai-webui` | 127.0.0.1:3310 | 1,5 GB | ~1,3 GB (din care ~0,8 GB memorie proprie) |

Pe VPS-ul de 4 GB, implicit rulează **doar gateway-ul**. Open WebUI se pornește doar dacă rămâne memorie
(`sudo vac ui enable` refuză sub 1,8 GB liberi). Nicio inferență locală pe VPS.

Fiecare container: rețea proprie `vellur-ai-core`, porturi doar pe 127.0.0.1, fără socket Docker, fără privilegii,
capabilități eliminate, sistem de fișiere doar-citire (gateway, tunel), limite de memorie/CPU/procese, jurnale rotite
(3 × 10 MB), repornire automată.

## GPU Autopilot

Panou: **https://ai.vellurdigital.com/autopilot/** (public doar vizualizare; comenzile cer login). Pornește și eliberează GPU-ul automat, cu buget lunar,
plafoane pe server și dry run implicit. HyperAI e asistat (fără API de pornire/oprire), Vast.ai e automat (după ce
pui o cheie). Detalii, limite și ce e testat: [`docs/AUTOPILOT.md`](docs/AUTOPILOT.md).

| Serviciu | Container | Port | RAM (limită) | Măsurat |
|---|---|---|---|---|
| GPU Autopilot | `vellur-ai-autopilot` | 127.0.0.1:3312 (+ intern `gpu-backend:8000`) | 512 MB | ~51 MB, ~0,2 % CPU |

## Jocuri pentru Xbox (NOVA Project Console)

Cerere nouă de tip **Xbox game**: NOVA scrie jocul, îl compilează nativ pentru Xbox (Developer Mode), îl împachetează
și semnează. Instalarea pe consolă trece printr-un mic program („relay”) pe un PC Windows din casă, care se conectează
doar spre NOVA; consola nu e expusă pe internet, parola Device Portal rămâne pe PC. Detalii și pașii tăi: `docs/XBOX.md`.

## Game Studio (jocuri Unity, editare fără AI)

Din **Setări → Game Studio** deschizi un joc Unity în browser și îl editezi direct, fără AI și fără să aștepți un build
la fiecare modificare. Detalii tehnice: `docs/GAME-STUDIO.md`.

1. **Adaugi proiectul**: *Link a repository* (un joc Unity pe care NOVA îl construiește deja) sau *Import a public
   project* (de exemplu Boat Attack: NOVA verifică licența, face o copie **privată** în contul tău GitHub, originalul nu
   se atinge; apeși *Finish import* când jobul GitHub a terminat).
2. Opțional: **Builds → Export browser build** (pe GitHub, gratuit; pentru Boat Attack până la ~80 de minute prima dată). Apoi **Start the preview**. Editarea nativă de mai jos nu are nevoie de build.
3. **Edit**: atingi un obiect în joc sau îl alegi din listă; îl muți/rotești/scalezi (butoanele Move/Rotate/Scale sau
   câmpurile din dreapta) și schimbi valorile permise (viteză, lumină, masă etc.). **Play** ca să încerci jocul.
4. **Undo/Redo** oricând. **Save** scrie modificările în repository; buildurile următoare (browser și Xbox) le includ.
   Dacă altcineva a salvat între timp, alegi: versiunea de pe GitHub sau a ta.
5. **Assets**: colecție CC0 potrivită cu Boat Attack (plante tropicale, debarcader, butoaie, nave, un om animat).
   *Add to game* aduce doar fișierele acelui obiect; după următorul build pentru browser îl pui în scenă cu *Place*.
6. **Settings → Protection**: bifezi ce nu are voie să schimbe nimeni (nici agenții): de exemplu fizica sau personajul.
7. **Ask NOVA**: pentru schimbări care cer cod (comportament nou, setări noi editabile) se deschide o cerere în Service
   Desk, verificată ca orice cerere.
8. **Build for Xbox** când ești mulțumit; pachetul ajunge pe consolă prin relay, ca până acum.

### Editare nativă în Unity pe PC-ul tău (recomandat)

Editorul Unity adevărat rulează pe PC-ul tău de acasă și îl vezi pe telefon, tabletă sau alt PC prin Moonlight. Nu mai
aștepți un build pentru browser: deschizi proiectul, apeși Play, modifici și salvezi. Build-ul pentru browser rămâne
opțional. NOVA nu rulează Unity pe server și nu primește parolele tale.

**Configurare, o singură dată** (doar tu poți instala și accepta licențe):
1. Pe PC: instalează **Unity Hub** + **Unity 6000.3.10f1** (cu licența ta Personal), **Git for Windows** (te autentifici
   o dată la GitHub când îți cere) și **Sunshine** (https://github.com/LizardByte/Sunshine). Pe telefon/tabletă:
   **Moonlight**.
2. Recomandat pentru siguranță: un utilizator Windows separat, **fără drepturi de administrator** (de exemplu
   „NovaUnity”). Relay-ul refuză editarea nativă dacă rulează ca administrator.
3. Instalează **Unity CLI Loop** (în PowerShell, ca acel utilizator):
   `irm https://raw.githubusercontent.com/hatayama/unity-cli-loop/main/scripts/install.ps1 | iex`, apoi
   `setx ULOOP_DISABLE_SELF_UPDATE 1`.
4. Din NOVA descarcă din nou kitul relay-ului (Setări → Xbox console) și rulează `xbox-relay.ps1`. Asocierea rămâne.
5. Pornește editarea nativă, alegând un folder dedicat:
   `& "$env:LOCALAPPDATA\NOVA\xbox-relay\venv\Scripts\python.exe" "$env:LOCALAPPDATA\NOVA\xbox-relay\nova_xbox_relay.py" unity-setup --root D:\NovaUnity`
   și rulează din nou `xbox-relay.ps1`.
6. În NOVA, Game Studio → proiectul → apasă **Allow NOVA to use my PC as the Unity development host**. La Settings →
   Streaming scrie adresa PC-ului (de exemplu 192.168.1.20).
7. În Moonlight adaugă PC-ul și asociază-l cu codul afișat de Sunshine (doar în rețeaua de acasă).

**Folosire:** **Get project** (prima dată) → **Open native editor** (prima deschidere a Boat Attack durează mai mult;
apoi e rapidă, cache-ul rămâne) → în Moonlight lucrezi direct în Unity (obiecte, materiale, lumini, valori) → **Play** /
**Stop** → salvezi scena în Unity → **Save checkpoint** (NOVA salvează pe GitHub de pe PC-ul tău; părțile protejate
sunt refuzate). Pentru schimbări cu AI: când agentul termină, scrii numărul task-ului și apeși **Try this agent change
on my PC**. Erorile de compilare apar imediat și le trimiți agentului cu **Send these errors to the agent**, fără niciun
build pe GitHub.

**Live Director (de pe iPhone, ca un regizor):** în Game Studio, panoul **Live Director** de sus. **Capture** → Unity
pornește jocul câteva secunde și îți arată imaginea reală din **Game** și **Scene**. **Record** → un clip scurt (5–20 s).
**Play / Stop** pornesc și opresc jocul în Unity. Sub imagine ai cronologia; **Before / after** compară cu captura
anterioară. Atingi imaginea ca să arăți un loc, scrii ce vrei schimbat și apeși **Send to the agent**: dacă agentul
lucrează, o citește din mers sau o primește la final, cu imaginea atașată. În **Director settings** poți porni
(opțional): capturi automate după fiecare rundă a agentului și permisiunea ca agentul să-și vadă singur rezultatul.
Tot acolo alegi scena de joc (implicit prima scenă din Build Profiles). Ai nevoie de kitul nou al releului (versiunea
1.4.0): descarcă-l din nou și rulează `xbox-relay.ps1` o dată.

**Butoane simple pentru laptop (și TV):** sus, în Live Director: **▶ Start game** (deschide Unity pe scena jocului
dacă e închis, îl aduce în față ca să meargă controllerul și pornește jocul), **■ Stop game** și **⏻ Close Unity**
(închide Unity ca de la butonul X: dacă ai modificări nesalvate, Unity te întreabă pe laptop). Bifa **Fill the screen
(for the TV)** pune jocul pe tot ecranul cât te joci (cu kitul NOVA în proiect). Celelalte butoane tehnice sunt la
*More Unity tools*.

**Schimbări în timp real cât te joci:** cât timp jocul rulează în Unity, NOVA **nu-l mai întrerupe** (schimbările
agentului așteaptă până apeși Stop). În Live Director apare „▶ you are playing” și butonul **⚡ Change it now**: scrii
de pe telefon ce vrei („barca mai rapidă”, „lumina mai caldă”) și valorile se schimbă în joc în câteva secunde, fără
recompilare. La Stop, Unity le uită: apasă **Keep** ca să le păstrezi (apoi **Save**) sau **Undo** ca să revii.
Merge pentru valori (viteză, lumini, culori, cameră), nu pentru logică nouă; aia rămâne la agent. Ai nevoie de releul
1.5.0 și de kitul NOVA în proiectul Unity.

**Agentul își testează singur jocul pe laptop (mod autonom):** în Live Director bifezi **Autonomous mode…**. Din acel
moment agentul poate, cât lucrează: să compileze schimbarea lui în Unity-ul tău, să ruleze testele de joc (un
controller Xbox virtual apasă butoane, se fac capturi, se măsoară FPS-ul, fizica, timpii de lovitură etc.) și să
repare până trec țintele din `nova-game.json`. Nu te întrerupe niciodată cât te joci și face cel mult 12 teste pe oră.
La final NOVA rulează singur aceleași teste și decide el dacă e gata. Ai nevoie de releul **1.6.0**.

**Jocurile noi nu mai pornesc de la zero:** agentul pornește fiecare joc Unity nou de la șablonul NOVA *third-person*:
un om animat (merge, aleargă, sare, dă cu pumnul; 46 de animații), cameră care îl urmărește, controller Xbox și
decor (copaci, pietre, foc de tabără). Totul e gratuit, cu licență liberă (CC0) sau pachete oficiale Unity, și se
instalează singur: tu nu ai nimic de făcut. Agentul construiește jocul tău peste el.

NOVA poate face pe PC doar acțiunile de mai sus, în folderul ales. Nu poate rula alte comenzi, nu vede alte fișiere și
nu primește parolele tale. Dezactivare: `... unity-setup --off`.

## Domenii

- `ai.vellurdigital.com` — un singur nume pentru tot: pagina (sau Open WebUI) la `/`, gateway-ul la `/v1`.
  Un singur DNS, un singur certificat. Înregistrare Cloudflare: **A `ai` → IP-ul VPS-ului, „DNS only” (nor gri)**, la fel ca `bloom`.
- `gateway.ai.vellurdigital.com` — opțional (`GATEWAY_DOMAIN` în `.env` + încă o înregistrare A). Nu e necesar.

## Fișiere pe VPS

| Unde | Ce |
|---|---|
| `/opt/vellur-ai-core/.env` | setări și secrete (root, 600) |
| `/opt/vellur-ai-core/secrets/` | chei client, cheia SSH pentru GPU (root/10001, 700) |
| `/opt/vellur-ai-core/litellm/models.yaml` | modelele active (gol până la GPU); `models.gpu.yaml`, `models.example.yaml` = șabloane |
| `/opt/vellur-ai-core/compose.yaml` | serviciile |
| `/etc/caddy/vellur-ai-core.caddy` | site-ul Caddy generat (root:caddy, 640) + **o singură linie** `import` în `/etc/caddy/Caddyfile` |
| `/var/backups/vellur-ai-core/` | raport inițial, backup-uri |
| `/usr/local/bin/vac` | comanda de administrare |

## Instalare

De pe PC (PowerShell, cu `gh` autentificat), din acest folder:
```powershell
powershell -ExecutionPolicy Bypass -File deploy-from-pc.ps1
```
Scriptul copiază folderul pe VPS și pornește `install.sh` acolo. Instalatorul:
1. face un raport doar-citire al serverului și se oprește dacă nu sunt resurse;
2. **întreabă** înainte de swap (2 GB, recomandat pe 4 GB fără swap) și de instalarea Docker (dacă lipsește);
3. pune fișierele în `/opt/vellur-ai-core`, generează secretele;
4. pornește gateway-ul și creează prima cheie client (`opencode`, afișată **o singură dată**);
5. publică site-ul în Caddy **doar dacă DNS-ul indică deja VPS-ul**; altfel îți spune exact ce înregistrare să adaugi;
6. rulează verificările.

Nu oprește, nu repornește și nu modifică alte proiecte, containere, firewall sau DNS. Se poate rula din nou oricând.

## Folosire zilnică

```bash
sudo vac status            # containere, memorie, public sau nu, modele
sudo vac verify            # toate verificările (local + HTTPS + inferență dacă e GPU)
sudo vac logs gateway -f
sudo vac keys add laptop   # cheie nouă (afișată o dată); sudo vac keys revoke laptop
sudo vac expose            # după ce ai adăugat DNS-ul
sudo vac gpu up | down     # tunelul către GPU (vezi docs/GPU-AND-MODELS.md)
sudo vac ui enable         # Open WebUI, doar dacă ajunge memoria
sudo vac autopilot status  # GPU Autopilot (panou: /autopilot/)
```

## OpenCode

1. Pe VPS: `sudo vac keys add opencode` (sau folosește cheia de la instalare).
2. Pe PC: variabila de mediu `VELLUR_AI_KEY` cu cheia (PowerShell: `setx VELLUR_AI_KEY "sk-vellur-…"`).
3. Copiază `opencode/opencode.json` în proiect sau în `~/.config/opencode/opencode.json`.
4. Test: `opencode/test-endpoint.ps1`. Până la GPU răspunde „No inference backend connected yet”.

Configurația: provider OpenAI-compatibil, model `vellur/vellur-coder` (128k context, 32k ieșire, tool calling,
raționament), permisiuni prudente (editări și comenzi cu confirmare). **Nu a fost testată cu un model real**: abia după
activarea GPU-ului putem spune că merge.

Agenții de cod lucrează pe PC sau într-un mediu de dezvoltare izolat, cu acces la depozitele alese explicit
(token GitHub limitat la acele depozite). **Niciodată** pe VPS-ul de producție și niciodată cu cheile lui.

## Modele

Clienții văd doar nume publice (`vellur-coder`). Ce model și ce GPU stau în spate se schimbă în
`litellm/models.yaml` + `.env`, apoi `sudo vac restart gateway`. OpenCode nu se reconfigurează.
Detalii, recomandarea pentru RTX 5090 și costuri: [`docs/GPU-AND-MODELS.md`](docs/GPU-AND-MODELS.md).

## Pornire, oprire, actualizare, restaurare

| Ce | Comandă |
|---|---|
| oprire / pornire | `sudo vac stop` / `sudo vac start` |
| actualizare | schimbi versiunile în `.env` → `sudo vac update` |
| backup | `sudo vac backup` (setări + secrete + date Open WebUI) |
| restaurare | `sudo vac restore /var/backups/vellur-ai-core/<fișier>` |
| scoatere de pe internet (rollback) | `sudo vac unexpose` — readuce Caddyfile-ul exact cum era |
| dezinstalare completă | `sudo vac unexpose && cd /opt/vellur-ai-core && sudo docker compose down` (datele rămân în volum) |

## Securitate

- HTTPS prin Caddy-ul existent; site-urile existente nu sunt atinse (o singură linie `import`, validare înainte de
  reîncărcare, restaurare automată la orice eroare).
- `/v1` acceptă doar endpoint-uri de inferență și doar cu o cheie client; cheia master a gateway-ului nu e acceptată
  din internet și nu părăsește serverul. Căile de administrare ale LiteLLM nu sunt publice.
- Cheile nu apar în jurnale (Authorization e mascat de Caddy, X-Api-Key este șters).
- Secretele stau doar pe VPS (`.env`, `secrets/`), niciodată în git (`.gitignore`).
- GPU-ul nu primește nicio cheie a VPS-ului, a GitHub-ului sau a producției.
- Fără porturi noi deschise în firewall; totul trece prin 443, deja deschis pentru Caddy.

## Faza 2 (propunere)

1. Activarea GPU (după aprobare și răspunsurile HyperAI din `docs/GPU-AND-MODELS.md`); alegerea build-ului modelului;
   evaluare pe sarcini VELLUR reale.
2. Mediu izolat pentru agenți de cod (devcontainer sau VM separată), token GitHub fin pe depozite.
3. Automatizare start/stop GPU din OpenCode/Claude Code prin MCP-ul oficial HyperAI.
4. Memorie de proiect partajată (ușoară: fișiere de context versionate + un server MCP), doar dacă aduce valoare.
5. Monitorizare ușoară: `vac verify` programat, cu alertă pe email.
6. Dacă vor fi mai mulți utilizatori: chei cu bugete în LiteLLM (cere o bază de date, deci mai multă memorie).
