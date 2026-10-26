const colunas = ["a_fazer", "andamento", "concluido"];
let tarefas = [], arrastandoId = null, reconhecimento;
const $ = (s) => document.querySelector(s);
const status = (texto, erro=false) => { $("#status").textContent = texto; $("#status").style.color = erro ? "#b91c1c" : "#475569"; };

async function api(url, opcoes={}) {
  const resposta = await fetch(url, {headers:{"Content-Type":"application/json"}, ...opcoes});
  if (!resposta.ok) throw new Error((await resposta.json().catch(()=>({detail:"Erro"}))).detail || "Erro na operação");
  return resposta.status === 204 ? null : resposta.json();
}
async function carregar() { tarefas = await api("/api/tarefas"); renderizar(); }
function renderizar() {
  colunas.forEach(c => { $("#"+c).innerHTML=""; $("#contador-"+c).textContent = tarefas.filter(t=>t.coluna===c).length; });
  const modelo = $("#modelo-cartao");
  tarefas.forEach(t => {
    const el = modelo.content.firstElementChild.cloneNode(true);
    el.dataset.id=t.id; el.querySelector(".titulo").textContent=t.titulo;
    const i=colunas.indexOf(t.coluna);
    el.querySelector(".anterior").disabled=i===0; el.querySelector(".proxima").disabled=i===2;
    el.querySelector(".anterior").onclick=()=>mover(t.id,colunas[i-1]);
    el.querySelector(".proxima").onclick=()=>mover(t.id,colunas[i+1]);
    el.querySelector(".excluir").onclick=()=>excluir(t.id);
    el.addEventListener("dragstart",()=>{arrastandoId=t.id;el.classList.add("arrastando")});
    el.addEventListener("dragend",()=>el.classList.remove("arrastando"));
    $("#"+t.coluna).appendChild(el);
  });
}
async function criar(titulo) { await api("/api/tarefas",{method:"POST",body:JSON.stringify({titulo})}); status(`Tarefa “${titulo}” adicionada em A fazer.`); }
async function mover(id,coluna) { if(!coluna)return; await api(`/api/tarefas/${id}`,{method:"PATCH",body:JSON.stringify({coluna})}); }
async function excluir(id) { const t=tarefas.find(x=>x.id===id); if(confirm(`Excluir “${t.titulo}”?`)){await api(`/api/tarefas/${id}`,{method:"DELETE"});} }

$("#form-tarefa").onsubmit=async e=>{e.preventDefault();const input=$("#nova-tarefa");try{await criar(input.value.trim());input.value=""}catch(e){status(e.message,true)}};
document.querySelectorAll(".cartoes").forEach(area=>{area.ondragover=e=>e.preventDefault();area.ondrop=async e=>{e.preventDefault();try{await mover(arrastandoId,area.dataset.coluna)}catch(e){status(e.message,true)}}});

function normalizar(s){return s.toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g,"").replace(/\s+/g," ").trim();}
function encontrar(nome){const n=normalizar(nome);return tarefas.find(t=>normalizar(t.titulo)===n)||tarefas.find(t=>normalizar(t.titulo).includes(n));}
async function interpretar(fala){
  const c=normalizar(fala); status(`Comando ouvido: “${fala}”`);
  let m=c.match(/^(adicionar|adicione|criar tarefa) (.+)$/); if(m){await criar(m[2]);return;}
  m=c.match(/^mover (.+) para (a fazer|andamento|em andamento|concluido)$/); if(m){const t=encontrar(m[1]);if(!t)throw Error("Tarefa não encontrada.");const destino={"a fazer":"a_fazer",andamento:"andamento","em andamento":"andamento",concluido:"concluido"}[m[2]];await mover(t.id,destino);return;}
  m=c.match(/^(concluir|conclua|finalizar|finalize) (.+)$/);if(m){const t=encontrar(m[2]);if(!t)throw Error("Tarefa não encontrada.");await mover(t.id,"concluido");return;}
  m=c.match(/^(remover|excluir|apagar) (.+)$/);if(m){const t=encontrar(m[2]);if(!t)throw Error("Tarefa não encontrada.");await api(`/api/tarefas/${t.id}`,{method:"DELETE"});return;}
  throw Error("Não entendi. Diga, por exemplo: adicionar estudar Python.");
}
function configurarVoz(){
  const SR=window.SpeechRecognition||window.webkitSpeechRecognition;
  if(!SR){$("#botao-voz").disabled=true;status("Reconhecimento de voz indisponível neste navegador. Use uma versão recente do Chrome ou Edge.",true);return;}
  reconhecimento=new SR();reconhecimento.lang="pt-BR";reconhecimento.interimResults=false;reconhecimento.continuous=false;
  reconhecimento.onstart=()=>{$("#botao-voz").textContent="🔴 Ouvindo...";status("Fale seu comando agora.");};
  reconhecimento.onend=()=>$("#botao-voz").textContent="🎙️ Falar comando";
  reconhecimento.onerror=e=>status(`Erro de voz: ${e.error}`,true);
  reconhecimento.onresult=async e=>{try{await interpretar(e.results[0][0].transcript)}catch(err){status(err.message,true)}};
  $("#botao-voz").onclick=()=>reconhecimento.start();
}
function conectar(){const protocolo=location.protocol==="https:"?"wss":"ws";const ws=new WebSocket(`${protocolo}://${location.host}/ws`);ws.onopen=()=>{$("#conexao").textContent="● Ao vivo";$("#conexao").style.background="#047857"};ws.onmessage=()=>carregar();ws.onclose=()=>{$("#conexao").textContent="Reconectando...";$("#conexao").style.background="#334155";setTimeout(conectar,1500)}}
carregar().catch(e=>status(e.message,true));configurarVoz();conectar();