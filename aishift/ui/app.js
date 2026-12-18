'use strict';
const $ = id => document.getElementById(id);
const secret = document.querySelector('meta[name=shift]').content;
const names = {running:'실행 중', queued:'순서 대기', review:'확인 필요', waiting:'재시도 대기',
  external:'웹 결과 대기', done:'완료', paused:'일시정지', cancelled:'취소'};
const issues = {auth:'인증 확인',denied:'권한 거부 · 작업 확인 필요',missing_cli:'OpenCode 실행 파일 확인',check_cli:'CLI 응답 확인',
  check_routes:'연결 확인 필요',connection:'통신 오류',provider_error:'모델 오류',
  interrupted:'실행 중 중단',exhausted:'한도 소진',cooldown:'일시 제한',quota_wait:'재시도 대기',
  catalog_changed:'무료 목록이 변경됨',invalid_response:'응답 형식 오류',expired:'유효기간 만료'};
let routes=[], current='', job=null, version='', timer, keys=[], busy=false;

function notice(msg){
  $('notice').textContent=msg;
  $('notice').hidden=false;
  clearTimeout(timer);
  timer=setTimeout(()=>$('notice').hidden=true,4500);
}
async function api(path, body){
  const opts={headers:{'X-Shift':secret}};
  if(body){
    opts.method='POST';
    opts.headers['Content-Type']='application/json';
    opts.body=JSON.stringify(body);
  }
  const res=await fetch('/api/'+path,opts);
  const data=await res.json();
  if(!res.ok) throw new Error(data.error || '연결을 확인하세요.');
  return data;
}
function bind(el,fn){
  el.onclick=async()=>{
    el.disabled=true;
    try{await fn();}catch(e){notice(e.message);}finally{el.disabled=false;}
  };
}
function add(parent,tag,text='',fn=null){
  const el=document.createElement(tag);
  el.textContent=text;
  if(fn)bind(el,fn);
  parent.append(el);
  return el;
}
function time(sec){return new Date(sec*1000).toLocaleString('ko-KR');}
function edit(){
  current=''; job=null; version='';
  $('editor').hidden=false;
  $('detail').hidden=true;
  refresh();
}
function pick(id){
  current=id; job=null; version='';
  $('response').value=''; $('file').value=''; $('request').value='';
  $('detail').hidden=true;
  $('editor').hidden=true;
  window.scrollTo(0,0);
  refresh();
}
function drawRoutes(){
  $('routes').replaceChildren();
  routes.forEach((r,i)=>{
    const row=add($('routes'),'div',r.kind+' · '+r.model+(r.port?' @ '+r.port:'')+(r.expiry?' · '+time(r.expiry):''));
    row.className='route';
    add(row,'button','삭제',()=>{routes.splice(i,1);drawRoutes();});
  });
}
function settings(){
  const kind=$('kind').value, local=kind==='local', free=kind==='free', sub=kind==='subscription';
  $('portWrap').hidden=!local;
  $('expiryWrap').hidden=local||sub||free;
  $('confirmWrap').hidden=local;
  $('confirmed').checked=false;
  $('model').placeholder=free?'opencode/…-free':sub?'provider/model':'모델 ID';
  $('hint').textContent=free?'내 PC에서 찾기를 눌러 현재 무료 표시 모델을 선택하세요.':
    local?'127.0.0.1의 OpenAI 호환 서버를 사용합니다.':
    sub?'OpenCode에서 로그인한 구독 경로의 모델 ID를 입력하세요.':
    '환경 변수 AISHIFT_'+kind.toUpperCase()+'_KEY '+(keys.includes(kind)?'감지됨':'필요')+' · 무료 잔액은 직접 확인하세요.';
  $('confirmText').textContent=free?'현재 무료 조건과 데이터 전송 범위를 확인했습니다.':
    sub?'구독에 포함되며 추가 결제가 차단된 경로임을 확인했습니다.':
    '무료 크레딧과 유효기간을 확인했고 공급자 측에서 유료 전환을 차단했습니다.';
}
$('kind').onchange=()=>{$('model').value='';settings();};
$('external').onchange=()=>{
  $('connections').hidden=$('rolesPanel').hidden=$('external').checked;
  $('run').textContent=$('external').checked?'인계 요청 만들기 →':'작업 시작 →';
};
bind($('discover'),async()=>{
  $('found').replaceChildren();
  add($('found'),'p','연결 찾는 중…');
  const result=await api('discover',{});
  $('found').replaceChildren();
  add($('found'),'p',(result.cli?'OpenCode 감지':'OpenCode 실행 파일 없음')+' · 무료 후보 '+result.free.length+'개 · 로컬 '+result.local.length+'개');
  for(const r of [...result.free.map(model=>({model})),...result.local]){
    add($('found'),'button',r.model+(r.port?' @ '+r.port:''),()=>{
      $('kind').value=r.port?'local':'free';settings();
      $('model').value=r.model;
      if(r.port)$('port').value=r.port;
    });
  }
});
bind($('add'),()=>{
  const kind=$('kind').value,model=$('model').value.trim();
  if(!model)throw Error('모델 ID가 필요합니다.');
  const r={kind,model,confirmed:$('confirmed').checked};
  if(kind==='local')r.port=Number($('port').value);
  else if(!r.confirmed)throw Error('전송 및 요금 조건을 확인하세요.');
  if(!$('expiryWrap').hidden){
    r.expiry=Date.parse($('expiry').value)/1000;
    if(!keys.includes(kind)||!(r.expiry>Date.now()/1000))throw Error('환경 변수와 사용 종료 시각을 확인하세요.');
  }
  routes.push(r);$('model').value='';settings();drawRoutes();
});
bind($('new'),()=>{$('prompt').value='';edit();});
bind($('demo'),async()=>pick((await api('new',{demo:true,project:'체험',prompt:'demo',roles:['demo'],routes:[]})).id));
bind($('run'),async()=>{
  const external=$('external').checked;
  const req={project:$('project').value,prompt:$('prompt').value,roles:external?['웹']:$('roles').value.split(','),
    merge:$('merge').checked,routes:external?[]:routes,external};
  if(!external&&!routes.length)throw Error('먼저 모델을 추가하세요.');
  pick((await api('new',req)).id);
});
bind($('copy'),async()=>{
  try{await navigator.clipboard.writeText($('request').value);notice('인계 요청을 복사했습니다.');}
  catch{ $('request').select();notice('선택한 요청을 복사하세요.');}
});
$('file').onchange=async()=>{
  const f=$('file').files[0];
  if(f&&f.size<1200000)$('response').value=await f.text();
  else notice('파일 크기를 확인하세요.');
};
bind($('import'),async()=>{await api('import',{id:current,text:$('response').value});await refresh();});
bind($('save'),()=>{
  const a=document.createElement('a');
  a.download='shift-'+job.id+'.txt';
  a.href=URL.createObjectURL(new Blob([job.prompt,...job.steps.map(s=>'\n\n['+s.role+']\n'+s.result)],{type:'text/plain'}));
  a.click();setTimeout(()=>URL.revokeObjectURL(a.href),2000);
});
function render(j){
  $('detail').hidden=false;
  $('projectTitle').textContent=j.project+(j.demo?' · 모의 실행':'');
  $('jobTitle').textContent=j.prompt;
  $('actions').replaceChildren();$('steps').replaceChildren();$('log').replaceChildren();
  const states=j.steps.map(s=>s.state);
  function action(text,action){
    add($('actions'),'button',text,async()=>{
      if(['recheck','cancel','resume'].includes(action)&&!confirm(text+'하시겠습니까? 재개 시 이전 요청이 다시 전송될 수 있습니다.'))return;
      await api('control',{id:j.id,action});await refresh();
    });
  }
  if(states.some(s=>!['done','cancelled'].includes(s))){
    if(!j.external){
      if(states.some(s=>['running','queued','waiting'].includes(s)))action('일시정지','pause');
      if(states.some(s=>['paused','review','waiting'].includes(s)))action('재개','resume');
      if(states.some(s=>['review','waiting'].includes(s)))action('한도 재확인','recheck');
    }
    action('취소','cancel');
  }
  if(!j.demo)add($('actions'),'button','후속 작업',()=>{
    const prev=j.steps.filter(s=>s.result).map(s=>s.role+'\n'+s.result).join('\n');
    $('project').value=j.project==='OpenCode'?'후속 작업':j.project;
    $('prompt').value=(j.prompt+'\n\n이전 결과\n'+prev).slice(0,29000)+'\n\n추가 요청\n';
    $('external').checked=j.external;$('external').onchange();
    edit();
  });
  $('packet').hidden=!states.includes('external');
  for(const s of j.steps){
    const card=add($('steps'),'div');card.className='box';
    add(card,'b',s.role+' · '+names[s.state]);
    add(card,'div',[s.model,s.attempt?'시도 '+s.attempt+'회':'',issues[s.reason]||s.reason,s.wake?time(s.wake):''].filter(Boolean).join(' · '));
    if(s.result)add(card,'pre',s.result);
  }
  for(const [at,msg] of [...j.log].reverse())add($('log'),'div',time(at)+'  '+msg);
}
async function refresh(){
  if(busy)return;
  busy=true;
  try{
    const data=await api('jobs');
    $('health').textContent='● 로컬 연결됨';
    $('version').textContent='v'+data.version;
    if(String(keys)!==String(data.keys)){keys=data.keys;settings();}
    const historyKey=current+JSON.stringify(data.jobs);
    if(historyKey!==version){
      $('history').replaceChildren();
      for(const r of data.jobs){
        const state=['review','running','waiting','paused','external','queued','cancelled','done'].find(s=>r.states.includes(s));
        const b=add($('history'),'button',r.project+' · '+names[state]+'\n'+r.title.slice(0,24),()=>pick(r.id));
        if(r.id===current)b.className='selected';
      }
      if(!data.jobs.length)add($('history'),'small','아직 작업이 없습니다.');
      version=historyKey;
    }
    const rows=Object.entries(data.limits).filter(([name,l])=>!name.startsWith('demo:')&&(!l.until||l.until*1000>Date.now()));
    $('limitsPane').hidden=!rows.length;
    $('limits').replaceChildren();
    for(const [name,l] of rows)add($('limits'),'div',name+' · '+(issues[l.reason]||l.reason)+(l.until?' · '+time(l.until):''));
    const id=current, head=data.jobs.find(r=>r.id===id);
    if(head&&(!job||job.rev!==head.rev)){
      const detail=await api('job?id='+id);
      if(id!==current)return;
      job=detail;render(job);
      if(!$('packet').hidden){
        const pkt=await api('packet?id='+id);
        if(id===current)$('request').value=pkt.text;
      }
    }
  }catch(e){$('health').textContent='연결 확인 필요';}
  finally{busy=false;}
}
settings();refresh();setInterval(refresh,800);
