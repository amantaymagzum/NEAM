'use strict';
(() => {
  const $ = (q, root = document) => root.querySelector(q);
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const dept = v => v === 'tech' ? 'Техперсонал' : 'IT-отдел';
  const status = v => ({new:'Новая',in_progress:'В работе',closed:'Закрыта'}[v] || v);
  const date = v => v ? new Intl.DateTimeFormat('ru-RU',{timeZone:'Asia/Almaty',dateStyle:'short',timeStyle:'short'}).format(new Date(v)) : '—';
  const pill = v => `<span class="pill ${['new','in_progress','closed'].includes(v) ? v : ''}">${esc(status(v))}</span>`;
  const s = {user:null,tickets:[],stats:[],filter:'all',tab:'queue',query:'',current:null,epoch:0,loading:false};
  let timer, toastTimer, deviceToken;
  const staff = () => ['it','tech'].includes(s.user?.role);
  const manages = t => staff() && s.user.role === t.department;
  function toast(message) { $('#toast').textContent=message; $('#toast').hidden=false; clearTimeout(toastTimer); toastTimer=setTimeout(()=>$('#toast').hidden=true,5000); }
  async function bridge(name,...args) {
    if (typeof window[name] !== 'function') throw Error('Не загрузился модуль входа. Обновите страницу сочетанием Ctrl+F5.');
    const result=JSON.parse(await window[name](...args));
    if (!result.ok) throw Error(result.error || 'Не удалось выполнить действие');
    return result.result;
  }
  async function api(method,path,body) {
    let token=await bridge('neamAuthToken',false);
    async function send() {
      const controller=new AbortController();const timeout=setTimeout(()=>controller.abort(),60000);
      try { return await fetch(path,{method,headers:{'Content-Type':'application/json','Authorization':`Bearer ${token}`},
        body:body===undefined?undefined:JSON.stringify(body),cache:'no-store',signal:controller.signal}); }
      catch(e){throw Error(e.name==='AbortError'?'Сервер не ответил. Проверьте подключение.':'Не удалось связаться с сервером.');}
      finally{clearTimeout(timeout);}
    }
    let r=await send();
    if(r.status===401){token=await bridge('neamAuthToken',true);r=await send();}
    let value;try{value=await r.json();}catch{throw Error(`Неожиданный ответ сервера (${r.status}). Проверьте версию сервера.`);}
    if(!r.ok)throw Error(typeof value.detail==='string'?value.detail:'Проверьте заполнение полей и формат фотографий.');
    return value;
  }
  async function subscribe(request=false) {
    try {const sub=await bridge('neamPushSubscribe',request);if(!sub||!s.user)return;
      const result=await api('POST','/devices/web/register',sub);deviceToken=result.token;
      if(request)toast('Уведомления включены');
    }catch(e){if(request)toast(e.message);}
  }
  async function login(restore=false) {
    const button=$('#sign-in');if(button)button.disabled=true;
    try {
      const result=await bridge(restore?'neamAuthRestore':'neamAuthSignIn');
      if(!result)return;
      s.user=await api('GET','/me');s.epoch++;s.filter=staff()?'new':'all';
      renderAccount();renderDesk();await refresh();
      window.neamPushListen?.(raw=>{
        try {const event=JSON.parse(raw);if(event.recipient_id!==s.user?.id)return;
          if(event.clicked && /^\d+$/.test(String(event.ticket_id)))openTicket(Number(event.ticket_id));
          else{toast('Обновление заявки. Обновляем список…');refresh();}
        }catch{ /* Ignore malformed notifications. */ }
      });
      subscribe();clearInterval(timer);timer=setInterval(()=>{if(!document.hidden&&!$('#dialog').open)refresh();},10000);
    }catch(e){if($('#login-error')){$('#login-error').textContent=e.message;$('#login-error').hidden=false;}else toast(e.message);}
    finally{if(button){button.disabled=false;button.textContent='Войти через Microsoft';}}
  }
  async function logout() {
    clearInterval(timer);s.epoch++;window.neamPushUnlisten?.();
    if(deviceToken)await Promise.race([api('POST','/devices/unregister',{token:deviceToken}).catch(()=>{}),new Promise(r=>setTimeout(r,2500))]);
    bridge('neamPushStop').catch(()=>{});
    try{await bridge('neamAuthSignOut');location.replace('/');}catch(e){toast(e.message);}
  }
  function renderAccount() {
    $('#account').innerHTML=`<div class="identity">${esc(s.user.name)}<small>${staff()?dept(s.user.role):'Сотрудник школы'}</small></div><button data-action="notifications" title="Включить уведомления">Уведомления</button><button data-action="logout">Выйти</button>`;
  }
  async function refresh() {
    if(!s.user||s.loading)return;
    s.loading=true;const epoch=s.epoch;
    try {
      const [tickets,stats]=await Promise.all([api('GET','/tickets'),staff()?api('GET','/stats'):Promise.resolve([])]);
      if(epoch!==s.epoch)return;
      s.tickets=tickets;s.stats=stats;
      if(s.current && !$('#dialog').open){const viewId=s.current.id;const value=await api('GET',`/tickets/${viewId}`);if(epoch===s.epoch && s.current?.id===viewId && !$('#dialog').open){s.current=value;renderDetail();}}
      else if(!s.current)renderList();
      if($('#refresh-error'))$('#refresh-error').hidden=true;
    }catch(e){if($('#refresh-error')){$('#refresh-error').textContent=e.message;$('#refresh-error').hidden=false;}else toast(e.message);}
    finally{s.loading=false;}
  }
  function renderDesk() {
    s.current=null;
    $('#main').innerHTML=`<div class="page-title"><div><div class="eyebrow">${staff()?esc(dept(s.user.role)):'ВАШИ ОБРАЩЕНИЯ'}</div><h1>${staff()?'Рабочая очередь':'Мои заявки'}</h1><p>Создавайте обращения и следите за ходом работы.</p></div><button class="primary" data-action="create">+ Новая заявка</button></div>
      ${staff()?`<nav class="tabs" aria-label="Разделы"><button data-tab="queue">Все заявки отдела</button><button data-tab="mine">Я — исполнитель</button><button data-tab="stats">Статистика</button></nav>`:''}
      <div id="refresh-error" class="error" role="alert" hidden></div><div id="workspace"></div>`;
    renderList();
  }
  function renderList() {
    const root=$('#workspace');if(!root)return;
    document.querySelectorAll('[data-tab]').forEach(b=>{b.classList.toggle('selected',b.dataset.tab===s.tab);b.setAttribute('aria-pressed',b.dataset.tab===s.tab);});
    if(s.tab==='stats'&&staff()) {
      root.innerHTML=`<div class="page-title"><div><h2>Работа команды</h2><p>Текущее число закрытых заявок. Повторно открытые снова учитываются в очереди.</p></div></div><div class="stats">${s.stats.map(u=>`<article class="panel"><h3>${esc(u.name)}</h3><div class="counts"><div><strong>${u.in_progress}</strong><div class="muted">в работе</div></div><div><strong>${u.closed}</strong><div class="muted">закрыто</div></div></div></article>`).join('')||'<div class="empty">Исполнители появятся после первого входа.</div>'}</div>`;return;
    }
    const source=s.tickets.filter(t=>s.tab!=='mine'||t.assignee_id===s.user.id);
    const counts=Object.fromEntries(['new','in_progress','closed'].map(k=>[k,source.filter(t=>t.status===k).length]));
    root.innerHTML=`<div class="summary"><div><strong>${counts.new}</strong><span>Новые заявки</span></div><div><strong>${counts.in_progress}</strong><span>В работе</span></div><div><strong>${counts.closed}</strong><span>Закрытые</span></div></div><div class="toolbar"><div class="filters" aria-label="Фильтр по статусу">${['all','new','in_progress','closed'].map(k=>`<button data-filter="${k}" class="${s.filter===k?'selected':''}" aria-pressed="${s.filter===k}">${k==='all'?'Все':status(k)} · ${k==='all'?source.length:counts[k]}</button>`).join('')}</div><input id="search" class="search" type="search" aria-label="Поиск заявок" placeholder="Номер, кабинет, описание…" value="${esc(s.query)}"></div><div id="ticket-list" class="ticket-grid"></div>`;
    renderCards(source);
    $('#search').addEventListener('input',e=>{s.query=e.target.value;renderCards(source);});
  }
  function renderCards(source) {
    const q=s.query.toLocaleLowerCase('ru');
    const visible=source.filter(t=>(s.filter==='all'||t.status===s.filter)&&[t.number,t.room,t.description,t.requester_name,t.assignee_name].join(' ').toLocaleLowerCase('ru').includes(q));
    $('#ticket-list').innerHTML=visible.map(t=>`<button class="ticket-card" data-action="open" data-id="${t.id}" aria-label="Открыть ${esc(t.number)}"><div class="card-head"><span class="number">${esc(t.number)}</span>${pill(t.status)}</div><span class="department">${dept(t.department)}</span><h3>Кабинет ${esc(t.room)}</h3><p class="description">${esc(t.description)}</p><div class="assignee">${t.assignee_name?'Исполнитель: '+esc(t.assignee_name):'Ожидает исполнителя'}${t.photos?.length?' · Фото: '+t.photos.length:''}</div><div class="card-bottom"><span>${esc(t.requester_name)}</span><span>${esc(date(t.created_at))}</span></div></button>`).join('')||'<section class="empty panel"><h3>Здесь пока нет заявок</h3><p>Попробуйте другой фильтр или создайте новое обращение.</p></section>';
  }
  async function openTicket(id) {
    try {const epoch=s.epoch;const t=await api('GET',`/tickets/${id}`);if(epoch!==s.epoch)return;s.current=t;renderDetail();window.scrollTo(0,0);}catch(e){toast(e.message);}
  }
  function renderDetail() {
    const t=s.current;if(!t)return;
    const own=manages(t)&&t.assignee_id===s.user.id&&t.status==='in_progress';
    const actions={created:'Создал заявку',claimed:'Взял в работу',closed:'Закрыл заявку',reopened:'Открыл повторно',transferred:'Передал заявку',photos_added:'Прикрепил фото'};
    $('#main').innerHTML=`<button class="link" data-action="back">← К списку заявок</button><div class="page-title" style="margin-top:16px"><div><div class="eyebrow">${dept(t.department)}</div><h1>${esc(t.number)}</h1><p>Кабинет ${esc(t.room)}</p></div>${pill(t.status)}</div><div id="refresh-error" class="error" hidden></div><div class="details"><div><section class="panel detail-section"><h3>Описание проблемы</h3><p class="preserve">${esc(t.description)}</p><div class="photos">${(t.photos||[]).map((p,i)=>`<button class="photo-open" data-action="photo" data-id="${p.id}">▧ Фото ${i+1}</button>`).join('')}</div>${t.status!=='closed'&&t.photos.length<5?'<button class="tiny" data-action="add-photos">+ Прикрепить фотографии</button>':''}${t.status==='closed'?`<div class="info" style="margin:22px 0 0"><h3>Что сделано</h3><p class="preserve">${esc(t.resolution)}</p></div>`:''}<div class="actions">${manages(t)&&t.status==='new'?'<button class="primary" data-action="claim">Взять в работу</button>':''}${own?'<button data-action="transfer">Передать коллеге</button><button class="primary" data-action="close">Выполнить и закрыть</button>':''}${t.status==='closed'?'<button data-action="reopen">Открыть повторно</button>':''}</div></section><section class="panel detail-section" style="margin-top:18px"><h3>История заявки</h3><ol class="timeline">${t.history.map(e=>`<li><b>${esc(actions[e.action]||e.action)}</b><div>${esc(e.actor_name)}</div><small>${esc(date(e.created_at))}</small>${e.note?`<p class="preserve">${esc(e.note)}</p>`:''}</li>`).join('')}</ol></section></div><aside class="panel detail-section"><h3>Данные заявки</h3><dl class="meta"><div><dt>Заявитель</dt><dd>${esc(t.requester_name)}</dd></div><div><dt>Исполнитель</dt><dd>${esc(t.assignee_name||'Ещё не назначен')}</dd></div><div><dt>Создана</dt><dd>${esc(date(t.created_at))}</dd></div>${t.closed_at?`<div><dt>Закрыта</dt><dd>${esc(date(t.closed_at))}</dd></div>`:''}<div><dt>Отдел</dt><dd>${dept(t.department)}</dd></div></dl><p class="hint">Время Астаны · UTC+5</p></aside></div>`;
  }
  function dialog(title,subtitle,content) {
    $('#dialog-content').innerHTML=`<div class="dialog-head"><div><h2>${esc(title)}</h2><p>${esc(subtitle)}</p></div><button data-action="dismiss" aria-label="Закрыть окно">×</button></div><div class="error" id="form-error" role="alert" hidden></div>${content}`;
    if(!$('#dialog').open)$('#dialog').showModal();
  }
  const photoFields=()=>`<div class="upload"><label for="photos">Фотографии</label><input id="photos" type="file" accept="image/jpeg,image/png,image/webp" multiple><p class="hint">До 5 фото на заявку, каждое до 4 МБ. JPEG, PNG или WebP.</p><div id="photo-previews" class="photos"></div></div>`;
  function photoPicker(limit=5) {
    const images=[];let reading=false;
    const render=()=>{$('#photo-previews').innerHTML=images.map((p,i)=>`<div class="photo-preview"><img src="${p.url}" alt="Фото ${i+1}"><button type="button" data-remove="${i}" aria-label="Убрать фото ${i+1}">×</button></div>`).join('');};
    $('#photo-previews').onclick=e=>{const b=e.target.closest('[data-remove]');if(b){images.splice(Number(b.dataset.remove),1);render();}};
    $('#photos').onchange=async e=>{
      if(reading)return;reading=true;$('#form-error').hidden=true;
      try{for(const f of e.target.files){
        if(images.length>=limit)throw Error(`К этой заявке можно добавить ещё ${limit} фото.`);
        if(!['image/jpeg','image/png','image/webp'].includes(f.type))throw Error('Выберите JPEG, PNG или WebP.');
        if(f.size>4*1024*1024)throw Error('Фотография больше 4 МБ. Уменьшите размер файла.');
        const url=await new Promise((resolve,reject)=>{const r=new FileReader();r.onload=()=>resolve(r.result);r.onerror=()=>reject(Error('Не удалось прочитать фото'));r.readAsDataURL(f);});
        images.push({url,data:url.split(',')[1]});render();
      }}catch(error){$('#form-error').textContent=error.message;$('#form-error').hidden=false;}finally{reading=false;e.target.value='';}
    };
    return ()=>{if(reading)throw Error('Дождитесь загрузки выбранных фотографий.');return images.map(p=>({data:p.data}));};
  }
  function bindForm(save) {
    const form=$('#action-form');let busy=false;
    form.onsubmit=async e=>{
      e.preventDefault();if(busy||!form.reportValidity())return;busy=true;
      const fieldset=$('fieldset',form);fieldset.disabled=true;$('#form-error').hidden=true;
      try{await save(new FormData(form));$('#dialog').close();}
      catch(error){$('#form-error').textContent=error.message;$('#form-error').hidden=false;}
      finally{busy=false;fieldset.disabled=false;}
    };
  }
  function create() {
    dialog('Новая заявка','Выберите отдел, которому нужна ваша заявка.',`<form id="action-form"><fieldset><label for="department">Кому направить</label><select id="department" name="department"><option value="it">IT-отдел</option><option value="tech">Техперсонал</option></select><div class="notice" id="platform-notice"><strong>Заявки по школьным платформам</strong>Если ваша заявка связана с СУШ, «Единым профилем», ЕИОС или другими платформами, пожалуйста, укажите свои ФИО, ИИН и должность.</div><label for="room">Кабинет</label><input id="room" name="room" maxlength="80" required placeholder="Например, 204 или библиотека"><label for="description">Описание проблемы</label><textarea id="description" name="description" minlength="5" maxlength="3000" required placeholder="Что случилось и какая помощь нужна?"></textarea>${photoFields()}<div class="actions"><button type="button" data-action="dismiss">Отмена</button><button class="primary" type="submit">Отправить заявку</button></div></fieldset></form>`);
    $('#department').onchange=e=>$('#platform-notice').hidden=e.target.value!=='it';
    const getPhotos=photoPicker();
    bindForm(async()=>{const room=$('#room').value.trim(),description=$('#description').value.trim();
      if(!room||description.length<5)throw Error('Укажите кабинет и опишите проблему подробнее.');
      const value=await api('POST','/tickets',{department:$('#department').value,room,description,photos:getPhotos()});
      s.filter='all';await openTicket(value.id);toast(`Заявка ${value.number} отправлена`);refresh();
    });
  }
  async function change(action) {
    const t=s.current;
    const settings={close:['Выполнить и закрыть','Что было сделано?','Результат работы','Закрыть заявку'],reopen:['Открыть повторно','Заявка вернётся в очередь отдела. Номер, фото и история сохранятся.','Что нужно доделать','Открыть повторно'],transfer:['Передать заявку','Новый исполнитель получит уведомление.','Причина передачи','Передать заявку']}[action];
    let people=[];
    if(action==='transfer'){try{people=(await api('GET','/staff')).filter(u=>u.id!==s.user.id);if(!people.length){toast('Других исполнителей нет. Коллеге нужно войти в NEAM с ролью своего отдела.');return;}}catch(e){toast(e.message);return;}}
    dialog(settings[0],`${t.number} · ${settings[1]}`,`<form id="action-form"><fieldset>${action==='transfer'?`<label for="assignee">Новый исполнитель</label><select id="assignee" required><option value="">Выберите коллегу</option>${people.map(u=>`<option value="${esc(u.id)}">${esc(u.name)}</option>`).join('')}</select>`:''}<label for="reason">${settings[2]}</label><textarea id="reason" minlength="3" maxlength="3000" required></textarea><div class="actions"><button type="button" data-action="dismiss">Отмена</button><button class="primary" type="submit">${settings[3]}</button></div></fieldset></form>`);
    bindForm(async()=>{const reason=$('#reason').value.trim();if(reason.length<3)throw Error('Укажите пояснение, минимум 3 символа.');const body=action==='close'?{resolution:reason}:{reason};if(action==='transfer')body.assignee_id=$('#assignee').value;
      await api('POST',`/tickets/${t.id}/${action}`,body);await openTicket(t.id);toast('Заявка обновлена');refresh();});
  }
  function addPhotos() {
    const t=s.current;dialog('Прикрепить фотографии',t.number,`<form id="action-form"><fieldset>${photoFields()}<div class="actions"><button type="button" data-action="dismiss">Отмена</button><button class="primary" type="submit">Прикрепить</button></div></fieldset></form>`);
    const getPhotos=photoPicker(5-t.photos.length);
    bindForm(async()=>{const photos=getPhotos();if(!photos.length)throw Error('Выберите хотя бы одну фотографию.');await api('POST',`/tickets/${t.id}/photos`,{photos});await openTicket(t.id);toast('Фотографии прикреплены');});
  }
  async function photo(id) {
    dialog('Фотография',s.current.number,'<p id="photo-state">Загружаем фотографию…</p>');
    try{const p=await api('GET',`/tickets/${s.current.id}/photos/${id}`);if(!$('#photo-state'))return;
      const img=document.createElement('img');img.className='photo-full';img.alt='Фотография к заявке';img.src=`data:image/jpeg;base64,${p.data}`;$('#photo-state').replaceWith(img);
    }catch(e){if($('#photo-state'))$('#photo-state').textContent=e.message;}
  }
  document.addEventListener('click',async e=>{
    const b=e.target.closest('button');if(!b)return;
    if(b.dataset.filter){s.filter=b.dataset.filter;renderList();return;}
    if(b.dataset.tab){s.tab=b.dataset.tab;s.filter='all';renderList();return;}
    const action=b.dataset.action;
    if(action==='dismiss'){$('#dialog').close();return;}
    if(action==='logout'){b.disabled=true;await logout();b.disabled=false;return;}
    if(action==='notifications'){subscribe(true);return;}
    if(action==='create'){create();return;}
    if(action==='back'){renderDesk();refresh();return;}
    if(action==='open'){await openTicket(Number(b.dataset.id));return;}
    if(action==='photo'){await photo(Number(b.dataset.id));return;}
    if(action==='add-photos'){addPhotos();return;}
    if(['close','reopen','transfer'].includes(action)){await change(action);return;}
    if(action==='claim'){b.disabled=true;try{await api('POST',`/tickets/${s.current.id}/claim`,{});await openTicket(s.current.id);toast('Заявка закреплена за вами');refresh();}catch(error){toast(error.message);b.disabled=false;}}
  });
  document.addEventListener('visibilitychange',()=>{if(!document.hidden&&!$('#dialog').open)refresh();});
  async function start() {
    try {
      const r=await fetch('/health',{cache:'no-store',signal:AbortSignal.timeout(15000)});if(!r.ok)throw Error('Не удалось проверить версию сервера.');const health=await r.json();
      $('#server-version').textContent=`Сервер ${health.version}`;
      if(!/^0\.(6|[7-9]|[1-9]\d)\./.test(health.version))throw Error(`На сервере осталась версия ${health.version}. Для новых функций установите Python-файлы из обновления и перезапустите NEAM.`);
      $('#sign-in').disabled=false;$('#sign-in').textContent='Войти через Microsoft';$('#sign-in').onclick=()=>login();await login(true);
    }catch(e){$('#login-error').textContent=e.message;$('#login-error').hidden=false;$('#sign-in').textContent='Обновите сервер и страницу';}
  }
  start();
})();
