import test from 'node:test';
import assert from 'node:assert/strict';
import { freshSeries } from '../src/seriesFeed.js';
const now=Date.parse('2026-10-26T17:00:00+08:00');
test('automatic titles expire after seven days while manual titles remain',()=>{
 assert.equal(freshSeries({autoDiscovered:true,verifiedAt:'2026-10-26T16:00:00+08:00',releasePrecision:'day',releaseDate:'2026-10-18',releaseSourceUrl:'https://example.com/release'},now),true);
 for(const verifiedAt of [undefined,'bad','2026-10-18T16:00:00+08:00','2026-10-27T16:00:00+08:00'])assert.equal(freshSeries({autoDiscovered:true,verifiedAt},now),false);
 assert.equal(freshSeries({},now),true);
});
import { selectDailySeries, selectUpcomingSeries } from '../src/seriesFeed.js';
const feed={recommendations:[{id:'tw',title:'新手上路',type:'台劇',platform:'Netflix',description:'synopsis',verified:true,autoDiscovered:true,verifiedAt:'2026-10-26T16:00:00+08:00',releasePrecision:'day',releaseDate:'2026-10-18',releaseSourceUrl:'https://example.com/release'},{id:'kr',title:'韓劇新片',type:'韓劇',platform:'Netflix',description:'synopsis',verified:true,autoDiscovered:true,verifiedAt:'2026-10-26T16:00:00+08:00',releasePrecision:'day',releaseDate:'2026-10-18',releaseSourceUrl:'https://example.com/release'}]};
test('no drama interest means no recommendations or candidates even with all filter',()=>{
 for(const interests of [[],['棒球'],['棒球','籃球']]){
  const result=selectDailySeries(feed,'all',interests,now);
  assert.equal(result.all.length,0);assert.equal(result.items.length,0);assert.equal(result.candidates.length,0);
 }
});
test('single and multiple interests are a strict boundary for every filter',()=>{
 assert.equal(selectDailySeries(feed,'mine',['陸劇'],now).items.length,0);
 assert.deepEqual(selectDailySeries(feed,'mine',['台劇'],now).items.map(x=>x.type),['台劇']);
 assert.deepEqual(selectDailySeries(feed,'韓劇',['台劇'],now).items.map(x=>x.type),['台劇']);
 assert.equal(selectDailySeries(feed,'mine',['台劇','韓劇'],now).items.length,2);
 assert.deepEqual(selectDailySeries(feed,'韓劇',['台劇','韓劇'],now).items.map(x=>x.type),['韓劇']);
 const data={...feed,seriesDiscovery:{candidates:[{title:'陸劇線索',type:'陸劇',sourceUrl:'https://example.com/news',publishedAt:'2026-10-26T16:00:00+08:00'},{title:'台劇線索',type:'台劇',sourceUrl:'https://example.com/news',publishedAt:'2026-10-26T16:00:00+08:00'}]}};
 assert.deepEqual(selectDailySeries(data,'all',['陸劇'],now).candidates.map(x=>x.type),['陸劇']);
});
test('current-year manual titles join the unified list and title duplicates/news are removed',()=>{
 const data={recommendations:[...feed.recommendations,{id:'manual',title:'陸劇作品',type:'陸劇',platform:'愛奇藝',description:'synopsis',verified:true,releasePrecision:'day',releaseDate:'2026-10-19',releaseSourceUrl:'https://example.com/release'},{...feed.recommendations[0],id:'duplicate',platform:'其他平台'},{id:'old',title:'往年作品',type:'台劇',platform:'Netflix',description:'synopsis',verified:true,releaseDate:'2025-10-01'}],seriesDiscovery:{candidates:[{title:'新手上路',type:'台劇',sourceUrl:'https://example.com/news',publishedAt:'2026-10-26T16:00:00+08:00'},{title:'新片線索',type:'陸劇',sourceUrl:'https://example.com/news',publishedAt:'2026-10-26T16:00:00+08:00'}]}};
 const result=selectDailySeries(data,'mine',['台劇','韓劇','陸劇'],now);
 assert.equal(result.items.length,3);assert.equal(result.items.filter(x=>x.title==='新手上路').length,1);
 assert.equal(selectDailySeries(data,'陸劇',['陸劇'],now).items.length,1);
 assert.deepEqual(result.candidates.map(x=>x.title),['新片線索']);
});

import {recentPremiere,currentWeeklyHot} from '../src/seriesFeed.js';
test('new means a sourced premiere in last 30 days, not this year or a fresh check',()=>{
 const base={releasePrecision:'day',releaseDate:'2026-10-16',releaseSourceUrl:'https://example.com/evidence'};
 assert.equal(recentPremiere(base,now),true);
 for(const patch of [{releaseDate:'2026-02-06'},{releaseDate:'2026-09-26'},{releaseDate:'2026-10-27'},{releaseDate:'2026-02-31'},{releasePrecision:'year'},{releaseSourceUrl:undefined}])assert.equal(recentPremiere({...base,...patch},now),false);
 assert.equal(recentPremiere({...base,releaseDate:'2026-09-27'},now),true);
});
test('weekly topics reject prior week, future reports and unrelated interests',()=>{
 const hot={weekStart:'2026-10-26',weekEnd:'2026-11-01',items:[{title:'current',type:'陸劇',sourceUrl:'https://example.com',observedAt:'2026-10-26T16:00:00+08:00'},{title:'old',type:'陸劇',sourceUrl:'https://example.com',observedAt:'2026-10-25T16:00:00+08:00'},{title:'future',type:'陸劇',sourceUrl:'https://example.com',observedAt:'2026-10-27T16:00:00+08:00'},{title:'other',type:'台劇',sourceUrl:'https://example.com',observedAt:'2026-10-26T16:00:00+08:00'}]};
 assert.deepEqual(currentWeeklyHot({weeklyHot:hot},['陸劇'],now).map(x=>x.title),['current']);
 assert.deepEqual(currentWeeklyHot({weeklyHot:{...hot,weekStart:'2026-10-19',weekEnd:'2026-10-25'}},['陸劇'],now),[]);
});

import {dailySeriesEligible} from '../src/seriesFeed.js';
test('past premiere dates leave upcoming status and enter the daily list',()=>{
 const now=Date.parse('2026-12-10T08:00:00+08:00');
 const past={id:'past-premiere',title:'雲初令',type:'陸劇',platform:'愛奇藝',description:'official synopsis',verified:true,releasePrecision:'day',releaseDate:'2026-12-09',releaseStatus:'upcoming',releaseSourceUrl:'https://example.com/official'};
 const future={...past,id:'future-premiere',title:'新聊齋',platform:'WeTV',releaseDate:'2026-12-16'};
 const undated={...past,id:'undated-premiere',title:'待定新劇',platform:'優酷',releaseDate:undefined,releasePrecision:undefined};
 const feed={recommendations:[past,future,undated]};
 assert.deepEqual(selectDailySeries(feed,'陸劇',['陸劇'],now).items.map(x=>x.title),['雲初令']);
 assert.deepEqual(selectUpcomingSeries(feed,'陸劇',['陸劇'],now).map(x=>x.title),['新聊齋','待定新劇']);
 assert.equal(dailySeriesEligible(past,now),true);
 assert.equal(dailySeriesEligible(future,now),false);
 assert.equal(dailySeriesEligible(undated,now),false);
});

test('unknown dates remain visible while known old and future releases are excluded',()=>{
 assert.equal(dailySeriesEligible({releasePrecision:'year',catalogueYear:2026},now),true);
 assert.equal(dailySeriesEligible({},now),true);
 assert.equal(dailySeriesEligible({releaseDate:'2026-09-26'},now),false);
 assert.equal(dailySeriesEligible({releaseDate:'2026-09-27'},now),true);
 assert.equal(dailySeriesEligible({catalogueYear:2025},now),false);
 assert.equal(dailySeriesEligible({releaseDate:'2026-10-27'},now),false);
 assert.equal(dailySeriesEligible({type:'綜藝',releaseDate:'2026-01-01',latestEpisodeDate:'2026-10-25'},now),true);
 assert.equal(dailySeriesEligible({type:'綜藝',latestEpisodeDate:'2026-09-01'},now),false);
 const unknown={id:'jp',title:'日劇日期待確認',type:'日劇',platform:'Netflix',description:'official',verified:true};
 assert.equal(selectDailySeries({recommendations:[unknown]},'mine',['日劇'],now).items.length,1);
 assert.equal(selectDailySeries({recommendations:[unknown]},'mine',['棒球'],now).items.length,0);
});

test('connect both candidate feeds, correct mixed-article category, keep 30 days and deduplicate verified works',()=>{
 const now=Date.parse('2026-10-28T12:00:00+08:00');
 const data={recommendations:[{title:'嫁金釵',type:'陸劇',platform:'Netflix',description:'official',verified:true,releaseDate:'2026-10-16'}],
 seriesDiscovery:{candidates:[{title:'尚公主',type:'台劇',publishedAt:'2026-10-23T12:00:00+08:00',sourceUrl:'https://example.com/news'}]},
 chinaDramaNewTitles:{items:[{title:'尚公主',publishedAt:'2026-10-23T15:00:00+08:00',sourceUrl:'https://example.com/new'},{title:'嫁金釵',publishedAt:'2026-10-23T15:00:00+08:00',sourceUrl:'https://example.com/new'},{title:'過期線索',publishedAt:'2026-09-01T15:00:00+08:00',sourceUrl:'https://example.com/old'}]}};
 const result=selectDailySeries(data,'mine',['陸劇'],now);
 assert.deepEqual(result.items.map(x=>x.title),['嫁金釵']);
 assert.deepEqual(result.candidates.map(x=>[x.title,x.type]),[['尚公主','陸劇']]);
 assert.equal(selectDailySeries(data,'mine',['台劇'],now).candidates.length,0);
 assert.equal(selectDailySeries(data,'mine',[],now).candidates.length,0);
});

test('SBS translated official title replaces duplicate catalogue card only for Korean interests',()=>{
 const title='Doctor X：白色黑手黨時代';
 const base={title,type:'韓劇',description:'translated',verified:true,releaseDate:'2026-10-09'};
 const feed={recommendations:[{...base,id:'netflix-auto-1',platform:'Netflix'},{...base,id:'sbs-auto-doctorx',platform:'SBS',originalTitle:'닥터X : 하얀 마피아의 시대'}]};
 const result=selectDailySeries(feed,'mine',['韓劇'],Date.parse('2026-10-28T12:00:00+08:00'));
 assert.equal(result.items.length,1);assert.equal(result.items[0].platform,'SBS');
 assert.equal(selectDailySeries(feed,'mine',['陸劇'],Date.parse('2026-10-28T12:00:00+08:00')).items.length,0);
});

test('latest daily list has five items per platform and excludes dubbed editions',()=>{
 const now=Date.parse('2026-11-06T10:00:00+08:00');
 const entries=Array.from({length:20},(_,i)=>({
  id:'drama-'+i,title:'陸劇新作'+i,type:'陸劇',platform:'WeTV',description:'synopsis',
  verified:true,releasePrecision:'year',catalogueYear:2026,
  firstSeenAt:new Date(now-(20-i)*60000).toISOString()
 }));
 entries.push({...entries[0],id:'dubbed',title:'陸劇新作配音版',firstSeenAt:new Date(now).toISOString()});
 const result=selectDailySeries({recommendations:entries},'陸劇',['陸劇'],now);
 assert.equal(result.items.length,5);
 assert.equal(result.platformGroups.length,1);
 assert.equal(result.platformGroups[0].items.length,5);
 assert.equal(result.all.length,20);
 assert.ok(result.items.every(x=>!x.title.includes('配音版')));
 assert.equal(result.items[0].title,'陸劇新作19');
 assert.equal(result.items[4].title,'陸劇新作15');
});

test('five per platform without admitting unverified catalogue candidates',()=>{
 const now=Date.parse('2026-11-11T20:00:00+08:00');
 const wetv=Array.from({length:22},(_,i)=>({id:'wetv-'+i,title:'WeTV 劇'+i,type:'陸劇',platform:'WeTV',description:'verified synopsis',verified:true,catalogueYear:2026,firstSeenAt:new Date(now-i*1000).toISOString()}));
 const iqiyi={id:'iqiyi',title:'愛奇藝已核實新劇',type:'陸劇',platform:'愛奇藝',description:'verified synopsis',verified:true,releaseDate:'2026-11-01',firstSeenAt:'2026-11-01T12:00:00+08:00'};
 const manga={id:'mango',title:'芒果TV已核實新劇',type:'陸劇',platform:'芒果TV',description:'verified synopsis',verified:true,releaseDate:'2026-11-02',firstSeenAt:'2026-11-02T12:00:00+08:00'};
 const candidate={title:'HBO 未核實作品',platform:'HBO Max',type:'陸劇',description:'pending',verified:false};
 const result=selectDailySeries({recommendations:[...wetv,iqiyi,manga,candidate]},'陸劇',['陸劇'],now);
 assert.equal(result.items.length,7);
 assert.deepEqual(new Set(result.items.map(x=>x.platform)),new Set(['WeTV','愛奇藝','芒果TV']));
 assert.deepEqual(result.platformGroups.map(x=>x.platform),['WeTV','芒果TV','愛奇藝']);
 assert.ok(!result.items.some(x=>x.title==='HBO 未核實作品'));
 assert.equal(result.items.filter(x=>x.platform==='WeTV').length,5);
});

test('evidenced release dates precede undated titles regardless of daily verification time',()=>{
 const now=Date.parse('2026-11-16T06:30:00+08:00');
 const base={type:'陸劇',platform:'WeTV',description:'verified synopsis',verified:true,autoDiscovered:true,verifiedAt:'2026-11-16T06:25:00+08:00',catalogueYear:2026};
 const titles=[
  {...base,id:'old-undated',title:'美人餘',firstSeenAt:'2026-10-28T10:00:00+08:00'},
  {...base,id:'new-undated',title:'新發現作品',firstSeenAt:'2026-11-14T10:00:00+08:00'},
  {...base,id:'dated',title:'正式首播新劇',releasePrecision:'day',releaseDate:'2026-11-15',releaseSourceUrl:'https://example.com/official'}
 ];
 const list=selectDailySeries({recommendations:titles},'陸劇',['陸劇'],now).items;
 assert.deepEqual(list.map(x=>x.title),['正式首播新劇','新發現作品','美人餘']);
});

test('same drama can appear once on each verified platform',()=>{
 const now=Date.parse('2026-11-16T06:30:00+08:00');
 const base={title:'兩平台同步新劇',type:'陸劇',description:'verified synopsis',verified:true,
 releasePrecision:'day',releaseDate:'2026-11-15',releaseSourceUrl:'https://example.com/official'};
 const result=selectDailySeries({recommendations:[{...base,id:'a',platform:'WeTV'},{...base,id:'b',platform:'愛奇藝'}]},'陸劇',['陸劇'],now);
 assert.deepEqual(result.items.map(x=>x.platform),['WeTV','愛奇藝']);
});

test('Taiwan drama news rejects Korean, Mainland and Hong Kong titles mislabeled by search',()=>{
 const now=Date.parse('2026-11-16T10:00:00+08:00');
 const sample=(title,headline)=>({title,type:'台劇',headline,sourceUrl:'https://example.com/news',publishedAt:'2026-11-14T07:30:00+08:00'});
 const feed={seriesDiscovery:{candidates:[
   sample('夢響年代','砸800億韓幣！宋慧喬、孔劉《夢響年代》定檔12月'),
   sample('淚之女王','韓星網：金高銀新劇《淚之女王》編劇'),
   sample('今天是太陽雨','楊超越主演《今天是太陽雨》登Netflix'),
   sample('玫瑰戰爭','台慶劇《玫瑰戰爭》今晚開播'),
   sample('真正台灣新劇','台灣原創影集《真正台灣新劇》正式開播')
 ]}};
 assert.deepEqual(selectDailySeries(feed,'台劇',['台劇'],now).candidates.map(x=>x.title),['真正台灣新劇']);
 assert.equal(selectDailySeries(feed,'台劇',['韓劇'],now).candidates.length,0);
});


import { selectPlatformReleaseLeads } from '../src/seriesFeed.js';
test('monthly platform sources are surfaced as unverified leads, not promoted to confirmed dramas',()=>{
 const now=Date.parse('2026-12-04T12:00:00+08:00');
 const feed={recommendations:[{title:'已核實陸劇',aliases:['已核實陸劇別名'],type:'陸劇',verified:true}],
  seriesDiscovery:{releaseCandidates:[
   {title:'新陸劇線索',type:'陸劇',platform:'WeTV',headline:'WeTV 12月新劇《新陸劇線索》',sourceUrl:'https://example.com/wetv',publishedAt:'2026-12-03T12:00:00+08:00',verified:false},
   {title:'韓劇線索',type:'韓劇',platform:'Netflix',headline:'Netflix 12月片單《韓劇線索》',sourceUrl:'https://example.com/netflix',publishedAt:'2026-12-03T12:00:00+08:00',verified:false},
   {title:'沙丘',type:'待分類',platform:'Netflix',headline:'GQ片單：《沙丘》與《國寶》影集電影看不完',sourceUrl:'https://example.com/movie',publishedAt:'2026-12-03T12:30:00+08:00',verified:false},
   {title:'過期線索',type:'陸劇',platform:'優酷',sourceUrl:'https://example.com/old',publishedAt:'2026-10-01T12:00:00+08:00'},
   {title:'已核實陸劇',type:'陸劇',platform:'WeTV',sourceUrl:'https://example.com/duplicate',publishedAt:'2026-12-03T12:00:00+08:00'}
  ]}};
 const leads=selectPlatformReleaseLeads(feed,['陸劇'],now);
 assert.deepEqual(leads.map(x=>x.title),['新陸劇線索']);
 assert.ok(leads.every(x=>x.verified===false));
 assert.deepEqual(selectPlatformReleaseLeads(feed,['韓劇'],now).map(x=>x.title),['韓劇線索']);
});
test('monthly source headlines remain visible when the backend has not generated release candidates yet',()=>{
 const now=Date.parse('2026-12-04T12:00:00+08:00');
 const feed={seriesDiscovery:{releaseNews:[
  {platform:'Netflix',headline:'Netflix 12月韓劇片單：《夢響年代》年度新劇壓軸登場',sourceUrl:'https://example.com/news',publishedAt:'2026-12-03T12:00:00+08:00'}
 ]}};
 const leads=selectPlatformReleaseLeads(feed,['韓劇'],now);
 assert.equal(leads.length,1);assert.equal(leads[0].title,'夢響年代');assert.equal(leads[0].type,'韓劇');
});


test('frontend fallback extracts Mango TV slash-separated upcoming drama titles',()=>{
 const now=Date.parse('2026-12-04T12:00:00+08:00');
 const feed={seriesDiscovery:{releaseNews:[{platform:'芒果TV',headline:'芒果TV2027劇集片單推薦｜15部必睇：鹹魚飛升/何不同舟渡/鳳不棲/恰逢春 - UHK 港生活',sourceUrl:'https://example.com/mango',publishedAt:'2026-12-03T12:00:00+08:00'}]}};
 const leads=selectPlatformReleaseLeads(feed,['陸劇'],now);
 assert.deepEqual(leads.map(x=>x.title),['鹹魚飛升','何不同舟渡','鳳不棲','恰逢春']);
 assert.ok(leads.every(x=>x.type==='陸劇'&&x.verified===false));
});
