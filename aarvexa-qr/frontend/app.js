"use strict";
const app = document.getElementById("app");
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const money = n => "₹" + Number(n || 0).toFixed(2).replace(/\.00$/, "");
const statusLabel = s => ({new:"New",accepted:"Accepted",sent_to_kitchen:"Sent to Kitchen",preparing:"Preparing",ready:"Ready",completed:"Completed",cancelled:"Cancelled"}[s] || s);
let toastTimer;
function toast(msg){ const t=document.getElementById("toast"); t.textContent=msg; t.classList.add("show"); clearTimeout(toastTimer); toastTimer=setTimeout(()=>t.classList.remove("show"),3400); }
async function api(path, opts={}){
  const res = await fetch(path, {headers:{"Content-Type":"application/json"}, credentials:"same-origin", ...opts});
  let data = {}; try{ data = await res.json(); }catch(e){}
  if(!res.ok) throw new Error(data.detail || "Something went wrong. Please try again.");
  return data;
}
function modal(html){
  const root=document.getElementById("modal-root");
  root.innerHTML=`<div class="overlay" id="ov"><div class="sheet">${html}</div></div>`;
  document.getElementById("ov").addEventListener("click",e=>{ if(e.target.id==="ov") closeModal(); });
}
function closeModal(){ document.getElementById("modal-root").innerHTML=""; }
function connectWS(params, onEvent, onState){
  let ws, closed=false, retry=1000;
  function open(){
    const proto = location.protocol==="https:"?"wss:":"ws:";
    ws = new WebSocket(`${proto}//${location.host}/ws?${params}`);
    ws.onopen=()=>{ retry=1000; onState&&onState(true); };
    ws.onmessage=e=>{ try{ onEvent(JSON.parse(e.data)); }catch(err){} };
    ws.onclose=()=>{ onState&&onState(false); if(!closed){ setTimeout(open,retry); retry=Math.min(retry*2,15000); } };
    ws.onerror=()=>{ try{ws.close();}catch(e){} };
  }
  open();
  const ping=setInterval(()=>{ if(ws&&ws.readyState===1) ws.send("ping"); },25000);
  return ()=>{ closed=true; clearInterval(ping); try{ws.close();}catch(e){} };
}
const path = location.pathname;

/* ---------------- Landing ---------------- */
function landing(){
  app.innerHTML=`<div class="landing"><div>
    <div class="brand">AARVEXA QR</div>
    <h1>Scan. Order. Relax.</h1>
    <p>Every table gets its own QR code. Guests browse the menu and order from their phone — reception and kitchen see it instantly. No app to install.</p>
    <div class="links"><a href="/setup">🏨 Setup Your Restaurant</a><a class="alt" href="/login">Staff Login</a><a class="alt" href="/reception">Reception</a><a class="alt" href="/kitchen">Kitchen</a><a class="alt" href="/admin">Admin</a></div>
    <p style="margin-top:26px;font-size:13px">Customers: please scan the QR code on your table.</p>
  </div></div>`;
}

/* ---------------- Customer menu ---------------- */
async function customerMenu(token){
  let data;
  try{ data = await api(`/api/public/menu/${encodeURIComponent(token)}`); }
  catch(e){ app.innerHTML=`<div class="wrap" style="padding-top:60px;text-align:center"><h1>⚠️</h1><h2>${esc(e.message)}</h2></div>`; return; }
  const cart = new Map(); // key itemId|customization|notes -> {item, qty, customization, notes}
  let activeCat = "all", query = "", vegOnly = false, lastOrder = null;
  const r = data.restaurant;
  function cartCount(){ return [...cart.values()].reduce((a,c)=>a+c.qty,0); }
  function cartTotal(){ return [...cart.values()].reduce((a,c)=>a+c.qty*c.item.price,0); }
  function render(){
    const items = data.items.filter(i =>
      (activeCat==="all" || i.category_id===activeCat) &&
      (!vegOnly || i.is_veg) &&
      (i.name+" "+i.description).toLowerCase().includes(query.toLowerCase()));
    const groups = data.categories.map(c=>({c, items:items.filter(i=>i.category_id===c.id)})).filter(g=>g.items.length);
    app.innerHTML=`
    <header class="hero">
      <div class="brand">AARVEXA QR</div>
      <h1>${esc(r.name)}</h1>
      <p>${esc(r.description)}</p>
      <p>${esc(r.address)} ${r.phone?"· "+esc(r.phone):""}</p>
      <span class="table-pill">🪑 Table ${esc(data.table_label)}</span>
      ${lastOrder?`<div style="margin-top:14px"><button class="btn small" id="track-btn">Track order ${esc(lastOrder.order_number)} — ${esc(statusLabel(lastOrder.status))}</button></div>`:""}
    </header>
    <main class="wrap">
      <div class="toolbar">
        <input id="search" type="search" placeholder="Search dishes…" value="${esc(query)}" aria-label="Search menu">
        <div class="chips">
          <button class="chip ${activeCat==="all"?"active":""}" data-cat="all">All</button>
          ${data.categories.map(c=>`<button class="chip ${activeCat===c.id?"active":""}" data-cat="${c.id}">${esc(c.name)}</button>`).join("")}
          <button class="chip ${vegOnly?"active":""}" id="veg-toggle">🟢 Veg only</button>
        </div>
      </div>
      ${groups.length? groups.map(g=>`<h2 class="cat-title">${esc(g.c.name)}</h2>${g.items.map(itemHtml).join("")}`).join("")
        : `<p class="muted" style="text-align:center;padding:40px">No dishes match your search.</p>`}
    </main>
    ${cartCount()?`<button class="cartbar" id="open-cart"><span>${cartCount()} item(s) added</span><span>View cart · <b>${money(cartTotal())}</b></span></button>`:""}`;
    document.getElementById("search").addEventListener("input",e=>{ query=e.target.value; const pos=e.target.selectionStart; render(); const s=document.getElementById("search"); s.focus(); s.setSelectionRange(pos,pos); });
    document.querySelectorAll("[data-cat]").forEach(b=>b.onclick=()=>{ activeCat=b.dataset.cat==="all"?"all":Number(b.dataset.cat); render(); });
    document.getElementById("veg-toggle").onclick=()=>{ vegOnly=!vegOnly; render(); };
    document.querySelectorAll("[data-add]").forEach(b=>b.onclick=()=>customize(Number(b.dataset.add)));
    const oc=document.getElementById("open-cart"); if(oc) oc.onclick=openCart;
    const tb=document.getElementById("track-btn"); if(tb) tb.onclick=track;
  }
  function itemHtml(i){
    return `<article class="item ${i.is_available?"":"unavail"}">
      ${i.image_url?`<img src="${esc(i.image_url)}" alt="${esc(i.name)}" loading="lazy">`:""}
      <div><h3><span class="veg ${i.is_veg?"":"nonveg"}"><i></i></span>${esc(i.name)}</h3>
      <p>${esc(i.description)}</p><div class="price">${money(i.price)}</div>
      ${i.is_available?"":'<div class="badge cancelled">Unavailable</div>'}</div>
      <div class="item-side">${i.is_available?`<button class="btn small" data-add="${i.id}">ADD +</button>`:""}</div>
    </article>`;
  }
  function customize(itemId){
    const item=data.items.find(i=>i.id===itemId); let qty=1;
    modal(`<h2>${esc(item.name)}</h2><p class="muted">${esc(item.description)} · ${money(item.price)}</p>
      ${item.customizations.length?`<label>Customization</label><select id="cust"><option value="">Standard</option>${item.customizations.map(c=>`<option>${esc(c)}</option>`).join("")}</select>`:""}
      <label>Special instructions</label><input id="notes" placeholder="e.g. less oil, serve hot">
      <label>Quantity</label><div class="qty"><button id="minus">−</button><b id="q">1</b><button id="plus">+</button></div>
      <div class="actions"><button class="btn" id="confirm-add">Add to cart</button><button class="btn secondary" onclick="document.getElementById('modal-root').innerHTML=''">Cancel</button></div>`);
    document.getElementById("plus").onclick=()=>{qty=Math.min(qty+1,50);document.getElementById("q").textContent=qty;};
    document.getElementById("minus").onclick=()=>{qty=Math.max(qty-1,1);document.getElementById("q").textContent=qty;};
    document.getElementById("confirm-add").onclick=()=>{
      const customization=document.getElementById("cust")?.value||"";
      const notes=document.getElementById("notes").value.trim();
      const key=`${item.id}|${customization}|${notes}`;
      const ex=cart.get(key); if(ex) ex.qty+=qty; else cart.set(key,{item,qty,customization,notes});
      closeModal(); render(); toast(`${item.name} added to cart`);
    };
  }
  function openCart(){
    const subtotal=cartTotal(), tax=subtotal*r.tax_rate/100;
    modal(`<h2>Your cart — Table ${esc(data.table_label)}</h2>
      ${[...cart.entries()].map(([key,c])=>`<div class="row"><div><b>${esc(c.item.name)}</b><div class="muted">${esc(c.customization)} ${esc(c.notes)}</div><div class="muted">${money(c.item.price)} each</div></div>
        <div class="qty"><button data-dec="${esc(key)}">−</button><b>${c.qty}</b><button data-inc="${esc(key)}">+</button></div>
        <b>${money(c.qty*c.item.price)}</b></div>`).join("")}
      <div class="row"><span>Subtotal</span><span>${money(subtotal)}</span></div>
      <div class="row"><span>Tax (${r.tax_rate}%)</span><span>${money(tax)}</span></div>
      <div class="row total-row"><span>Total</span><span>${money(subtotal+tax)}</span></div>
      <label>Your name (optional)</label><input id="cust-name" placeholder="Name">
      <label>Special instructions for the order</label><input id="order-notes" placeholder="e.g. serve everything together">
      <div class="actions"><button class="btn" id="place">Place Order · ${money(subtotal+tax)}</button>
      <button class="btn secondary" id="close-cart">Keep browsing</button></div>`);
    document.getElementById("close-cart").onclick=closeModal;
    document.querySelectorAll("[data-inc]").forEach(b=>b.onclick=()=>{cart.get(b.dataset.inc).qty++;openCart();render();});
    document.querySelectorAll("[data-dec]").forEach(b=>b.onclick=()=>{const c=cart.get(b.dataset.dec);c.qty--;if(c.qty<1)cart.delete(b.dataset.dec); if(cart.size){openCart();}else closeModal(); render();});
    document.getElementById("place").onclick=async()=>{
      const btn=document.getElementById("place"); btn.disabled=true; btn.textContent="Placing order…";
      // One idempotency key per checkout attempt: double-taps / retries cannot duplicate the order.
      if(!btn.dataset.key) btn.dataset.key = (crypto.randomUUID?crypto.randomUUID():"order-"+Date.now()+"-"+Math.random().toString(16).slice(2));
      try{
        const res=await api("/api/public/orders",{method:"POST",body:JSON.stringify({
          token, client_order_id:btn.dataset.key,
          customer_name:document.getElementById("cust-name").value,
          special_instructions:document.getElementById("order-notes").value,
          items:[...cart.values()].map(c=>({menu_item_id:c.item.id,quantity:c.qty,customization:c.customization,notes:c.notes}))
        })});
        lastOrder=res.order; cart.clear();
        modal(`<div style="text-align:center"><div style="font-size:52px">✅</div><h2>Order placed!</h2>
          <p>Order <b>${esc(lastOrder.order_number)}</b> · Table <b>${esc(data.table_label)}</b></p>
          <p class="muted">Total ${money(lastOrder.total)} · Status: ${esc(statusLabel(lastOrder.status))}</p>
          <p class="muted">Scan the same QR again anytime to order more — it will be added as a new order for your table.</p>
          <div class="actions" style="justify-content:center"><button class="btn" id="done">Done</button></div></div>`);
        document.getElementById("done").onclick=()=>{closeModal();render();};
        render();
      }catch(e){ toast(e.message); btn.disabled=false; btn.textContent="Place Order"; }
    };
  }
  async function track(){
    try{
      const res=await api(`/api/public/orders/${encodeURIComponent(lastOrder.order_number)}?token=${encodeURIComponent(token)}`);
      lastOrder=res.order;
      modal(`<h2>${esc(lastOrder.order_number)}</h2><p>Table ${esc(data.table_label)} · <span class="badge ${esc(lastOrder.status)}">${esc(statusLabel(lastOrder.status))}</span></p>
        ${lastOrder.items.map(i=>`<div class="row"><span>${i.quantity} × ${esc(i.name)}</span><span>${money(i.line_total)}</span></div>`).join("")}
        <div class="row total-row"><span>Total</span><span>${money(lastOrder.total)}</span></div>
        <div class="actions"><button class="btn secondary" id="refresh-track">Refresh status</button><button class="btn" id="close-track">Close</button></div>`);
      document.getElementById("refresh-track").onclick=track;
      document.getElementById("close-track").onclick=()=>{closeModal();render();};
    }catch(e){ toast(e.message); }
  }
  render();
  connectWS(`table_token=${encodeURIComponent(token)}`, ev=>{
    if(ev.order && lastOrder && ev.order.order_number===lastOrder.order_number){
      lastOrder=ev.order; toast(`Order update: ${statusLabel(ev.order.status)}`); render();
    }
  });
}

/* ---------------- Staff shell ---------------- */
async function requireLogin(roles){
  try{
    const {user}=await api("/api/auth/me");
    if(roles && !roles.includes(user.role)){ toast("Your account cannot open this screen."); location.href = user.role==="kitchen"?"/kitchen":user.role==="admin"?"/admin":"/reception"; return null; }
    return user;
  }catch(e){ location.href="/login?next="+encodeURIComponent(path); return null; }
}
function staffShell(user, title, bodyHtml){
  app.innerHTML=`<header class="staff-top"><span class="brand">AARVEXA QR</span><b>${esc(title)}</b>
    <nav><a href="/reception">Reception</a><a href="/kitchen">Kitchen</a>${user.role==="admin"?'<a href="/admin">Admin</a>':""}
    <span style="align-self:center" class="muted">${esc(user.name)} (${esc(user.role)})</span>
    <button id="logout">Logout</button></nav></header>
    <main class="staff-wrap"><div class="conn" id="conn"></div>${bodyHtml}</main>`;
  document.getElementById("logout").onclick=async()=>{ await api("/api/auth/logout",{method:"POST"}).catch(()=>{}); location.href="/login"; };
}
function connBanner(online){
  const el=document.getElementById("conn"); if(!el) return;
  el.className="conn "+(online?"on":"off");
  el.innerHTML=online?"🟢 Live — new orders appear automatically.":`🔴 Connection lost. Reconnecting… <button class="btn small secondary" onclick="location.reload()">Refresh now</button>`;
  if(online) setTimeout(()=>{ if(el.className.includes("on")) el.style.display="none"; },2500); else el.style.display="block";
}
function orderCard(o, actionsHtml){
  return `<article class="order-card ${o.status==="new"?"new":""}" id="order-${o.id}">
    <div class="row" style="border:0;padding:0"><h3>Table ${esc(o.table_label)}</h3><span class="badge ${esc(o.status)}">${esc(statusLabel(o.status))}</span></div>
    <div class="muted">${esc(o.order_number)} · ${new Date(o.created_at).toLocaleString()} ${o.customer_name?"· "+esc(o.customer_name):""}</div>
    ${o.items.map(i=>`<div class="row"><span><b>${i.quantity} ×</b> ${esc(i.name)} ${i.customization?`<span class="muted">(${esc(i.customization)})</span>`:""} ${i.notes?`<div class="muted">📝 ${esc(i.notes)}</div>`:""}</span><span class="muted">${esc(i.kitchen_status)}</span><span>${money(i.line_total)}</span></div>`).join("")}
    ${o.special_instructions?`<p class="muted">📝 ${esc(o.special_instructions)}</p>`:""}
    ${o.cancel_reason?`<p class="muted">Cancelled: ${esc(o.cancel_reason)}</p>`:""}
    <div class="row total-row"><span>Total</span><span>${money(o.total)}</span></div>
    <div class="actions">${actionsHtml||""}</div></article>`;
}

async function loginPage(){
  app.innerHTML=`<div class="login-box"><div class="brand" style="letter-spacing:.35em;color:var(--gold2);font-weight:800">AARVEXA QR</div>
    <h1 style="font-family:Georgia,serif">Staff login</h1>
    <label>Email</label><input id="email" type="email" autocomplete="username" placeholder="admin@aarvexa.in">
    <label>Password</label><input id="password" type="password" autocomplete="current-password">
    <div class="actions"><button class="btn" id="do-login" style="width:100%">Login</button></div>
    <p class="muted">Demo accounts are listed in the project README. Change them before going live.</p></div>`;
  const go=async()=>{
    try{
      const {user}=await api("/api/auth/login",{method:"POST",body:JSON.stringify({email:document.getElementById("email").value,password:document.getElementById("password").value})});
      const next=new URLSearchParams(location.search).get("next");
      location.href=next||(user.role==="kitchen"?"/kitchen":user.role==="admin"?"/admin":"/reception");
    }catch(e){ toast(e.message); }
  };
  document.getElementById("do-login").onclick=go;
  document.getElementById("password").addEventListener("keydown",e=>{if(e.key==="Enter")go();});
}

/* ---------------- Reception ---------------- */
async function receptionPage(){
  const user=await requireLogin(["admin","reception"]); if(!user) return;
  staffShell(user,"Reception Dashboard",`<div id="stats" class="stats"></div>
    <div class="tabs" id="filters">${["","new","accepted","sent_to_kitchen","preparing","ready","completed","cancelled"].map(s=>`<button class="chip ${s===""?"active":""}" data-f="${s}">${s?statusLabel(s):"All orders"}</button>`).join("")}</div>
    <div id="orders" class="grid"><p class="muted">Loading orders…</p></div>`);
  let filter="";
  async function load(){
    const [stats, {orders}] = await Promise.all([api("/api/dashboard/stats"), api("/api/orders"+(filter?`?status=${filter}`:""))]);
    document.getElementById("stats").innerHTML=[["Orders today",stats.total_today],["New",stats.new],["Sent to kitchen",stats.sent_to_kitchen],["Preparing",stats.preparing],["Ready",stats.ready],["Completed",stats.completed],["Revenue today",money(stats.revenue_today)]]
      .map(([l,n])=>`<div class="stat"><div class="n">${n}</div><div class="l">${l}</div></div>`).join("");
    document.getElementById("orders").innerHTML = orders.length? orders.map(o=>orderCard(o, actions(o))).join("") : `<p class="muted">No orders yet. New QR orders will appear here automatically.</p>`;
    bind(orders);
  }
  function actions(o){
    const b=[];
    if(o.status==="new") b.push(`<button class="btn small" data-act="accept" data-id="${o.id}">Accept</button>`);
    if(["new","accepted","sent_to_kitchen","preparing"].includes(o.status) && o.items.some(i=>i.kitchen_status==="pending"))
      b.push(`<button class="btn small" data-act="forward" data-id="${o.id}">Forward to Kitchen</button>`,
             `<button class="btn small secondary" data-act="forward-sel" data-id="${o.id}">Forward selected…</button>`);
    if(!["completed","cancelled"].includes(o.status)) b.push(`<button class="btn small secondary" data-act="add" data-id="${o.id}">Add items</button>`);
    if(o.status==="ready") b.push(`<button class="btn small" data-act="complete" data-id="${o.id}">Complete / Served</button>`);
    if(!["completed","cancelled"].includes(o.status)) b.push(`<button class="btn small danger" data-act="cancel" data-id="${o.id}">Cancel</button>`);
    return b.join("");
  }
  function bind(orders){
    document.querySelectorAll("[data-act]").forEach(btn=>btn.onclick=async()=>{
      const id=btn.dataset.id, act=btn.dataset.act, order=orders.find(o=>o.id==id);
      try{
        if(act==="accept") await api(`/api/orders/${id}/status`,{method:"PATCH",body:JSON.stringify({status:"accepted"})});
        if(act==="complete") await api(`/api/orders/${id}/status`,{method:"PATCH",body:JSON.stringify({status:"completed"})});
        if(act==="forward"){ await api(`/api/orders/${id}/forward`,{method:"POST",body:JSON.stringify({})}); toast("Sent to kitchen 🍳"); }
        if(act==="cancel"){
          const reason=prompt("Cancellation reason (required):"); if(!reason) return;
          await api(`/api/orders/${id}/status`,{method:"PATCH",body:JSON.stringify({status:"cancelled",reason})});
        }
        if(act==="forward-sel"){
          modal(`<h2>Forward selected items</h2><p class="muted">${esc(order.order_number)} · Table ${esc(order.table_label)}</p>
            ${order.items.filter(i=>i.kitchen_status==="pending").map(i=>`<label style="display:flex;gap:10px;align-items:center;color:var(--ink)"><input type="checkbox" class="fwd-item" value="${i.id}" checked style="width:auto"> ${i.quantity} × ${esc(i.name)}</label>`).join("")}
            <div class="actions"><button class="btn" id="do-fwd">Forward selected</button><button class="btn secondary" id="no-fwd">Cancel</button></div>`);
          document.getElementById("no-fwd").onclick=closeModal;
          document.getElementById("do-fwd").onclick=async()=>{
            const ids=[...document.querySelectorAll(".fwd-item:checked")].map(x=>Number(x.value));
            try{ await api(`/api/orders/${id}/forward`,{method:"POST",body:JSON.stringify({item_ids:ids})}); closeModal(); toast("Selected items sent to kitchen"); load(); }
            catch(e){ toast(e.message); }
          };
          return;
        }
        if(act==="add"){
          const menu=await api("/api/menu/items").catch(()=>null);
          if(!menu){ toast("Could not load the menu. Ask the guest to scan the QR again for a new order."); return; }
          modal(`<h2>Add items — Table ${esc(order.table_label)}</h2>
            <label>Item</label><select id="add-item">${menu.items.filter(i=>i.is_available).map(i=>`<option value="${i.id}">${esc(i.name)} — ${money(i.price)}</option>`).join("")}</select>
            <label>Quantity</label><input id="add-qty" type="number" value="1" min="1" max="50">
            <div class="actions"><button class="btn" id="do-add">Add to order</button><button class="btn secondary" id="no-add">Cancel</button></div>`);
          document.getElementById("no-add").onclick=closeModal;
          document.getElementById("do-add").onclick=async()=>{
            try{ await api(`/api/orders/${id}/items`,{method:"POST",body:JSON.stringify({items:[{menu_item_id:Number(document.getElementById("add-item").value),quantity:Number(document.getElementById("add-qty").value)}]})}); closeModal(); toast("Item added"); load(); }
            catch(e){ toast(e.message); }
          };
          return;
        }
        load();
      }catch(e){ toast(e.message); }
    });
  }
  document.querySelectorAll("[data-f]").forEach(b=>b.onclick=()=>{ filter=b.dataset.f; document.querySelectorAll("[data-f]").forEach(x=>x.classList.toggle("active",x===b)); load(); });
  await load();
  connectWS("", ev=>{ if(ev.type==="order_created") toast(`🔔 New order ${ev.order.order_number} — Table ${ev.order.table_label}`); if(ev.order) load(); }, connBanner);
}

/* ---------------- Kitchen ---------------- */
async function kitchenPage(){
  const user=await requireLogin(["admin","kitchen"]); if(!user) return;
  staffShell(user,"Kitchen Screen",`<div id="orders" class="grid"><p class="muted">Loading kitchen orders…</p></div>`);
  async function load(){
    const {orders}=await api("/api/kitchen/orders");
    const active=orders.filter(o=>o.status!=="completed");
    document.getElementById("orders").innerHTML = active.length? active.map(o=>orderCard(o,
      o.items.map(i=> i.kitchen_status==="forwarded"?`<button class="btn small" data-k="${i.id}" data-s="preparing">▶ Preparing: ${esc(i.name)}</button>`
        : i.kitchen_status==="preparing"?`<button class="btn small" data-k="${i.id}" data-s="ready">✅ Ready: ${esc(i.name)}</button>`:"").join("")
    )).join("") : `<p class="muted">No kitchen orders yet. Forwarded orders appear here automatically.</p>`;
    document.querySelectorAll("[data-k]").forEach(b=>b.onclick=async()=>{
      try{ await api(`/api/kitchen/items/${b.dataset.k}/status`,{method:"PATCH",body:JSON.stringify({status:b.dataset.s})}); load(); }
      catch(e){ toast(e.message); }
    });
  }
  await load();
  connectWS("", ev=>{ if(ev.type==="kitchen_order") toast(`🍳 New kitchen order — Table ${ev.order.table_label}`); if(ev.order) load(); }, connBanner);
}

/* ---------------- Admin ---------------- */
async function adminPage(){
  const user=await requireLogin(["admin"]); if(!user) return;
  staffShell(user,"Admin Panel",`<div id="admin-body"><p class="muted">Loading…</p></div>`);
  async function load(){
    const d=await api("/api/admin/overview");
    const catName=id=>(d.categories.find(c=>c.id===id)||{}).name||"";
    document.getElementById("admin-body").innerHTML=`
    <div class="card"><h2>Restaurant settings</h2>
      <label>Name</label><input id="r-name" value="${esc(d.restaurant.name)}">
      <label>Description</label><input id="r-desc" value="${esc(d.restaurant.description)}">
      <label>Address</label><input id="r-addr" value="${esc(d.restaurant.address)}">
      <label>Phone</label><input id="r-phone" value="${esc(d.restaurant.phone)}">
      <label>Logo URL</label><input id="r-logo" value="${esc(d.restaurant.logo_url)}">
      <label>Tax %</label><input id="r-tax" type="number" step="0.1" value="${d.restaurant.tax_rate}">
      <div class="actions"><button class="btn" id="save-r">Save settings</button></div></div>

    <div class="card"><h2>Tables & QR codes</h2>
      <div class="actions"><input id="new-table" placeholder="Table label e.g. T9" style="max-width:220px"><button class="btn" id="add-table">Add table + QR</button>
      <button class="btn secondary" onclick="window.print()">Print QR sheet</button></div>
      <div class="qr-grid print-area" style="margin-top:16px">${d.tables.map(t=>`<div class="qr-card">
        <h3>Table ${esc(t.label)}</h3><img src="/api/admin/tables/${t.id}/qr.png" alt="QR for table ${esc(t.label)}">
        <p class="muted" style="word-break:break-all">${esc(t.menu_url)}</p>
        <div class="actions" style="justify-content:center">
          <a class="btn small secondary" href="/api/admin/tables/${t.id}/qr.png">Download QR</a>
          <button class="btn small secondary" data-toggle-table="${t.id}" data-active="${t.is_active}">${t.is_active?"Disable":"Enable"}</button>
          <button class="btn small secondary" data-regen="${t.id}">New token</button>
        </div></div>`).join("")}</div></div>

    
    <div class="card"><h2>⚡ Quick customize — bulk add</h2>
      <label>Add many tables at once (prefix + count, e.g. T + 20 = T1…T20)</label>
      <div class="actions"><input id="bulk-prefix" value="T" style="max-width:90px">
      <input id="bulk-start" type="number" value="1" min="1" style="max-width:110px" title="Start number">
      <input id="bulk-count" type="number" value="10" min="1" max="200" style="max-width:110px" title="How many">
      <button class="btn" id="bulk-tables-btn">Add tables + QRs</button></div>
      <label>Or table names, comma separated (Family 1, Family 2, Garden 1)</label>
      <div class="actions"><input id="bulk-labels" placeholder="Family 1, Family 2, Garden 1"><button class="btn secondary" id="bulk-labels-btn">Add these tables</button></div>
      <label>Import full menu — paste one item per line: Category | Item | Price | veg</label>
      <textarea id="menu-import" rows="7" placeholder="Starters | Paneer Tikka | 249 | veg&#10;Starters | Chicken 65 | 299 | non-veg&#10;Main Course | Butter Chicken | 349 | non-veg"></textarea>
      <label style="display:flex;gap:8px;align-items:center"><input type="checkbox" id="menu-replace" style="width:auto"> Replace current menu (old items will be hidden)</label>
      <div class="actions"><button class="btn" id="menu-import-btn">Import menu</button></div></div>

    <div class="card"><h2>Categories</h2>
      <div class="actions"><input id="new-cat" placeholder="New category" style="max-width:260px"><button class="btn" id="add-cat">Add category</button></div>
      <table>${d.categories.map(c=>`<tr><td>${esc(c.name)}</td><td><button class="btn small danger" data-del-cat="${c.id}">Delete</button></td></tr>`).join("")}</table></div>

    <div class="card"><h2>Menu items</h2>
      <div class="actions"><button class="btn" id="add-item-btn">+ Add item</button></div>
      <table><tr><th>Item</th><th>Category</th><th>Price</th><th>Type</th><th>Available</th><th></th></tr>
      ${d.items.map(i=>`<tr><td><b>${esc(i.name)}</b><div class="muted">${esc(i.description)}</div></td><td>${esc(catName(i.category_id))}</td>
        <td>${money(i.price)}</td><td>${i.is_veg?"🟢 Veg":"🔴 Non-veg"}</td><td>${i.is_available?"Yes":"No"}</td>
        <td><button class="btn small secondary" data-edit-item="${i.id}">Edit</button>
        <button class="btn small danger" data-del-item="${i.id}">Remove</button></td></tr>`).join("")}</table></div>

    <div class="card"><h2>Staff accounts</h2>
      <label>Name</label><input id="u-name"><label>Email</label><input id="u-email" type="email">
      <label>Password (min 8)</label><input id="u-pass" type="password">
      <label>Role</label><select id="u-role"><option>reception</option><option>kitchen</option><option>admin</option></select>
      <div class="actions"><button class="btn" id="add-user">Create staff account</button></div>
      <table>${d.users.map(u=>`<tr><td>${esc(u.name)}</td><td>${esc(u.email)}</td><td>${esc(u.role)}</td><td>${u.is_active?"Active":"Disabled"}</td>
        <td><button class="btn small secondary" data-toggle-user="${u.id}" data-active="${u.is_active}">${u.is_active?"Disable":"Enable"}</button></td></tr>`).join("")}</table></div>`;
    // bind
    
    document.getElementById("bulk-tables-btn").onclick=async()=>{ try{
      const r=await api("/api/admin/tables/bulk",{method:"POST",body:JSON.stringify({prefix:val("bulk-prefix"),start:Number(val("bulk-start")),count:Number(val("bulk-count"))})});
      toast(`${r.created.length} tables created${r.skipped_existing.length?", "+r.skipped_existing.length+" already existed":""}`); load(); }catch(e){toast(e.message);} };
    document.getElementById("bulk-labels-btn").onclick=async()=>{ try{
      const labels=val("bulk-labels").split(",").map(x=>x.trim()).filter(Boolean);
      const r=await api("/api/admin/tables/bulk",{method:"POST",body:JSON.stringify({labels})});
      toast(`${r.created.length} tables created`); load(); }catch(e){toast(e.message);} };
    document.getElementById("menu-import-btn").onclick=async()=>{ try{
      const r=await api("/api/admin/menu/import",{method:"POST",body:JSON.stringify({menu_text:document.getElementById("menu-import").value,replace_existing:document.getElementById("menu-replace").checked})});
      toast(`${r.items_created} menu items imported — live on customer phones`); load(); }catch(e){toast(e.message);} };
    document.getElementById("save-r").onclick=async()=>{ try{
      await api("/api/admin/restaurant",{method:"PUT",body:JSON.stringify({name:val("r-name"),description:val("r-desc"),address:val("r-addr"),phone:val("r-phone"),logo_url:val("r-logo"),tax_rate:Number(val("r-tax"))})});
      toast("Settings saved — menu updated instantly"); }catch(e){toast(e.message);} };
    document.getElementById("add-table").onclick=async()=>{ try{ await api("/api/admin/tables",{method:"POST",body:JSON.stringify({label:val("new-table")})}); toast("Table + QR created"); load(); }catch(e){toast(e.message);} };
    document.getElementById("add-cat").onclick=async()=>{ try{ await api("/api/admin/categories",{method:"POST",body:JSON.stringify({name:val("new-cat")})}); load(); }catch(e){toast(e.message);} };
    document.getElementById("add-user").onclick=async()=>{ try{ await api("/api/admin/users",{method:"POST",body:JSON.stringify({name:val("u-name"),email:val("u-email"),password:val("u-pass"),role:val("u-role")})}); toast("Staff account created"); load(); }catch(e){toast(e.message);} };
    document.querySelectorAll("[data-del-cat]").forEach(b=>b.onclick=async()=>{ try{ await api(`/api/admin/categories/${b.dataset.delCat}`,{method:"DELETE"}); load(); }catch(e){toast(e.message);} });
    document.querySelectorAll("[data-del-item]").forEach(b=>b.onclick=async()=>{ if(confirm("Remove this item from the menu?")){ await api(`/api/admin/items/${b.dataset.delItem}`,{method:"DELETE"}); load(); } });
    document.querySelectorAll("[data-toggle-table]").forEach(b=>b.onclick=async()=>{ await api(`/api/admin/tables/${b.dataset.toggleTable}`,{method:"PATCH",body:JSON.stringify({is_active:b.dataset.active!=="true"})}); load(); });
    document.querySelectorAll("[data-regen]").forEach(b=>b.onclick=async()=>{ if(confirm("Generate a new QR token? The old printed QR will stop working.")){ await api(`/api/admin/tables/${b.dataset.regen}`,{method:"PATCH",body:JSON.stringify({regenerate_token:true})}); load(); } });
    document.querySelectorAll("[data-toggle-user]").forEach(b=>b.onclick=async()=>{ try{ await api(`/api/admin/users/${b.dataset.toggleUser}`,{method:"PATCH",body:JSON.stringify({is_active:b.dataset.active!=="true"})}); load(); }catch(e){toast(e.message);} });
    const itemForm=(item)=>{
      modal(`<h2>${item?"Edit":"Add"} menu item</h2>
        <label>Name</label><input id="i-name" value="${esc(item?.name||"")}">
        <label>Description</label><input id="i-desc" value="${esc(item?.description||"")}">
        <label>Category</label><select id="i-cat">${d.categories.map(c=>`<option value="${c.id}" ${item&&item.category_id===c.id?"selected":""}>${esc(c.name)}</option>`).join("")}</select>
        <label>Price (₹)</label><input id="i-price" type="number" step="1" min="0" value="${item?.price??""}">
        <label>Image URL</label><input id="i-img" value="${esc(item?.image_url||"")}" placeholder="https://…">
        ${item?`<label>Or upload image</label><input id="i-file" type="file" accept="image/jpeg,image/png,image/webp">`:""}
        <label>Customizations (comma separated)</label><input id="i-cust" value="${esc(item?.customizations||"")}" placeholder="Less spicy, Extra spicy">
        <label style="display:flex;gap:8px;align-items:center"><input type="checkbox" id="i-veg" ${!item||item.is_veg?"checked":""} style="width:auto"> Vegetarian</label>
        <label style="display:flex;gap:8px;align-items:center"><input type="checkbox" id="i-avail" ${!item||item.is_available?"checked":""} style="width:auto"> Available</label>
        <div class="actions"><button class="btn" id="save-item">Save item</button><button class="btn secondary" id="cancel-item">Cancel</button></div>`);
      document.getElementById("cancel-item").onclick=closeModal;
      document.getElementById("save-item").onclick=async()=>{
        const body={name:val("i-name"),description:val("i-desc"),category_id:Number(val("i-cat")),price:Number(val("i-price")),
          image_url:val("i-img"),customizations:val("i-cust"),is_veg:document.getElementById("i-veg").checked,
          is_available:document.getElementById("i-avail").checked};
        try{
          if(item){ await api(`/api/admin/items/${item.id}`,{method:"PUT",body:JSON.stringify(body)});
            const f=document.getElementById("i-file").files[0];
            if(f){ const fd=new FormData(); fd.append("file",f);
              const res=await fetch(`/api/admin/items/${item.id}/image`,{method:"POST",body:fd,credentials:"same-origin"});
              if(!res.ok) throw new Error((await res.json()).detail||"Image upload failed"); }
          } else await api("/api/admin/items",{method:"POST",body:JSON.stringify(body)});
          closeModal(); toast("Menu updated — live on customer phones"); load();
        }catch(e){ toast(e.message); }
      };
    };
    document.getElementById("add-item-btn").onclick=()=>itemForm(null);
    document.querySelectorAll("[data-edit-item]").forEach(b=>b.onclick=()=>itemForm(d.items.find(i=>i.id==b.dataset.editItem)));
  }
  const val=id=>document.getElementById(id).value.trim();
  await load();
}


/* ---------------- Self-service restaurant setup ---------------- */
async function setupPage(){
  app.innerHTML=`<div class="wrap" style="max-width:720px;padding-top:34px">
    <div style="text-align:center"><div class="brand" style="letter-spacing:.35em;color:var(--gold2);font-weight:800">AARVEXA QR</div>
    <h1 style="font-family:Georgia,serif">Setup your restaurant / hotel</h1>
    <p class="muted">Apna restaurant khud setup karo — naam, tables, pura menu. 2 minute lagega, developer ki zarurat nahi.</p></div>
    <div class="card"><h2>1 · Restaurant details</h2>
      <label>Restaurant / hotel name *</label><input id="s-name" placeholder="e.g. Sharma Dhaba & Restaurant">
      <label>Description</label><input id="s-desc" placeholder="e.g. Pure veg family restaurant">
      <label>Address</label><input id="s-addr" placeholder="Full address">
      <label>Phone</label><input id="s-phone" placeholder="+91 …">
      <label>Tax %</label><input id="s-tax" type="number" value="5" step="0.1" min="0" max="50"></div>
    <div class="card"><h2>2 · Owner account</h2>
      <label>Your name *</label><input id="s-owner" placeholder="Owner name">
      <label>Email *</label><input id="s-email" type="email" placeholder="you@restaurant.com">
      <label>Password * (min 8 characters)</label><input id="s-pass" type="password"></div>
    <div class="card"><h2>3 · Tables</h2>
      <label>Kitni tables hain? (QR har table ke liye auto banega)</label>
      <div class="actions"><input id="s-prefix" value="T" style="max-width:90px" title="Prefix">
      <input id="s-tcount" type="number" value="10" min="0" max="200" style="max-width:130px"></div>
      <label>Ya apne table names likho, comma separated (optional)</label>
      <input id="s-labels" placeholder="Family 1, Family 2, Garden 1, AC 1"></div>
    <div class="card"><h2>4 · Menu</h2>
      <p class="muted">Ek line me ek item likho is format me:<br><b>Category | Item | Price | veg</b></p>
      <textarea id="s-menu" rows="10" placeholder="Starters | Paneer Tikka | 249 | veg&#10;Starters | Chicken 65 | 299 | non-veg&#10;Main Course | Butter Chicken | 349 | non-veg&#10;Main Course | Dal Tadka | 249 | veg&#10;Breads | Butter Naan | 60 | veg&#10;Drinks | Cold Coffee | 160 | veg"></textarea>
      <p class="muted">Menu abhi khaali bhi chhod sakte ho — baad me Admin panel se kabhi bhi add/edit kar sakte ho.</p></div>
    <button class="btn" id="s-submit" style="width:100%;padding:16px;font-size:17px">✅ Create my restaurant</button>
    <p class="muted" style="text-align:center">Pehle se account hai? <a href="/login">Login karo</a></p></div>`;
  const v=id=>document.getElementById(id).value.trim();
  document.getElementById("s-submit").onclick=async()=>{
    const btn=document.getElementById("s-submit"); btn.disabled=true; btn.textContent="Creating…";
    try{
      const labels=v("s-labels")?v("s-labels").split(",").map(x=>x.trim()).filter(Boolean):[];
      const r=await api("/api/setup/restaurant",{method:"POST",body:JSON.stringify({
        restaurant_name:v("s-name"),description:v("s-desc"),address:v("s-addr"),phone:v("s-phone"),
        tax_rate:Number(v("s-tax")||5),owner_name:v("s-owner"),owner_email:v("s-email"),owner_password:v("s-pass"),
        table_labels:labels,table_count:labels.length?0:Number(v("s-tcount")||0),table_prefix:v("s-prefix")||"T",
        menu_text:document.getElementById("s-menu").value})});
      app.innerHTML=`<div class="wrap" style="max-width:720px;padding-top:50px;text-align:center">
        <div style="font-size:56px">🎉</div><h1 style="font-family:Georgia,serif">${esc(r.restaurant.name)} is ready!</h1>
        <p>${r.tables_created} tables (QR ready) · ${r.menu_items_created} menu items added</p>
        <p class="muted">Ab Admin panel me jaake QR codes download/print karo, reception + kitchen staff accounts banao, aur menu kabhi bhi customize karo.</p>
        <div class="actions" style="justify-content:center"><a class="btn" href="/admin" style="text-decoration:none">Open Admin Panel →</a>
        <a class="btn secondary" href="/reception" style="text-decoration:none">Reception</a></div></div>`;
    }catch(e){ toast(e.message); btn.disabled=false; btn.textContent="✅ Create my restaurant"; }
  };
}

/* ---------------- Router ---------------- */
if(path.startsWith("/m/")) customerMenu(decodeURIComponent(path.slice(3)));
else if(path==="/setup") setupPage();
else if(path==="/login") loginPage();
else if(path==="/reception") receptionPage();
else if(path==="/kitchen") kitchenPage();
else if(path==="/admin") adminPage();
else landing();
