import datetime as dt
import importlib.util
import json
from pathlib import Path
import unittest
spec=importlib.util.spec_from_file_location('series',Path(__file__).resolve().parents[1]/'scripts/discover_series.py')
s=importlib.util.module_from_spec(spec);spec.loader.exec_module(s)
NOW=dt.datetime(2026,10,26,17,tzinfo=s.TZ)

def page(kind='Show', available=True, year=2026):
    data={'models':{'nmTitleGQL':{'data':{'metaData':{'videoId':83124329,'type':kind,'isAvailable':available},'copy':{'title':'新手上路','synopsis':'一位新手媽媽因寶寶遭挾持，與意想不到的夥伴一起展開救援任務。'},'persons':{'actors':[{'name':'陳意涵'}]}}}}}
    return '<script>netflix.reactContext = '+json.dumps(data)+';</script><li>'+str(year)+'</li><h4>類型</h4><span>台灣、喜劇節目和奇幻節目</span>'

def wetv_page(region='內地', year=2026, title_id='3spckqfxno9qpkz'):
    url='https://wetv.vip/zh-tw/play/'+title_id
    graph=[{'@type':'TVSeries','url':url,'name':'美人餘','description':'富家女發現婚姻中的財產算計，與朋友攜手面對危機，重新取得生活的自主權。'}, {'@type':'TVEpisode','url':url+'/episode','countryOfOrigin':{'name':region},'actor':[{'name':'李一桐'}]}]
    return '<script type="application/ld+json">'+json.dumps({'@graph':graph})+'</script><div class="play-info__text"><span><span>'+str(year)+'</span></span></div>'

class SeriesTests(unittest.TestCase):
    def test_official_title_fields(self):
        item=s.parse_official(page(),'83124329',NOW)
        self.assertEqual(item['title'],'新手上路');self.assertEqual(item['type'],'台劇')
        self.assertTrue(item['verified']);self.assertEqual(item['releasePrecision'],'year')
        self.assertNotIn('releaseDate',item)
    def test_scans_latest_and_leading_rows_not_old_catalogue(self):
        html='<div data-uia="locp-collections-title-row"><h2>接下來就看這部</h2><a href="https://www.netflix.com/tw/title/1">A</a></div><div data-uia="locp-collections-title-row"><h2>Netflix 最新作品</h2><a href="https://www.netflix.com/tw/title/2">B</a></div><div data-uia="locp-collections-title-row"><h2>經典舊片</h2><a href="https://www.netflix.com/tw/title/3">C</a></div>'
        self.assertEqual(s.official_ids(html),['1','2'])

    def test_movies_unavailable_old_titles_not_added(self):
        for html in [page(kind='Movie'),page(available=False),page(year=2023)]:
            self.assertIsNone(s.parse_official(html,'83124329',NOW))
    def test_cloud_region_unavailability_does_not_override_taiwan_catalogue(self):
        self.assertIsNone(s.parse_official(page(available=False),'83124329',NOW))
        item=s.parse_official(page(available=False),'83124329',NOW,listed_in_taiwan=True)
        self.assertEqual(item['title'],'新手上路')
        self.assertFalse(item['platformAvailabilityVerified'])
        self.assertEqual(item['releaseStatus'],'catalogue-listed')
        self.assertIsNone(s.parse_official(page(kind='Movie',available=False),'83124329',NOW,listed_in_taiwan=True))

    def test_release_evidence_requires_same_title_and_carries_date_source(self):
        item=s.parse_official(page(),'83124329',NOW)
        evidence={'title':'新手上路','releaseDate':'2026-10-18','releaseSourceUrl':'https://example.com/date'}
        self.assertEqual(s.apply_release_evidence(item,evidence)['releasePrecision'],'day')
        self.assertEqual(s.apply_release_evidence(item,{**evidence,'title':'別部作品'})['releasePrecision'],'year')

    def test_wrong_title_and_changed_layout_fail(self):
        for html,title_id in [(page(),'999'),('<html>blocked</html>','83124329')]:
            with self.assertRaises((ValueError,KeyError)):s.parse_official(html,title_id,NOW)
        with self.assertRaises(ValueError):s.official_ids('blocked')
    def test_success_empty_is_not_source_failure(self):
        def load(url):
            if url==s.SBS_HOME:return '<a href="https://programs.sbs.co.kr/drama/untitled/main">drama</a>'
            for slug,translation in s.SBS_TRANSLATIONS.items():
                source=s.SBS_SOURCE_URLS.get(slug,'https://programs.sbs.co.kr/drama/'+slug+'/main')
                if url==source:
                    if translation.get('sourceKeywords'):return '<html><body>'+' '.join(translation['sourceKeywords'])+'</body></html>'
                    return '<meta property="og:title" content="'+translation['originalTitle']+'"><meta name="description" content="'+translation['originalDescription']+'">'
            if 'programs.sbs.co.kr' in url:return '<meta property="og:title" content="새 드라마"><meta name="description" content="새로운 드라마를 소개하는 공식 방송사 소개문입니다">'
            if url==s.WETV_HOME:return '<a href="/zh-tw/play/3spckqfxno9qpkz">series</a>'
            if '/zh-tw/play/' in url:return wetv_page(region='泰國')
            if url==s.MANGO_URL:return json.dumps({'code':200,'data':{'hitDocs':[]}})
            if url==s.MANGO_DRAMA_URL:return json.dumps({'code':200,'data':{'hitDocs':[]}})
            if '/browse/' in url:return '<a href="https://www.netflix.com/tw/title/83124329">title</a>'
            if '/title/' in url:return page(kind='Movie')
            return '<rss><channel></channel></rss>'
        result=s.discover({},NOW,load)
        self.assertEqual(result['status'],'success');self.assertEqual({x['id'] for x in result['verified']},{'sbs-auto-'+slug for slug in s.SBS_TRANSLATIONS})
    def test_discovered_title_automatically_enters_recommendations(self):
        def load(url):
            if url==s.SBS_HOME:return '<a href="https://programs.sbs.co.kr/drama/untitled/main">drama</a>'
            for slug,translation in s.SBS_TRANSLATIONS.items():
                source=s.SBS_SOURCE_URLS.get(slug,'https://programs.sbs.co.kr/drama/'+slug+'/main')
                if url==source:
                    if translation.get('sourceKeywords'):return '<html><body>'+' '.join(translation['sourceKeywords'])+'</body></html>'
                    return '<meta property="og:title" content="'+translation['originalTitle']+'"><meta name="description" content="'+translation['originalDescription']+'">'
            if 'programs.sbs.co.kr' in url:return '<meta property="og:title" content="새 드라마"><meta name="description" content="새로운 드라마를 소개하는 공식 방송사 소개문입니다">'
            if url==s.WETV_HOME:return '<a href="/zh-tw/play/3spckqfxno9qpkz">series</a>'
            if '/zh-tw/play/' in url:return wetv_page(region='泰國')
            if url==s.MANGO_URL:return json.dumps({'code':200,'data':{'hitDocs':[]}})
            if url==s.MANGO_DRAMA_URL:return json.dumps({'code':200,'data':{'hitDocs':[]}})
            if '/browse/' in url:return '<a href="https://www.netflix.com/tw/title/83124329">title</a>'
            if '/title/' in url:return page()
            return '<rss><channel></channel></rss>'
        result=s.discover({},NOW,load)
        feed=s.merge({'recommendations':[]},result,NOW,reviewed=[])
        titles=[x['title'] for x in feed['recommendations']]
        self.assertIn('新手上路',titles)
        self.assertTrue({'惡夢','Dash'}.issubset(set(titles)))
        self.assertEqual(len({(x['title'],x['platform']) for x in feed['recommendations']}),len(feed['recommendations']))
        self.assertEqual(result['status'],'success')

    def test_source_failure_preserves_real_verification_time_then_expires(self):
        old=s.parse_official(page(),'83124329',NOW-dt.timedelta(days=1))
        def fail(url):raise OSError('HTTP 404')
        result=s.discover({'verified':[old]},NOW,fail)
        self.assertEqual(result['status'],'failed');self.assertNotEqual(result.get('lastSuccessfulAt'),NOW.isoformat(timespec='seconds'))
        self.assertEqual(result['verified'][0]['verifiedAt'],old['verifiedAt'])
        result=s.discover({'verified':[old]},NOW+dt.timedelta(days=8),fail)
        self.assertEqual(result['verified'],[])
    def test_merge_deduplicates_and_does_not_lose_manual_or_other_data(self):
        item=s.parse_official(page(),'83124329',NOW)
        feed={'recommendations':[{'title':'新手上路','platform':'Netflix','id':'manual'}],'cpblGames':[{'id':'keep'}]}
        out=s.merge(feed,{'verified':[item]},NOW,reviewed=[])
        self.assertEqual(len(out['recommendations']),1);self.assertEqual(out['cpblGames'],[{'id':'keep'}])
        out=s.merge({'recommendations':[]},{'verified':[item]},NOW+dt.timedelta(days=8),reviewed=[])
        self.assertEqual(out['recommendations'],[])


class PlatformReleaseLeadTests(unittest.TestCase):
    def test_monthly_platform_sources_become_visible_unverified_title_leads(self):
        rows=[
            {'platform':'Netflix','headline':'Netflix 12月韓劇片單：《夢響年代》年度新劇壓軸登場','source':'新聞','sourceUrl':'https://example.com/netflix','publishedAt':'2026-12-03T10:00:00+08:00'},
            {'platform':'HBO Max','headline':'HBO Max新片單：《信號》第2季回歸','source':'新聞','sourceUrl':'https://example.com/hbo','publishedAt':'2026-12-03T11:00:00+08:00'},
            {'platform':'WeTV','headline':'WeTV 12月新劇影集推薦','source':'新聞','sourceUrl':'https://example.com/wetv','publishedAt':'2026-12-03T12:00:00+08:00'},
            {'platform':'芒果TV','headline':'芒果TV2027劇集片單推薦｜15部必睇：鹹魚飛升/何不同舟渡/鳳不棲/恰逢春 - UHK 港生活','source':'新聞','sourceUrl':'https://example.com/mango','publishedAt':'2026-12-03T13:00:00+08:00'},
            {'platform':'Netflix','headline':'GQ片單：《沙丘》與《國寶》影集電影看不完','source':'新聞','sourceUrl':'https://example.com/gq','publishedAt':'2026-12-03T13:00:00+08:00'},
        ]
        leads=s.build_release_candidates(rows,[])
        self.assertEqual([x['title'] for x in leads],['夢響年代','信號',None,'鹹魚飛升','何不同舟渡','鳳不棲','恰逢春'])
        self.assertTrue(all(x['type']=='陸劇' for x in leads[-4:]))
        self.assertEqual(leads[0]['type'],'韓劇')
        self.assertNotIn('沙丘',[x['title'] for x in leads])
        self.assertFalse(leads[0]['verified'])
        wetv=next(x for x in leads if x['platform']=='WeTV')
        self.assertIsNone(wetv['title'])


    def test_zanghai_chuan_is_always_classified_as_mainland_drama(self):
        rows=[
            {'title':'藏海傳','type':'待核對','headline':'優酷《藏海傳》新劇即將推出'},
            {'title':'藏海传','type':'待核對','headline':'优酷《藏海传》新剧即将推出'},
        ]
        classified=s.classify_candidates(rows)
        self.assertEqual([x['type'] for x in classified],['陸劇','陸劇'])

    def test_zanghai_chuan_platform_release_lead_is_mainland_drama(self):
        rows=[{'platform':'優酷','headline':'優酷新劇《藏海傳》最新預告公開','sourceUrl':'https://example.com/zanghai'}]
        leads=s.build_release_candidates(rows,[])
        self.assertEqual(len(leads),1)
        self.assertEqual(leads[0]['title'],'藏海傳')
        self.assertEqual(leads[0]['type'],'陸劇')
        self.assertFalse(leads[0]['verified'])

    def test_release_leads_are_published_but_not_promoted_as_verified_recommendations(self):
        discovery={'verified':[],'releaseNews':[{'platform':'Netflix','headline':'Netflix新劇《新作品》','sourceUrl':'https://example.com/a','publishedAt':'2026-12-03T10:00:00+08:00'}]}
        out=s.merge({'recommendations':[]},discovery,NOW,reviewed=[])
        self.assertEqual(out['recommendations'],[])
        self.assertEqual(out['seriesDiscovery']['releaseCandidates'][0]['title'],'新作品')
        self.assertFalse(out['seriesDiscovery']['releaseCandidates'][0]['verified'])

class MangoTests(unittest.TestCase):
    def test_latest_episode_is_not_premiere_and_old_episodes_excluded(self):
        row={'clipId':'123','playPartId':'456','fstlvlId':'1','title':'官方綜藝','story':'節目介紹','updateInfo':'2026-10-25期'}
        payload={'code':200,'data':{'hitDocs':[row,{**row,'updateInfo':'2026-09-26期'},{**row,'updateInfo':'2026-10-27期'},{**row,'updateInfo':'2026-02-31期'}]}}
        items=s.parse_mango(json.dumps(payload),NOW)
        self.assertEqual(len(items),1);self.assertNotIn('releaseDate',items[0])
        self.assertEqual(items[0]['latestEpisodeDate'],'2026-10-25')
        self.assertEqual(s.merge({'recommendations':[]},{'verified':items},NOW,reviewed=[])['recommendations'],items)
    def test_mango_failure_does_not_refresh_old_timestamp(self):
        item={'id':'mango-auto-123','verifiedAt':(NOW-dt.timedelta(days=1)).isoformat()}
        def fail(url):raise OSError('unavailable')
        result=s.discover({'verified':[item]},NOW,fail)
        self.assertEqual(result['verified'][0]['verifiedAt'],item['verifiedAt'])
        self.assertEqual(s.discover({'verified':[item]},NOW+dt.timedelta(days=8),fail)['verified'],[])
    def test_invalid_mango_response_is_error_not_empty_success(self):
        with self.assertRaises(ValueError):s.parse_mango('{"code":500}',NOW)

class WeTVTests(unittest.TestCase):
    def test_official_fields_alias_and_no_invented_premiere(self):
        item=s.parse_wetv(wetv_page(),'3spckqfxno9qpkz',NOW)
        self.assertEqual((item['title'],item['type'],item['platform']),('美人餘','陸劇','WeTV'))
        self.assertIn('美人余',item['aliases']);self.assertNotIn('releaseDate',item)
        self.assertEqual(s.merge({'recommendations':[]},{'verified':[item]},NOW,reviewed=[])['recommendations'],[item])
    def test_country_year_redirect_and_broken_layout(self):
        self.assertIsNone(s.parse_wetv(wetv_page(region='泰國'),'3spckqfxno9qpkz',NOW))
        self.assertIsNone(s.parse_wetv(wetv_page(year=2025),'3spckqfxno9qpkz',NOW))
        for page in ['blocked',wetv_page(title_id='wrongtitle123')]:
            with self.assertRaises(ValueError):s.parse_wetv(page,'3spckqfxno9qpkz',NOW)
        with self.assertRaises(ValueError):s.wetv_ids('blocked')
    def test_discovery_and_failure_expiry(self):
        def load(url):return '<a href="/zh-tw/play/3spckqfxno9qpkz">series</a>' if url==s.WETV_HOME else wetv_page()
        items,sources=s.discover_wetv({},NOW,load)
        self.assertEqual(len(items),1);self.assertTrue(all(x['status']=='success' for x in sources))
        def fail(url):raise OSError('unavailable')
        saved,_=s.discover_wetv({'verified':items},NOW+dt.timedelta(days=1),fail)
        self.assertEqual(saved[0]['verifiedAt'],items[0]['verifiedAt']);self.assertTrue(saved[0]['verificationStale'])
        expired,sources=s.discover_wetv({'verified':items},NOW+dt.timedelta(days=8),fail)
        self.assertEqual(expired,[]);self.assertTrue(all(x['status']=='error' for x in sources))

class SBSTests(unittest.TestCase):
    def fixture(self):
        t=s.SBS_TRANSLATIONS['doctorx']
        return '<meta property="og:title" content="'+t['originalTitle']+'"><meta name="description" content="'+t['originalDescription']+'">'
    def test_translation_keeps_original_source_and_korean_release(self):
        item,pending=s.parse_sbs(self.fixture(),'doctorx',NOW)
        self.assertIsNone(pending);self.assertEqual(item['type'],'韓劇');self.assertEqual(item['platform'],'SBS')
        self.assertEqual(item['releaseDate'],'2026-10-09');self.assertIn('韓國首播',item['availabilityNote'])
        self.assertEqual(s.merge({'recommendations':[]},{'verified':[item]},NOW,reviewed=[])['recommendations'],[item])
    def test_sbs_known_current_dramas_are_translated_and_verified(self):
        for slug in ('goodpartner2', 'ninetosix'):
            translation=s.SBS_TRANSLATIONS[slug]
            page='<meta property="og:title" content="'+translation['originalTitle']+'"><meta name="description" content="'+translation['originalDescription']+'">'
            item,pending=s.parse_sbs(page,slug,NOW)
            self.assertIsNone(pending)
            self.assertEqual(item['platform'],'SBS')
            self.assertEqual(item['type'],'韓劇')
            self.assertEqual(item['releaseDate'],translation['releaseDate'])
            self.assertTrue(item['verified'])

    def test_sbs_upcoming_titles_use_official_source_fallbacks(self):
        nightmare='<html><body>악몽 방송일시 2027년 방송예정 김남길 이유미</body></html>'
        item,pending=s.parse_sbs(nightmare,'nightmare',NOW)
        self.assertIsNone(pending)
        self.assertEqual(item['title'],'惡夢')
        self.assertEqual(item['releaseStatus'],'upcoming')
        self.assertEqual(item['releaseWindow'],'預計2027年播出')
        self.assertNotIn('releaseDate',item)
        dash='<html><body>Dash Shin Hae Sun Kim Jun Han Park Bo Kyoung scheduled to premiere in February 2027</body></html>'
        item,pending=s.parse_sbs(dash,'dash',NOW)
        self.assertIsNone(pending)
        self.assertEqual(item['title'],'Dash')
        self.assertEqual(item['releaseStatus'],'upcoming')
        self.assertEqual(item['releaseWindow'],'預計2027年2月首播')
        self.assertNotIn('releaseDate',item)

    def test_sbs_award_event_is_not_a_drama_slug(self):
        page='<a href="https://programs.sbs.co.kr/drama/goodpartner2/main"><a href="https://programs.sbs.co.kr/drama/2026drama/main">'
        self.assertEqual(s.sbs_program_ids(page),['goodpartner2'])

    def test_changed_original_requires_translation_review(self):
        item,pending=s.parse_sbs(self.fixture().replace('하얀 가운','수정 가운'),'doctorx',NOW)
        self.assertIsNone(item);self.assertEqual(pending['translationStatus'],'待繁體中文翻譯核對')
        self.assertNotIn('publishedAt',pending)
        with self.assertRaises(ValueError):s.parse_sbs('<html>blocked</html>','doctorx',NOW)
        with self.assertRaises(ValueError):s.sbs_program_ids('blocked')
    def test_failure_keeps_timestamp_then_expires(self):
        def load(url):
            if url==s.SBS_HOME:return '<a href="https://programs.sbs.co.kr/drama/doctorx/main">title</a>'
            slug=next(key for key in s.SBS_TRANSLATIONS if s.SBS_SOURCE_URLS.get(key,'https://programs.sbs.co.kr/drama/'+key+'/main')==url)
            translation=s.SBS_TRANSLATIONS[slug]
            if translation.get('sourceKeywords'):return '<html><body>'+' '.join(translation['sourceKeywords'])+'</body></html>'
            return '<meta property="og:title" content="'+translation['originalTitle']+'"><meta name="description" content="'+translation['originalDescription']+'">'
        items,sources,queue=s.discover_sbs({},NOW,load)
        self.assertEqual(len(items),5);self.assertEqual(queue,[])
        self.assertTrue(all(source['status']=='success' for source in sources))
        def fail(url):raise OSError('blocked')
        saved,_,_=s.discover_sbs({'verified':items},NOW+dt.timedelta(days=1),fail)
        self.assertEqual(saved[0]['verifiedAt'],items[0]['verifiedAt'])
        self.assertEqual(s.discover_sbs({'verified':items},NOW+dt.timedelta(days=8),fail)[0],[])


class NetworkRetryTests(unittest.TestCase):
    def test_incomplete_read_is_retried_without_using_partial_html(self):
        from unittest.mock import MagicMock, patch
        import http.client
        bad=MagicMock();bad.__enter__.return_value.read.side_effect=http.client.IncompleteRead(b'partial',10)
        good=MagicMock();good.__enter__.return_value.read.return_value=b'complete response'
        with patch.dict(s.os.environ,{'WECARE_OFFLINE':'0'}), patch.object(s.urllib.request,'urlopen',side_effect=[bad,good]) as open_url:
            self.assertEqual(s.get('https://example.com'),'complete response')
            self.assertEqual(open_url.call_count,2)
    def test_retry_limit_and_permanent_http_errors(self):
        from unittest.mock import patch
        import http.client
        with patch.dict(s.os.environ,{'WECARE_OFFLINE':'0'}), patch.object(s.urllib.request,'urlopen',side_effect=http.client.IncompleteRead(b'partial',10)) as open_url:
            with self.assertRaises(http.client.IncompleteRead):s.get('https://example.com')
            self.assertEqual(open_url.call_count,3)
        error=s.urllib.error.HTTPError('https://example.com',404,'not found',None,None)
        with patch.dict(s.os.environ,{'WECARE_OFFLINE':'0'}), patch.object(s.urllib.request,'urlopen',side_effect=error) as open_url:
            with self.assertRaises(s.urllib.error.HTTPError):s.get('https://example.com')
            self.assertEqual(open_url.call_count,1)



class ConcurrentPublicationTests(unittest.TestCase):
    def test_merge_new_discovery_into_latest_feed_preserves_other_refreshes(self):
        now=NOW
        item=s.parse_official(page(),'83124329',now)
        latest={'updatedAt':'2026-10-29T09:20:00+08:00','recommendations':[],
            'categories':{'陸劇':[{'title':'最新娛樂新聞'}]},
            'chinaDramaNewTitles':{'checkedAt':'2026-10-29T09:20:00+08:00','items':[{'title':'最新新片消息'}]},
            'cpblGames':[{'id':'latest-game'}],'weeklyHot':{'checkedAt':'latest-weekly-check'}}
        out=s.merge(latest,{'verified':[item],'checkedAt':now.isoformat()},now,reviewed=[])
        self.assertEqual(out['categories']['陸劇'][0]['title'],'最新娛樂新聞')
        self.assertEqual(out['chinaDramaNewTitles']['checkedAt'],'2026-10-29T09:20:00+08:00')
        self.assertEqual(out['cpblGames'],[{'id':'latest-game'}])
        self.assertEqual(out['weeklyHot']['checkedAt'],'latest-weekly-check')
        self.assertEqual(out['recommendations'][0]['title'],'新手上路')



class MangoDramaCatalogueChecks(unittest.TestCase):
    def test_official_drama_rows_have_no_unverified_release_dates(self):
        payload={'code':200,'data':{'hitDocs':[{'title':'新芒果陸劇','clipId':123,'playPartId':456},
          {'title':'新芒果陸劇配音版','clipId':124,'playPartId':457}]}}
        rows=s.parse_mango_drama_catalogue(json.dumps(payload),NOW)
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]['platform'],'芒果TV')
        self.assertNotIn('releaseDate',rows[0])
        self.assertNotIn('verified',rows[0])
    def test_broken_mango_drama_catalogue_is_reported(self):
        with self.assertRaises(ValueError):s.parse_mango_drama_catalogue('{"code":404}',NOW)

class AdditionalPlatformChecks(unittest.TestCase):
    def test_official_pages_are_checked_without_claiming_premiere(self):
        samples={
          s.IQIYI_DRAMA_URL:'<a href="https://www.iq.com/album/new-drama-2026-abc">新劇甲</a><a href="/album/dubbed-abc">配音版</a>',
          s.HBO_PRESS_URL:'<a href="/tw/zh/series/new-hbo-show">New HBO Series</a>',
        }
        checks,updates=s.check_official_platforms(NOW,lambda url:samples[url])
        self.assertEqual({x['platform'] for x in checks if x['status']=='success'},{'愛奇藝','HBO Max'})
        self.assertEqual([x['title'] for x in updates],['新劇甲','New HBO Series'])
        self.assertTrue(all('首播日' in x['status'] for x in updates))
        self.assertTrue(all('releaseDate' not in x and 'verified' not in x for x in updates))
    def test_iqiyi_image_card_links_without_visible_anchor_text(self):
        markup='<a href="/album/2026-new-show?lang=zh_tw"><img alt="折月亮" src="/poster.webp"></a>'
        rows=s.official_link_titles(markup,s.IQIYI_DRAMA_URL,'www.iq.com','/album/')
        self.assertEqual(rows[0]['title'],'折月亮')
        self.assertTrue(rows[0]['sourceUrl'].startswith('https://www.iq.com/album/'))
    def test_layout_or_source_failure_is_recorded_not_misreported_success(self):
        def load(url):
            if url==s.IQIYI_DRAMA_URL:return '<html>no catalogue anchors</html>'
            raise OSError('timeout')
        checks,updates=s.check_official_platforms(NOW,load)
        self.assertEqual([x['status'] for x in checks],['error','error','error'])
        self.assertEqual(updates,[])
    def test_foreign_and_http_links_cannot_fake_official_titles(self):
        links=s.official_link_titles('<a href="https://evil.example/album/1">fake</a><a href="http://www.iq.com/album/2">http</a>',
             s.IQIYI_DRAMA_URL,'www.iq.com','/album/')
        self.assertEqual([x['title'] for x in links],[])

if __name__=='__main__':unittest.main()

