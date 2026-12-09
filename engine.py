import re, json, socket, ipaddress, requests
from urllib.parse import urlparse, urljoin
from bs4 import BeautifulSoup

HEADERS={'User-Agent':'LLMO-Diagnostic/1.0 (site audit; contact site administrator)'}

def safe_url(url):
    p=urlparse(url)
    if p.scheme not in ('http','https') or not p.hostname or p.username or p.password or p.port not in (None,80,443):
        raise ValueError('http/httpsの公開URLのみ対応しています。')
    host=p.hostname.lower().rstrip('.')
    if host in ('localhost','localhost.localdomain') or host.endswith(('.local','.internal','.localhost')):
        raise ValueError('内部アドレスにはアクセスできません。')
    try:
        addresses=socket.getaddrinfo(host,None,type=socket.SOCK_STREAM)
    except OSError:
        raise ValueError('ドメインを解決できません。')
    if not addresses or any(not ipaddress.ip_address(x[4][0]).is_global for x in addresses):
        raise ValueError('公開インターネット上のアドレスのみ診断できます。')
    return url

def fetch(url):
    safe_url(url)
    session=requests.Session(); session.trust_env=False
    for _ in range(4):
        resp=session.get(url,headers=HEADERS,timeout=(5,12),allow_redirects=False,stream=True)
        if resp.status_code in (301,302,303,307,308):
            dest=resp.headers.get('Location');resp.close()
            if not dest: raise ValueError('リダイレクト先が不明です。')
            url=urljoin(url,dest);safe_url(url);continue
        if resp.status_code>=400: raise ValueError(f'HTTP {resp.status_code}：ページを取得できません。')
        if 'text/html' not in resp.headers.get('Content-Type','').lower():
            raise ValueError('HTMLページではありません。')
        data=bytearray()
        for part in resp.iter_content(16384):
            data.extend(part)
            if len(data)>2_000_000: raise ValueError('ページ容量が2MBを超えています。')
        resp._content=bytes(data);resp.close()
        return url,resp
    raise ValueError('リダイレクトが多すぎます。')

def audit(url):
    final,resp=fetch(url)
    soup=BeautifulSoup(resp.content,'html.parser')
    for tag in soup(['script','style','noscript','svg']):tag.decompose()
    text=soup.get_text(' ',strip=True)
    headings={f'h{i}':[x.get_text(' ',strip=True) for x in soup.find_all(f'h{i}')] for i in range(1,7)}
    title=soup.title.get_text(' ',strip=True) if soup.title else ''
    description=soup.find('meta',attrs={'name':re.compile('^description$',re.I)})
    desc=description.get('content','') if description else ''
    schema=len(soup.find_all('script',type='application/ld+json')) # scripts removed: handled below via original HTML
    original=BeautifulSoup(resp.content,'html.parser')
    schema=len(original.find_all('script',type='application/ld+json'))
    links=[a.get('href','') for a in soup.find_all('a',href=True)]
    internal=sum(urlparse(urljoin(final,l)).hostname==urlparse(final).hostname for l in links)
    external=sum(urlparse(urljoin(final,l)).hostname not in (None,urlparse(final).hostname) for l in links)
    images=soup.find_all('img')
    alt_count=sum(bool(i.get('alt','').strip()) for i in images)
    # robots is advisory only; a failed fetch is not interpreted as a block.
    robots='未確認'
    try:
        root=urlparse(final); robot_url=f'{root.scheme}://{root.netloc}/robots.txt'
        _,rr=fetch_text(robot_url)
        robots='取得可能' if rr.status_code==200 else '取得不可・要確認'
    except Exception:robots='未確認'
    tests=[
      ('ページ取得',20,20,'HTMLページを正常取得できました。','取得できない場合はサーバー・アクセス制限を確認してください。'),
      ('タイトル',10,10 if 10<=len(title)<=75 else (5 if title else 0),f'タイトル：{title[:100] or "未設定"}','ページ固有の内容が伝わるタイトルを設定してください。'),
      ('説明文',10,10 if 50<=len(desc)<=180 else (5 if desc else 0),f'meta description：{len(desc)}文字','ページの内容を端的に説明する文章を設定してください。'),
      ('見出し構造',15,15 if len(headings['h1'])==1 and bool(headings['h2']) else (8 if headings['h1'] else 0),f'H1：{len(headings["h1"])}件、H2：{len(headings["h2"])}件','H1を明確にし、H2で内容を整理してください。'),
      ('本文の充実度',15,15 if len(text)>=1500 else (8 if len(text)>=500 else 0),f'本文文字数：約{len(text)}文字','質問に直接答える具体的な情報を増やしてください。文字数だけで品質は判断できません。'),
      ('構造化データ',10,10 if schema else 0,f'JSON-LD：{schema}件','適切な種類の構造化データを検討してください。設置だけでAI掲載が保証されるものではありません。'),
      ('内部リンク',10,10 if internal>=3 else (5 if internal else 0),f'内部リンク：{internal}件','関連ページへのわかりやすいリンクを追加してください。'),
      ('画像の代替テキスト',5,5 if not images or alt_count==len(images) else (2 if alt_count else 0),f'alt設定：{alt_count}/{len(images)}件','情報を持つ画像には内容を表すaltを設定してください。'),
      ('外部参照',5,5 if external else 0,f'外部リンク：{external}件','根拠となる一次資料がある場合は参照先を明示してください。'),
    ]
    items=[{'name':n,'max':m,'score':s,'evidence':e,'advice':a} for n,m,s,e,a in tests]
    return {'url':final,'title':title,'description':desc,'score':sum(t['score'] for t in items),'items':items,'headings':headings,'text_length':len(text),'robots':robots,'note':'この点数は取得した単一ページの技術・情報構造を簡易評価したもので、AI検索での露出率や順位を予測しません。'}

def fetch_text(url):
    safe_url(url)
    session=requests.Session();session.trust_env=False
    r=session.get(url,timeout=(3,5),headers=HEADERS,allow_redirects=False,stream=True)
    return url,r

def analyze_answer(answer,brand,competitors,site_url=''):
    names=[brand]+[n for n in competitors if n.strip()]
    result={name:bool(name.strip()) and name.casefold() in answer.casefold() for name in names}
    urls=re.findall(r'https?://[^\s<>"\]\)]+',answer)
    domain=urlparse(site_url).hostname or ''
    citations=[u.rstrip('.,。') for u in urls]
    return {'mentions':result,'urls':citations,'site_cited':any(domain and urlparse(u).hostname and (urlparse(u).hostname==domain or urlparse(u).hostname.endswith('.'+domain)) for u in citations)}

def gemini_query(key,question,model='gemini-2.5-flash'):
    if not re.fullmatch(r'gemini-[a-zA-Z0-9.-]+',model):raise ValueError('モデル名が不正です。')
    endpoint=f'https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent'
    payload={'contents':[{'parts':[{'text':question}]}], 'generationConfig':{'temperature':0.2}}
    r=requests.post(endpoint,headers={'x-goog-api-key':key,'Content-Type':'application/json'},json=payload,timeout=35)
    if r.status_code!=200:raise ValueError(f'Gemini APIエラー（HTTP {r.status_code}）。無料枠・モデル名・APIキーを確認してください。')
    data=r.json();return '\n'.join(p.get('text','') for c in data.get('candidates',[]) for p in c.get('content',{}).get('parts',[]))
