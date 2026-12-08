const main = document.querySelector('main');
const currentPage = document.body.dataset.page;
const query = new URLSearchParams(location.search);
const today = new Intl.DateTimeFormat('en-CA', {timeZone:'Asia/Kolkata',year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date());
const offset = (date, days) => {
  const value = new Date(date + 'T00:00:00Z');
  value.setUTCDate(value.getUTCDate() + days);
  return value.toISOString().slice(0,10);
};
const format = date => date ? new Intl.DateTimeFormat('en-IN',{dateStyle:'medium',timeZone:'Asia/Kolkata'}).format(new Date(date)) : 'Not specified';
const stamp = date => date ? new Intl.DateTimeFormat('en-IN',{dateStyle:'medium',timeStyle:'short',timeZone:'Asia/Kolkata'}).format(new Date(date)) + ' IST' : 'Pending';
const defaults = {education:'B.Sc.', subject:'Computer Science', postgraduate:'M.Sc. Computer Science', age:'', category:'', years:'', employment:'Administrative experience at an IIT, Accounts and Finance, government procurement and office administration', designation:'', pay:''};
const tracking = ['Interested','Applied','Application pending','Hard copy submitted','Shortlisted','Examination scheduled','Interview scheduled','Completed'];
function stored(key, fallback) {
  try { return JSON.parse(localStorage.getItem('radar-' + key)) ?? fallback; }
  catch { return fallback; }
}
function store(key, value) {
  try { localStorage.setItem('radar-' + key, JSON.stringify(value)); }
  catch { alert('Browser storage is unavailable. Changes could not be saved.'); }
}
let profile = {...defaults, ...stored('profile',{})}, saved = stored('saved',{});
let dataset, institutes, health, names, noticeById;
const institutionType = institute => institute.type || 'IIT';
const institutionTypes = () => [...new Set(institutes.map(institutionType))];
const jobTypes = {'Permanent recruitment':'Permanent',Contractual:'Contract-based',Deputation:'Deputation'};
const jobType = job => jobTypes[job.employment] || 'Verification required';
const e = (tag, props = {}, ...children) => {
  const node = document.createElement(tag);
  for (const [key,value] of Object.entries(props)) {
    if (key.startsWith('on')) node.addEventListener(key.slice(2),value);
    else if (value !== null && value !== undefined) node.setAttribute(key,String(value));
  }
  node.append(...children.flat().filter(v => v !== null && v !== undefined));
  return node;
};
const a = (href, text, css) => e('a',{href,class:css},text);
const official = (url, label, id) => {
  try {
    const u = new URL(url);
    if (u.protocol !== 'https:' || u.username || u.password || u.port ||
        !institutes.find(x => x.id === id)?.domains.some(d => u.hostname === d || u.hostname.endsWith('.' + d))) return null;
    return e('a',{href:u.href,target:'_blank',rel:'noopener noreferrer'},label);
  } catch { return null; }
};
const heading = (title, description) => e('section',{},e('h1',{},title),e('p',{class:'muted'},description));
const block = (title, body, link) => e('section',{},e('div',{class:'section-head'},e('h2',{},title),link),body);
const empty = msg => e('p',{class:'panel muted',role:'status'},msg);
const badge = (s, css='') => e('span',{class:'badge ' + css},s);
const titleFor = id => names.get(id) || id;
const jobURL = job => 'jobs.html?id=' + encodeURIComponent(job.id || job.ad_id);
const status = job => job.cancelled ? 'Cancelled' : !job.deadline ? 'Verification required' : job.deadline < today ? 'Expired' : job.deadline <= offset(today,7) ? 'Closing soon' : 'Active';
const active = job => ['Active','Closing soon'].includes(status(job));
const isNew = job => job.published ? job.published === today : job.first_seen?.slice(0,10) === today;
const priority = /junior assistant|senior assistant|superintendent|accountant|computer (?:operator|assistant)|technical assistant|office assistant|assistant registrar|administrative officer|programmer|system administrator/i;
function relevance(job) {
  const reasons = [];
  let score = 0;
  const add = (points, reason) => { score += points; reasons.push('+' + points + ' ' + reason); };
  if (priority.test(job.title)) add(35,'priority designation');
  if (job.categories.some(c => ['Administrative','Accounts and Finance','Computer and IT','Non-teaching'].includes(c))) add(25,'priority category');
  if (profile.designation && job.title.toLowerCase().includes(profile.designation.toLowerCase())) add(25,'preferred designation');
  if (profile.subject && job.qualification?.toLowerCase().includes(profile.subject.toLowerCase())) add(20,'subject appears in qualification');
  if (profile.pay && job.pay_level === profile.pay) add(10,'preferred pay level');
  if ((/account|finance/i.test(profile.employment) && job.categories.includes('Accounts and Finance')) ||
      (/administrat|procurement/i.test(profile.employment) && job.categories.includes('Administrative'))) add(10,'related employment experience');
  return {score,reasons};
}
function eligibility(job) {
  const genericAge = !profile.category || /^(general|ur|unreserved)$/i.test(profile.category.trim());
  if (profile.age && job.age && genericAge && profile.category && Number(profile.age) > Number(job.age))
    return ['Eligibility criteria not met','Entered age exceeds the extracted unreserved age limit. Check the official cut-off date and relaxations.'];
  const subject = profile.subject.trim().toLowerCase();
  const qualification = (job.qualification || '').toLowerCase();
  const degrees = [profile.education,profile.postgraduate].map(v => v.trim().toLowerCase()).filter(Boolean);
  const minimum = (job.experience || '').match(/^(?:at least |minimum(?: of)? )?(\d{1,2})\s+years?\b/i);
  const experienceMatches = !job.experience || (minimum && profile.years && Number(profile.years) >= Number(minimum[1]));
  if (subject && qualification.includes(subject) && degrees.some(v => qualification.includes(v)) &&
      (!job.age || (profile.age && Number(profile.age) <= Number(job.age))) && experienceMatches)
    return ['Potentially eligible','The degree and subject match extracted text. Review the official advertisement for all remaining conditions.'];
  return ['Additional verification required','Compare all qualifications, experience, reservation, age cut-off and relaxation rules with the official advertisement.'];
}
function saveButton(job, rerender) {
  const button = e('button',{type:'button','aria-pressed':Boolean(saved[job.id])},saved[job.id] ? '★ Saved' : '☆ Save');
  button.addEventListener('click',() => {
    if (saved[job.id]) delete saved[job.id]; else saved[job.id] = {tracking:tracking[0]};
    store('saved',saved);
    button.textContent = saved[job.id] ? '★ Saved' : '☆ Save';
    button.setAttribute('aria-pressed',Boolean(saved[job.id]));
    if (rerender) rerender();
  });
  return button;
}
const fields = [['advertisement_number','Advertisement number'],['published','Publication date'],['vacancies','Vacancies'],['pay_level','Pay level'],['salary','Salary range'],['qualification','Essential qualifications'],['desirable','Desirable qualifications'],['experience','Required experience'],['age','Maximum age'],['reservation','Reservation'],['fee','Application fee'],['start','Application opens'],['deadline','Application deadline'],['hard_copy','Hard-copy deadline'],['exam','Examination'],['interview','Interview'],['instructions','Application instructions'],['confidence','Extraction confidence'],['verified','Last verification']];
function card(job, options={}) {
  const state = status(job), match = relevance(job);
  const details = fields.flatMap(([key,label]) => [
    e('dt',{},label),e('dd',{},key === 'verified' ? stamp(job[key]) : ['published','start','deadline','hard_copy','exam','interview'].includes(key) ? format(job[key]) : job[key] || 'Not specified')
  ]);
  const pages = job.evidence?.qualification || [];
  if (pages.length) details.push(e('dt',{},'Qualification source'),e('dd',{},'PDF page ' + pages.join(', ')));
  const latest = job.versions?.[0]?.kind;
  const updates = (job.updates || []).map(id => noticeById.get(id)).filter(Boolean);
  return e('article',{class:'card'},
    e('div',{class:'row'},badge(state,state==='Cancelled'?'bad':state==='Closing soon'||state==='Verification required'?'warn':active(job)?'ok':''),isNew(job)&&!['Cancelled','Expired'].includes(state)?badge(job.published?'New':'Newly detected'):null,(job.original_deadline || latest==='Deadline extension')?badge('Extended','ok'):null),
    e('p',{class:'meta'},titleFor(job.institute)),e('h3',{},a(jobURL(job),job.title)),
    e('p',{class:'meta'},job.categories.join(' · ') || 'Category requires verification'),
    e('p',{},'Job type · '+jobType(job)),
    e('p',{},job.deadline ? 'Apply by ' + format(job.deadline) : 'Deadline requires verification'),
    options.relevance ? e('p',{class:'meta'},'Relevance ' + match.score + ' points' + (match.reasons.length ? ' · ' + match.reasons.join(' · ') : '')) : null,
    options.eligibility ? e('p',{class:'meta'},eligibility(job).join(' · ')) : null,
    e('details',{},e('summary',{},'Advertisement details'),e('dl',{},details),
      updates.length ? e('ul',{class:'list'},updates.map(u=>e('li',{},official(u.pdf||u.url,u.kind,u.institute)))) : null,
      job.versions?.length > 1 ? e('ul',{class:'list'},job.versions.slice(0,5).map(v=>e('li',{},v.kind + ' · ' + stamp(v.stamp)))) : null),
    e('div',{class:'actions'},official(job.pdf || job.url,job.pdf?'Official PDF':'Official listing',job.institute),official(job.application,'Apply online',job.institute),saveButton(job,options.rerender)),
    options.track ? tracker(job) : null);
}
const grid = (rows, options) => rows.length ? e('div',{class:'grid'},rows.map(row=>card(row,options))) : empty('No matching advertisements in the current dataset.');
const latest = (a,b) => (b.published || b.first_seen).localeCompare(a.published || a.first_seen);
const deadline = (a,b) => (a.deadline || '9999').localeCompare(b.deadline || '9999');
function dashboards() {
  const rows = dataset.jobs, live = rows.filter(active);
  const sourceCount = health.filter(x=>x.successful).length;
  const publishedAds = (from,to) => new Set(rows.filter(j=>j.published>=from && j.published<=to).map(j=>j.ad_id)).size;
  const tile = (value,label) => e('article',{class:'tile'},e('span',{class:'meta'},label),e('strong',{},value));
  const weekStart = offset(today, -((new Date(today+'T00:00:00Z').getUTCDay()+6)%7));
  const search = e('form',{action:'jobs.html'},e('input',{name:'q',type:'search','aria-label':'Search vacancies',placeholder:'Search roles, institutions or advertisement numbers'}),e('button',{type:'submit'},'Search vacancies'));
  const short = live.filter(j=>j.deadline<=offset(today,7)).sort(deadline);
  main.append(e('section',{class:'hero'},e('h1',{},'Academic recruitment dashboard'),e('p',{},'Find official recruitment advertisements, deadlines and updates across India.'),search),
    e('section',{class:'grid stats','aria-label':'Recruitment overview'},
      tile(dataset.updated_at?live.length:'—','Active listings'),tile(dataset.updated_at?publishedAds(today,today):'—','Published today'),
      tile(dataset.updated_at?publishedAds(weekStart,today):'—','Published this week'),tile(dataset.updated_at?short.length:'—','Closing within 7 days'),
      tile(institutes.length,'Institutions configured')),
    e('section',{class:'panel'},e('div',{class:'row'},badge(sourceCount + ' institutions with a successful scan',sourceCount?'ok':'warn'),e('span',{class:'meta'},'Last successful update · ' + stamp(dataset.updated_at)),a('status.html','Source status'))),
    block('Browse by institution type',e('div',{class:'row'},institutionTypes().map(type=>a('jobs.html?type='+encodeURIComponent(type),type,'badge')))),
    block('Recommended vacancies',grid(live.filter(j=>relevance(j).score).sort((a,b)=>relevance(b).score-relevance(a).score).slice(0,3),{relevance:true}),a('settings.html','Edit profile')),
    block('Recently discovered',grid([...rows].sort((a,b)=>b.first_seen.localeCompare(a.first_seen)||latest(a,b)).slice(0,6)),a('jobs.html','Browse all')),
    e('div',{class:'split'},block('Upcoming deadlines',short.length?e('ul',{class:'list panel'},short.slice(0,8).map(j=>e('li',{},a(jobURL(j),j.title),e('div',{class:'meta'},titleFor(j.institute)+' · '+format(j.deadline))))):empty('No confirmed deadlines in the next seven days.')),
    block('Institute statistics',e('ul',{class:'list panel'},institutes.map(i=>{
      const scan = health.find(h=>h.id===i.id);
      const known = live.filter(j=>j.institute===i.id).length;
      return e('li',{},a('institutes.html?iit='+i.id,i.name),e('div',{class:'meta'},(known || scan?.status==='Successful' ? known+' active listings' : 'Active count unavailable') + ' · ' + (scan?.status || 'Pending')));
    })))));
}
function select(label,name,choices,value,onchange) {
  const input = e('select',{name,'aria-label':label,onchange:event=>onchange(event.target.value)},choices.map(choice=> {
    const [key,title] = Array.isArray(choice)?choice:[choice,choice];
    return e('option',{value:key,selected:key===value?'':null},title);
  }));
  return e('label',{},label,input);
}
function input(label,name,value,onchange,type='text') {
  return e('label',{},label,e('input',{name,value,type,oninput:event=>onchange(event.target.value)}));
}
function tracker(job) {
  return select('Application status','track',tracking,saved[job.id]?.tracking,value=>{
    saved[job.id].tracking=value;
    store('saved',saved);
  });
}
function table(rows, refresh, tracked) {
  const columns = ['Post','Institute','Job type','Deadline','Status','Save'];
  if (tracked) columns.push('Application status');
  return e('div',{class:'scroll'},e('table',{class:'table'},
    e('thead',{},e('tr',{},columns.map(x=>e('th',{scope:'col'},x)))),
    e('tbody',{},rows.map(j=>e('tr',{},e('td',{},a(jobURL(j),j.title)),e('td',{},titleFor(j.institute)),e('td',{},jobType(j)),e('td',{},format(j.deadline)),e('td',{},status(j)),e('td',{},saveButton(j,refresh)),tracked?e('td',{},tracker(j)):null)))));
}
function jobList(tracked=false) {
  const id = query.get('id'), one = dataset.jobs.find(j=>j.id===id);
  if (one && !tracked) {
    main.append(heading(one.title,titleFor(one.institute)), grid([one],{relevance:true,eligibility:true}),a('jobs.html','All vacancies'));
    return;
  }
  const options = {q:query.get('q')||'', iit:query.get('iit')||'', type:query.get('type')||'', category:query.get('category')||'', qualification:'', pay:'', employment:'', deadline:'', published:'', state:'', sort:'latest', view:'Cards'};
  const typesById = new Map(institutes.map(i=>[i.id,institutionType(i)]));
  let number = 1;
  const results = e('div'), controls = e('div',{class:'filters'});
  const sorters = {latest,deadline:(a,b)=>Number(active(b))-Number(active(a))||deadline(a,b),pay:(a,b)=>(parseInt(b.pay_level)||0)-(parseInt(a.pay_level)||0),institute:(a,b)=>titleFor(a.institute).localeCompare(titleFor(b.institute)),relevance:(a,b)=>relevance(b).score-relevance(a).score};
  const choices = data => [['','All'],...data];
  const unique = xs => [...new Set(xs.filter(Boolean))].sort();
  const change = key => value => { options[key]=value; number=1; render(); };
  const controlsList = [
    input('Search','q',options.q,change('q'),'search'),
    select('Institution type','type',choices(institutionTypes()),options.type,change('type')),
    select('Institute','iit',choices(institutes.map(i=>[i.id,i.name])),options.iit,change('iit')),
    select('Category','category',choices(['Accounts and Administrative',...unique(dataset.jobs.flatMap(j=>j.categories))]),options.category,change('category')),
    input('Qualification','qualification','',change('qualification')),
    select('Pay level','pay',choices(unique(dataset.jobs.map(j=>j.pay_level))),'',change('pay')),
    select('Job type','employment',choices([...Object.values(jobTypes),'Verification required']),'',change('employment')),
    input('Deadline on or before','deadline','',change('deadline'),'date'),
    input('Published on or after','published','',change('published'),'date'),
    select('Status or match','state',choices(['Active','Expired','New','Saved','Potentially eligible','Verification required','Cancelled']),'',change('state')),
    select('Sort by','sort',[['latest','Latest advertisements'],['deadline','Upcoming deadlines'],['pay','Highest pay level'],['institute','Institute name'],['relevance','Candidate relevance']],'latest',change('sort')),
    select('View','view',['Cards','Table'],'Cards',change('view'))];
  controls.append(...controlsList);
  main.append(heading(tracked?'Saved jobs':'All vacancies',tracked?'Track applications stored on this browser.':'Search official advertisements by role, institute and recruitment criteria.'),controls,results);
  function render() {
    const matches = dataset.jobs.filter(j=>{
      const hay = [j.title,j.advertisement,titleFor(j.institute),j.advertisement_number,j.qualification,...j.categories].join(' ').toLowerCase();
      const cat = options.category==='Accounts and Administrative' ? j.categories.some(x=>['Accounts and Finance','Administrative'].includes(x)) : j.categories.includes(options.category);
      const state = {'Active':active(j),'Expired':status(j)==='Expired','New':isNew(j),'Saved':Boolean(saved[j.id]),'Potentially eligible':eligibility(j)[0]==='Potentially eligible','Verification required':status(j)==='Verification required','Cancelled':j.cancelled};
      return (!tracked || saved[j.id]) && (!options.state || state[options.state]) &&
        (!options.iit || j.institute===options.iit) && (!options.type || typesById.get(j.institute)===options.type) && (!options.category || cat) &&
        (!options.q || hay.includes(options.q.trim().toLowerCase())) &&
        (!options.qualification || (j.qualification||'').toLowerCase().includes(options.qualification.toLowerCase())) &&
        (!options.pay || j.pay_level===options.pay) && (!options.employment || jobType(j)===options.employment) &&
        (!options.deadline || j.deadline && j.deadline<=options.deadline) && (!options.published || j.published && j.published>=options.published);
    }).sort(sorters[options.sort]);
    const refresh = tracked || options.state==='Saved' ? render : null;
    const pages = Math.max(1,Math.ceil(matches.length/18));
    number=Math.min(number,pages);
    const visible=matches.slice((number-1)*18,number*18);
    results.replaceChildren(e('p',{class:'meta',role:'status'},matches.length+' matching listings · Page '+number+' of '+pages),
      options.view==='Table' && visible.length ? table(visible,refresh,tracked) : grid(visible,{track:tracked,relevance:options.sort==='relevance',eligibility:options.state==='Potentially eligible',rerender:refresh}),
      pages>1?e('div',{class:'row page-controls'},e('button',{disabled:number===1?'':null,onclick:()=>{number--;render();}},'Previous'),e('button',{disabled:number===pages?'':null,onclick:()=>{number++;render();}},'Next')):e('span'));
  }
  render();
}
function sourcePanel(i) {
  const row = health.find(x=>x.id===i.id);
  const sources = row?.sources?.length ? row.sources : i.urls.map(url=>({url,status:'Manual verification required',detail:'Automated scan pending'}));
  return e('article',{class:'panel'},e('h3',{},i.name),badge(row?.status||'Manual verification required',row?.status==='Successful'?'ok':'warn'),
    e('p',{class:'meta'},'Last successful scan · '+stamp(row?.successful)),
    e('ul',{class:'list'},sources.map(s=>e('li',{},official(s.url,'Official recruitment source',i.id),
      e('div',{class:'meta'},s.status+' · '+(s.discovered==null?'Count unavailable':s.discovered+' advertisements discovered')),
      s.detail?e('div',{class:'meta'},s.detail):null))));
}
function institutePage() {
  const selected = institutes.find(x=>x.id===query.get('iit'));
  main.append(heading(selected?.name||'Recruitment by institution',selected?institutionType(selected)+' · Official sources, vacancies and recruitment notices.':'Choose an institution to view its recruitment activity.'));
  if (!selected) {
    for (const type of institutionTypes()) {
      const cards = institutes.filter(i=>institutionType(i)===type).map(i=>e('article',{class:'panel'},e('h3',{},a('institutes.html?iit='+i.id,i.name)),e('p',{class:'meta'},health.find(h=>h.id===i.id)?.status||'Pending')));
      main.append(block(type,e('div',{class:'grid'},cards),a('jobs.html?type='+encodeURIComponent(type),'Browse vacancies')));
    }
    return;
  }
  const rows = dataset.jobs.filter(j=>j.institute===selected.id);
  main.append(sourcePanel(selected),block('Active vacancies',grid(rows.filter(active).sort(deadline).slice(0,12))),
    block('Recent advertisements',grid([...rows].sort(latest).slice(0,9)),a('jobs.html?iit='+selected.id,'All institute listings')),
    block('Expired vacancies',grid(rows.filter(j=>status(j)==='Expired').sort(latest).slice(0,9))),
    block('Latest corrigenda and notices',notices(selected.id)));
}
function notices(id) {
  const rows = dataset.notices.filter(n=>!id||id===n.institute).slice(0,15);
  return rows.length ? e('ul',{class:'list panel'},rows.map(n=>e('li',{},badge(n.kind),e('div',{},official(n.pdf||n.url,n.title,n.institute)),e('p',{class:'meta'},titleFor(n.institute))))) : empty('No notices in the current dataset.');
}
const profileFields = [['education','Educational qualification'],['subject','Graduation subject'],['postgraduate','Postgraduate qualifications'],['age','Age','number'],['category','Category (e.g. UR, SC, OBC-NCL)'],['years','Work experience (years)','number'],['employment','Current employment and experience'],['designation','Preferred job designation'],['pay','Preferred pay level']];
function profileForm(check=false) {
  const output=e('div'), message=e('span',{role:'status',class:'meta'});
  const form=e('form',{class:'panel',onsubmit:event=>{
    event.preventDefault();
    profile={...defaults,...Object.fromEntries(new FormData(form))};
    store('profile',profile);
    message.textContent='Profile saved on this browser.';
    if(check) show();
  }},e('div',{class:'form-grid'},profileFields.map(([key,label,type='text'])=>e('label',{},label,e('input',{name:key,type,value:profile[key],min:type==='number'?0:null,max:key==='age'?120:null})))),
  e('div',{class:'row'},e('button',{class:'primary'},check?'Save and check eligibility':'Save profile'),message));
  main.append(heading(check?'Eligibility checker':'Settings',check?'Compare your profile with extracted criteria. Review the official advertisement for a final decision.':'Edit the candidate profile used for relevance and eligibility. It is stored in this browser.'),form,output);
  function show() {
    const rows=dataset.jobs.filter(active).sort((a,b)=>relevance(b).score-relevance(a).score);
    output.replaceChildren(...['Potentially eligible','Additional verification required','Eligibility criteria not met'].map(label=>{
      const group=rows.filter(j=>eligibility(j)[0]===label);
      return block(label+' ('+group.length+')',grid(group.slice(0,9),{eligibility:true,relevance:true}),group.length>9?a('jobs.html','All vacancies'):null);
    }));
  }
  if(check)show();
}
function calendar() {
  const out=e('div'), month=e('input',{type:'month',value:today.slice(0,7),'aria-label':'Calendar month',onchange:()=>render()});
  main.append(heading('Deadline calendar','Application, hard-copy, examination and interview dates from official sources.'),month,out);
  function render() {
    if(!month.value)return;
    const start=new Date(month.value+'-01T00:00:00Z');
    const days=new Date(Date.UTC(start.getUTCFullYear(),start.getUTCMonth()+1,0)).getUTCDate();
    const events=new Map();
    for(const j of [...dataset.jobs.filter(j=>!j.cancelled),...dataset.notices]){
      for(const [key,label] of [['deadline',j.original_deadline||j.kind==='Deadline extension'?'Extended deadline':'Application deadline'],['hard_copy','Hard-copy deadline'],['exam','Examination'],['interview','Interview']]){
        if(!j[key]?.startsWith(month.value) || j.kind && !['Deadline extension','Examination scheduled','Interview scheduled'].includes(j.kind))continue;
        const link=j.id?a(jobURL(j),j.title):official(j.pdf||j.url,j.title,j.institute);
        const values=events.get(j[key])||[];
        values.push({label,link}); events.set(j[key],values);
      }
    }
    const cells=['Mon','Tue','Wed','Thu','Fri','Sat','Sun'].map(d=>e('div',{class:'weekday'},d));
    for(let i=0;i<(start.getUTCDay()+6)%7;i++)cells.push(e('div'));
    for(let day=1;day<=days;day++){
      const key=offset(month.value+'-01',day-1), count=events.get(key)?.length||0;
      cells.push(e('div',{class:'day'},String(day),count?e('a',{href:'#d'+key,'aria-label':format(key)+', '+count+' events'},String(count)):null));
    }
    out.replaceChildren(e('div',{class:'calendar','aria-label':'Month overview'},cells),events.size?e('ul',{class:'list panel'},[...events].sort(([a],[b])=>a.localeCompare(b)).map(([date,items])=>e('li',{id:'d'+date},e('strong',{},format(date)),items.map(x=>e('div',{},x.label+' · ',x.link))))):empty('No confirmed events for this month.'));
  }
  render();
}
const theme=document.querySelector('#theme');
function setTheme(dark) {
  document.documentElement.dataset.theme=dark?'dark':'light';
  theme.setAttribute('aria-pressed',dark);
}
setTheme(stored('dark',matchMedia('(prefers-color-scheme: dark)').matches));
theme.addEventListener('click',()=>{const dark=document.documentElement.dataset.theme!=='dark';setTheme(dark);store('dark',dark);});
const menu=document.querySelector('#menu'), sidebar=document.querySelector('#sidebar');
menu.addEventListener('click',()=>menu.setAttribute('aria-expanded',sidebar.classList.toggle('open')));
document.addEventListener('keydown',event=>{if(event.key==='Escape'&&sidebar.classList.contains('open')){sidebar.classList.remove('open');menu.setAttribute('aria-expanded','false');menu.focus();}});
async function load() {
  try {
    [dataset,institutes,health] = await Promise.all(['jobs','institutes','status'].map(async name=>{
      const response=await fetch('data/'+name+'.json',{cache:'no-cache'});
      if(!response.ok)throw new Error('Dataset unavailable');
      return response.json();
    }));
    names=new Map(institutes.map(i=>[i.id,i.name]));
    noticeById=new Map(dataset.notices.map(n=>[n.ad_id,n]));
    main.replaceChildren();
    const views={index:dashboards,jobs:()=>jobList(),saved:()=>jobList(true),institutes:institutePage,
      eligibility:()=>profileForm(true),settings:()=>profileForm(false),calendar,status:()=>{
        main.append(heading('System status','A failed or incomplete scan leaves previous records available. Source counts describe only the latest scan.'),e('div',{class:'grid'},institutes.map(sourcePanel)),block('Recent recruitment updates',notices()));
      }};
    views[currentPage]();
  }catch(error){
    console.error(error);
    main.replaceChildren(heading('Recruitment data unavailable','The site could not load its recruitment dataset.'),e('button',{onclick:()=>location.reload()},'Retry'));
  }finally{main.removeAttribute('aria-busy');}
}
load();

