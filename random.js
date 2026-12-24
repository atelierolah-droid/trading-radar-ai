"use strict";
const byId=id=>document.getElementById(id);
const money=n=>new Intl.NumberFormat("ro-RO",{style:"currency",currency:"EUR"}).format(n);
let chart;
async function refresh(){
  try{
    const response=await fetch(location.hostname==='atelierolah-droid.github.io'?'https://raw.githubusercontent.com/atelierolah-droid/trading-radar-ai/shadow-v091/prospective_report.json':'prospective_report.json',{cache:"no-store"});
    if(!response.ok)throw Error();
    const data=await response.json(), s=data.random_control;
    if(data.random_error)throw Error();
    if(!s){byId("status").textContent="Se așteaptă prima rulare automată.";return;}
    const j=s.journal, fills=s.orders.filter(o=>o.status==="filled");
    const m=s.global_mark;
    byId("status").textContent=fills.length+" intrări executate · "+(m?.halted?"Oprit la limita de risc":s.global_block?"Intrări blocate":"Simulare virtuală");
    if(m){
      byId("total").textContent=money(m.equity_eur);
      byId("net").textContent=money(m.equity_eur-10000);
      byId("date").textContent=new Date(m.time).toLocaleString("ro-RO");
    }
    const pairs=j.filter(e=>e.event==="comparison");
    byId("info").textContent=pairs.length<2?"Graficul apare după două evaluări comune.":pairs.length+" evaluări simultane · randament net în %";
    if(chart)chart.destroy();
    if(pairs.length>=2 && window.Chart)chart=new Chart(byId("chart"),{type:"line",data:{
      labels:pairs.map(e=>new Date(e.time).toLocaleString("ro-RO")),datasets:["ai","random"].map((k,i)=>({
        label:i?"Random %":"AI %",borderColor:i?"#e1ba67":"#6dafff",
        data:pairs.map(e=>100*(e[k]/pairs[0][k]-1)),pointRadius:2
      }))},options:{responsive:true,maintainAspectRatio:false,scales:{x:{ticks:{maxTicksLimit:5}}}}});
    const body=byId("events");body.replaceChildren();
    function row(t,b,a,label,p){
      const tr=document.createElement("tr");
      for(const value of [t.slice(0,16).replace("T"," "),b,a,label,p?money(p):"—"]){
        const td=document.createElement("td");td.textContent=value;tr.append(td);
      }
      body.prepend(tr);
    }
    for(const e of j){
      if(e.event==="draw")row(e.time,e.book,e.asset,"Decizie "+e.side);
      if(e.event==="paper_fill"){const o=fills.find(x=>x.id===e.id);row(e.bar_time,o.book,o.asset,"Cumpărare",o.price);}
      if(e.event==="paper_exit")row(e.bar_time,e.book,e.asset,"Vânzare",e.price);
      for(const x of e.exits||[])row(e.time,e.book,x.asset,x.reason,x.price);
    }
  }catch{byId("status").textContent="Actualizare indisponibilă. Datele afișate pot fi vechi.";}
}
refresh();setInterval(refresh,60000);
