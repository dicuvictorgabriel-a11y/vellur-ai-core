import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { Activity, Add, Apps, ArrowUp, Attachment, Chat, Checkmark, Close, Folder, Launch, StopFilled } from "@carbon/icons-react";
import { useAuth } from "../auth";
import { BrandMark } from "../components/AppShell";
import { Markdown } from "../components/Markdown";
import { navigate, useHashRoute } from "../router";
import "../styles/convergence.css";

type Project = { id: number; name: string; created: number };
type Approval = { id: string; display_name: string; arguments: string };
type Run = { id: string; project: number; request: string; state: string; created: number; version: string;
  result: { text?: string; approvals?: Approval[]; preview_url?: string; artifacts?: {name:string;url:string}[] } };
type FileRef = { id:string; project:number; name:string; path:string; bytes:number };
type Snapshot = { projects:Project[]; runs:Run[]; attachments:FileRef[]; agent_id:string };
type SchemaField = { type:string; title?:string; enum?:string[]; default?:unknown };
type Service = { service_id:string; title:string; description:string; input_schema:{ properties:Record<string,SchemaField>; required?:string[] } };
type Event = { id:number; kind:string; created:number; data: { action?:string; path?:string; text?:string; error?:string } };

const base="/autopilot/api/convergence/";
async function request<T>(path:string, body?:unknown):Promise<T> {
  const response=await fetch(base+path,{method:body===undefined?"GET":"POST",credentials:"same-origin",
    headers:{"Content-Type":"application/json","X-Vellur-Request":"1","Idempotency-Key":crypto.randomUUID()},
    body:body===undefined?undefined:JSON.stringify(body)});
  if(!response.ok){const data=await response.json().catch(()=>({}));throw Error(typeof data.detail==="string"?data.detail:`Cererea nu a reușit (${response.status}).`);}
  return response.json();
}
const labels:Record<string,string>={running:"În lucru",waiting_approval:"Așteaptă aprobarea",unverified:"Agentul a terminat · de verificat",
  verifying:"Verificare independentă",succeeded:"Finalizat",failed:"Necesită atenție",cancelled:"Anulat",interrupted:"Întrerupt"};
const active=(r:Run)=>["running","waiting_approval","verifying"].includes(r.state);
const date=(ts:number)=>new Date(ts*1000).toLocaleString("ro-RO",{day:"numeric",month:"short",hour:"2-digit",minute:"2-digit"});

export function ConvergenceStudio(){
  const {logout}=useAuth();const route=useHashRoute();
  const tab=["chat","projects","services","activity"].includes(route.name)?route.name:"chat";
  const [snapshot,setSnapshot]=useState<Snapshot>({projects:[],runs:[],attachments:[],agent_id:""});
  const [project,setProject]=useState<number>(0);const [selected,setSelected]=useState("");
  const [message,setMessage]=useState("");const [revision,setRevision]=useState("");const [error,setError]=useState("");
  const [busy,setBusy]=useState(false);const [newName,setNewName]=useState("");const [creating,setCreating]=useState(false);
  const [services,setServices]=useState<Service[]>([]);const [service,setService]=useState<Service|null>(null);
  const [inputs,setInputs]=useState<Record<string,unknown>>({});const [events,setEvents]=useState<Event[]>([]);
  const [files,setFiles]=useState<string[]>([]);const [preview,setPreview]=useState("");
  const fileInput=useRef<HTMLInputElement>(null);const cursor=useRef(0);const lastState=useRef("");
  const reload=useCallback(async()=>{
    const data=await request<Snapshot>("state");setSnapshot(data);
    setProject(p=>data.projects.some(v=>v.id===p)?p:data.projects[0]?.id||0);
  },[]);
  useEffect(()=>{void reload().catch(e=>setError(e.message));void request<{services:Service[]}>("services").then(d=>setServices(d.services)).catch(e=>setError(e.message));},[reload]);
  useEffect(()=>{
    let timer:ReturnType<typeof setTimeout>;let stopped=false;
    async function poll(){
      if(!document.hidden){try{await reload();}catch(e){if(!stopped)setError((e as Error).message);}}
      if(!stopped)timer=setTimeout(poll,snapshot.runs.some(active)?2000:15000);
    }
    timer=setTimeout(poll,snapshot.runs.some(active)?2000:15000);
    return()=>{stopped=true;clearTimeout(timer);};
  },[reload,snapshot.runs]);
  const runs=snapshot.runs.filter(r=>r.project===project);
  const run=runs.find(r=>r.id===selected)||runs[0];
  useEffect(()=>{cursor.current=0;setEvents([]);setFiles([]);setPreview("");lastState.current="";},[run?.id]);
  useEffect(()=>{
    if(!run)return;
    let stopped=false;let timer:ReturnType<typeof setTimeout>;
    async function poll(){
      if(!document.hidden){try{
        const data=await request<{events:Event[]}>(`runs/${run.id}/events?after=${cursor.current}`);
        if(!stopped&&data.events.length){cursor.current=data.events[data.events.length-1].id;setEvents(old=>[...old,...data.events].slice(-120));}
      }catch{/* main state exposes connection errors */}}
      if(!stopped)timer=setTimeout(poll,active(run)?2000:15000);
    }
    void poll();return()=>{stopped=true;clearTimeout(timer);};
  },[run?.id,run?.state]);
  const doAction=async(action:()=>Promise<unknown>)=>{setBusy(true);setError("");try{await action();await reload();}catch(e){setError((e as Error).message);}finally{setBusy(false);}};
  async function createProject(e:FormEvent){e.preventDefault();await doAction(async()=>{const p=await request<Project>("projects",{name:newName});setProject(p.id);setCreating(false);setNewName("");navigate("chat");});}
  async function submit(e:FormEvent){e.preventDefault();if(!message.trim()||!project)return;await doAction(async()=>{
    const r=await request<Run>("runs",{project,message:message.trim(),...(revision?{revision_of:revision}:{})});setSelected(r.id);setMessage("");setRevision("");});}
  async function upload(file:File){await doAction(async()=>{
    const response=await fetch(base+`projects/${project}/attachments`,{method:"POST",credentials:"same-origin",
      headers:{"X-Vellur-Request":"1","X-File-Name":encodeURIComponent(file.name)},body:file});
    if(!response.ok){const data=await response.json();throw Error(data.detail||"Fișierul nu a putut fi încărcat.");}
  });}
  async function openFiles(){await doAction(async()=>{const d=await request<{files:string[]}>(`projects/${project}/files`);setFiles(d.files);});}
  function chooseProject(id:number){setProject(id);setSelected("");setRevision("");setService(null);}
  const projectName=snapshot.projects.find(p=>p.id===project)?.name;
  const nav=[{id:"chat",name:"Chat",icon:<Chat/>},{id:"projects",name:"Projects",icon:<Folder/>},
    {id:"services",name:"Services",icon:<Apps/>},{id:"activity",name:"Activity",icon:<Activity/>}];
  return <div className="cv-shell">
    <aside className="cv-rail" aria-label="Navigare principală"><a className="cv-wordmark" href="#/chat"><BrandMark/><strong>NOVA</strong></a>
      <nav>{nav.map(n=><button key={n.id} aria-current={tab===n.id?"page":undefined} onClick={()=>navigate(n.id)}>{n.icon}<span>{n.name}</span></button>)}</nav>
      <a className="cv-studio-link" href="https://n8n.vellurdigital.com" target="_blank" rel="noreferrer"><Launch/>Agent Studio</a>
    </aside>
    <div className="cv-main"><header className="cv-header"><div className="cv-mobile-brand"><BrandMark/><strong>NOVA</strong></div>
      <div className="cv-breadcrumb">Workspace <span>/</span> {projectName||"Bine ai venit"}</div>
      <span className="cv-lab">Experimental</span><button className="cv-account" onClick={()=>void logout()}>Ieșire</button></header>
      {error?<div className="cv-error" role="alert">{error}<button aria-label="Închide eroarea" onClick={()=>setError("")}><Close/></button></div>:null}
      <main id="main-content" className={`cv-content cv-content-${tab}`}>
        {tab==="projects"?<><div className="cv-page-title"><div><span className="cv-eyebrow">Spațiul tău de lucru</span><h1>Projects</h1><p>Idei, conversații și rezultate care rămân împreună.</p></div><button className="n-btn is-primary" onClick={()=>setCreating(true)}><Add/>Proiect nou</button></div>
          <div className="cv-project-grid">{snapshot.projects.map(p=><button className="cv-project" key={p.id} onClick={()=>{chooseProject(p.id);navigate("chat");}}><Folder/><h2>{p.name}</h2><p>{snapshot.runs.filter(r=>r.project===p.id).length} execuții · {date(p.created)}</p><span>Deschide proiectul ↗</span></button>)}</div>
          {!snapshot.projects.length?<div className="cv-empty"><Folder/><h2>Un loc pentru următoarea idee.</h2><p>Creează primul proiect. Repository-ul poate fi adăugat când ai nevoie.</p></div>:null}
        </>:null}
        {tab==="chat"?<div className="cv-workspace"><section className="cv-conversation" aria-label="Conversație">
          <div className="cv-chat-top"><select aria-label="Proiect activ" value={project||""} onChange={e=>chooseProject(Number(e.target.value))}><option value="" disabled>Alege un proiect</option>{snapshot.projects.map(p=><option key={p.id} value={p.id}>{p.name}</option>)}</select><button className="cv-icon" aria-label="Proiect nou" onClick={()=>setCreating(true)}><Add/></button>
            {runs.length?<select aria-label="Conversație" value={run?.id||""} onChange={e=>setSelected(e.target.value)}>{runs.map(r=><option key={r.id} value={r.id}>{r.request.slice(0,55)}</option>)}</select>:null}</div>
          {!run?<div className="cv-welcome"><span className="cv-orbit"><BrandMark/></span><span className="cv-eyebrow">Ideea ta. Un pas mai departe.</span><h1>Ce construim<br/>împreună?</h1><p>Descrie rezultatul dorit. NOVA păstrează contextul proiectului și îți arată ce se întâmplă.</p>{!project?<button className="n-btn is-primary" onClick={()=>setCreating(true)}>Creează un proiect</button>:null}</div>:
            <div className="cv-thread"><div className="cv-user-message"><span>Tu · {date(run.created)}</span><p>{run.request}</p></div>
              <div className="cv-agent-message"><div className="cv-message-label"><BrandMark/><strong>NOVA</strong><span className={`cv-state cv-state-${run.state}`}>{labels[run.state]||run.state}</span></div>
                {run.result.text?<Markdown text={run.result.text}/>:<p className="cv-muted">{run.state==="waiting_approval"?"Am nevoie de aprobarea ta pentru următorul pas.":"Cererea este în lucru. Operațiile și rezultatele apar aici."}</p>}
                {(run.state==="waiting_approval"?run.result.approvals||[]:[]).map(a=><div key={a.id} className="cv-approval"><span className="cv-eyebrow">Decizia ta</span><h3>{a.display_name}</h3><details><summary>Vezi operația exactă</summary><pre>{a.arguments}</pre></details><div className="cv-actions"><button className="n-btn is-primary" disabled={busy} onClick={()=>void doAction(()=>request(`runs/${run.id}/approval`,{id:a.id,approved:true}))}><Checkmark/>Aprobă această operație</button><button className="n-btn" disabled={busy} onClick={()=>void doAction(()=>request(`runs/${run.id}/approval`,{id:a.id,approved:false}))}>Refuză</button></div></div>)}
                {!active(run)?<div className="cv-actions"><button className="n-btn" onClick={()=>{setRevision(run.id);setMessage("");}}>Continuă / cere o revizie</button><button className="n-btn" disabled={busy} onClick={()=>void doAction(()=>request(`runs/${run.id}/verify`,{}))}>Verifică independent</button>{run.result.preview_url?<a className="n-btn" href={run.result.preview_url} target="_blank" rel="noreferrer"><Launch/>Deschide preview-ul verificat</a>:null}</div>:<button className="n-btn" disabled={busy} onClick={()=>void doAction(()=>request(`runs/${run.id}/cancel`,{}))}><StopFilled/>Oprește execuția</button>}
              </div>
              {events.length?<details className="cv-progress" open={active(run)}><summary>Progres · {events.length} evenimente recente</summary><ol>{events.slice(-80).map(ev=><li key={ev.id}><span>{date(ev.created)}</span><strong>{ev.data.action||({admitted:"Cerere primită",approval_requested:"Aprobare necesară",approval_decision:"Decizie înregistrată",agent_finished:"Agentul a răspuns",cancelled:"Execuție oprită",failed:"Execuție întreruptă",service_completed:"Serviciu finalizat"}[ev.kind]||ev.kind)}</strong>{ev.data.path?<code>{ev.data.path}</code>:null}</li>)}</ol></details>:null}
            </div>}
          <form className="cv-composer" onSubmit={submit}>{revision?<div className="cv-revision">Revizie a conversației selectate<button type="button" aria-label="Anulează revizia" onClick={()=>setRevision("")}><Close/></button></div>:null}
            <textarea id="nova-chat-input" aria-label="Mesaj către NOVA" placeholder="Spune-mi ce vrei să realizezi…" value={message} onChange={e=>setMessage(e.target.value)} rows={3} disabled={!project}/>
            <div className="cv-composer-actions"><input type="file" hidden ref={fileInput} onChange={e=>{const f=e.target.files?.[0];if(f)void upload(f);e.target.value="";}}/><button type="button" className="cv-icon" aria-label="Atașează un fișier" disabled={!project||busy} onClick={()=>fileInput.current?.click()}><Attachment/></button><span>Un singur agent. Contextul proiectului tău.</span><button className="cv-send" aria-label="Trimite mesajul" disabled={!message.trim()||!project||busy||snapshot.runs.some(active)}><ArrowUp/></button></div>
          </form>
        </section><aside className="cv-project-panel"><span className="cv-eyebrow">În proiect</span><h2>{projectName||"Workspace"}</h2><p>Fișierele și rezultatele rămân disponibile între conversații.</p>
          <button className="n-btn" disabled={!project||busy} onClick={()=>void openFiles()}><Folder/>Fișiere și artefacte</button>
          {snapshot.attachments.filter(f=>f.project===project).map(f=><a className="cv-file" key={f.id} href={base+`files/${project}/`+f.path} target="_blank" rel="noreferrer"><Attachment/>{f.name}<small>{Math.ceil(f.bytes/1024)} KB</small></a>)}
          {files.map(f=><div className="cv-file" key={f}><a href={base+`files/${project}/`+f} target="_blank" rel="noreferrer">{f}</a>{f.endsWith(".html")?<button className="cv-icon" aria-label={`Previzualizează ${f}`} onClick={()=>setPreview(base+`files/${project}/`+f)}><Launch/></button>:null}</div>)}
          {preview?<><div className="cv-preview-label">Preview live · codul proiectului<button className="cv-icon" aria-label="Închide preview" onClick={()=>setPreview("")}><Close/></button></div><iframe title="Preview live al proiectului" src={preview} sandbox="allow-scripts allow-pointer-lock" referrerPolicy="no-referrer"/></>:null}
          <div className="cv-note">Configurația agentului se editează în <a href="https://n8n.vellurdigital.com" target="_blank" rel="noreferrer">n8n Agent Studio ↗</a>.</div>
        </aside></div>:null}
        {tab==="services"?<><div className="cv-page-title"><div><span className="cv-eyebrow">Automatizări aprobate</span><h1>Services</h1><p>Serviciile publicate în n8n, pregătite pentru workspace-ul tău.</p></div><button className="n-btn" onClick={()=>void request<{services:Service[]}>("services?refresh=1").then(d=>setServices(d.services)).catch(e=>setError(e.message))}>Actualizează catalogul</button></div>
          <div className="cv-project-grid">{services.map(s=><button key={s.service_id} className="cv-project" onClick={()=>{setService(s);setInputs({});}}><Apps/><h2>{s.title}</h2><p>{s.description}</p><span>Deschide serviciul ↗</span></button>)}</div>
          {!services.length?<div className="cv-empty"><Apps/><h2>Catalogul este pregătit.</h2><p>Serviciile aprobate în n8n apar aici fără o nouă versiune NOVA.</p></div>:null}
          {service?<form className="cv-service-form" onSubmit={e=>{e.preventDefault();void doAction(async()=>{const r=await request<Run>(`services/${service.service_id}/run`,{project,inputs});setSelected(r.id);setService(null);navigate("activity");});}}><h2>{service.title}</h2><p>{service.description}</p><label>Proiect<select value={project} onChange={e=>setProject(Number(e.target.value))}>{snapshot.projects.map(p=><option key={p.id} value={p.id}>{p.name}</option>)}</select></label>
            {Object.entries(service.input_schema.properties).map(([name,spec])=><label key={name}>{spec.title||name}{spec.enum?<select required={service.input_schema.required?.includes(name)} value={String(inputs[name]||"")} onChange={e=>setInputs(v=>({...v,[name]:e.target.value}))}><option value="">Alege…</option>{spec.enum.map(v=><option key={v}>{v}</option>)}</select>:spec.type==="boolean"?<input type="checkbox" checked={!!inputs[name]} onChange={e=>setInputs(v=>({...v,[name]:e.target.checked}))}/>:<input required={service.input_schema.required?.includes(name)} type={["number","integer"].includes(spec.type)?"number":"text"} value={String(inputs[name]??"")} onChange={e=>setInputs(v=>({...v,[name]:["number","integer"].includes(spec.type)?Number(e.target.value):e.target.value}))}/>}</label>)}
            <div className="cv-actions"><button className="n-btn is-primary" disabled={busy||!project}>Pornește serviciul</button><button type="button" className="n-btn" onClick={()=>setService(null)}>Închide</button></div></form>:null}
        </>:null}
        {tab==="activity"?<><div className="cv-page-title"><div><span className="cv-eyebrow">Ce se întâmplă</span><h1>Activity</h1><p>Progres, aprobări și rezultate, în același loc.</p></div></div><div className="cv-activity-list">{snapshot.runs.map(r=><button key={r.id} onClick={()=>{chooseProject(r.project);setSelected(r.id);navigate("chat");}}><span className={`cv-state cv-state-${r.state}`}>{labels[r.state]||r.state}</span><h2>{r.request.slice(0,130)}</h2><p>{snapshot.projects.find(p=>p.id===r.project)?.name} · {date(r.created)}</p></button>)}</div>{!snapshot.runs.length?<div className="cv-empty"><Activity/><h2>Totul începe cu o idee.</h2><p>Prima cerere va apărea aici, cu progresul ei real.</p></div>:null}</>:null}
      </main>
    </div>
    <nav className="cv-mobile-nav" aria-label="Navigare mobilă">{nav.map(n=><button key={n.id} aria-current={tab===n.id?"page":undefined} onClick={()=>navigate(n.id)}>{n.icon}<span>{n.name}</span></button>)}</nav>
    {creating?<div className="cv-dialog-backdrop"><form className="cv-dialog" role="dialog" aria-modal="true" aria-labelledby="cv-project-title" onSubmit={createProject}><span className="cv-eyebrow">Un nou început</span><h2 id="cv-project-title">Creează un proiect</h2><label>Numele proiectului<input autoFocus required maxLength={120} value={newName} onChange={e=>setNewName(e.target.value)} placeholder="De exemplu, Jocul meu"/></label><div className="cv-actions"><button className="n-btn is-primary" disabled={busy}>Creează proiectul</button><button type="button" className="n-btn" onClick={()=>setCreating(false)}>Anulează</button></div></form></div>:null}
  </div>;
}
