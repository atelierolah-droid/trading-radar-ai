"use strict";
const el=id=>document.getElementById(id);
const money=n=>new Intl.NumberFormat("en-US",{style:"currency",currency:"USD"}).format(n);
function replay(rows,seed){
 let state=seed>>>0,cash=10000,qty=0,peak=10000,dd=0,pending=2,halted=false;
 const trades=[],curve=[],dates=[],fee=.001,slippage=.001;
 function draw(){state=(Math.imul(state,1664525)+1013904223)>>>0;return Math.floor(state/4294967296*3);}
 for(const row of rows){
  const p=row.close,t=row.time;
  if(pending===0&&!qty&&!halted){const price=p*(1+slippage);qty=cash*.2/(price*(1+fee));cash-=qty*price*(1+fee);trades.push([t,"BUY",price,qty]);}
  else if((pending===1||halted)&&qty){const price=p*(1-slippage);cash+=qty*price*(1-fee);trades.push([t,"SELL",price,qty]);qty=0;}
  const equity=cash+qty*p*(1-slippage)*(1-fee);peak=Math.max(peak,equity);dd=Math.max(dd,1-equity/peak);if(dd>=.1)halted=true;
  dates.push(t);curve.push(equity);pending=draw();
 }
 return {trades,curve,dates,dd,equity:curve.at(-1),halted};
}
let chart,rows=[];
function run(){
 const seed=Number(el("seed").value);
 if(!Number.isInteger(seed)||seed<0||seed>4294967295||rows.length<2){el("status").textContent="Valid seed and market observations required.";return;}
 const r=replay(rows,seed);el("equity").textContent=money(r.equity);el("ret").textContent=((r.equity/10000-1)*100).toFixed(2)+"%";el("dd").textContent=(r.dd*100).toFixed(2)+"%";el("orders").textContent=r.trades.length;
 el("status").textContent=rows.length+" historical observations · seed "+seed+(r.halted?" · 10% drawdown halt triggered":"");
 el("trades").replaceChildren();for(const [t,side,p,q] of r.trades){const tr=document.createElement("tr");for(const v of [t,side,money(p),q.toFixed(5)]){const td=document.createElement("td");td.textContent=v;tr.append(td);}el("trades").append(tr);}
 if(chart)chart.destroy();if(window.Chart)chart=new Chart(el("chart"),{type:"line",data:{labels:r.dates,datasets:[{label:"Random equity USD",data:r.curve,borderColor:"#d9b35d",pointRadius:0}]},options:{responsive:true,maintainAspectRatio:false}});
}
el("run").onclick=run;el("new").onclick=()=>{el("seed").value=crypto.getRandomValues(new Uint32Array(1))[0];run();};
(async()=>{try{const res=await fetch("dashboard.json",{cache:"no-store"});if(!res.ok)throw Error();const data=await res.json();const unique=new Map();for(const r of data.year||[]){const t=Date.parse(r.time);if(Number.isFinite(t)&&typeof r.close==="number"&&Number.isFinite(r.close)&&r.close>0)unique.set(t,r);}rows=[...unique.entries()].sort((a,b)=>a[0]-b[0]).map(x=>x[1]);run();}catch(e){el("status").textContent="Historical data unavailable; no synthetic prices used.";}})();
