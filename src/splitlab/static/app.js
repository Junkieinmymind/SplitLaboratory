const rubles=(value)=>new Intl.NumberFormat("ru-RU",{maximumFractionDigits:0}).format(value)+" ₽";
const byId=(id)=>document.getElementById(id);
function node(tag,className,text){const el=document.createElement(tag);if(className)el.className=className;if(text!==undefined)el.textContent=text;return el;}

async function loadProducts(){
 const container=byId("products");
 try{
  const response=await fetch("/api/products");if(!response.ok)throw new Error("Не удалось загрузить каталог");
  const products=await response.json();container.replaceChildren();const icons=["🎧","⌨️","🖥️","📚","🎒"];
  products.forEach((product,index)=>{
   const card=node("article","product-card");card.append(node("div","product-icon",icons[index%icons.length]));
   card.append(node("div","product-category",product.category));card.append(node("h3","product-name",product.name));
   const bottom=node("div","product-bottom");bottom.append(node("span","product-price",rubles(product.price)));
   const button=node("button","pick-button","Выбрать");button.type="button";
   button.addEventListener("click",()=>{byId("requested-amount").value=product.price;byId("simulation-amount").value=product.price;byId("calculator").scrollIntoView({behavior:"smooth"});});
   bottom.append(button);card.append(bottom);container.append(card);
  });
 }catch(error){container.replaceChildren(node("p","loading-card",error.message));}
}
function renderAssessment(payload){
 const card=byId("assessment-result");card.replaceChildren();const d=payload.decision;
 const top=node("div","result-top");top.append(node("span","status-pill"+(d.approved?"":" declined"),d.approved?"Покупка проходит":"Лимита недостаточно"));
 top.append(node("span","result-meta","Учебная модель"));card.append(top);
 const amount=node("div","limit-number");amount.style.marginTop="18px";amount.textContent=rubles(d.approved_limit);card.append(amount);
 card.append(node("div","result-meta","Рассчитанный лимит"));
 [["Свободный доход",rubles(d.disposable_income)],["Базовый лимит",rubles(d.baseline_limit)],["Коэффициент истории",d.history_multiplier],["Запрошенная сумма",rubles(d.requested_amount)]].forEach(([label,value])=>{
  const row=node("div","metric-row");row.append(node("span","",label));row.append(node("b","",value));card.append(row);
 });
 card.append(node("p","explanation",payload.explanation));card.append(node("div","result-meta","Источник объяснения: "+payload.explanation_mode));
}
byId("assessment-form").addEventListener("submit",async(event)=>{
 event.preventDefault();const form=new FormData(event.currentTarget);
 const payload={income:Number(form.get("income")),monthly_expenses:Number(form.get("monthly_expenses")),existing_obligations:Number(form.get("existing_obligations")),history:form.get("history"),requested_amount:Number(form.get("requested_amount"))};
 const button=event.currentTarget.querySelector("button");button.disabled=true;button.textContent="Считаем…";
 try{
  const response=await fetch("/api/assess",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(payload)});
  const data=await response.json();if(!response.ok)throw new Error(data.detail?.[0]?.msg||"Проверь введённые данные");renderAssessment(data);
 }catch(error){byId("assessment-result").replaceChildren(node("p","explanation",error.message));}
 finally{button.disabled=false;button.innerHTML='Рассчитать учебный лимит <span>→</span>';}
});
byId("simulation-form").addEventListener("submit",async(event)=>{
 event.preventDefault();const form=new FormData(event.currentTarget);
 const payload={purchase_amount:Number(form.get("purchase_amount")),first_payment_date:form.get("first_payment_date"),late_days:form.getAll("late_days").map(Number)};
 const button=event.currentTarget.querySelector("button");button.disabled=true;button.textContent="Строим график…";
 try{
  const response=await fetch("/api/simulate",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(payload)});
  const data=await response.json();if(!response.ok)throw new Error(data.detail?.[0]?.msg||"Проверь введённые данные");
  const card=byId("simulation-result");card.replaceChildren();const summary=node("div","schedule-summary");
  [["on_time_count","Вовремя"],["late_count","С задержкой"]].forEach(([key,label])=>{const item=node("div");item.append(node("strong","",data[key]));item.append(node("span","",label));summary.append(item);});card.append(summary);
  const list=node("div","schedule-list");data.installments.forEach((item)=>{
   const row=node("div","schedule-row"+(item.status==="late"?" late":""));row.append(node("span","week-number",String(item.number)));
   const details=node("div");details.append(node("b","","Неделя "+item.number));details.append(node("small","","Срок: "+item.due_date+(item.delay_days?" · задержка "+item.delay_days+" дн.":" · вовремя")));
   row.append(details);row.append(node("strong","",rubles(item.amount)));list.append(row);
  });card.append(list);card.append(node("p","micro-note",data.disclaimer));
 }catch(error){byId("simulation-result").replaceChildren(node("p","explanation",error.message));}
 finally{button.disabled=false;button.innerHTML='Построить график <span>→</span>';}
});
const dateInput=document.querySelector('input[name="first_payment_date"]');
if(dateInput){const today=new Date();dateInput.value=new Date(today.getTime()-today.getTimezoneOffset()*60000).toISOString().slice(0,10);}
loadProducts();
