"""Small restartable scheduler. Jobs and stages use ports, never database sessions."""
import logging
import os
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

from campus_backend.classification.collected_facts import analyze_collected_document
from campus_backend.documents.service import extract_document
from campus_backend.core.storage import StorageError
from .html import decode_html, parse_list, ParseError
from .http import FetchError
from .service import CollectionService, job_id, notice_id, source_http_options, title_only

logger=logging.getLogger(__name__)

# 每个栏目最多回翻几页历史。通知的时效性都落在前几页，翻到底只会把几年前的
# 公示重新捞一遍；需要更深的存档时用 CAMPUS_HISTORY_PAGES 调大。
HISTORY_PAGES = int(os.environ.get('CAMPUS_HISTORY_PAGES', '3'))
# 抽样核查模式：每个栏目只处理列表最前面的若干条，用于快速确认栏目是否可采。
# 0 表示不额外裁剪。无论怎么设，单栏单轮都不会超过 MAX_ITEMS_PER_SOURCE：
# 列表页常有几十条历史条目，全量入队会让队列在每轮巡检时成倍膨胀。
ITEMS_PER_SOURCE = int(os.environ.get('CAMPUS_ITEMS_PER_SOURCE', '0'))
MAX_ITEMS_PER_SOURCE = int(os.environ.get('CAMPUS_MAX_ITEMS_PER_SOURCE', '40'))
# 只收最近多少天内发布的条目。栏目列表页常把几年前的旧公告挂在末尾，
# 全部收进来只会稀释正文质量；0 表示不过滤（历史回补时需要）。
PUBLISH_WINDOW_DAYS = int(os.environ.get('CAMPUS_PUBLISH_WINDOW_DAYS', '0'))
# 采集时间下限：更早的条目不再抓取、不再入库。学生只看近期通知，历史公告没有使用价值。
# 留空表示不设下限；到期需要回补历史时把它清空即可。
PUBLISH_SINCE_DEFAULT = '2026-11-01'


def publish_since():
    return os.environ.get('CAMPUS_PUBLISH_SINCE', PUBLISH_SINCE_DEFAULT).strip()
# 附件识别失败后的重试上限。源站把附件链接写错、返回 404、或用站外短链时，
# 重试多少次都不会成功，无上限重试只会让同一个僵尸任务在每轮巡检里反复失败。
# 递增退避下 5 次约覆盖一小时，足够跨过真正的识别服务抖动。
MAX_DOCUMENT_ATTEMPTS = int(os.environ.get('CAMPUS_MAX_DOCUMENT_ATTEMPTS', '5'))


class CollectorWorker:
    def __init__(self,sources,jobs,notices,assets,http,*,clock=None,ocr=None):
        self.sources,self.jobs,self.notices=sources,jobs,notices
        self.assets,self.http,self.ocr=assets,http,ocr
        self.clock=clock or (lambda:datetime.now(timezone.utc))
        self.collection=CollectionService(http,assets)

    def _list(self,source,job):
        url=job['payload']['url']
        if source.get('direct_article'):
            parsed={'items':[{'url':url,'title':source.get('article_title') or source.get('direct_article_title') or source['name'],'published_at':source.get('published_at')}],'next_urls':[]}
        else:
            response=self.http.get(url,source['allowed_hosts'],**source_http_options(source))
            parsed=parse_list(decode_html(response),source,response['url'])
        items = parsed['items']
        if PUBLISH_WINDOW_DAYS:
            # 没有日期的条目保留：有些栏目列表不显示日期，交给抓取后再判断。
            cutoff = (self.clock() - timedelta(days=PUBLISH_WINDOW_DAYS)).date().isoformat()
            items = [i for i in items if not i.get('published_at') or i['published_at'] >= cutoff]
        if PUBLISH_SINCE := publish_since():
            items = [i for i in items if not i.get('published_at') or i['published_at'] >= PUBLISH_SINCE]
        limit = min(ITEMS_PER_SOURCE or MAX_ITEMS_PER_SOURCE, MAX_ITEMS_PER_SOURCE)
        for item in items[:limit]:
            self.jobs.enqueue(job_id('detail',source['source_id'],item['url']),'detail',source['source_id'],item,
                              self.clock(),repeat=job['kind']=='source',parent=job)
        if job['kind']=='source' and not ITEMS_PER_SOURCE:
            for item in self.notices.refresh_candidates(source['source_id']):
                self.jobs.enqueue(job_id('detail',source['source_id'],item['url']),'detail',source['source_id'],item,
                                  self.clock(),repeat=True,parent=job)
        history_added=False
        depth=job['payload'].get('depth',0)
        for next_url in parsed['next_urls']:
            if depth>=HISTORY_PAGES:
                break
            added=self.jobs.enqueue(job_id('history',source['source_id'],next_url),'history',source['source_id'],
                                    {'url':next_url,'depth':depth+1},self.clock(),parent=job)
            history_added=history_added or added
        mode=source.get('history_mode')
        if mode in ('unknown','restricted'):
            history_status=mode
        elif self.jobs.history_pending(source['source_id'],job['id']):
            history_status='running'
        elif parsed['next_urls'] or job['kind']=='history' or mode in ('single_page','direct') or source.get('direct_article'):
            history_status='complete'
        else:
            history_status='unknown'
        self.sources.update_status(source['source_id'],self.clock(),status='checking' if source.get('direct_article') else 'ready',
                                   success=job['kind']=='source' and not source.get('direct_article'),
                                   history_status=history_status,job=job)

    def _detail(self,source,job):
        item=job['payload']
        # 队列里可能还压着时间下限之前的旧条目，直接跳过，不再浪费请求。
        since=publish_since()
        if since and item.get('published_at') and item['published_at']<since:
            return True
        job['fetch_started_at']=self.clock()
        host=urlsplit(item['url']).hostname
        if host in source.get('title_only_hosts',[]):
            raw=title_only(source,item,code='external_title_only',message='公开栏目提供外部链接，本阶段仅收录标题和官方跳转',now=job['fetch_started_at'])
        else:
            raw=self.collection.article(source,item,now=job['fetch_started_at'])
        # 列表页没给日期的条目，抓完才知道真实发布时间；早于下限的不入库。
        since=publish_since()
        published=(raw.get('payload') or {}).get('published_at')
        too_old = since and published and published < since
        if not too_old:
            self.notices.save_raw(raw,self.clock(),job=job)
        if source.get('unit_type') == 'contest_official':
            blocked = next((e for e in raw.get('errors', []) if e['code'] == 'access_restricted'), None)
            if blocked:
                raise FetchError(blocked['code'], blocked['message'])
        if too_old:
            return True
        if source.get('direct_article'):
            self.sources.update_status(source['source_id'],self.clock(),status='ready',success=True,job=job)
        retry=next((error for error in raw.get('errors',[]) if error.get('code') in ('network_error','rate_limited','http_error')),None)
        if retry:
            self.jobs.retry(job,self.clock(),delay=30 if retry['code']=='network_error' else 300,error=f"{retry['code']}:部分附件待重试")
            return False
        return True

    def _document(self,source,job):
        current=self.notices.get(job['payload']['notice_id'])
        if current and current['latest_version']!=job['payload']['content_version']:
            return True
        raw=self.notices.raw(job['payload']['notice_id'],job['payload']['content_version'])
        if raw is None:
            raise ValueError('Document task refers to a missing original')
        document=extract_document(raw,self.assets.root,ocr=self.ocr,now=self.clock())
        # 原件已入库但正文刚解析出真实日期的，同样按时间下限把关，避免历史公告回流。
        since=publish_since()
        published=(document.get('payload') or {}).get('published_at')
        if since and published and published<since:
            return True
        analysis=analyze_collected_document(document,now=self.clock())
        published=self.notices.publish(document,analysis,self.clock(),job=job)
        if not published:
            current=self.notices.get(job['payload']['notice_id'])
            if current and current['latest_version']!=job['payload']['content_version']:
                return True
        # Empty OCR is a stable reading gap, not evidence of a transient outage.
        # Keep the partial artifact; changed originals or explicit reprocessing
        # can retry it without repeatedly spending OCR on unchanged QR images.
        transient={'ocr_unavailable','ocr_timeout','ocr_failed','document_timeout','asset_unavailable','extraction_failed'}
        if any(error.get('code') in transient for error in document.get('errors',[])) \
                and job['attempts'] < MAX_DOCUMENT_ATTEMPTS:
            self.jobs.retry(job,self.clock(),delay=min(1200,60*max(1,job['attempts'])),error='document_retry:部分识别暂未完成')
            return False
        return True

    def tick(self,*,max_jobs=20,source_ids=None,schedule=True,kinds=None):
        scheduled=self.sources.schedule(self.clock(),source_ids=source_ids) if schedule else 0
        stats={'scheduled':scheduled,'processed':0,'failed':0}
        for _ in range(max_jobs):
            job=self.jobs.claim(self.clock(),kinds=kinds,source_ids=source_ids)
            if job is None:
                break
            source=self.sources.get(job['source_id'])
            official = source and source.get('unit_type') == 'contest_official'
            try:
                if not source or source.get('status')!='enabled':
                    self.jobs.finish(job,self.clock())
                    continue
                if official and source.get('state') == 'access_restricted' and job['kind'] in ('history', 'detail'):
                    self.jobs.finish(job,self.clock())
                    continue
                if job.get('last_error','') and job['last_error'].startswith('network_error:'):
                    probe_url=job['payload'].get('url',source['url'])
                    self.http.probe(probe_url,source['allowed_hosts'],**source_http_options(source))
                if job['kind'] in ('source','history'):
                    self._list(source,job)
                elif job['kind']=='detail':
                    if not self._detail(source,job):
                        stats['failed']+=1
                        continue
                elif job['kind']=='document':
                    if not self._document(source,job):
                        stats['failed']+=1
                        continue
                else:
                    raise ValueError('Unsupported durable job kind')
                self.jobs.finish(job,self.clock())
                stats['processed']+=1
            except (FetchError,ParseError) as exc:
                delay=30 if exc.code=='network_error' else (getattr(exc,'retry_after',None) or 300)
                if official and (exc.code == 'access_restricted' or (job['kind'] == 'source' and exc.code == 'network_error')):
                    self.sources.update_status(source['source_id'], self.clock(), status=exc.code, error=exc.message, job=job)
                    self.jobs.finish(job, self.clock())
                    stats['failed'] += 1
                    continue
                if job['kind']=='detail':
                    item=job['payload']
                    started=job.get('fetch_started_at',self.clock())
                    raw=title_only(source,item,code=exc.code,message=exc.message,now=started)
                    self.notices.save_raw(raw,self.clock(),job=job)
                    self.notices.record_failure(notice_id(item['url']),exc.code,exc.message,self.clock(),job=job,fetch_started_at=started)
                    if source.get('direct_article'):
                        self.sources.update_status(source['source_id'],self.clock(),status=exc.code,error=exc.message,job=job)
                else:
                    self.sources.update_status(source['source_id'],self.clock(),status=exc.code,error=exc.message,job=job)
                self.jobs.retry(job,self.clock(),delay=delay,error=f'{exc.code}:{exc.message}')
                stats['failed']+=1
            except Exception as exc:
                # Public messages omit paths, credentials and raw exception payloads.
                logger.warning('collector task failed id=%s kind=%s error_type=%s',job['id'],job['kind'],type(exc).__name__)
                if job['kind']=='document':
                    self.notices.record_failure(job['payload']['notice_id'],'processing_error','识别暂未完成，保留上次成功结果',self.clock(),job=job,expected_version=job['payload']['content_version'])
                elif job['kind'] in ('source','history'):
                    self.sources.update_status(source['source_id'],self.clock(),status='processing_error',error='栏目处理异常，等待自动重试',job=job)
                self.jobs.retry(job,self.clock(),delay=60,error='processing_error:处理暂未完成，保留上次成功结果')
                stats['failed']+=1
        return stats

    def run_forever(self,*,stop=None,duration=None,max_jobs=10,kinds=None,schedule=True):
        began=time.monotonic()
        while not (stop and stop.is_set()):
            if duration is not None and time.monotonic()-began>=duration:
                break
            try:
                result=self.tick(max_jobs=max_jobs,kinds=kinds,schedule=schedule)
                if result['processed'] or result['failed']:
                    logger.info('collector tick %s',result)
                else:
                    time.sleep(1)
            except StorageError:
                logger.warning('collector storage unavailable; retrying in 5 seconds')
                time.sleep(5)
