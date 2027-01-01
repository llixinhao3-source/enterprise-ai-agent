// Suggestions only. Never use an example to supply a value absent from the request.
const normalized = text => text.normalize('NFKC').trim()
const stem = f => normalized(f.example).replace(/\s+[A-Za-z0-9-]+$/, '')
const literal = s => s.replace(/[.*+?^$\{\}()|[\]\\]/g, '\\$&')
const datePattern = /(?<!\d)(?:(\d{4})[年/-])?(\d{1,2})[月/-](\d{1,2})(?:日|号)?(?!\d)/g

export function route(text, versions) {
  const t = normalized(text)
  if (!t || /取消|撤销|撤回|不用|不要|不想|不需要|先别|别帮|暂缓|如何|怎么|能否|是否|吗|[?？]/.test(t))
    return {blocked:true, matches:[]}
  const eligible = versions.filter(({spec})=>!(spec.exclusions||[]).some(word=>t.includes(normalized(word))))
  const matches = eligible.filter(({spec}) => {
    const title = normalized(spec.title).replace(/申请$|预约$/, '')
    const vocabulary=[...spec.aliases||[],...spec.terms||[],...spec.phrases||[]]
    return vocabulary.some(word=>normalized(word).length>=2 && t.includes(normalized(word))) ||
      (title.length >= 2 && t.includes(title)) || t.includes(spec.title) ||
      spec.fields.some(f => (f.kind==='text' && stem(f).length>=2 && t.includes(stem(f))) ||
        (f.name.length>=2 && t.includes(f.name) && /[:=]/.test(t)))
  })
  return {blocked:false,matches,eligible}
}

function integer(x) {
  if (/^[1-9]\d{0,8}$/.test(x)) return x
  if (!/^[一二两三四五六七八九]?十[一二三四五六七八九]?$|^[一二两三四五六七八九]$/.test(x)) return ''
  const digit = c => '零一二三四五六七八九'.indexOf(c==='两'?'二':c)
  if (!x.includes('十')) return String(digit(x))
  const [a,b]=x.split('十')
  return String((a?digit(a):1)*10+(b?digit(b):0))
}

export function valid(f,value) {
  const v=value.trim()
  if (!v || v.length>100) return false
  if (f.kind==='integer') return /^[1-9]\d{0,8}$/.test(v)
  if (f.kind==='date') return /^[1-9]\d{3}-\d\d-\d\d$/.test(v) && Number.isFinite(Date.parse(v)) && new Date(v).toISOString().startsWith(v)
  return true
}

export function extract(text,spec) {
  const t=normalized(text)
  const dates=[...t.matchAll(datePattern)]
  return spec.fields.map(f=>{
    const labels=[...t.matchAll(new RegExp(literal(f.name)+'\\s*[:=]\\s*([^,。;\\n]+)','g'))]
    if(labels.length>1)return ''
    if(labels.length){
      const v=labels[0][1].trim()
      return f.kind==='integer'?integer(v):valid(f,v)?v:''
    }
    if(f.kind==='date' && dates.length===1 && spec.fields.filter(x=>x.kind==='date').length===1){
      const [,year,m,d]=dates[0]
      const v=year+'-'+m.padStart(2,'0')+'-'+d.padStart(2,'0')
      return valid(f,v)?v:''
    }
    if(f.kind==='integer'){
      const unit=f.name.match(/(小时|分钟|天|件|份|人|台|张|本|套|箱|个|次)数?$/)?.[1]
      if(!unit || spec.fields.filter(x=>x.kind==='integer'&&x.name.replace(/数$/,'').endsWith(unit)).length!==1)return ''
      const values=[...t.matchAll(new RegExp('(?<![.0-9负+/-])([0-9一二两三四五六七八九十零百]+)\\s*个?'+unit,'g'))]
      return values.length===1&&!/半|到|至|或|改成|改为/.test(t.replaceAll(datePattern,''))?integer(values[0][1]):''
    }
    if(f.kind==='text'){
      const base=stem(f)
      if(base.length<2 || t.split(base).length!==2)return ''
      const tail=t.split(base)[1]
      return base+(tail.match(/^\s*[a-zA-Z][a-zA-Z0-9-]*/)?.[0]||'')
    }
    return ''
  })
}

export function monthDay(text,spec){
  const dates=[...normalized(text).matchAll(datePattern)]
  if(dates.length!==1 || dates[0][1] || spec.fields.filter(f=>f.kind==='date').length!==1)return ''
  const [, ,month,day]=dates[0]
  const suffix=month.padStart(2,'0')+'-'+day.padStart(2,'0')
  return valid({kind:'date'},'2000-'+suffix)?suffix:''
}

// Read-only intents take precedence over form matching. Missing routes never fall through.
export function dispatchIntent(text,signals){
  const t=normalized(text)
  const has=k=>signals[k].some(word=>t.includes(word))
  if(!t||has('unclear'))return 'clarify'
  if(has('cancel'))return has('question')||has('notify')||has('repair')?'clarify':'withdraw'
  if(has('stats'))return has('room')&&/上个?月/.test(t)&&!has('book')&&!has('repair')?'usage':'clarify'
  if(has('question'))return 'lookup'
  if(has('repair'))return has('book')||has('notify')?'clarify':has('devices')||has('room')?'repair':'form'
  if(has('room')&&has('book'))return has('notify')?'bundle':'book'
  if(has('notify'))return 'clarify'
  return 'form'
}
