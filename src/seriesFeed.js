export function freshSeries(item, now=Date.now()) {
  if(!item)return false;
  if(!item.autoDiscovered)return true;
  const verified=Date.parse(item.verifiedAt);
  return Number.isFinite(verified)&&verified<=now&&now-verified<=7*86400000;
}
export function isDubbedEdition(item) {
  // Alternate dubbed editions should not consume a slot in the daily list.
  return /配音版|國語配音|中文配音|普通話配音|dubbed/i.test(String(item?.title||''));
}
// A search made for Taiwan dramas is NOT evidence that every title in its
// results was produced in Taiwan. Reject mixed Korean/Hong Kong/Mainland items.
export function isTaiwanDramaCandidate(item) {
  if(item?.type!=='台劇')return true;
  if(item.originVerified===true && ['TW','Taiwan','台灣','臺灣'].includes(item.originCountry))return true;
  const headline=String(item.headline||'');
  return /台劇|臺劇|台灣(原創)?(劇|影集|戲劇)|臺灣(原創)?(劇|影集|戲劇)/.test(headline)
    && !/韓劇|韓星|韓國|韓幣|港劇|台慶劇|TVB|陸劇|中國大陸/.test(headline)
    && headline.includes('《'+item.title+'》');
}
// Scheduled titles remain separate until their premiere is confirmed.
export function selectUpcomingSeries(feed,filter='mine',interests=[],now=Date.now()) {
  const today=new Date(now+8*3600000).toISOString().slice(0,10);
  const seen=new Set();
  return (feed?.recommendations||[]).filter(x=>x?.verified===true&&x.title&&x.platform&&x.description&&interests.includes(x.type)&&(!interests.includes(filter)||x.type===filter)&&!isDubbedEdition(x)&&freshSeries(x,now)&&/^https:\/\//.test(x.releaseSourceUrl||x.url||'')&&(/^\\d{4}-\\d{2}-\\d{2}$/.test(x.releaseDate||'')?x.releaseDate>today:x.releaseStatus==='upcoming')).sort((a,b)=>String(a.releaseDate||'9999').localeCompare(String(b.releaseDate||'9999'))).filter(x=>{const key=x.title.normalize('NFKC').replace(/\s/g,'')+'|'+x.platform;if(seen.has(key))return false;seen.add(key);return true;});
}
export function selectPlatformReleaseLeads(feed,interests=[],now=Date.now()) {
  const known=new Map(),knownTitles=new Set();
  for(const item of feed?.recommendations||[]) if(item?.verified===true&&item.type) {
    for(const title of [item.title,...(item.aliases||[])]) if(title) {known.set(title,item.type);knownTitles.add(title.normalize('NFKC').replace(/\s/g,'').toLowerCase());}
  }
  known.set('信號','韓劇');known.set('艾蜜莉在巴黎','歐美劇');known.set('哈利波特','歐美劇');known.set('哈利波特－神秘的魔法石','歐美劇');
  const movieTitles=new Set(['一一','後來，有個克里夫','沙丘','國寶']);
  const rows=feed?.seriesDiscovery?.releaseCandidates?.length
    ? feed.seriesDiscovery.releaseCandidates
    : (feed?.seriesDiscovery?.releaseNews||[]).flatMap(row=>{
        const headline=String(row.headline||'');
        const matches=[...headline.matchAll(/《([^》]{2,40})》/g)];
        if(matches.length)return matches.map(match=>({...row,title:match[1],type:'待分類'}));
        if(row.platform==='芒果TV') {
          const list=headline.match(/(?:必睇|推薦|片單)[:：]\s*(.+?)(?:\s+-\s+|$)/);
          if(list)return list[1].split(/[/／、]/).map(title=>title.trim()).filter(title=>title.length>=2&&title.length<=40).map(title=>({...row,title,type:/劇集片單|陸劇|國產劇|中國劇/.test(headline)?'陸劇':'待分類'}));
        }
        return [{...row,title:null,type:'待分類'}];
      });
  const categoryPatterns=[['陸劇',/陸劇|中國大陸|中國劇|國產劇|国产剧/],['韓劇',/韓劇|韓國劇/],['台劇',/台劇|臺劇|台灣影集|臺灣影集/],['日劇',/日劇|日本影集/],['歐美劇',/歐美劇|美劇|英劇|歐美影集/],['綜藝',/綜藝|真人秀|實境節目/]];
  const seriesCue=/第[一二三四五六七八九十0-9]+季|季回歸|最終季|影集|劇集|電視劇|新劇|韓劇|陸劇|台劇|臺劇|日劇|歐美劇|美劇|英劇/;
  const movieCue=/電影|神片|院線|票房/;
  const seen=new Set(),out=[];
  for(const row of rows) {
    const published=Date.parse(row.publishedAt||''),age=now-published;
    if(!Number.isFinite(published)||age<0||age>30*86400000)continue;
    const headline=String(row.headline||''),title=row.title||null;
    const at=title?headline.indexOf('《'+title+'》'):-1;
    const context=at>=0?headline.slice(Math.max(0,at-12),Math.min(headline.length,at+title.length+26)):headline;
    const normalizedTitle=String(title||'').normalize('NFKC').replace(/\s/g,'').toLowerCase();
    if(title&&(movieTitles.has(title)||knownTitles.has(normalizedTitle)))continue;
    let type=known.get(title)||null;
    if(title&&!type&&(movieCue.test(context)||!seriesCue.test(context)))continue;
    if(!type)type=categoryPatterns.find(([,pattern])=>pattern.test(context))?.[0]||row.type||'待分類';
    if(!title&&!seriesCue.test(headline))continue;
    if(type!=='待分類'&&!interests.includes(type))continue;
    const canonical=title&&title.startsWith('哈利波特')?'哈利波特':title;
    const key=String(canonical||headline).normalize('NFKC').replace(/\s/g,'')+'|'+String(row.platform||'');
    if(seen.has(key))continue;
    seen.add(key);
    out.push({...row,type,verified:false});
  }
  return out.sort((a,b)=>String(b.publishedAt||'').localeCompare(String(a.publishedAt||'')));
}

export function selectDailySeries(feed, filter='mine', interests=[], now=Date.now()) {
  const eligible=(feed?.recommendations||[]).filter(x=>interests.includes(x?.type)&&x?.verified===true&&x.title&&!isDubbedEdition(x)&&x.platform&&x.description&&freshSeries(x,now)&&dailySeriesEligible(x,now));
  const unique=new Map();
  for(const item of eligible){const titleKey=item.title.normalize('NFKC').replace(/\s/g,'').toLowerCase();const key=item.type==='陸劇'?titleKey+'|'+item.platform:titleKey;if(!unique.has(key)||item.platform==='SBS')unique.set(key,item);}
  const all=[...unique.values()];
  const knownTitles=new Set([...all,...selectUpcomingSeries(feed,filter,interests,now)].flatMap(item=>[item.title,...(item.aliases||[])]).map(title=>title.normalize("NFKC").replace(/\s/g,"").toLowerCase()));
  const matches=x=>interests.includes(x.type)&&(!interests.includes(filter)||x.type===filter);
  const ranked=all.filter(matches).sort((a,b)=>{
    // An official dated premiere takes priority over catalogue-only titles.
    // verifiedAt is a refresh/check timestamp, never a release timestamp.
    const dated=x=>x.releasePrecision==='day'&&recentPremiere(x,now);
    if(dated(a)!==dated(b))return dated(b)-dated(a);
    if(dated(a))return b.releaseDate.localeCompare(a.releaseDate);
    // Undated catalogue works retain their original discovery order instead
    // of jumping to the top every time they are reverified.
    return String(b.firstSeenAt||'').localeCompare(String(a.firstSeenAt||''))
      ||String(a.title).localeCompare(String(b.title),'zh-TW');
  });
  // Separate lists: at most five verified eligible titles from each platform.
  // No global fifteen-title cap and no unverified catalogue cards.
  const grouped=new Map();
  for(const item of ranked){
    if(!grouped.has(item.platform))grouped.set(item.platform,[]);
    if(grouped.get(item.platform).length<5)grouped.get(item.platform).push(item);
  }
  const platformGroups=[...grouped].map(([platform,items])=>({platform,items}));
  const items=platformGroups.flatMap(group=>group.items);
  const candidateMap=new Map();
  const typeByTitle=new Map((feed?.recommendations||[]).filter(x=>x.verified===true).flatMap(x=>[x.title,...(x.aliases||[])].map(t=>[t,x.type])));
  typeByTitle.set('尚公主','陸劇');
  typeByTitle.set('小城良方','陸劇');
  typeByTitle.set('嫁金釵','陸劇');
  for(const raw of [...(feed?.seriesDiscovery?.candidates||[]),...(feed?.chinaDramaNewTitles?.items||[])]){
    if(!raw?.title||isDubbedEdition(raw))continue;
    const x={...raw,type:typeByTitle.get(raw.title)||raw.type||'陸劇'};
    const key=x.title.normalize('NFKC').replace(/\s/g,'').toLowerCase();
    const age=now-Date.parse(x.publishedAt);
    if(!matches(x)||!isTaiwanDramaCandidate(x)||knownTitles.has(key)||!/^https:\/\//.test(x.sourceUrl||'')||!Number.isFinite(age)||age<0||age>30*86400000)continue;
    if(!candidateMap.has(key)||x.publishedAt>candidateMap.get(key).publishedAt)candidateMap.set(key,x);
  }
  const candidates=[...candidateMap.values()].sort((a,b)=>b.publishedAt.localeCompare(a.publishedAt));
  return {all,items,platformGroups,candidates};
}
export function recentPremiere(item,now=Date.now()) {
  if(item?.releasePrecision!=='day'||!/^\d{4}-\d{2}-\d{2}$/.test(item.releaseDate||'')||!/^https:\/\//.test(item.releaseSourceUrl||''))return false;
  const day=Date.parse(item.releaseDate+'T00:00:00Z');
  if(!Number.isFinite(day)||new Date(day).toISOString().slice(0,10)!==item.releaseDate)return false;
  const today=Date.parse(new Date(now+8*3600000).toISOString().slice(0,10)+'T00:00:00Z');
  return day<=today&&today-day<30*86400000;
}
// Unknown premiere dates stay visible; never use the check time as a release date.
export function dailySeriesEligible(item, now=Date.now()) {
  const raw=item?.type==='綜藝'&&item.latestEpisodeDate ? item.latestEpisodeDate : item?.releaseDate;
  const today=new Date(now+8*3600000).toISOString().slice(0,10);
  if(/^\d{4}-\d{2}-\d{2}$/.test(raw||'')) {
    const date=Date.parse(raw+'T00:00:00Z');
    if(Number.isFinite(date)&&new Date(date).toISOString().slice(0,10)===raw)
      return date<=Date.parse(today)&&Date.parse(today)-date<30*86400000;
  }
  // A passed exact premiere date overrides a stale "upcoming" label. If no
  // exact date exists, keep undated upcoming titles out of the daily list.
  if(item?.releaseStatus==='upcoming')return false;
  // A past year is enough evidence that a work exceeds 30 days, except
  // at the year boundary where the exact day could still be recent.
  const year=Number(item?.catalogueYear||(/^\d{4}/.exec(raw||'')||[])[0]);
  if(year&&Date.parse(`${year}-12-31T00:00:00Z`)<Date.parse(today)-29*86400000)return false;
  return true;
}
export function currentWeeklyHot(feed,interests=[],now=Date.now()) {
  const taipei=new Date(now+8*3600000);const day=new Date(Date.UTC(taipei.getUTCFullYear(),taipei.getUTCMonth(),taipei.getUTCDate()));day.setUTCDate(day.getUTCDate()-((day.getUTCDay()+6)%7));const start=day.toISOString().slice(0,10);const end=new Date(day.getTime()+6*86400000).toISOString().slice(0,10);
  const hot=feed?.weeklyHot;
  if(hot?.weekStart!==start||hot?.weekEnd!==end)return [];
  return (hot.items||[]).filter(x=>interests.includes(x.type)&&x.sourceUrl&&Number.isFinite(Date.parse(x.observedAt))&&x.observedAt.slice(0,10)>=start&&x.observedAt.slice(0,10)<=end&&Date.parse(x.observedAt)<=now).sort((a,b)=>Number(!!b.isWeiboMention)-Number(!!a.isWeiboMention)||String(b.observedAt).localeCompare(String(a.observedAt)));
}

