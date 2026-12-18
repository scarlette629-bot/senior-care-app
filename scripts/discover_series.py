"""Daily title discovery, with official Netflix verification and explicit source health."""
import concurrent.futures
import datetime as dt
import email.utils
import html
import http.client
import urllib.error
import json
import os
from pathlib import Path
import re
import threading
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

TZ = dt.timezone(dt.timedelta(hours=8))
KINDS = ('台劇', '韓劇', '陸劇', '日劇', '歐美劇', '綜藝')
TITLE_KINDS = {'美人余': '陸劇', '美人餘': '陸劇', '小城良方': '陸劇', '尚公主': '陸劇', '嫁金釵': '陸劇', '嫁金钗': '陸劇', '谷雨': '陸劇', '穀雨': '陸劇', '折月亮': '陸劇', '藏海傳': '陸劇', '藏海传': '陸劇'}


def classify_candidates(items):
    # A search query for 台劇 can return Korean, Hong Kong and Mainland titles.
    # Search categories are not proof of production origin.
    taiwan_evidence = re.compile(r'台劇|臺劇|台灣(?:原創)?(?:劇|影集|戲劇)|臺灣(?:原創)?(?:劇|影集|戲劇)')
    foreign_evidence = re.compile(r'韓劇|韓星|韓國|韓幣|港劇|台慶劇|TVB|陸劇|中國大陸')
    result = []
    for item in items:
        title = item.get('title')
        known = {**TITLE_KINDS}
        reviewed_path = Path(__file__).resolve().parents[1]/'data/series-recent-reviewed.json'
        if reviewed_path.exists():
            for row in json.loads(reviewed_path.read_text()):
                if row.get('verified') is True and row.get('type') in KINDS:
                    for name in [row.get('title'), *row.get('aliases', [])]:
                        if name: known[name] = row['type']
        kind = known.get(title, item.get('type'))
        headline = item.get('headline') or ''
        # A clearly identified mainland title overrides the search category,
        # but a mixed-country headline alone cannot establish origin.
        if title not in known and re.search(r'陸劇|國產劇|中国大陆|中國大陸', headline) and not re.search(r'韓劇|韓國|日劇|泰劇|港劇|台劇|臺劇|歐美劇', headline) and '《'+str(title)+'》' in headline:
            kind = '陸劇'
        if kind == '台劇' and title not in known and not (
            item.get('originVerified') is True
            and item.get('originCountry') in ('TW', 'Taiwan', '台灣', '臺灣')
        ) and not (
            taiwan_evidence.search(headline)
            and not foreign_evidence.search(headline)
            and '《' + str(title) + '》' in headline
        ):
            # Preserve the lead as uncategorized rather than falsely claiming 台劇.
            kind = '待核對'
        if kind == '陸劇' and title not in known and re.search(r'韓劇|韓國|日劇|泰劇|港劇|台劇|臺劇|歐美劇', headline):
            kind = '待核對'
        result.append({**item, 'type': kind,
                       'aliases': ['穀雨'] if title == '谷雨' else item.get('aliases', [])})
    return result
CATALOGUES = ('https://www.netflix.com/tw/browse/genre/434295', 'https://www.netflix.com/tw/browse/genre/83', 'https://www.netflix.com/tw/browse/genre/2173895', 'https://www.netflix.com/tw/browse/genre/83222507')
DISCOVERY = Path('public/series-discovery.json')
MANGO_URL = 'https://pianku.api.mgtv.com/rider/list/pcweb/v3?allowedRC=1&platform=pcweb&channelId=1&pn=1&pc=80&hudong=1&_support=10000000&kind=a1&chargeInfo=a1&sort=c1'


# Pace requests per host across worker threads. This reduces burst traffic
# without slowing unrelated providers behind a single global limiter.
_HOST_LOCKS = {}
_HOST_NEXT_REQUEST = {}
_HOST_LOCKS_GUARD = threading.Lock()
_MIN_HOST_INTERVAL = 0.6


def _wait_for_host(url):
    host = urllib.parse.urlparse(url).netloc.lower()
    with _HOST_LOCKS_GUARD:
        lock = _HOST_LOCKS.setdefault(host, threading.Lock())
    with lock:
        now = time.monotonic()
        wait = _HOST_NEXT_REQUEST.get(host, now) - now
        if wait > 0:
            time.sleep(wait)
        _HOST_NEXT_REQUEST[host] = time.monotonic() + _MIN_HOST_INTERVAL


def _retry_delay(error, attempt):
    # Honor Retry-After when supplied; otherwise use capped exponential backoff.
    if isinstance(error, urllib.error.HTTPError):
        retry_after = error.headers.get('Retry-After') if error.headers else None
        if retry_after:
            try:
                return min(60.0, max(1.0, float(retry_after)))
            except ValueError:
                try:
                    retry_date = email.utils.parsedate_to_datetime(retry_after)
                    if retry_date.tzinfo is None:
                        retry_date = retry_date.replace(tzinfo=dt.timezone.utc)
                    return min(60.0, max(1.0, (retry_date - dt.datetime.now(dt.timezone.utc)).total_seconds()))
                except (TypeError, ValueError, OverflowError):
                    pass
    return min(30.0, 2.0 ** (attempt + 1))


def get(url):
    if os.environ.get('WECARE_OFFLINE') == '1':
        raise OSError('Offline test')
    req = urllib.request.Request(url, headers={
        'User-Agent': 'Mozilla/5.0 (compatible; WeCareSeriesBot/1.0; +https://github.com/scarlette629-bot/senior-care-app)',
        'Accept': 'application/rss+xml, application/xml, text/html, application/json;q=0.9, */*;q=0.8',
        'Accept-Language': 'zh-TW,zh;q=0.9',
        'Accept-Encoding': 'identity', 'Connection': 'close'})
    for attempt in range(3):
        try:
            _wait_for_host(url)
            with urllib.request.urlopen(req, timeout=30) as response:
                body = response.read()
                charset = response.headers.get_content_charset() if response.headers else None
                if not isinstance(charset, str) or not charset.strip():
                    charset = 'utf-8'
                return body.decode(charset, errors='replace')
        except (http.client.IncompleteRead, urllib.error.URLError, TimeoutError) as error:
            # 4xx responses other than rate limiting are permanent for this URL.
            if isinstance(error, urllib.error.HTTPError) and error.code < 500 and error.code != 429:
                raise
            if attempt == 2:
                raise
            delay = _retry_delay(error, attempt)
            print(f'Fetch retry {attempt + 1}/3 after {type(error).__name__}: {urlparse_host(url)}; wait {delay:.1f}s', flush=True)
            time.sleep(delay)


def urlparse_host(url):
    return urllib.parse.urlparse(url).netloc


def text(value):
    return html.unescape(re.sub('<[^>]+>', '', value)).strip()


def official_ids(page):
    # Read the public new-release rows plus the leading discovery row; do not
    # rescan thousands of old catalogue titles on every daily refresh.
    rows = re.split(r'data-uia="locp-collections-title-row"', page)[1:]
    if rows:
        selected = [rows[0]] + [row for row in rows if re.search(r'<h2[^>]*>[^<]*(?:最新作品|新上架|近期推出|新推出)', row)]
        page = '\n'.join(selected)
    ids = list(dict.fromkeys(re.findall(r'https://www\.netflix\.com/tw/title/(\d+)', page)))
    if not ids:
        raise ValueError('Official catalogue layout has changed or is unavailable')
    return ids


def parse_official(page, title_id, now, listed_in_taiwan=False):
    match = re.search(r'netflix.reactContext\s*=\s*({.*?});\s*</script>', page, re.S)
    if not match:
        raise ValueError('Official title metadata unavailable')
    data = json.loads(re.sub(r'\\x([0-9a-fA-F]{2})', r'\\u00\1', match.group(1)))['models']['nmTitleGQL']['data']
    meta = data['metaData']
    if str(meta['videoId']) != title_id:
        raise ValueError('Redirected to a different title')
    if meta.get('type') != 'Show' or (meta.get('isAvailable') is not True and not listed_in_taiwan):
        print('Excluded title', title_id, 'type=', meta.get('type'), 'available=', meta.get('isAvailable'), flush=True)
        return None
    genre = re.search(r'<h4[^>]*>類型</h4>\s*<span[^>]*>(.*?)</span>', page, re.S)
    genres = text(genre.group(1)) if genre else ''
    kind = next((v for k, v in [('台灣', '台劇'), ('韓國', '韓劇'), ('日本', '日劇'), ('中國', '陸劇'), ('美國', '歐美劇'), ('英國', '歐美劇'), ('加拿大', '歐美劇'), ('法國', '歐美劇'), ('德國', '歐美劇'), ('西班牙', '歐美劇')] if k in genres), None)
    if any(term in genres for term in ('實境', '綜藝', '競賽')):
        kind = '綜藝'
    release_evidence=load_release_evidence().get(title_id,{})
    if not kind and release_evidence.get('title')==data['copy']['title']:
        kind=release_evidence.get('type')
    if not kind or '動漫' in genres or '動畫' in genres:
        print('Excluded title', title_id, 'genres=', genres, flush=True)
        return None
    year_match = re.search(r'<li[^>]*>\s*(20\d{2})\s*</li>', page)
    if not year_match:
        raise ValueError('Title year missing')
    year = int(year_match.group(1))
    if year < now.year or year > now.year:
        print('Excluded title', title_id, 'year=', year, flush=True)
        return None
    title = data['copy']['title'].strip()
    synopsis = data['copy']['synopsis'].strip()
    if not title or len(synopsis) < 15:
        raise ValueError('Title description missing')
    url = 'https://www.netflix.com/tw/title/' + title_id
    return {'id': 'netflix-auto-' + title_id, 'title': title, 'type': kind, 'platform': 'Netflix',
            'cast': '、'.join(a['name'] for a in data['persons'].get('actors', [])[:5]) or '官方尚未提供',
            'description': synopsis, 'source': 'Netflix 台灣官方作品頁（自動核對）', 'url': url,
            'verified': True, 'verifiedAt': now.isoformat(timespec='seconds'), 'autoDiscovered': True,
            'releasePrecision': 'year', 'releaseWindow': str(year) + ' 年作品；確切上架日未核實',
            'releaseStatus': 'catalogue-listed', 'releaseSourceUrl': url, 'catalogueYear': year,
            'availabilityNote': 'Netflix 台灣官方公開片庫列出；實際可播放情況請開啟平台確認',
            'platformAvailabilityVerified': False}


def load_release_evidence():
    path=Path(__file__).resolve().parents[1]/'data/series-release-evidence.json'
    return json.loads(path.read_text()) if path.exists() else {}

def apply_release_evidence(item,evidence):
    if evidence and item.get('title')==evidence.get('title'):
        dt.date.fromisoformat(evidence['releaseDate'])
        return {**item,**evidence,'releasePrecision':'day','releaseStatus':'released'}
    return item


def parse_mango(payload, now):
    data=json.loads(payload)
    if data.get('code')!=200 or not isinstance(data.get('data',{}).get('hitDocs'),list):
        raise ValueError('Mango official catalogue layout unavailable')
    result=[]
    for row in data['data']['hitDocs']:
        if str(row.get('fstlvlId'))!='1':
            continue
        match=re.fullmatch(r'(\d{4}-\d{2}-\d{2})期',row.get('updateInfo',''))
        if not match:
            continue
        try:
            episode=dt.date.fromisoformat(match.group(1))
        except ValueError:
            continue
        if not 0 <= (now.date()-episode).days < 30:
            continue
        clip=str(row.get('clipId',''));part=str(row.get('playPartId',''))
        title=text(row.get('title',''));description=text(row.get('story') or row.get('subtitle',''))
        if not clip.isdigit() or not part.isdigit() or not title or not description:
            continue
        url=f'https://www.mgtv.com/b/{clip}/{part}.html'
        result.append({'id':'mango-auto-'+clip,'title':title,'type':'綜藝','platform':'芒果TV',
            'description':description,'cast':'請見官方節目頁','url':url,'source':'芒果TV 官方最新綜藝片庫',
            'verified':True,'verifiedAt':now.isoformat(timespec='seconds'),'autoDiscovered':True,
            'latestEpisodeDate':episode.isoformat(),'episodeSourceUrl':MANGO_URL,
            'releasePrecision':'unknown','releaseStatus':'catalogue-listed',
            'availabilityNote':'日期為最新一期，非節目首播；播放地區與會員限制以芒果TV為準'})
    return result


WETV_HOME = 'https://wetv.vip/zh-tw'
WETV_SEEDS = ('3spckqfxno9qpkz',)


def wetv_ids(page):
    ids=list(dict.fromkeys(re.findall(r'(?:https://(?:v\.)?wetv\.vip)?/zh-tw/play/([a-zA-Z0-9]{10,20})(?=[/?"\s<\-])',html.unescape(page))))
    if not ids:
        raise ValueError('WeTV catalogue layout unavailable or empty')
    return ids[:40]


def parse_wetv(page, title_id, now):
    nodes=[]
    for payload in re.findall(r'<script[^>]*type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',page,re.S):
        try:
            data=json.loads(payload)
            nodes.extend(data.get('@graph',[data]) if isinstance(data,dict) else data)
        except (ValueError,TypeError):
            continue
    series=next((x for x in nodes if x.get('@type')=='TVSeries' and '/play/'+title_id in x.get('url','')),None)
    episode=next((x for x in nodes if x.get('@type')=='TVEpisode' and '/play/'+title_id in x.get('url','')), {})
    if not series:
        raise ValueError('WeTV official series metadata unavailable or redirected')
    region=episode.get('countryOfOrigin',{})
    region=region.get('name','') if isinstance(region,dict) else str(region)
    kind=next((v for k,v in [('內地','陸劇'),('内地','陸劇'),('中國','陸劇'),('中国','陸劇'),('台灣','台劇'),('臺灣','台劇'),('韓國','韓劇'),('日本','日劇')] if k in region),None)
    if not kind:
        return None  # Do not classify Thai series as Mainland drama.
    title=text(series.get('name',''))
    description=text(series.get('description','')).split(' | ')[0]
    if not title or len(description)<15:
        raise ValueError('WeTV title or synopsis missing')
    match=re.search(r'class="play-info__text"[^>]*>\s*<span>\s*<span>(20\d{2})</span>',page)
    year=int(match.group(1)) if match else None
    if year is None:
        for node in (series,):
            for field in ('datePublished','dateCreated','startDate','releaseDate','copyrightYear'):
                value=str(node.get(field,''))
                if re.fullmatch(r'20\d{2}(?:-\d{2}-\d{2}(?:T.*)?)?',value):
                    year=int(value[:4]);break
            if year is not None:break
    if year is None:
        # Current WeTV pages also render year and origin as a pipe-separated line.
        display=text(page)
        match=re.search(r'(20\d{2})\s*\|\s*(?:內地|内地|中國|中国|台灣|臺灣|韩国|韓國|日本)',display)
        if match:year=int(match.group(1))
    if year is None:
        raise ValueError('WeTV catalogue year missing; official metadata has no reliable year')
    if year!=now.year:
        return None
    url='https://wetv.vip/zh-tw/play/'+title_id
    return {'id':'wetv-auto-'+title_id,'title':title,'aliases':['美人余'] if title=='美人餘' else [],
        'type':kind,'platform':'WeTV','cast':'、'.join(x['name'] for x in episode.get('actor',[])[:5] if x.get('name')) or '請見官方作品頁',
        'description':description,'url':url,'source':'WeTV 繁體中文官方作品頁（自動核對）',
        'verified':True,'verifiedAt':now.isoformat(timespec='seconds'),'autoDiscovered':True,
        'releasePrecision':'year','releaseWindow':str(year)+' 年作品；確切上架日未核實',
        'releaseStatus':'catalogue-listed','catalogueYear':year,'releaseSourceUrl':url,
        'platformAvailabilityVerified':False,'availabilityNote':'WeTV 官方作品頁列出；日期未明不代表近30天新片，地區及會員限制請見平台。'}


def discover_wetv(previous, now, load=get):
    stamp=now.isoformat(timespec='seconds')
    sources=[];items=[];ids=list(WETV_SEEDS)
    try:
        found=wetv_ids(load(WETV_HOME));ids.extend(found)
        sources.append({'url':WETV_HOME,'status':'success','checkedAt':stamp,'titleCount':len(found)})
    except Exception as exc:
        sources.append({'url':WETV_HOME,'status':'error','checkedAt':stamp,'error':str(exc)[:180]})
    for item in previous.get('verified',[]):
        if item.get('id','').startswith('wetv-auto-'):
            ids.append(item['id'].removeprefix('wetv-auto-'))
    old_by_id={x['id']:x for x in previous.get('verified',[]) if x.get('id','').startswith('wetv-auto-')}
    def verify_wetv_title(title_id):
        url='https://wetv.vip/zh-tw/play/'+title_id
        try:
            item=parse_wetv(load(url),title_id,now)
            if item:
                old_item=old_by_id.get(item['id'],{})
                # Keep the first discovery time stable. Rechecking the same
                # catalogue page does not make this series a new release.
                item['firstSeenAt']=old_item.get('firstSeenAt') or old_item.get('verifiedAt') or stamp
            return item,{'url':url,'status':'success','checkedAt':stamp,'titleCount':int(item is not None)}
        except Exception as exc:
            source={'url':url,'status':'error','checkedAt':stamp,'error':str(exc)[:180]}
            old=old_by_id.get('wetv-auto-'+title_id)
            if old:
                try:
                    age=now-dt.datetime.fromisoformat(old['verifiedAt'])
                    if dt.timedelta(0)<=age<=dt.timedelta(days=7):
                        return {**old,'verificationStale':True},source
                except (KeyError,TypeError,ValueError):
                    pass
            return None,source

    # WeTV exposes many individual catalogue pages. Fetch them with bounded
    # concurrency so one slow page cannot serialize the entire daily refresh.
    # pool.map preserves input order; results are merged on this thread only.
    unique_ids=list(dict.fromkeys(ids))
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        for item,source in pool.map(verify_wetv_title,unique_ids):
            if item:
                items.append(item)
            sources.append(source)
    return items,sources


SBS_HOME = 'https://www.sbs.co.kr/'
# Translations are reviewed against the original synopsis; changed source text
# goes back to the translation queue rather than silently reusing an old summary.
SBS_TRANSLATIONS = {
    'doctorx': {
        'title': 'Doctor X：白色黑手黨時代',
        'originalTitle': '닥터X : 하얀 마피아의 시대',
        'originalDescription': '하얀 가운을 입은 마피아들이 장악한 이곳에 다크히어로 천재의사가 등장한다. 오로지 실력으로 의사란 무엇인가를 증명하는 의사, 닥터X 계수정의 등장!',
        'description': '天才外科醫師桂秀貞進入被利益與權力把持的醫療體系，以醫術對抗不合理的權威，重新證明醫師救人的本職。',
        'cast': '金智媛、李姃垠、孫賢周',
        'releaseDate': '2026-10-09',
        'releaseSourceUrl': 'https://programs.sbs.co.kr/drama/doctorx/vod/88585/22000637949',
    },
    'goodpartner2': {
        'title': '好夥伴2',
        'originalTitle': '굿파트너2',
        'originalDescription': '국내 최초 이혼 로펌의 대표 변호사 차은경이 지독한 인연의 파트너와 손잡고 피할 수 없는 도전에 나서는 휴먼 법정 오피스 드라마',
        'description': '離婚律師事務所的代表律師車恩京，與命運糾葛深厚的夥伴攜手，迎接無法迴避的挑戰。以離婚訴訟為核心，描寫律師們的職場與人生。',
        'cast': '張娜拉、金惠奫、朴海鎮、表志勳',
        'releaseDate': '2026-11-20',
        'releaseSourceUrl': 'https://programs.sbs.co.kr/programTemplate/amp/vod/goodpartner2/22000640081',
    },
    'ninetosix': {
        'title': '朝九晚六',
        'originalTitle': '나인 투 식스',
        'originalDescription': '일로 자신을 증명하며 살아온 이성적인 여자가, 다정하고 감성적인 남자를 만나 일과 사랑, 행복의 기준을 다시 써 내려가는 온앤오프 워러밸 로맨스',
        'description': '理性、習慣以工作證明自己的女子，遇上溫柔感性的男子，兩人重新思考工作、愛情與幸福的定義，展開一段職場與生活交織的浪漫故事。',
        'cast': '朴敏英、陸星材、高洙、朱賢英',
        'releaseDate': '2026-11-25',
        'releaseSourceUrl': 'https://programs.sbs.co.kr/programTemplate/amp/vod/ninetosix/22000640240',
    },
    'nightmare': {
        'title': '惡夢',
        'originalTitle': '악몽',
        'sourceKeywords': ['악몽', '김남길', '이유미'],
        'description': '將無法以法律制裁的惡人囚禁於惡夢中的自警團，穿梭夢境與現實，展開奇幻的正義行動。',
        'cast': '金南佶、李瑜美',
        'releaseWindow': '預計2027年播出',
        'releaseStatus': 'upcoming',
        'releaseSourceUrl': 'https://programs.sbs.co.kr/drama/nightmare/about/89868',
    },
    'dash': {
        'title': 'Dash',
        'originalTitle': 'Dash',
        'sourceKeywords': ['Dash', 'Shin Hae Sun', 'Kim Jun Han', 'Park Bo Kyoung'],
        'description': '女檢察官追查母親死亡真相，卻發現丈夫捲入殺人疑雲；她在權力、婚姻與正義之間追尋真相。',
        'cast': '申惠善、金准韓、朴寶京',
        'releaseWindow': '預計2027年2月首播',
        'releaseStatus': 'upcoming',
        'releaseSourceUrl': 'https://news.sbs.co.kr/amp/news.amp?news_id=N1008869856',
    },
}


def sbs_program_ids(page):
    ids=list(dict.fromkeys(re.findall(r'(?:https?:)?//programs\.sbs\.co\.kr/drama/([a-zA-Z0-9_-]+)/',html.unescape(page))))
    if not ids:
        raise ValueError('SBS drama links unavailable')
    # Award-show hubs are not drama titles; keep them out of drama translation review.
    return [slug for slug in ids if slug != '2026drama'][:20]


SBS_SOURCE_URLS = {
    'nightmare': 'https://programs.sbs.co.kr/drama/nightmare/about/89868',
    'dash': 'https://news.sbs.co.kr/amp/news.amp?news_id=N1008869856',
}


def parse_sbs(page, slug, now):
    from html.parser import HTMLParser
    class Metadata(HTMLParser):
        def __init__(self):
            super().__init__();self.values={};self.parts=[]
        def handle_starttag(self, tag, attrs):
            a=dict(attrs)
            if tag=='meta':
                self.values[a.get('property') or a.get('name')]=a.get('content','')
        def handle_data(self, data):
            if data.strip():self.parts.append(data.strip())
    parser=Metadata();parser.feed(page)
    title=parser.values.get('og:title','').strip()
    synopsis=parser.values.get('description','').strip()
    body=' '.join(parser.parts)
    url=SBS_SOURCE_URLS.get(slug,'https://programs.sbs.co.kr/drama/'+slug+'/main')
    translation=SBS_TRANSLATIONS.get(slug)
    if translation and translation.get('sourceKeywords'):
        if not all(keyword.casefold() in body.casefold() for keyword in translation['sourceKeywords']):
            raise ValueError('SBS official source content did not match the reviewed title')
    elif not title or len(synopsis)<10 or not re.search(r'[\uac00-\ud7a3]',title):
        raise ValueError('SBS official programme metadata unavailable')
    elif not translation or title!=translation['originalTitle'] or synopsis!=translation['originalDescription']:
        return None,{'id':'sbs-'+slug,'originalTitle':title,'originalDescription':synopsis,
            'type':'韓劇','source':'SBS 官方節目頁','sourceUrl':url,
            'discoveredAt':now.isoformat(timespec='seconds'),'translationStatus':'待繁體中文翻譯核對'}
    item={**translation,'id':'sbs-auto-'+slug,'type':'韓劇','platform':'SBS',
        'aliases':[translation['originalTitle']],'url':url,
        'source':'SBS 官方節目介紹（繁體中文翻譯）' if slug!='dash' else 'SBS 官方新聞公告（繁體中文翻譯）',
        'verified':True,'autoDiscovered':True,'verifiedAt':now.isoformat(timespec='seconds'),
        'availabilityNote':('日期為韓國首播；台灣播放平台與上架日請依當地平台公告。' if translation.get('releaseDate') else '此為韓國官方已公布的待播資訊；台灣上架日請依當地平台公告。')}
    if translation.get('releaseDate'):
        item.update({'catalogueYear':int(translation['releaseDate'][:4]),
            'releasePrecision':'day','releaseStatus':'released'})
    else:
        item.update({'catalogueYear':int(re.search(r'20\d{2}',translation.get('releaseWindow','')).group()),
            'releasePrecision':'unknown','releaseStatus':'upcoming'})
    return item,None

def discover_sbs(previous, now, load=get):
    stamp=now.isoformat(timespec='seconds');sources=[];items=[];queue=[]
    slugs=list(SBS_TRANSLATIONS)
    try:
        found=sbs_program_ids(load(SBS_HOME));slugs.extend(found)
        sources.append({'url':SBS_HOME,'status':'success','checkedAt':stamp,'titleCount':len(found)})
    except Exception as exc:
        sources.append({'url':SBS_HOME,'status':'error','checkedAt':stamp,'error':str(exc)[:180]})
    for slug in dict.fromkeys(slugs):
        url=SBS_SOURCE_URLS.get(slug,'https://programs.sbs.co.kr/drama/'+slug+'/main')
        try:
            item,pending=parse_sbs(load(url),slug,now)
            if item:items.append(item)
            if pending:queue.append(pending)
            sources.append({'url':url,'status':'success','checkedAt':stamp,'translated':item is not None})
        except Exception as exc:
            sources.append({'url':url,'status':'error','checkedAt':stamp,'error':str(exc)[:180]})
            for old in previous.get('verified',[]):
                if old.get('id')=='sbs-auto-'+slug and dt.timedelta(0)<=now-dt.datetime.fromisoformat(old['verifiedAt'])<=dt.timedelta(days=7):
                    items.append({**old,'verificationStale':True})
    return items,sources,queue


# Official platform watchlists are distinct from confirmed premieres. These
# pages may advertise catalogued / upcoming works without a release date.
IQIYI_DRAMA_URL='https://www.iq.com/drama?lang=zh_tw'
IQIYI_BACKUP_URLS=('https://www.iq.com/wiki/zh_tw/ranking?area=1698686453347133%3B%3B&channel=2&sort=4&type=2822520805974533%3B','https://www.iq.com/ranking?lang=zh_tw','https://www.iq.com/?lang=zh_tw','https://pca.iq.com/?lang=zh_tw')
HBO_PRESS_URL='https://www.hbomax.com/tw/zh/series'
MANGO_DRAMA_URL='https://pianku.api.mgtv.com/rider/list/pcweb/v3?platform=pcweb&channelId=2&pn=1&pc=80&sort=c2'

def official_link_titles(page, base, allowed_host, required_path, max_items=24):
    from html.parser import HTMLParser
    class Links(HTMLParser):
        def __init__(self):
            super().__init__();self.href=None;self.parts=[];self.rows=[]
        def handle_starttag(self,tag,attrs):
            if tag=='a':
                a=dict(attrs);self.href=a.get('href','');self.parts=[a.get('aria-label') or a.get('title') or '']
            elif tag=='img' and self.href is not None:
                alt=dict(attrs).get('alt')
                if alt:self.parts.append(alt)
        def handle_data(self,data):
            if self.href is not None:self.parts.append(data)
        def handle_endtag(self,tag):
            if tag=='a' and self.href is not None:
                url=urllib.parse.urljoin(base,self.href)
                parsed=urllib.parse.urlparse(url)
                title=' '.join(''.join(self.parts).split())
                if parsed.scheme=='https' and parsed.hostname in ((allowed_host,allowed_host.removeprefix('www.'),'pca.iq.com') if allowed_host=='www.iq.com' else (allowed_host,allowed_host.removeprefix('www.'))) and required_path in parsed.path and 2<=len(title)<=100:
                    self.rows.append({'title':title,'sourceUrl':url})
                self.href=None;self.parts=[]
    parser=Links();parser.feed(page)
    # Some official cards are hydrated from embedded JSON, which encodes
    # album links as JSON strings rather than HTML anchors.
    if not parser.rows and allowed_host in ('www.iq.com','iq.com'):
        decoded=html.unescape(page).replace('\\\\/','/').replace('\\u002F','/')
        for match in re.finditer(r'(?:https?:)?//(?:www\\.)?iq\\.com/album/[^\\s"<>\\\\]{6,200}',decoded):
            url=match.group(0).rstrip('.,;)')
            if url.startswith('//'):url='https:'+url
            q=urllib.parse.urlparse(url)
            if q.scheme!='https' or q.hostname not in ('www.iq.com','iq.com'):continue
            nearby=decoded[max(0,match.start()-200):match.end()+200]
            title=re.search(r'"(?:title|albumName|name|displayName)"\s*:\s*"([^"]{2,70})"',nearby)
            if title:
                parser.rows.append({'title':title.group(1),'sourceUrl':url})
    unique={}
    for item in parser.rows:
        unique.setdefault(item['sourceUrl'].split('?')[0],item)
    return list(unique.values())[:max_items]

def parse_mango_drama_catalogue(payload,now):
    data=json.loads(payload)
    rows=data.get('data',{}).get('hitDocs')
    if data.get('code')!=200 or not isinstance(rows,list):
        raise ValueError('Mango TV drama catalogue format invalid')
    results=[];seen=set()
    for row in rows:
        title=text(str(row.get('title') or ''))
        clip=str(row.get('clipId') or '')
        part=str(row.get('playPartId') or '')
        if not 2<=len(title)<=60 or not clip.isdigit() or not part.isdigit() or '配音版' in title:continue
        if clip in seen:continue
        seen.add(clip)
        results.append({'title':title,'platform':'芒果TV','sourceUrl':f'https://www.mgtv.com/b/{clip}/{part}.html',
            'checkedAt':now.isoformat(timespec='seconds'),
            'status':'芒果TV 電視劇官方片庫列出；實際首播、台灣上架日期待核實'})
    return results[:30]

def check_official_platforms(now, load=get):
    stamp=now.isoformat(timespec='seconds')
    checks=[];updates=[]
    # iQIYI: inspect the user-provided Taiwan Chinese catalogue every day.
    # A catalogue appearance does not certify
    # mainland origin, availability in Taiwan or an initial release date.
    for platform,url,host,path in (
        ('愛奇藝',IQIYI_DRAMA_URL,'www.iq.com','/album/'),
        ('HBO Max',HBO_PRESS_URL,'www.hbomax.com','/tw/zh/')):
        try:
            urls=(url,*IQIYI_BACKUP_URLS) if platform=='愛奇藝' else (url,)
            links=[];checked_url=url;errors=[]
            for source_url in urls:
                try:
                    page=load(source_url)
                    found=official_link_titles(page,source_url,host,path)
                    if found:
                        links=found;checked_url=source_url
                        break
                    errors.append(f'{urllib.parse.urlparse(source_url).path}: HTML {len(page)} chars; no official title links')
                except Exception as source_error:
                    errors.append(f'{urllib.parse.urlparse(source_url).path}: {source_error}')
            if not links:raise ValueError('; '.join(errors) or 'No official title links')
            if platform=='HBO Max':
                links=[row for row in links if re.search(r'/tw/zh/(?:series|show|title|detail)/[^/]+',urllib.parse.urlparse(row['sourceUrl']).path)
                    and not re.fullmatch(r'(電影|劇集與節目|品牌|親子|探索內容|公司資訊|首頁|登入|會員|Movies|Series|Home)(?:\1)?',row['title'],re.I)]
                if not links:raise ValueError('Only navigation links found; no verified HBO series titles')
            if platform=='愛奇藝':
                links=[row for row in links if not re.search(r'配音版|粵語版',row['title'])]
            if not links:raise ValueError('No usable official title links')
            checks.append({'platform':platform,'url':checked_url,'status':'success','checkedAt':stamp,'titleCount':len(links)})
            for row in links:
                if platform=='愛奇藝' and ('配音版' in row['title'] or '粵語版' in row['title']):continue
                updates.append({**row,'platform':platform,'checkedAt':stamp,'status':'官方片庫／官方消息列出；首播日及台灣供應情況尚未核實'})
        except Exception as exc:
            checks.append({'platform':platform,'url':url,'status':'error','checkedAt':stamp,'error':str(exc)[:500]})
    try:
        mango_drama=parse_mango_drama_catalogue(load(MANGO_DRAMA_URL),now)
        # A valid official catalogue with zero usable rows is a successful empty check.
        # Do not turn an empty result into a source outage.
        updates.extend(mango_drama)
        checks.append({'platform':'芒果TV・電視劇','url':MANGO_DRAMA_URL,'status':'success','checkedAt':stamp,'titleCount':len(mango_drama)})
    except Exception as exc:
        checks.append({'platform':'芒果TV・電視劇','url':MANGO_DRAMA_URL,'status':'error','checkedAt':stamp,'error':str(exc)[:180]})
    return checks,updates

def discover(previous, now, load=get):
    stamp = now.isoformat(timespec='seconds')
    result = {'checkedAt': stamp, 'sources': [], 'verified': [], 'candidates': [], 'method': 'Netflix、WeTV、SBS、愛奇藝與 HBO Max 官方片庫／新聞頁，以及芒果TV 最新綜藝每日核對；官方片庫列示不等於已開播或台灣上架。'}
    ids = []
    for url in CATALOGUES:
        try:
            found = official_ids(load(url))
            ids.extend(found)
            result['sources'].append({'url': url, 'status': 'success', 'checkedAt': stamp, 'titleCount': len(found)})
        except Exception as exc:
            result['sources'].append({'url': url, 'status': 'error', 'checkedAt': stamp, 'error': str(exc)[:180]})
    ids = list(dict.fromkeys(ids))
    print('Official catalogue titles to check:', len(ids), flush=True)
    old = {x['id'].removeprefix('netflix-auto-'): x for x in previous.get('verified', []) if x['id'].startswith('netflix-auto-')}
    def verify(title_id):
        url = 'https://www.netflix.com/tw/title/' + title_id
        try:
            item=parse_official(load(url), title_id, now, listed_in_taiwan=True)
            return title_id, apply_release_evidence(item,load_release_evidence().get(title_id)) if item else None, None
        except Exception as exc:
            return title_id, None, str(exc)[:160]
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        for index, (title_id, item, error) in enumerate(pool.map(verify, ids), 1):
            if index % 50 == 0:
                print('Checked', index, '/', len(ids), 'titles', flush=True)
            if item:
                item['firstSeenAt'] = old.get(title_id, {}).get('firstSeenAt', stamp)
                result['verified'].append(item)
            if error:
                result['sources'].append({'url': 'https://www.netflix.com/tw/title/' + title_id, 'status': 'error', 'checkedAt': stamp, 'error': error})
    # A failed source may retain a dated, clearly identified result for up to 7 days.
    for title_id, item in old.items():
        if title_id not in ids or any(s['status'] == 'error' and (s['url'].endswith('/' + title_id) or s['url'] in CATALOGUES) for s in result['sources']):
            age = now - dt.datetime.fromisoformat(item['verifiedAt'])
            if age <= dt.timedelta(days=7) and not any(x['id'] == item['id'] for x in result['verified']):
                result['verified'].append({**item, 'verificationStale': True})
    try:
        mango=parse_mango(load(MANGO_URL),now)
        result['verified'].extend(mango)
        result['sources'].append({'url':MANGO_URL,'status':'success','checkedAt':stamp,'titleCount':len(mango)})
    except Exception as exc:
        result['sources'].append({'url':MANGO_URL,'status':'error','checkedAt':stamp,'error':str(exc)[:180]})
        for item in previous.get('verified',[]):
            if item['id'].startswith('mango-auto-') and dt.timedelta(0)<=now-dt.datetime.fromisoformat(item['verifiedAt'])<=dt.timedelta(days=7):
                result['verified'].append({**item,'verificationStale':True})
    wetv,wetv_sources=discover_wetv(previous,now,load)
    result['verified'].extend(wetv)
    result['sources'].extend(wetv_sources)
    sbs,sbs_sources,translation_queue=discover_sbs(previous,now,load)
    result['verified'].extend(sbs)
    result['sources'].extend(sbs_sources)
    result['translationQueue']=translation_queue
    platform_checks,platform_updates=check_official_platforms(now,load)
    result['platformChecks']=platform_checks
    result['platformUpdates']=platform_updates
    # Monthly release news is a separate evidence queue, never a verified premiere.
    result['releaseNews']=[]
    for platform in ('WeTV','愛奇藝','騰訊視頻','優酷','芒果TV','Netflix','HBO Max'):
        query=f'{platform} {now.year}年{now.month}月 (新劇 OR 片單 OR 首播 OR 上架) when:14d'
        url='https://news.google.com/rss/search?'+urllib.parse.urlencode({'q':query,'hl':'zh-TW','gl':'TW','ceid':'TW:zh-Hant'})
        try:
            root=ET.fromstring(load(url))
            if root.tag!='rss' or root.find('channel') is None:raise ValueError('Invalid RSS')
            count=0
            for story in root.findall('./channel/item'):
                headline=story.findtext('title') or ''
                link=story.findtext('link') or ''
                try: published=email.utils.parsedate_to_datetime(story.findtext('pubDate') or '').astimezone(TZ)
                except (ValueError,TypeError):continue
                if not now-dt.timedelta(days=14)<=published<=now or not link.startswith('https://'):continue
                if platform.lower() not in headline.lower():continue
                if not re.search(r'新劇|片單|首播|上架|定檔',headline):continue
                result['releaseNews'].append({'platform':platform,'headline':headline,'sourceUrl':link,'source':story.findtext('source') or '公開新聞','publishedAt':published.isoformat(timespec='seconds'),'status':'待核實作品及日期'})
                count+=1
                if count>=8:break
            result['sources'].append({'url':url,'platform':platform,'kind':'release-news','status':'success','checkedAt':stamp,'titleCount':count})
        except Exception as exc:
            result['sources'].append({'url':url,'platform':platform,'kind':'release-news','status':'error','checkedAt':stamp,'error':str(exc)[:180]})
    result['platformChecks'].append({'platform':'芒果TV','url':MANGO_URL,'status':next((x['status'] for x in result['sources'] if x['url']==MANGO_URL),'error'),'checkedAt':stamp,'titleCount':len(mango) if any(x['url']==MANGO_URL and x['status']=='success' for x in result['sources']) else 0})
    for kind in KINDS:
        query = kind + ' (新劇 OR 新上架 OR 開播 OR 首播 OR 定檔) (Netflix OR Disney OR HBO OR 愛奇藝 OR 騰訊 OR WeTV OR 芒果TV) when:7d'
        url = 'https://news.google.com/rss/search?' + urllib.parse.urlencode({'q': query, 'hl': 'zh-TW', 'gl': 'TW', 'ceid': 'TW:zh-Hant'})
        try:
            root = ET.fromstring(load(url))
            if root.tag != 'rss' or root.find('channel') is None:
                raise ValueError('News source returned an invalid feed')
            for story in root.findall('./channel/item'):
                headline = story.findtext('title') or ''
                link = story.findtext('link') or ''
                try:
                    published = email.utils.parsedate_to_datetime(story.findtext('pubDate') or '').astimezone(TZ)
                except (ValueError, TypeError):
                    continue
                if not now - dt.timedelta(days=7) <= published <= now or not link.startswith('https://'):
                    continue
                if not any(t in headline for t in ('新劇', '上架', '開播', '首播', '定檔')) or any(t in headline for t in ('重播', '回顧', '經典老劇')):
                    continue
                for title in re.findall(r'《([^》]{2,40})》', headline):
                    if any(x['title'] == title for x in result['verified'] + result['candidates']):
                        continue
                    result['candidates'].append({'title': title, 'type': kind, 'headline': headline, 'source': story.findtext('source') or '公開新聞', 'sourceUrl': link, 'publishedAt': published.isoformat(timespec='seconds'), 'status': '新聞提及，平台與上架日待核對'})
            result['sources'].append({'url': url, 'type': kind, 'status': 'success', 'checkedAt': stamp})
        except Exception as exc:
            result['sources'].append({'url': url, 'type': kind, 'status': 'error', 'checkedAt': stamp, 'error': str(exc)[:180]})
    result['candidates'] = classify_candidates(result['candidates'])
    result['platformStatus']='success' if all(x['status']=='success' for x in result['platformChecks']) else 'partial'
    result['lastSuccessfulAt'] = stamp if result['sources'] and all(s['status'] == 'success' for s in result['sources']) else previous.get('lastSuccessfulAt')
    result['status'] = 'success' if result['lastSuccessfulAt'] == stamp else 'partial' if any(s['status'] == 'success' for s in result['sources']) else 'failed'
    return result



def build_release_candidates(rows, recommendations=()):
    """Expose title-level drama/series leads from platform roundups without treating them as verified releases."""
    known={}
    for item in recommendations:
        if item.get('verified') is True and item.get('type') in KINDS:
            for title in [item.get('title'), *item.get('aliases', [])]:
                if title: known[title]=item['type']
    known.update({'信號':'韓劇','艾蜜莉在巴黎':'歐美劇','哈利波特':'歐美劇','哈利波特－神秘的魔法石':'歐美劇','藏海傳':'陸劇','藏海传':'陸劇'})
    movie_titles={'一一','後來，有個克里夫','沙丘','國寶'}
    category_patterns=(
        ('陸劇',r'陸劇|中國大陸|中國劇|國產劇|国产剧'),
        ('韓劇',r'韓劇|韓國劇'),
        ('台劇',r'台劇|臺劇|台灣影集|臺灣影集'),
        ('日劇',r'日劇|日本影集'),
        ('歐美劇',r'歐美劇|美劇|英劇|歐美影集'),
        ('綜藝',r'綜藝|真人秀|實境節目'),
    )
    series_cue=re.compile(r'第[一二三四五六七八九十0-9]+季|季回歸|最終季|影集|劇集|電視劇|新劇|韓劇|陸劇|台劇|臺劇|日劇|歐美劇|美劇|英劇')
    movie_cue=re.compile(r'電影|神片|院線|票房')
    result=[]
    seen=set()
    for row in rows or []:
        headline=row.get('headline') or ''
        matches=list(re.finditer(r'《([^》]{2,40})》',headline))
        entries=[]
        if matches:
            for match in matches:
                entries.append((match.group(1),headline[max(0,match.start()-12):min(len(headline),match.end()+24)]))
        elif row.get('platform')=='芒果TV':
            # Mango TV monthly drama lists often separate titles with slashes rather than book-title brackets.
            list_match=re.search(r'(?:必睇|推薦|片單)[:：]\s*(.+?)(?:\s+-\s+|$)',headline)
            names=[x.strip(' ：:，,。 ') for x in re.split(r'[/／、]',list_match.group(1))] if list_match else []
            entries.extend((name,headline) for name in names if 2<=len(name)<=40)
        if not entries:
            if not series_cue.search(headline) or re.search(r'電影片單|電影推薦',headline):
                continue
            entries=[(None,headline)]
        for title,context in entries:
            if title in movie_titles:continue
            kind=known.get(title) if title else None
            if not kind and row.get('platform')=='芒果TV' and re.search(r'劇集片單|陸劇|國產劇|中國劇',headline):
                kind='陸劇'
            if title and not kind and (movie_cue.search(context) or not series_cue.search(context)):
                continue
            if not kind:
                for label,pattern in category_patterns:
                    if re.search(pattern,context,re.I):
                        kind=label
                        break
            canonical='哈利波特' if title and title.startswith('哈利波特') else title
            key=((canonical or headline).strip(),row.get('platform',''))
            if key in seen:continue
            seen.add(key)
            result.append({
                'title':title,
                'type':kind or '待分類',
                'platform':row.get('platform',''),
                'headline':headline,
                'source':row.get('source','公開片單來源'),
                'sourceUrl':row.get('sourceUrl',''),
                'publishedAt':row.get('publishedAt',''),
                'status':'平台影集片單線索，尚未核實作品資訊及台灣上架日期',
                'verified':False,
            })
    return result

def merge(feed, discovery, now, reviewed=None):
    # Refresh the top-level timestamp whenever the daily discovery pipeline publishes a new feed.
    feed['updatedAt'] = now.astimezone(TZ).isoformat(timespec='seconds')
    manual = [x for x in feed.get('recommendations', []) if not x.get('autoDiscovered')]
    recent_path=Path(__file__).resolve().parents[1]/'data/series-recent-reviewed.json'
    recent=reviewed if reviewed is not None else json.loads(recent_path.read_text()) if recent_path.exists() else []
    recent_ids={x['id'] for x in recent}
    manual=[x for x in manual if x['id'] not in recent_ids]+recent
    titles = {(x['title'], x['platform']) for x in manual}
    auto = []
    for item in discovery.get('verified', []):
        age = now - dt.datetime.fromisoformat(item['verifiedAt'])
        if dt.timedelta(0) <= age <= dt.timedelta(days=7) and (item.get('catalogueYear') == now.year or item.get('releaseStatus') == 'upcoming' or item['id'].startswith('mango-auto-')) and (item['title'], item['platform']) not in titles:
            auto.append(item)
    evidence=load_release_evidence()
    feed['recommendations'] = [apply_release_evidence(item,evidence.get(item['id'].removeprefix('netflix-auto-'))) for item in manual + auto]
    feed['seriesDiscovery'] = {k: v for k, v in discovery.items() if k != 'verified'}
    feed['seriesDiscovery']['candidates'] = classify_candidates(discovery.get('candidates', []))
    feed['seriesDiscovery']['releaseCandidates'] = build_release_candidates(discovery.get('releaseNews', []), feed['recommendations'])
    feed['seriesDiscovery']['verifiedCount'] = len(auto)
    old_keys={(x.get('title'),x.get('platform')) for x in feed.get('seriesDiscoveryLastSnapshot', [])}
    current_snapshot=[{'title':x.get('title'),'platform':x.get('platform'),'type':x.get('type')} for x in auto]
    feed['seriesDiscovery']['newByInterest']={kind:sum(1 for x in current_snapshot if x['type']==kind and (x['title'],x['platform']) not in old_keys) for kind in ('台劇','韓劇','陸劇','日劇','歐美劇','綜藝')} if 'seriesDiscoveryLastSnapshot' in feed else None
    feed['seriesDiscovery']['countByInterest']={kind:sum(1 for x in current_snapshot if x['type']==kind) for kind in ('台劇','韓劇','陸劇','日劇','歐美劇','綜藝')}
    feed['seriesDiscoveryLastSnapshot']=current_snapshot
    return feed


if __name__ == '__main__':
    now = dt.datetime.now(TZ)
    previous = json.loads(DISCOVERY.read_text()) if DISCOVERY.exists() else {}
    result = discover(previous, now)
    DISCOVERY.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n')
    path = Path('public/entertainment-daily.json')
    feed = merge(json.loads(path.read_text()), result, now)
    path.write_text(json.dumps(feed, ensure_ascii=False, indent=2) + '\n')
    print('Series discovery:', result['status'], 'verified:', len(result['verified']), 'candidates:', len(result['candidates']))
    if result['status'] == 'failed' or not any(not x.get('verificationStale') for x in result['verified']) or any(x['status'] == 'error' and x['url'] in CATALOGUES for x in result['sources']):
        raise SystemExit(1)
    if result['status'] == 'partial':
        print('::warning::Some individual title or news sources could not be verified; see published source health.')
