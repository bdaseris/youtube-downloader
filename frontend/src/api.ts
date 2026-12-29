export type Job={id:string;url:string;format:string;quality:number;status:'queued'|'running'|'done'|'error';progress:number;message:string;filename:string|null;created_at:string};
export type Input={url:string;format:string;quality:number;authorized:boolean};
async function request<T>(path:string,options?:RequestInit):Promise<T>{const r=await fetch(path,options);if(!r.ok){const e=await r.json().catch(()=>({}));throw new Error(typeof e.detail==='string'?e.detail:'Solicitação inválida ou API indisponível');}return r.json();}
export const list=(page:number)=>request<Job[]>(`/api/jobs?limit=25&offset=${page*25}`);
export const create=(data:Input)=>request('/api/jobs',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)});
export const retry=(id:string)=>request(`/api/jobs/${id}/retry`,{method:'POST'});
